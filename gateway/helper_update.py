#!/usr/bin/env python3
"""Check and update the separately installed sudo helper and root helpers.

The gateway auto-updates itself into ~/.mcp-gateway/versions/<v> with ~/.mcp-gateway/current pointing at the active
version. The sudo helper (~/.local/lib/mcpgw-sudo/) and root helpers (/usr/local/sbin/mcpgw-* and
/usr/local/lib/mcpgw/reboot-once/) are NOT replaced by the updater automatically.

  status():       compare installed helper files byte-for-byte with current/gateway/ (sudo helper) and
                  current/scripts/linux/reboot-once/ (root helpers).
  update_helper(): copy sudo helper files from current/gateway/ over a plain user-owned install in the user's home
                  directory (compiles every new file first, backs up to previous/, writes atomically, restarts
                  mcp-gateway-sudo.service, runs `mcp-gateway backend restart sudo` only if sudo_mcp.py changed,
                  rolls back automatically if the unit is not active afterwards, never downgrades silently).
  rollback_helper(): restore previous/ and restart mcp-gateway-sudo.service (and backend restart sudo if
                  sudo_mcp.py changed). Never run automatically.
  Root-owned broker (/etc/mcpgw-sudo.conf, docs/ROOT-BROKER.md): status compares /usr/local/lib/mcpgw-sudo/ and
                  offers no command; update and rollback are refused (only its installer updates it); the root
                  helpers are not offered from a release whose login backend does not know that broker.

All paths and the command runner are injectable for tests. Stdlib only.
"""
import getpass
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time

SUDO_FILES = ("sudo_broker.py", "sudo_mcp.py", "crash_login.py")
SUDO_REQUIRED = ("sudo_broker.py", "sudo_mcp.py")
SUDO_UNIT = "mcp-gateway-sudo.service"
ROOT_SBIN_FILES = (
    "mcpgw-reboot-once",
    "mcpgw-autologin-reset",
    "mcpgw-relogin-once",
    "mcpgw-login-backend",
)
ROOT_LIB_SUBDIR = "reboot-once"
# The optional root-owned broker (scripts/linux/root-broker, docs/ROOT-BROKER.md): this file marks it, and its code
# lives in ROOT_BROKER_DIR. It is updated only by running its installer again, never from current/ by this module.
ROOT_BROKER_CONF = "/etc/mcpgw-sudo.conf"
ROOT_BROKER_DIR = "/usr/local/lib/mcpgw-sudo"
ROOT_BROKER_HOW = ("the sudo broker is root-owned here (docs/ROOT-BROKER.md): update it by running "
                   "sudo scripts/linux/root-broker/install.sh again from a checkout you have read, "
                   "not with mcp-gateway update helper")
# A login backend that knows the root-owned broker names its file; an older one would refuse that broker's requests.
ROOT_BROKER_MARK = b"/usr/local/lib/mcpgw-sudo/sudo_broker.py"
MARKER_NAME = ".updated-from-version"
MANIFEST_NAME = "manifest.json"
SEMVER_RE = re.compile(
    r"^v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?:-([0-9A-Za-z.-]{1,40}))?(?:\+[0-9A-Za-z.-]{1,40})?$"
)


# ---------------------------------------------------------------- versions

def _parse_ver(v):
    m = SEMVER_RE.match(str(v or "").strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)


def _norm_ver(v):
    p = _parse_ver(v)
    return str(v).strip().lstrip("v") if p else ""


def _pre_cmp(a, b):
    if a == b:
        return 0
    if a is None:
        return 1          # 1.0.0 > 1.0.0-rc.1
    if b is None:
        return -1
    xa, xb = a.split("."), b.split(".")
    for x, y in zip(xa, xb):
        if x == y:
            continue
        if x.isdigit() and y.isdigit():
            return -1 if int(x) < int(y) else 1
        if x.isdigit() != y.isdigit():
            return -1 if x.isdigit() else 1
        return -1 if x < y else 1
    return (len(xa) > len(xb)) - (len(xa) < len(xb))


def cmp_ver(a, b):
    """Semver precedence; returns -1, 0 or 1."""
    pa, pb = _parse_ver(a), _parse_ver(b)
    if pa is None or pb is None:
        return (pa is not None) - (pb is not None)
    if pa[:3] != pb[:3]:
        return -1 if pa[:3] < pb[:3] else 1
    return _pre_cmp(pa[3], pb[3])


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def _write_atomic_bytes(path, data, mode=0o755):
    """Write bytes atomically (temp file + fsync + chmod + os.replace + dir fsync)."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        fd = os.open(d, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except OSError:
        pass


# ---------------------------------------------------------------- paths & runner

def _resolve(
    mcpgw_home=None,
    current_dir=None,
    sudo_src_dir=None,
    sudo_dir=None,
    prev_dir=None,
    root_src_dir=None,
    root_sbin_dir=None,
    root_lib_dir=None,
    user_home=None,
    expected_uid=None,
    cli_path=None,
    backend_restart_cmd=None,
    root_conf=None,
    root_broker_dir=None,
):
    uh = user_home if user_home is not None else os.path.expanduser("~")
    if root_conf is None:     # tests point it into their sandbox, so a root-owned test laptop runs them unchanged
        root_conf = os.environ.get("MCPGW_TEST_ROOT_BROKER_CONF") or ROOT_BROKER_CONF
    home = mcpgw_home if mcpgw_home is not None else (os.environ.get("MCPGW_HOME") or os.path.join(uh, ".mcp-gateway"))
    cur = current_dir if current_dir is not None else os.path.join(home, "current")
    s_src = sudo_src_dir if sudo_src_dir is not None else os.path.join(cur, "gateway")
    s_dir = sudo_dir if sudo_dir is not None else os.path.join(uh, ".local", "lib", "mcpgw-sudo")
    p_dir = prev_dir if prev_dir is not None else os.path.join(s_dir, "previous")
    r_src = root_src_dir if root_src_dir is not None else os.path.join(cur, "scripts", "linux", ROOT_LIB_SUBDIR)
    r_sbin = root_sbin_dir if root_sbin_dir is not None else "/usr/local/sbin"
    r_lib = root_lib_dir if root_lib_dir is not None else "/usr/local/lib/mcpgw"
    uid = os.getuid() if expected_uid is None else expected_uid
    if backend_restart_cmd is None:
        cp = cli_path or os.path.join(home, "bin", "mcp-gateway")
        backend_restart_cmd = [sys.executable, "-I", cp, "backend", "restart", "sudo"]
    return {
        "mcpgw_home": home,
        "current_dir": cur,
        "sudo_src_dir": s_src,
        "sudo_dir": s_dir,
        "prev_dir": p_dir,
        "root_src_dir": r_src,
        "root_sbin_dir": r_sbin,
        "root_lib_dir": r_lib,
        "user_home": uh,
        "expected_uid": uid,
        "backend_restart_cmd": list(backend_restart_cmd),
        "root_conf": root_conf,
        "root_broker_dir": root_broker_dir if root_broker_dir is not None else ROOT_BROKER_DIR,
    }


def root_owned(p):
    """True when this computer runs the root-owned broker (its marker file exists)."""
    return os.path.lexists(p["root_conf"])


def _default_run(cmd, timeout=60):
    env = dict(os.environ)
    if cmd and cmd[0] == "systemctl" and not env.get("XDG_RUNTIME_DIR"):
        env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    try:
        return subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=timeout)
    except FileNotFoundError:
        return subprocess.CompletedProcess(cmd, 127, "", f"{cmd[0]}: not found")
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(cmd, 124, "", f"{cmd[0]}: timed out")


def _in_user_home(path, user_home):
    try:
        real_home = os.path.realpath(user_home)
        real_path = os.path.realpath(path)
        return os.path.commonpath([real_home, real_path]) == real_home and real_path != real_home
    except ValueError:
        return False


def check_user_owned_broker(sudo_dir, user_home, expected_uid):
    """Return (state, message). state is 'ok', 'not-installed' or 'refused'."""
    broker = os.path.join(sudo_dir, "sudo_broker.py")
    try:
        ds = os.lstat(sudo_dir)
    except FileNotFoundError:
        return "not-installed", (
            f"sudo helper is not installed ({broker} does not exist). "
            "Install it first: mcp-gateway setup laptop --sudo-broker yes"
        )
    except PermissionError:
        return "refused", (
            f"cannot access {sudo_dir} (permission denied). "
            "If this is a root-owned install, re-run its installer instead."
        )
    if not stat.S_ISDIR(ds.st_mode):
        return "refused", (
            f"{sudo_dir} is not a plain directory (it may be a symlink or a root-owned install). "
            "Re-run its installer instead."
        )
    if ds.st_uid != expected_uid:
        return "refused", (
            f"{sudo_dir} is owned by uid {ds.st_uid}, not this user (uid {expected_uid}). "
            "If this is a root-owned install, re-run its installer instead."
        )
    if not _in_user_home(sudo_dir, user_home):
        return "refused", (
            f"{sudo_dir} is outside your home directory ({user_home}). "
            "If this is a root-owned install, re-run its installer instead."
        )
    try:
        bs = os.lstat(broker)
    except FileNotFoundError:
        return "not-installed", (
            f"sudo helper is not installed ({broker} does not exist). "
            "Install it first: mcp-gateway setup laptop --sudo-broker yes"
        )
    except PermissionError:
        return "refused", (
            f"cannot access {broker} (permission denied). "
            "If this is a root-owned install, re-run its installer instead."
        )
    if not stat.S_ISREG(bs.st_mode):
        return "refused", (
            f"{broker} is not a plain file (it may be a symlink or a root-owned install). "
            "Re-run its installer instead."
        )
    if bs.st_uid != expected_uid:
        return "refused", (
            f"{broker} is owned by uid {bs.st_uid}, not this user (uid {expected_uid}). "
            "If this is a root-owned install, re-run its installer instead."
        )
    return "ok", ""


def _check_user_owned_file(path, expected_uid):
    """Return (exists, error_message). Missing file is ok (exists=False, error='')."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False, ""
    except PermissionError:
        return True, f"cannot access {path} (permission denied); re-run its installer instead"
    if not stat.S_ISREG(st.st_mode):
        return True, f"{path} is not a plain file (it may be a symlink); re-run its installer instead"
    if st.st_uid != expected_uid:
        return True, f"{path} is owned by uid {st.st_uid}, not this user (uid {expected_uid}); re-run its installer instead"
    return True, ""


def _check_user_owned_dir(path, expected_uid):
    """Return (exists, error_message). Missing directory is ok (exists=False, error='')."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False, ""
    except PermissionError:
        return True, f"cannot access {path} (permission denied)"
    if not stat.S_ISDIR(st.st_mode):
        return True, f"{path} is not a plain directory (it may be a symlink)"
    if st.st_uid != expected_uid:
        return True, f"{path} is owned by uid {st.st_uid}, not this user (uid {expected_uid})"
    return True, ""


def _current_user_name():
    user = os.environ.get("USER") or ""
    if not user:
        try:
            user = getpass.getuser()
        except Exception:  # noqa: BLE001
            user = "USER"
    return user


# ---------------------------------------------------------------- status

def _root_broker_status(p):
    """Status of the root-owned broker's copy against current/gateway/. Never offers a command: only its installer
    updates it."""
    out = {"status": "cannot-check", "changed": [], "missing": [], "unreadable": [], "detail": "", "command": "",
           "current_version": _norm_ver(_read_text(os.path.join(p["current_dir"], "VERSION"))),
           "marker_version": "", "downgrade": False, "user_owned": False, "root_owned": True}
    if not os.path.isdir(p["sudo_src_dir"]):
        out["detail"] = f"root-owned; no release files at {p['sudo_src_dir']}"
        return out
    for name in SUDO_FILES:
        src = os.path.join(p["sudo_src_dir"], name)
        dst = os.path.join(p["root_broker_dir"], name)
        if not os.path.isfile(src):
            continue
        try:
            same = _read_bytes(src) == _read_bytes(dst)
        except FileNotFoundError:
            out["missing"].append(name)
            continue
        except OSError:
            out["unreadable"].append(name)
            continue
        if not same:
            out["changed"].append(name)
    if out["changed"] or out["missing"]:
        out["status"] = "behind"
        out["detail"] = ROOT_BROKER_HOW
    elif out["unreadable"]:
        out["detail"] = "root-owned; unreadable: " + ", ".join(out["unreadable"])
    else:
        out["status"] = "up-to-date"
        out["detail"] = "root-owned (docs/ROOT-BROKER.md)"
    return out


def _sudo_status(p):
    if root_owned(p):
        return _root_broker_status(p)
    broker = os.path.join(p["sudo_dir"], "sudo_broker.py")
    own_state, own_msg = check_user_owned_broker(p["sudo_dir"], p["user_home"], p["expected_uid"])
    user_owned = own_state == "ok"
    cur_ver = _norm_ver(_read_text(os.path.join(p["current_dir"], "VERSION")))
    marker_raw = _read_text(os.path.join(p["sudo_dir"], MARKER_NAME))
    marker_ver = _norm_ver(marker_raw)
    downgrade = bool(marker_ver and (not cur_ver or cmp_ver(cur_ver, marker_ver) < 0))

    base = {
        "status": "not-installed",
        "changed": [],
        "missing": [],
        "unreadable": [],
        "detail": "",
        "command": "",
        "current_version": cur_ver,
        "marker_version": marker_ver,
        "downgrade": downgrade,
        "user_owned": user_owned,
    }
    if own_state == "not-installed":
        return base

    # Even if not user-owned, check whether files are readable so status stays accurate.
    try:
        bs = os.lstat(broker)
        if not stat.S_ISREG(bs.st_mode):
            base["status"] = "cannot-check"
            base["detail"] = f"{broker} is not a plain file"
            return base
    except FileNotFoundError:
        return base
    except OSError:
        base["status"] = "cannot-check"
        base["detail"] = f"cannot read {broker}"
        return base

    if not os.path.isdir(p["sudo_src_dir"]):
        base["status"] = "cannot-check"
        base["detail"] = f"no release files at {p['sudo_src_dir']}"
        return base

    changed, missing, unreadable, src_missing = [], [], [], []
    for name in SUDO_FILES:
        src = os.path.join(p["sudo_src_dir"], name)
        dst = os.path.join(p["sudo_dir"], name)
        if not os.path.isfile(src):
            if name in SUDO_REQUIRED:
                src_missing.append(name)
            continue
        try:
            src_data = _read_bytes(src)
        except OSError:
            src_missing.append(name)
            continue
        try:
            st = os.lstat(dst)
        except FileNotFoundError:
            missing.append(name)
            continue
        except OSError:
            unreadable.append(name)
            continue
        if not stat.S_ISREG(st.st_mode):
            unreadable.append(name)
            continue
        try:
            dst_data = _read_bytes(dst)
        except OSError:
            unreadable.append(name)
            continue
        if dst_data != src_data:
            changed.append(name)

    base["changed"] = changed
    base["missing"] = missing
    base["unreadable"] = unreadable

    if changed or missing:
        base["status"] = "behind"
        if downgrade:
            base["detail"] = (
                f"current/ is {cur_ver or 'unknown'}, older than installed helper marker ({marker_ver})"
            )
            base["command"] = ""
        elif not user_owned:
            base["detail"] = "not a plain user-owned install; re-run its installer instead"
            base["command"] = ""
        else:
            base["command"] = "mcp-gateway update helper"
    elif unreadable or src_missing:
        base["status"] = "cannot-check"
        parts = []
        if unreadable:
            parts.append("unreadable: " + ", ".join(unreadable))
        if src_missing:
            parts.append("missing in current/: " + ", ".join(src_missing))
        base["detail"] = "; ".join(parts)
    else:
        base["status"] = "up-to-date"
        if downgrade:
            base["detail"] = (
                f"current/ is {cur_ver or 'unknown'}, older than installed helper marker ({marker_ver})"
            )
    return base


def _root_pairs(p):
    """Return [(src, dst, label)] matching scripts/linux/reboot-once/install.sh."""
    r_src = p["root_src_dir"]
    pairs = []
    for name in ROOT_SBIN_FILES:
        pairs.append((os.path.join(r_src, name), os.path.join(p["root_sbin_dir"], name), name))
    lib_dst_dir = os.path.join(p["root_lib_dir"], ROOT_LIB_SUBDIR)
    if os.path.isdir(r_src):
        try:
            entries = sorted(os.listdir(r_src))
        except OSError:
            entries = []
        for name in entries:
            if name.startswith("."):
                continue
            sp = os.path.join(r_src, name)
            if os.path.isfile(sp):
                pairs.append((sp, os.path.join(lib_dst_dir, name), f"{ROOT_LIB_SUBDIR}/{name}"))
    return pairs


def _root_status(p):
    r_src = p["root_src_dir"]
    lib_dst_dir = os.path.join(p["root_lib_dir"], ROOT_LIB_SUBDIR)
    installer = os.path.join(r_src, "install.sh")
    cmd = f"sudo bash {shlex.quote(installer)} {shlex.quote(_current_user_name())}"
    pairs = _root_pairs(p)

    installed_any = False
    changed, missing, unreadable, src_missing = [], [], [], []
    for src, dst, label in pairs:
        try:
            st = os.lstat(dst)
        except FileNotFoundError:
            if os.path.isfile(src):
                missing.append(label)
            continue
        except OSError:
            installed_any = True
            unreadable.append(label)
            continue
        installed_any = True
        if not stat.S_ISREG(st.st_mode):
            unreadable.append(label)
            continue
        try:
            dst_data = _read_bytes(dst)
        except OSError:
            unreadable.append(label)
            continue
        if not os.path.isfile(src):
            src_missing.append(label)
            continue
        try:
            src_data = _read_bytes(src)
        except OSError:
            src_missing.append(label)
            continue
        if dst_data != src_data:
            changed.append(label)

    # Also detect an unreadable /usr/local/lib/mcpgw/reboot-once directory when no sbin file was seen.
    if not installed_any:
        try:
            os.lstat(lib_dst_dir)
            installed_any = True
            try:
                if not os.listdir(lib_dst_dir):
                    installed_any = False
            except OSError:
                unreadable.append(f"{ROOT_LIB_SUBDIR}/")
        except FileNotFoundError:
            pass
        except OSError:
            installed_any = True
            unreadable.append(f"{ROOT_LIB_SUBDIR}/")

    out = {
        "status": "not-installed",
        "changed": changed,
        "missing": missing,
        "unreadable": unreadable,
        "detail": "",
        "command": "",
    }
    if not installed_any and not unreadable:
        return out
    if not os.path.isdir(r_src):
        out["status"] = "cannot-check"
        out["detail"] = f"no release files at {r_src}"
        return out
    if root_owned(p) and "mcpgw-login-backend" in changed:
        # the root broker's installer put in a login backend that knows it; one from an older current/ would not
        try:
            installed = _read_bytes(os.path.join(p["root_sbin_dir"], "mcpgw-login-backend"))
            offered = _read_bytes(os.path.join(r_src, "mcpgw-login-backend"))
        except OSError:
            installed = offered = b""
        if ROOT_BROKER_MARK in installed and ROOT_BROKER_MARK not in offered:
            out["status"] = "cannot-check"
            out["detail"] = ("the installed mcpgw-login-backend knows the root-owned broker and the one in current/ "
                             "does not: do not reinstall the root helpers from this release")
            return out
    if changed or (installed_any and missing and len(missing) < len(pairs)):
        out["status"] = "behind"
        out["command"] = cmd
        if unreadable:
            out["detail"] = f"could not read {len(unreadable)} file(s)"
        return out
    if unreadable or src_missing:
        out["status"] = "cannot-check"
        parts = []
        if unreadable:
            parts.append("unreadable: " + _short_list(unreadable))
        if src_missing:
            parts.append("missing in current/: " + _short_list(src_missing))
        out["detail"] = "; ".join(parts)
        return out
    out["status"] = "up-to-date"
    return out


def _short_list(items, limit=4):
    if len(items) <= limit:
        return ", ".join(items)
    return ", ".join(items[:limit]) + f" (+{len(items) - limit} more)"


def status(**kwargs):
    """Return structured status dict for both the sudo helper and root helpers."""
    p = _resolve(**kwargs)
    return {"sudo": _sudo_status(p), "root": _root_status(p)}


def format_status(st):
    """Format the status dict as a short human-readable section."""
    labels = {
        "up-to-date": "up to date",
        "behind": "behind",
        "not-installed": "not installed",
        "cannot-check": "cannot check",
    }
    lines = ["helpers:"]
    for title, key in (("sudo helper", "sudo"), ("root helpers", "root")):
        info = st[key]
        word = labels.get(info["status"], info["status"])
        items = list(info.get("changed") or []) + [f"{x} missing" for x in (info.get("missing") or [])]
        if info["status"] == "behind" and items:
            lines.append(f"  {title}: {word} ({_short_list(items)})")
        elif info["status"] == "cannot-check" and info.get("detail"):
            lines.append(f"  {title}: {word} ({info['detail']})")
        else:
            lines.append(f"  {title}: {word}")
        if info["status"] == "behind":
            if info.get("command"):
                lines.append(f"    run: {info['command']}")
            elif info.get("detail"):
                lines.append(f"    note: {info['detail']}")
        elif info["status"] == "up-to-date" and info.get("detail"):
            lines.append(f"    note: {info['detail']}")
    return lines


# ---------------------------------------------------------------- backup / restore

def _backup(sudo_dir, prev_dir, existing_files, added_files, marker_path, cur_ver, expected_uid):
    """Copy current helper files and marker into prev_dir atomically."""
    exists, err = _check_user_owned_dir(prev_dir, expected_uid)
    if exists and err:
        raise OSError(err)
    prev_tmp = tempfile.mkdtemp(prefix=".previous-", dir=sudo_dir)
    try:
        os.chmod(prev_tmp, 0o700)
        backed_up = []
        modes = {}
        for name in existing_files:
            src = os.path.join(sudo_dir, name)
            if os.path.isfile(src):
                st = os.lstat(src)
                modes[name] = stat.S_IMODE(st.st_mode)
                shutil.copy2(src, os.path.join(prev_tmp, name))
                backed_up.append(name)
        marker_existed = False
        from_ver = ""
        if os.path.isfile(marker_path):
            m_exists, m_err = _check_user_owned_file(marker_path, expected_uid)
            if m_exists and m_err:
                raise OSError(m_err)
            shutil.copy2(marker_path, os.path.join(prev_tmp, MARKER_NAME))
            marker_existed = True
            from_ver = _norm_ver(_read_text(marker_path))
        manifest = {
            "backed_up": backed_up,
            "added": list(added_files),
            "modes": modes,
            "marker_existed": marker_existed,
            "from_version": from_ver,
            "to_version": cur_ver,
        }
        _write_atomic_bytes(
            os.path.join(prev_tmp, MANIFEST_NAME),
            (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            mode=0o600,
        )
        prev_old = None
        if os.path.lexists(prev_dir):
            prev_old = os.path.join(sudo_dir, f".previous-old-{os.getpid()}")
            if os.path.lexists(prev_old):
                prev_old = f"{prev_old}-{os.urandom(4).hex()}"
            os.rename(prev_dir, prev_old)
        try:
            os.rename(prev_tmp, prev_dir)
        except OSError:
            if prev_old and os.path.lexists(prev_old):
                os.rename(prev_old, prev_dir)
            raise
        if prev_old:
            shutil.rmtree(prev_old, ignore_errors=True)
    except BaseException:
        if os.path.isdir(prev_tmp):
            shutil.rmtree(prev_tmp, ignore_errors=True)
        raise


def _load_manifest(prev_dir):
    mp = os.path.join(prev_dir, MANIFEST_NAME)
    try:
        with open(mp, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _restore_from_backup(sudo_dir, prev_dir, expected_uid, compile_check=True):
    """Restore files (and marker) from prev_dir into sudo_dir. Returns (ok, mcp_changed, error)."""
    exists, err = _check_user_owned_dir(prev_dir, expected_uid)
    if not exists:
        return False, False, f"no backup found at {prev_dir}"
    if err:
        return False, False, err

    manifest = _load_manifest(prev_dir)
    if manifest is not None:
        restore_names = [n for n in (manifest.get("backed_up") or []) if n in SUDO_FILES]
        added_names = [n for n in (manifest.get("added") or []) if n in SUDO_FILES]
        modes = manifest.get("modes") or {}
    else:
        restore_names = [n for n in SUDO_FILES if os.path.lexists(os.path.join(prev_dir, n))]
        added_names = []
        modes = {}

    if not restore_names:
        return False, False, f"no backup files found in {prev_dir}"

    payloads = {}
    for name in restore_names:
        src = os.path.join(prev_dir, name)
        s_ok, s_err = _check_user_owned_file(src, expected_uid)
        if not s_ok:
            return False, False, f"backup file {src} is missing"
        if s_err:
            return False, False, s_err
        _, d_err = _check_user_owned_file(os.path.join(sudo_dir, name), expected_uid)
        if d_err:
            return False, False, d_err
        try:
            data = _read_bytes(src)
        except OSError as e:
            return False, False, f"cannot read backup file {src}: {e}"
        if compile_check:
            try:
                compile(data, name, "exec")
            except (SyntaxError, ValueError) as e:
                return False, False, f"backup file {name} does not compile ({e}); nothing was changed"
        payloads[name] = data

    for name in added_names:
        _, d_err = _check_user_owned_file(os.path.join(sudo_dir, name), expected_uid)
        if d_err:
            return False, False, d_err

    marker_path = os.path.join(sudo_dir, MARKER_NAME)
    if manifest is not None:
        _, m_err = _check_user_owned_file(marker_path, expected_uid)
        if m_err:
            return False, False, m_err
        if manifest.get("marker_existed"):
            m_src = os.path.join(prev_dir, MARKER_NAME)
            ms_ok, ms_err = _check_user_owned_file(m_src, expected_uid)
            if ms_ok and ms_err:
                return False, False, ms_err

    mcp_dst = os.path.join(sudo_dir, "sudo_mcp.py")
    mcp_before = None
    if os.path.isfile(mcp_dst):
        try:
            mcp_before = _read_bytes(mcp_dst)
        except OSError:
            mcp_before = None
    mcp_changed = False
    if "sudo_mcp.py" in payloads:
        mcp_changed = (mcp_before != payloads["sudo_mcp.py"])
    elif "sudo_mcp.py" in added_names and mcp_before is not None:
        mcp_changed = True

    try:
        for name, data in payloads.items():
            dst = os.path.join(sudo_dir, name)
            mode = modes.get(name, 0o755)
            if not isinstance(mode, int):
                mode = 0o755
            _write_atomic_bytes(dst, data, mode=mode)
        for name in added_names:
            dst = os.path.join(sudo_dir, name)
            try:
                os.unlink(dst)
            except FileNotFoundError:
                pass
        if manifest is not None:
            if manifest.get("marker_existed"):
                m_src = os.path.join(prev_dir, MARKER_NAME)
                if os.path.isfile(m_src):
                    _write_atomic_bytes(marker_path, _read_bytes(m_src), mode=0o644)
            else:
                try:
                    os.unlink(marker_path)
                except FileNotFoundError:
                    pass
    except OSError as e:
        return False, mcp_changed, f"restore failed: {e}"
    return True, mcp_changed, ""


# ---------------------------------------------------------------- restart helper

def _restart_and_check(run, settle_seconds):
    r = run(["systemctl", "--user", "restart", SUDO_UNIT])
    if settle_seconds and settle_seconds > 0:
        time.sleep(settle_seconds)
    act = run(["systemctl", "--user", "is-active", SUDO_UNIT])
    state = (act.stdout or "").strip()
    ok = (r.returncode == 0 and act.returncode == 0 and state == "active")
    return ok, state or (r.stderr or "").strip() or f"exit {r.returncode}"


def _confirm(prompt, yes, confirm_fn, input_fn):
    if yes:
        return True, ""
    if confirm_fn is not None:
        return bool(confirm_fn(prompt)), ""
    if input_fn is None and not sys.stdin.isatty():
        return False, "confirmation needs a terminal; re-run with --yes"
    fn = input_fn or input
    try:
        ans = fn(prompt).strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False, "cancelled"
    return ans in ("y", "yes"), ""


# ---------------------------------------------------------------- update / rollback

def update_helper(
    yes=False,
    run=None,
    confirm_fn=None,
    input_fn=None,
    out=print,
    err=None,
    settle_seconds=None,
    **kwargs,
):
    """Update the user-owned sudo helper from current/gateway/. Returns exit code (0 ok, 1 refused/failed)."""
    err = err or (lambda m: print(m, file=sys.stderr))
    is_real_runner = run is None
    run = run or _default_run
    if settle_seconds is None:
        settle_seconds = 1.0 if is_real_runner else 0.0
    p = _resolve(**kwargs)

    # 0. The root-owned broker is updated only by its own installer; the user-level copy must not come back.
    if root_owned(p):
        err(f"refused: {ROOT_BROKER_HOW}; nothing was changed")
        return 1

    # 1. Refuse if not installed or not a plain user-owned file in the user's own directory.
    own_state, own_msg = check_user_owned_broker(p["sudo_dir"], p["user_home"], p["expected_uid"])
    if own_state != "ok":
        err(own_msg)
        return 1

    # 2. Ensure current/gateway/ exists.
    if not os.path.isdir(p["sudo_src_dir"]):
        err(f"no release files at {p['sudo_src_dir']} (wait for an update or run: mcp-gateway update now)")
        return 1

    # 3. Never downgrade silently if current/ is older than the installed marker.
    cur_ver = _norm_ver(_read_text(os.path.join(p["current_dir"], "VERSION")))
    marker_path = os.path.join(p["sudo_dir"], MARKER_NAME)
    marker_ver = _norm_ver(_read_text(marker_path))
    if marker_ver:
        if not cur_ver:
            err(
                f"refusing to update sudo helper: current/ has no valid VERSION to compare with "
                f"the installed helper marker ({marker_ver})."
            )
            return 1
        if cmp_ver(cur_ver, marker_ver) < 0:
            err(
                f"refusing to downgrade sudo helper: current/ is {cur_ver}, older than "
                f"the installed helper marker ({marker_ver})."
            )
            return 1

    # 4. Read and compile() every new file BEFORE writing anything.
    new_bytes = {}
    for name in SUDO_FILES:
        src = os.path.join(p["sudo_src_dir"], name)
        if not os.path.isfile(src):
            if name in SUDO_REQUIRED:
                err(f"missing {src}; nothing was changed")
                return 1
            continue
        try:
            data = _read_bytes(src)
        except OSError as e:
            err(f"cannot read {src} ({e}); nothing was changed")
            return 1
        try:
            compile(data, name, "exec")
        except (SyntaxError, ValueError) as e:
            err(f"refused: {name} in {p['sudo_src_dir']} does not compile ({e}); nothing was changed")
            return 1
        new_bytes[name] = data

    # 5. Diff bytes against installed files and verify every target file is plain and user-owned.
    changed, added, existing_files, modes = [], [], [], {}
    for name, data in new_bytes.items():
        dst = os.path.join(p["sudo_dir"], name)
        exists, f_err = _check_user_owned_file(dst, p["expected_uid"])
        if f_err:
            err(f_err)
            return 1
        if not exists:
            changed.append(name)
            added.append(name)
            modes[name] = 0o755
            continue
        existing_files.append(name)
        modes[name] = stat.S_IMODE(os.lstat(dst).st_mode)
        try:
            old_data = _read_bytes(dst)
        except OSError as e:
            err(f"cannot read {dst} ({e}); nothing was changed")
            return 1
        if old_data != data:
            changed.append(name)

    if not changed:
        out("sudo helper is already up to date.")
        return 0

    # Also validate previous/ before prompting or writing anything.
    prev_exists, prev_err = _check_user_owned_dir(p["prev_dir"], p["expected_uid"])
    if prev_exists and prev_err:
        err(prev_err)
        return 1
    if marker_ver or os.path.lexists(marker_path):
        _, m_err = _check_user_owned_file(marker_path, p["expected_uid"])
        if m_err:
            err(m_err)
            return 1

    # 6. Ask y/N unless --yes.
    ver_note = f" (version {cur_ver})" if cur_ver else ""
    out(f"Will update sudo helper{ver_note}: {', '.join(changed)}")
    mcp_changed = "sudo_mcp.py" in changed
    if mcp_changed:
        out(f"Will restart {SUDO_UNIT} and run `mcp-gateway backend restart sudo`.")
    else:
        out(f"Will restart {SUDO_UNIT}.")
    ok_prompt, why_no = _confirm(f"Update sudo helper ({', '.join(changed)})? [y/N] ", yes, confirm_fn, input_fn)
    if not ok_prompt:
        if why_no == "cancelled" or not why_no:
            out("Cancelled; nothing was changed.")
            return 0
        err(why_no)
        return 1

    # 7. Back up old files to previous/.
    try:
        _backup(p["sudo_dir"], p["prev_dir"], existing_files, added, marker_path, cur_ver, p["expected_uid"])
    except OSError as e:
        err(f"backup to {p['prev_dir']} failed ({e}); nothing was changed")
        return 1

    # 8. Write updated files (and version marker) atomically.
    try:
        for name in changed:
            _write_atomic_bytes(os.path.join(p["sudo_dir"], name), new_bytes[name], mode=modes[name])
        if cur_ver:
            _write_atomic_bytes(marker_path, (cur_ver + "\n").encode("utf-8"), mode=0o644)
    except OSError as e:
        err(f"write failed ({e}); restoring backup")
        rok, _, rerr = _restore_from_backup(p["sudo_dir"], p["prev_dir"], p["expected_uid"], compile_check=False)
        if not rok:
            err(f"restore failed: {rerr}")
        return 1

    # 9. Restart mcp-gateway-sudo.service and verify it is active; roll back if not.
    active, state = _restart_and_check(run, settle_seconds)
    if not active:
        err(f"{SUDO_UNIT} is not active after restart ({state}); restoring previous/ and restarting")
        rok, _, rerr = _restore_from_backup(p["sudo_dir"], p["prev_dir"], p["expected_uid"], compile_check=False)
        if not rok:
            err(f"restore failed: {rerr}")
            return 1
        back_ok, back_state = _restart_and_check(run, settle_seconds)
        if back_ok:
            err(f"restored previous/ and restarted {SUDO_UNIT} (active).")
        else:
            err(f"restored previous/, but {SUDO_UNIT} is still not active ({back_state}).")
        return 1

    # 10. Reload the gateway's sudo backend only if sudo_mcp.py changed.
    if mcp_changed:
        br = run(p["backend_restart_cmd"])
        if br.returncode != 0:
            detail = ((br.stderr or "") + (br.stdout or "")).strip()
            err(
                "warning: sudo helper updated, but `mcp-gateway backend restart sudo` failed"
                + (f" ({detail[-200:]})" if detail else "")
                + "; run it by hand to load the new sudo_mcp.py"
            )
    out(f"Updated sudo helper{ver_note}: {', '.join(changed)}.")
    return 0


def rollback_helper(run=None, out=print, err=None, settle_seconds=None, **kwargs):
    """Restore previous/ over the sudo helper and restart mcp-gateway-sudo.service."""
    err = err or (lambda m: print(m, file=sys.stderr))
    is_real_runner = run is None
    run = run or _default_run
    if settle_seconds is None:
        settle_seconds = 1.0 if is_real_runner else 0.0
    p = _resolve(**kwargs)

    if root_owned(p):
        err(f"refused: {ROOT_BROKER_HOW}; nothing was changed")
        return 1

    own_state, own_msg = check_user_owned_broker(p["sudo_dir"], p["user_home"], p["expected_uid"])
    if own_state != "ok":
        err(own_msg)
        return 1

    rok, mcp_changed, rerr = _restore_from_backup(p["sudo_dir"], p["prev_dir"], p["expected_uid"], compile_check=True)
    if not rok:
        err(rerr)
        return 1

    active, state = _restart_and_check(run, settle_seconds)
    if not active:
        err(f"restored previous/, but {SUDO_UNIT} is not active ({state})")
        return 1

    if mcp_changed:
        br = run(p["backend_restart_cmd"])
        if br.returncode != 0:
            detail = ((br.stderr or "") + (br.stdout or "")).strip()
            err(
                "warning: sudo helper rolled back, but `mcp-gateway backend restart sudo` failed"
                + (f" ({detail[-200:]})" if detail else "")
                + "; run it by hand to reload sudo_mcp.py"
            )
    out(f"Rolled back sudo helper from {p['prev_dir']}.")
    return 0


def cli(argv, **kwargs):
    """CLI entry point for `mcp-gateway update helper [--yes] [--rollback]`."""
    import difflib
    yes = False
    rollback = False
    for a in argv:
        if a in ("--yes", "-y"):
            yes = True
        elif a == "--rollback":
            rollback = True
        else:
            hits = difflib.get_close_matches(a, ["--yes", "--rollback", "--help"], n=1, cutoff=0.5)
            hint = f"\n\nDid you mean '{hits[0]}'?" if hits else ""
            print(f"error: unknown option '{a}'{hint}\nSee: mcp-gateway update helper --help", file=sys.stderr)
            return 2
    if rollback:
        return rollback_helper(**kwargs)
    return update_helper(yes=yes, **kwargs)
