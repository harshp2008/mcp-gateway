#!/usr/bin/env python3
"""mcp-gateway updater: keeps every computer of the system (hub and devices) on the same release.

Source of truth: the GitHub Releases of the project (settings.json "update": {"source": ...} changes it). A release is
a tag vX.Y.Z with one archive per platform and a SHA256SUMS file. The updater never installs anything it got from a
peer: a hub or a device only TRIGGERS a check against the release source (and a hub may name a pinned version, which
is again fetched and verified from the release source).

When it checks: at start (boot), about a minute later, the moment the network comes back (down->up, or a failed
check retried with backoff while offline), every ~6 h (jittered), and when a peer reports another version (the hub
for a device; the devices for the hub), at most once per 10 min per peer version.

What it does when this computer is behind the target (latest release, or the hub's pin):
  download over HTTPS -> verify SHA-256 against the release's SHA256SUMS -> unpack into versions/<v>-<time>/ (no
  links, no paths outside) -> check the new files (VERSION, `mcpproxyd -version`, Python compiles, updater self-test)
  -> wait until no tool call runs (max 15 min) -> switch the `current` link atomically (the old version stays in
  versions/ and `previous`) -> render the config with the new CLI -> restart through the service manager (also the
  remote-approver units, mcp-gateway-approver-<hub>.service: best effort, never a reason to roll back) -> health
  check (the gateway answers /version with the new version for 5 s in a row, within 90 s) -> if not healthy: switch
  back, restore config, restart, mark the version as failed here (not retried until a newer one or --force).
  Every step goes to logs/updater.log. An interrupted update (power cut) is finished or rolled back at next start.

Never downgrades by itself; a pin (`mcp-gateway update pin X` on the hub) is the only way back to an older release.
A device follows the hub: it waits (at most 24 h) while the hub runs an older version than the target.

  python3 -I updater.py run            the service (mcp-gateway-updater)
  python3 -I updater.py check [--force] [--trigger NAME]
  python3 -I updater.py status [--json] | rollback | selftest
"""
import datetime, glob, hashlib, json, os, random, re, shutil, socket, subprocess, sys, tarfile, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)   # platform_adapter.py sits next to the real file (flat install, release tree, repo)
import platform_adapter as pa  # noqa: E402

HOME = os.environ.get("MCPGW_HOME") or os.path.expanduser("~/.mcp-gateway")
PORT = int(os.environ.get("MCPGW_PORT") or 8765)
DEFAULT_SOURCE = "https://api.github.com/repos/harshp2008/mcp-gateway"
STATE = os.path.join(HOME, "update-state.json")
LOGF = os.path.join(HOME, "logs", "updater.log")
LOCK = os.path.join(HOME, "update.lock")
VERS = os.path.join(HOME, "versions")
CUR = os.path.join(HOME, "current")
PREV = os.path.join(HOME, "previous")


def tune(name, default):
    """Timings in seconds; MCPGW_UPD_<NAME> overrides (tests use short ones)."""
    v = os.environ.get("MCPGW_UPD_" + name)
    try:
        return float(v) if v else float(default)
    except ValueError:
        return float(default)


SECOND_CHECK = tune("SECOND_CHECK", 60)          # the second check after start
PERIOD = tune("PERIOD", 6 * 3600)                 # periodic check ...
JITTER = tune("JITTER", 1800)                     # ... +- this much, so devices do not all ask at once
BACKOFF_MIN = tune("BACKOFF_MIN", 30)             # failed check / offline: retry after 30 s, 60 s, ... 30 min
BACKOFF_MAX = tune("BACKOFF_MAX", 1800)
TICK = tune("TICK", 1)                            # loop tick (network state is read every tick)
HUB_POLL = tune("HUB_POLL", 300)                  # device: tell the hub this version, read the hub's version and pin
PEER_POLL = tune("PEER_POLL", 60)                 # hub: read the devices' versions from the local gateway
PEER_GAP = tune("PEER_GAP", 600)                  # a peer's version triggers at most one check per this long
NEEDED_GAP = tune("NEEDED_GAP", 60)               # "update needed" from the hub: at most one check per this long
IDLE_MAX = tune("IDLE_MAX", 900)                  # wait this long for running tool calls, then update anyway
IDLE_POLL = tune("IDLE_POLL", 2)
HEALTH_TIMEOUT = tune("HEALTH_TIMEOUT", 90)
HEALTH_STABLE = int(tune("HEALTH_STABLE", 5))     # consecutive good answers, one second apart
HUB_FIRST_MAX = tune("HUB_FIRST_MAX", 24 * 3600)  # a device waits at most this long for its hub to update first
DOWNLOAD_MAX = int(tune("DOWNLOAD_MAX", 300 * 1024 * 1024))

SEMVER = re.compile(r"^v?(\d{1,9})\.(\d{1,9})\.(\d{1,9})(?:-([0-9A-Za-z.-]{1,40}))?(?:\+[0-9A-Za-z.-]{1,40})?$")


# A download that failed; `network` says it is worth retrying once the network is back.
class FetchError(Exception):
    def __init__(self, msg, network=False):
        super().__init__(msg)
        self.network = network


class InstallError(Exception):
    """Failed before anything was switched: this computer is unchanged."""


# ---------------------------------------------------------------- versions

# Split a version like v1.2.3-rc1 into its parts, or None if it is not one.
def parse(v):
    m = SEMVER.match(str(v or "").strip())
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3)), m.group(4)


# A version without the leading v, or "" if it is not a version.
def norm(v):
    p = parse(v)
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


def cmp(a, b):
    """Semver precedence. An unknown version (empty, "dev", garbage) is lower than every real one."""
    pa_, pb = parse(a), parse(b)
    if pa_ is None or pb is None:
        return (pa_ is not None) - (pb is not None)
    if pa_[:3] != pb[:3]:
        return -1 if pa_[:3] < pb[:3] else 1
    return _pre_cmp(pa_[3], pb[3])


def decide(own, target, pinned=False, hub_version="", is_node=False, bad=None, deferred_since=None, now=None,
           hub_first_max=None):
    """-> (action, reason). action: "update" | "none" | "defer". Pure: the whole update rule is here."""
    now = time.time() if now is None else now
    hub_first_max = HUB_FIRST_MAX if hub_first_max is None else hub_first_max
    if not parse(target):
        return "none", "no release found"
    if bad and target in bad:
        return "none", (f"skipped {target}: it failed here before ({bad[target]}). A newer release, or "
                        "`mcp-gateway update now --force`, tries again")
    c = cmp(own, target)
    if c == 0:
        return "none", f"up to date ({own})"
    if c > 0:
        if pinned:
            return "update", f"pinned to {target}: going back from {own}"
        return "none", (f"this computer runs {own}, newer than the latest release {target} (a development build): "
                        "never downgraded automatically")
    if is_node and not pinned and parse(hub_version) and cmp(hub_version, target) < 0:
        since = now if deferred_since is None else deferred_since
        if now - since < hub_first_max:
            return "defer", (f"hub first: the hub runs {hub_version}; this computer updates to {target} once the hub "
                             f"has (or after {hub_first_max / 3600:g} h)")
        return "update", f"the hub is still on {hub_version} after {hub_first_max / 3600:g} h: updating to {target} anyway"
    return "update", f"{own or 'unknown version'} -> {target}" + (" (pinned)" if pinned else "")


# ---------------------------------------------------------------- small helpers

# Now, as written into logs and state files.
def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# Now, as used in folder names.
def stamp():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


_NEEDS_QUOTE = re.compile(r'[\s"=]')


# One key=value line in the updater's log.
def log(step, **kv):
    parts = [utcnow(), step]
    for k, v in kv.items():
        s = str(v)
        quoted = json.dumps(s) if (not s or _NEEDS_QUOTE.search(s)) else s
        parts.append(f"{k}={quoted}")
    line = " ".join(parts)
    try:
        os.makedirs(os.path.dirname(LOGF), exist_ok=True)
        if os.path.exists(LOGF) and os.path.getsize(LOGF) > 1024 * 1024:
            os.replace(LOGF, LOGF + ".1")
        with open(LOGF, "a") as f:
            f.write(line + "\n")
        os.chmod(LOGF, 0o600)
    except OSError:
        pass
    print("updater:", line, file=sys.stderr, flush=True)


# Replace a file in one step, so a crash never leaves half of it.
def write_atomic(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# What the updater remembers between runs (empty if unreadable).
def load_state():
    try:
        st = json.load(open(STATE))
        return st if isinstance(st, dict) else {}
    except (OSError, ValueError):
        return {}


# Store that state.
def save_state(st):
    write_atomic(STATE, json.dumps(st, indent=2, sort_keys=True) + "\n")


# This computer's settings.json.
def settings():
    try:
        s = json.load(open(os.path.join(HOME, "settings.json")))
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


# What this computer is: hub, node, standalone, or several.
def roles(s):
    return set(str(s.get("role") or "standalone").split("+"))


# Where updates come from, the pinned version and whether to update automatically.
def update_settings(s):
    u = s.get("update") if isinstance(s.get("update"), dict) else {}
    src = os.environ.get("MCPGW_UPDATE_SOURCE") or u.get("source") or DEFAULT_SOURCE
    return {"source": str(src).rstrip("/"), "pin": norm(u.get("pin")), "auto": u.get("auto", True) is not False}


# Does this computer belong to a hub?
def is_node(s):
    return "node" in roles(s) and bool((s.get("hub") or {}).get("url"))


# The gateway's environment file as a dictionary.
def read_env():
    out = {}
    try:
        for line in open(os.path.join(HOME, "gateway.env")):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    except OSError:
        pass
    return out


# The installed version.
def own_version():
    try:
        return norm(open(os.path.join(HOME, "VERSION")).read())
    except OSError:
        return ""


# The version of an unpacked release tree.
def tree_version(tree):
    try:
        return norm(open(os.path.join(tree, "VERSION")).read())
    except OSError:
        return ""


def http(url, data=None, headers=None, timeout=5, method=None):
    """(status, body bytes); status 0 = unreachable. For the local gateway and the hub (no HTTPS rule here)."""
    req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(1024 * 1024)
    except urllib.error.HTTPError as e:
        return e.code, e.read(1024 * 1024)
    except Exception as e:  # noqa: BLE001 - any failure is "unreachable"
        return 0, str(e).encode()


# What the running gateway on this computer says about itself, or None.
def local_info(timeout=3):
    code, body = http(f"http://127.0.0.1:{PORT}/version", timeout=timeout)
    if code != 200:
        return None
    try:
        d = json.loads(body)
        return d if isinstance(d, dict) else None
    except ValueError:
        return None


# The wire protocol this computer speaks (from the running gateway, else from its binary).
def own_protocol():
    info = local_info()
    if info and isinstance(info.get("protocol"), int):
        return info["protocol"]
    try:
        out = subprocess.run([os.path.join(HOME, "bin", "mcpproxyd"), "-version"], capture_output=True, text=True,
                             timeout=15).stdout
        m = re.search(r"protocol (\d+)", out)
        return int(m.group(1)) if m else 1
    except (OSError, subprocess.SubprocessError):
        return 1


# ---------------------------------------------------------------- release source (HTTPS only)

def _allowed(url):
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" and u.hostname:
        return True
    # plain http only to this computer (the tests' fake release server)
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")


class _Redirects(urllib.request.HTTPRedirectHandler):
    # Refuse a redirect away from HTTPS.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise FetchError(f"refused a redirect to a non-HTTPS address ({urllib.parse.urlparse(newurl).scheme}://...)")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirects)


# Download over HTTPS with a size limit, to memory or to a file.
def fetch(url, accept=None, dest=None, max_bytes=2 * 1024 * 1024, timeout=30):
    if not _allowed(url):
        raise FetchError(f"refused: not an HTTPS address: {url[:80]}")
    host = urllib.parse.urlparse(url).hostname
    h = {"User-Agent": f"mcp-gateway-updater/{own_version() or 'unknown'}"}
    if accept:
        h["Accept"] = accept
    try:
        with _opener.open(urllib.request.Request(url, headers=h), timeout=timeout) as r:
            n, chunks = 0, []
            out = open(dest, "wb") if dest else None
            try:
                while True:
                    b = r.read(65536)
                    if not b:
                        break
                    n += len(b)
                    if n > max_bytes:
                        raise FetchError(f"{host}: answer larger than {max_bytes} bytes; refused")
                    (out.write(b) if out else chunks.append(b))
            finally:
                if out:
                    out.close()
            return b"".join(chunks)
    except urllib.error.HTTPError as e:
        raise FetchError(f"{host} answered HTTP {e.code}", network=e.code >= 500 or e.code == 429)
    except FetchError:
        raise
    except (urllib.error.URLError, OSError, socket.timeout) as e:
        reason = getattr(e, "reason", e)
        raise FetchError(f"cannot reach {host}: {reason}", network=True)


# The latest release of the source, or one given version, with its files.
def get_release(source, version=None):
    url = source + ("/releases/latest" if not version else f"/releases/tags/v{version}")
    try:
        data = json.loads(fetch(url, accept="application/vnd.github+json"))
    except ValueError:
        raise FetchError("the release source answered something that is not JSON")
    if not isinstance(data, dict) or data.get("draft"):
        raise FetchError("no published release found")
    v = norm(data.get("tag_name"))
    if not v:
        raise FetchError(f"the release tag {str(data.get('tag_name'))[:40]!r} is not vX.Y.Z")
    assets = {}
    for a in data.get("assets") or []:
        if isinstance(a, dict) and isinstance(a.get("name"), str) and isinstance(a.get("browser_download_url"), str):
            assets[a["name"]] = a["browser_download_url"]
    return {"version": v, "assets": assets, "tag": data.get("tag_name")}


# The SHA256SUMS file as {file name: hash}.
def parse_sums(text):
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line.strip())
        if m:
            out[m.group(2)] = m.group(1).lower()
    return out


# The SHA-256 of a file.
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(65536), b""):
            h.update(b)
    return h.hexdigest()


# ---------------------------------------------------------------- the hub (devices only)

def hub_handshake(s=None):
    """Tell the hub this computer's version; returns the hub's answer (version, protocol, pin) or None."""
    s = s if s is not None else settings()
    if not is_node(s):
        return None
    hub = s["hub"]
    env = read_env()
    client = f"hub-{re.sub(r'[^a-z0-9]+', '-', str(hub.get('name') or 'hub').lower()).strip('-')[:30] or 'pc'}"[:31]
    tok = env.get("CLIENT_TOKEN_" + client.upper().replace("-", "_"))
    if not tok:
        return None
    body = {"version": own_version(), "protocol": own_protocol()}
    if hub.get("device"):
        body["device"] = hub["device"]
    code, raw = http(hub["url"].rstrip("/") + "/device/version", data=json.dumps(body).encode(), method="POST",
                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok}, timeout=10)
    if code not in (200, 426):
        return {"reachable": code != 0, "code": code}
    try:
        d = json.loads(raw)
    except ValueError:
        return {"reachable": True, "code": code}
    d = d if isinstance(d, dict) else {}
    d.update(reachable=True, code=code, update_needed=code == 426 or bool(d.get("update_needed")))
    d["hub_version"] = norm(d.get("hub_version")) or str(d.get("hub_version") or "")[:20]
    d["pin"] = norm(d.get("pin"))
    return d


# ---------------------------------------------------------------- install: stage, verify, switch, check, roll back

# The platform adapter for this computer.
def plat():
    return pa.get_platform()


# Where a managed file's link points: into the `current` version folder.
def rel_target(home_rel, tree_rel):
    return os.path.relpath(os.path.join(HOME, "current", tree_rel), os.path.dirname(os.path.join(HOME, home_rel)))


# Is this install already made of links into version folders?
def linked():
    if not os.path.islink(CUR):
        return False
    for home_rel, tree_rel in plat().managed_files():
        p = os.path.join(HOME, home_rel)
        if not os.path.islink(p) or os.readlink(p) != rel_target(home_rel, tree_rel):
            return False
    return True


def migrate():
    """Flat install (install.sh) -> versions/<own>-local-<time> + links. Every step leaves a working install: the
    snapshot is a copy of the running files, so each link points at the same content as the file it replaces."""
    p = plat()
    snap = os.path.join(VERS, f"{own_version() or '0.0.0-unknown'}-local-{stamp()}")
    os.makedirs(snap, mode=0o700)
    for home_rel, tree_rel in p.managed_files():
        src = os.path.join(HOME, home_rel)
        if os.path.isfile(src):
            dst = os.path.join(snap, tree_rel)
            os.makedirs(os.path.dirname(dst), exist_ok=True)
            shutil.copy2(src, dst)
    # The CLI's modules are not linked (a release keeps them inside its own tree), but the snapshot needs its copy:
    # a later install.sh replaces the ones in HOME.
    modules = os.path.join(HOME, "mcpgw_commands")
    if os.path.isdir(modules):
        shutil.copytree(modules, os.path.join(snap, "gateway", "mcpgw_commands"),
                        ignore=shutil.ignore_patterns("__pycache__"))
    p.link(os.path.relpath(snap, HOME), CUR)
    for home_rel, tree_rel in p.managed_files():
        if os.path.exists(os.path.join(snap, tree_rel)):
            os.makedirs(os.path.dirname(os.path.join(HOME, home_rel)), exist_ok=True)
            p.link(rel_target(home_rel, tree_rel), os.path.join(HOME, home_rel))
    log("layout", snapshot=os.path.relpath(snap, HOME))
    return snap


# Unpack a release archive, refusing paths that leave its folder.
def extract(tgz, dest, top):
    with tarfile.open(tgz, "r:gz") as tf:
        members = tf.getmembers()
        for m in members:
            n = m.name.rstrip("/")
            if n.startswith("/") or ".." in n.split("/") or not (n == top or n.startswith(top + "/")):
                raise InstallError(f"unsafe path in the archive: {n[:80]!r}")
            if not (m.isfile() or m.isdir()):
                raise InstallError(f"the archive holds a link or device ({n[:80]!r}); refused")
            m.mode = 0o755 if (m.isdir() or m.mode & 0o111) else 0o644
            m.uid = m.gid = 0
            m.uname = m.gname = ""
        kw = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
        tf.extractall(dest, members=members, **kw)
    return os.path.join(dest, top)


# Check that an unpacked release is complete and really that version before switching to it.
def validate(tree, v):
    if tree_version(tree) != v:
        raise InstallError(f"the archive says version {tree_version(tree) or '?'}, the release says {v}")
    for _, tree_rel in plat().managed_files():
        if not os.path.isfile(os.path.join(tree, tree_rel)):
            raise InstallError(f"the archive misses {tree_rel}")
    try:
        out = subprocess.run([os.path.join(tree, "bin", "mcpproxyd"), "-version"], capture_output=True, text=True,
                             timeout=20).stdout.strip()
    except (OSError, subprocess.SubprocessError) as e:
        raise InstallError(f"the new gateway does not run here: {e}")
    if not out.startswith(f"mcpproxyd {v} protocol "):
        raise InstallError(f"the new gateway reports {out[:80]!r}, expected version {v}")
    modules = glob.glob(os.path.join(glob.escape(tree), "gateway", "mcpgw_commands", "*.py"))   # none before the split
    for rel in (["bin/mcp-gateway"] + [r for _, r in plat().managed_files() if r.endswith(".py")]
                + [os.path.relpath(m, tree) for m in sorted(modules)]):
        try:
            compile(open(os.path.join(tree, rel)).read(), rel, "exec")
        except (SyntaxError, ValueError, OSError) as e:
            raise InstallError(f"{rel} in the archive does not compile: {e}")
    r = subprocess.run([sys.executable, "-I", os.path.join(tree, "gateway", "updater.py"), "selftest"],
                       capture_output=True, text=True, timeout=30, env=dict(os.environ, MCPGW_HOME=HOME))
    if r.returncode != 0 or f"selftest ok {v}" not in r.stdout:
        raise InstallError(f"the new updater fails its self-test: {(r.stderr or r.stdout).strip()[-200:]}")
    m = re.search(r"protocol (\d+)", out)
    return int(m.group(1)) if m else 1


# Wait until no tool call is running, up to a limit.
def wait_idle():
    deadline, said = time.monotonic() + IDLE_MAX, False
    while True:
        busy = plat().busy(local_info())
        if busy == 0:
            log("idle", waited="yes" if said else "no")
            return True
        if time.monotonic() >= deadline:
            log("idle-timeout", busy=busy, max_wait=f"{IDLE_MAX:g}s", note="updating anyway; those calls may fail")
            return False
        if not said:
            log("waiting-for-idle", busy=busy, max_wait=f"{IDLE_MAX:g}s")
            said = True
        time.sleep(IDLE_POLL)


def healthy(v, timeout=None, legacy_ok=False):
    """The gateway answers /version with version v (or, legacy_ok, /healthz for a version without /version), HEALTH_STABLE
    times in a row one second apart, and the service manager says it runs."""
    deadline, good = time.monotonic() + (HEALTH_TIMEOUT if timeout is None else timeout), 0
    p = plat()
    while time.monotonic() < deadline:
        info = local_info(2)
        ok = bool(info) and norm(info.get("version")) == v
        if not ok and legacy_ok and info is None:
            ok = http(f"http://127.0.0.1:{PORT}/healthz", timeout=2)[0] == 200
        if ok and p.service_active("gateway") is not False:
            good += 1
            if good >= HEALTH_STABLE:
                return True
        else:
            good = 0
        time.sleep(1)
    return False


# Keep the config of the version being replaced next to it.
def backup_state(d):
    bk = os.path.join(d, ".state")
    os.makedirs(bk, mode=0o700, exist_ok=True)
    for f in ("config.yaml", "gateway.env"):
        src = os.path.join(HOME, f)
        if os.path.isfile(src):
            shutil.copy2(src, os.path.join(bk, f))
            os.chmod(os.path.join(bk, f), 0o600)


# Put that config back.
def restore_state(d):
    for f in ("config.yaml", "gateway.env"):
        src = os.path.join(d, ".state", f)
        if os.path.isfile(src):
            tmp = os.path.join(HOME, f + ".restore")
            shutil.copy2(src, tmp)
            os.replace(tmp, os.path.join(HOME, f))


def restart_extra_approvers(v):
    """The remote-approver units (popups for other hubs) run approver.py too and would keep the old code until a
    reboot. Best effort: whatever happens here is logged and never fails or rolls back an update. Remembers the
    version they were handled for (`approvers_for`), so the updater's next start does not do it again."""
    try:
        results = plat().restart_extra_approvers()
        for unit, outcome, detail in results:
            log("extra-approver", unit=unit, outcome=outcome, detail=detail, version=v or "?")
        if not results:
            log("extra-approvers", found=0)
        st = load_state()
        st["approvers_for"] = v
        save_state(st)
    except Exception as e:  # noqa: BLE001 - see above
        log("extra-approvers-error", error=f"{type(e).__name__}: {e}", note="the update itself is not affected")


def settle_approvers():
    """The updater that installs a version is the OLD one, and 0.1.0 does not know the remote-approver units. So the
    new updater, started right after the switch, restarts them once."""
    st = load_state()
    own = own_version()
    lr = st.get("last_result") or {}
    if own and lr.get("result") == "updated" and lr.get("version") == own and st.get("approvers_for") != own:
        restart_extra_approvers(own)


def activate(tree, v):
    """After the switch: service files, config (new CLI), restart, health. -> (ok, why)."""
    p = plat()
    changed, d = p.refresh_service_files(tree)
    log("service-files", changed=changed, detail=d)
    r = subprocess.run([sys.executable, "-I", os.path.join(HOME, "bin", "mcp-gateway"), "render", "--quiet"],
                       capture_output=True, text=True, timeout=120, env=dict(os.environ, MCPGW_HOME=HOME))
    if r.returncode != 0:
        return False, "the new CLI could not render the config: " + (r.stderr or r.stdout).strip()[-300:]
    log("rendered")
    ok, d = p.restart_service("gateway")
    log("restart", service="gateway", ok=ok, detail=d)
    if not ok:
        return False, "restart failed: " + d
    if not healthy(v):
        return False, f"not healthy within {HEALTH_TIMEOUT:g}s (no stable answer with version {v})"
    log("healthy", version=v)
    ok, d = p.restart_service("approver")
    log("restart", service="approver", ok=ok, detail=d)
    restart_extra_approvers(v)
    return True, ""


# Go back to the previous version after a failed update.
def rollback(old_dir, old_v, bad_v, why):
    p = plat()
    log("rollback", bad=bad_v, back_to=old_v or "?", reason=why)
    p.link(os.path.relpath(old_dir, HOME), CUR)
    restore_state(old_dir)
    p.refresh_service_files(old_dir)
    ok = False
    for attempt in (1, 2):
        okr, d = p.restart_service("gateway")
        log("restart", service="gateway", ok=okr, detail=d, attempt=attempt)
        ok = healthy(old_v, legacy_ok=True)
        if ok:
            break
    p.restart_service("approver")
    restart_extra_approvers(old_v)
    st = load_state()
    st.setdefault("bad", {})[bad_v] = f"{why} ({utcnow()})"
    st.pop("pending", None)
    st["last_result"] = {"time": utcnow(), "result": "rolled-back", "version": bad_v, "back_to": old_v, "healthy": ok}
    save_state(st)
    log("rolled-back", version=old_v, healthy=ok, note="" if ok else "the previous version does not answer either; see mcp-gateway doctor")
    return ok


# Delete old version folders, keeping the current and the previous one.
def prune():
    keep = {os.path.realpath(CUR), os.path.realpath(PREV)}
    try:
        names = os.listdir(VERS)
    except OSError:
        return
    for n in names:
        d = os.path.join(VERS, n)
        if os.path.realpath(d) in keep or os.path.ismount(d) or os.path.islink(d):
            continue
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)
        else:
            try:
                os.unlink(d)
            except OSError:
                pass
        log("pruned", dir=n)


def refresh_app(tree):
    """Copies of the tests and the browser extension (used by `mcp-gateway extension`); not needed to run."""
    for sub in ("tests", "extension"):
        src = os.path.join(tree, sub)
        if os.path.isdir(src):
            dst = os.path.join(HOME, "app", sub)
            try:
                shutil.copytree(src, dst, dirs_exist_ok=True)
            except OSError:
                pass


def swap(new_dir, v):
    """Switch to new_dir; roll back if it is not healthy. -> "updated" | "rolled-back"."""
    p = plat()
    if not linked():
        migrate()
    old_dir = os.path.realpath(CUR)
    old_v = tree_version(old_dir)
    backup_state(old_dir)
    st = load_state()
    st["pending"] = {"target": v, "to": os.path.relpath(new_dir, HOME), "from": os.path.relpath(old_dir, HOME),
                     "from_version": old_v, "started": utcnow()}
    save_state(st)
    p.link(os.path.relpath(old_dir, HOME), PREV)
    p.link(os.path.relpath(new_dir, HOME), CUR)
    log("switched", frm=old_v or "?", to=v)
    try:
        ok, why = activate(new_dir, v)
    except Exception as e:  # noqa: BLE001 - whatever broke, go back
        ok, why = False, f"{type(e).__name__}: {e}"
    if not ok:
        rollback(old_dir, old_v, v, why)
        return "rolled-back"
    st = load_state()
    st.pop("pending", None)
    st["last_result"] = {"time": utcnow(), "result": "updated", "version": v, "from": old_v}
    save_state(st)
    refresh_app(new_dir)
    prune()
    log("updated", frm=old_v or "?", to=v)
    return "updated"


# Download, check and switch to a release; roll back if it does not come up healthy.
def install(rel):
    p = plat()
    v = rel["version"]
    name = p.asset_name(v)
    url = rel["assets"].get(name)
    if not url:
        built = ", ".join(sorted(a for a in rel["assets"] if a.endswith(".tar.gz"))) or "none"
        raise InstallError(f"release {v} has no file for this computer ({name}); it has: {built}")
    if "SHA256SUMS" not in rel["assets"]:
        raise InstallError(f"release {v} has no SHA256SUMS file; refused")
    want = parse_sums(fetch(rel["assets"]["SHA256SUMS"], max_bytes=65536).decode(errors="replace")).get(name)
    if not want:
        raise InstallError(f"SHA256SUMS of {v} has no line for {name}; refused")
    os.makedirs(VERS, mode=0o700, exist_ok=True)
    stage = os.path.join(VERS, f".staging-{v}-{stamp()}")
    os.makedirs(stage, mode=0o700)
    tgz = stage + ".tar.gz"
    try:
        log("download", version=v, file=name)
        fetch(url, dest=tgz, max_bytes=DOWNLOAD_MAX, timeout=120)
        got = sha256_file(tgz)
        if got != want:
            log("checksum-mismatch", file=name, want=want, got=got)
            raise InstallError(f"checksum mismatch for {name}: SHA256SUMS says {want[:16]}..., the download is "
                               f"{got[:16]}...; nothing installed")
        log("verified", file=name, sha256=got)
        tree = extract(tgz, stage, name[:-len(".tar.gz")])
        proto = validate(tree, v)
        final = os.path.join(VERS, f"{v}-{stamp()}")
        os.rename(tree, final)
        log("staged", dir=os.path.relpath(final, HOME), protocol=proto)
    finally:
        for x in (tgz,):
            try:
                os.unlink(x)
            except OSError:
                pass
        shutil.rmtree(stage, ignore_errors=True)
    wait_idle()
    return swap(final, v)


# ---------------------------------------------------------------- one check

class _Lock:
    def __init__(self):
        self.f = None

    def __enter__(self):
        try:
            import fcntl
        except ImportError:   # not Linux/macOS: the platform adapter refuses earlier anyway
            return self
        self.f = open(LOCK, "a")
        try:
            fcntl.flock(self.f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self.f.close()
            self.f = None
            raise InstallError("another update is running on this computer")
        return self

    def __exit__(self, *a):
        if self.f:
            self.f.close()


def check(trigger="manual", force=False):
    """One check. -> "updated" | "rolled-back" | "none" | "defer" | "failed" (failed = retry with backoff)."""
    st = load_state()
    s = settings()
    us = update_settings(s)
    own = own_version()
    node = is_node(s)
    pin, hub_version = us["pin"], ""
    if node:
        hs = hub_handshake(s)
        if hs and hs.get("code") in (200, 426):
            hub_version = hs.get("hub_version", "")
            st["hub"] = {"version": hub_version, "pin": hs.get("pin", ""), "seen": utcnow(),
                         "update_needed": bool(hs.get("update_needed")), "message": hs.get("message", "")}
        if not pin:
            pin = (st.get("hub") or {}).get("pin", "")   # the hub's pin; the last one it said while unreachable
    try:
        rel = get_release(us["source"], pin or None)
    except FetchError as e:
        st["last_check"] = {"time": utcnow(), "trigger": trigger, "own": own, "result": "failed", "reason": str(e)}
        save_state(st)
        log("check-failed", trigger=trigger, reason=e, offline=e.network)
        return "failed"
    target = rel["version"]
    bad = dict(st.get("bad") or {})
    if force:
        bad.pop(target, None)
        (st.get("bad") or {}).pop(target, None)
    ds = st.get("deferred") or {}
    action, reason = decide(own, target, bool(pin), hub_version, node, bad,
                            ds.get("since") if ds.get("target") == target else None)
    st["last_check"] = {"time": utcnow(), "trigger": trigger, "own": own, "target": target, "pin": pin,
                        "hub_version": hub_version, "result": action, "reason": reason}
    if action == "defer":
        if ds.get("target") != target:
            st["deferred"] = {"target": target, "since": time.time()}
    else:
        st.pop("deferred", None)
    save_state(st)
    log("check", trigger=trigger, own=own or "?", target=target, pin=pin or "-", hub=hub_version or "-",
        action=action, reason=reason)
    if action != "update":
        return action
    if not us["auto"] and trigger != "manual":
        log("auto-update-off", note="settings.json update.auto is false: run mcp-gateway update now")
        return "none"
    try:
        with _Lock():
            res = install(rel)
    except (InstallError, FetchError) as e:
        st = load_state()
        st["last_result"] = {"time": utcnow(), "result": "failed", "version": target, "reason": str(e)}
        save_state(st)
        log("install-failed", version=target, reason=e, note="nothing was switched; this computer is unchanged")
        return "failed"
    if res == "updated" and node:
        hub_handshake()     # the hub hears the new version now, not at its next probe
    return res


def resume_pending():
    """An update that was interrupted (power cut, killed) between the switch and its health check."""
    st = load_state()
    pend = st.get("pending")
    if not pend:
        return
    to, frm = os.path.join(HOME, pend.get("to", "")), os.path.join(HOME, pend.get("from", ""))
    log("resume-pending", target=pend.get("target"), started=pend.get("started"))
    if os.path.realpath(CUR) == os.path.realpath(to):
        restarted, _ = plat().restart_service("gateway")
        if healthy(pend.get("target", "")):
            st.pop("pending", None)
            st["last_result"] = {"time": utcnow(), "result": "updated", "version": pend.get("target"),
                                 "note": "finished after an interruption"}
            save_state(st)
            log("updated", to=pend.get("target"), note="finished after an interruption")
            return
        rollback(frm, pend.get("from_version", ""), pend.get("target", ""), "not healthy after an interrupted update")
        return
    st.pop("pending", None)
    save_state(st)
    log("resume-pending", note="the switch had not happened; nothing to do")


# ---------------------------------------------------------------- the service

# Spread a waiting time so computers do not all check at once.
def jittered(base):
    return base + random.uniform(-JITTER, JITTER) if JITTER else base


def start_app_watch():
    """The phone app's plug-in watcher (gateway/app_install.py) in a thread of this service, on computers with adb:
    a plugged-in phone with an older Gateway app is updated, one without it gets an offer. settings.json
    "app": {"watch": false} turns it off. Whatever happens there never stops the updater."""
    try:
        import app_install
        t = app_install.start_watcher(log)
        log("app-watch", state="on" if t else "off", note="" if t else "no adb here, or app.watch is false")
        return t
    except Exception as e:  # noqa: BLE001 - see above
        log("app-watch-error", error=f"{type(e).__name__}: {e}")
        return None


# The updater service: check at start, on the network coming back, on the hub's word and periodically.
def run():
    p = plat()
    p.os_arch()   # a stub platform stops here, with its plain sentence
    log("start", version=own_version() or "?", platform=p.name, pid=os.getpid())
    resume_pending()
    try:
        settle_approvers()
    except Exception as e:  # noqa: BLE001 - never stops the updater
        log("extra-approvers-error", error=f"{type(e).__name__}: {e}")
    start_app_watch()
    s = settings()
    now = time.monotonic()
    startup_due, second_due = now, now + SECOND_CHECK
    periodic_due = now + jittered(PERIOD)
    hub_due, peer_due = now + 3, now + PEER_POLL
    retry_at, backoff = None, 0.0
    net_prev = p.network_up()
    last_peer, last_needed = {}, -1e9
    while True:
        now = time.monotonic()
        s = settings()
        trig = None
        net = p.network_up()
        if net and not net_prev:
            trig = "network-up"
            log("network", state="up")
        elif net_prev and not net:
            log("network", state="down")
        net_prev = net
        if trig is None and startup_due is not None and now >= startup_due:
            trig, startup_due = "startup", None
        if trig is None and second_due is not None and now >= second_due:
            trig, second_due = "second", None
        if trig is None and retry_at is not None and now >= retry_at:
            trig = "retry"
        if trig is None and now >= periodic_due:
            trig, periodic_due = "periodic", now + jittered(PERIOD)
        if trig is None and is_node(s) and now >= hub_due and net:
            hub_due = now + HUB_POLL
            hs = hub_handshake(s)
            if hs and hs.get("code") in (200, 426):
                st = load_state()
                st["hub"] = {"version": hs.get("hub_version", ""), "pin": hs.get("pin", ""), "seen": utcnow(),
                             "update_needed": bool(hs.get("update_needed")), "message": hs.get("message", "")}
                save_state(st)
                hv, own = hs.get("hub_version", ""), own_version()
                if hs.get("update_needed") and now - last_needed >= NEEDED_GAP:
                    last_needed = now
                    log("hub-says", message=hs.get("message", "update needed"))
                    trig = "update-needed"
                elif (hv and hv != own) or (hs.get("pin") and hs["pin"] != own):
                    key = f"hub:{hv}:{hs.get('pin', '')}"
                    if now - last_peer.get(key, -1e9) >= PEER_GAP:
                        last_peer[key] = now
                        log("peer-version", peer="hub", version=hv, pin=hs.get("pin", "") or "-", own=own or "?")
                        trig = "peer"
        if trig is None and "hub" in roles(s) and now >= peer_due:
            peer_due = now + PEER_POLL
            info = local_info()
            own = own_version()
            for d in (info or {}).get("devices") or []:
                if d.get("stale"):
                    continue   # the last known version of an offline computer is not news
                v = str(d.get("version") or "")
                if v and v != own and now - last_peer.get(v, -1e9) >= PEER_GAP:
                    last_peer[v] = now
                    log("peer-version", peer=d.get("name", "?"), version=v, own=own or "?")
                    trig = "peer"
                    break
        if trig:
            if not net:
                backoff = min(max(BACKOFF_MIN, backoff * 2), BACKOFF_MAX)
                retry_at = now + backoff
                log("offline", trigger=trig, note=f"no network; retry in {backoff:g}s or as soon as it is back")
            else:
                try:
                    res = check(trig)
                except Exception as e:  # noqa: BLE001 - the service must keep running
                    log("check-error", error=f"{type(e).__name__}: {e}")
                    res = "failed"
                if res == "failed":
                    backoff = min(max(BACKOFF_MIN, backoff * 2), BACKOFF_MAX)
                    retry_at = time.monotonic() + backoff
                    log("retry-scheduled", seconds=f"{backoff:g}")
                else:
                    backoff, retry_at = 0.0, None
                if res == "updated":
                    log("restart-updater", note="running the new updater")
                    p.self_replace(["run"])
        time.sleep(TICK)


# ---------------------------------------------------------------- command line

# The update state, as `mcp-gateway update status` prints it.
def status():
    st = load_state()
    info = local_info()
    s = settings()
    out = {"version": own_version(), "protocol": (info or {}).get("protocol"), "platform": pa.describe(),
           "gateway_version": (info or {}).get("version"), "busy": (info or {}).get("busy"),
           "pin": update_settings(s)["pin"], "source": update_settings(s)["source"], "layout": "versions" if linked() else "flat",
           "last_check": st.get("last_check"), "last_result": st.get("last_result"), "hub": st.get("hub"),
           "bad": st.get("bad") or {}, "pending": st.get("pending"), "devices": (info or {}).get("devices") or []}
    return out


def manual_rollback():
    """Back to `previous` now; the version left is remembered as failed (not reinstalled until a newer one)."""
    if not linked() or not os.path.islink(PREV) or os.path.realpath(PREV) == os.path.realpath(CUR):
        print("No previous version to go back to.")
        return 1
    cur_v, prev_dir = tree_version(os.path.realpath(CUR)), os.path.realpath(PREV)
    backup_state(os.path.realpath(CUR))
    with _Lock():
        ok = rollback(prev_dir, tree_version(prev_dir), cur_v, "rolled back by hand (mcp-gateway update rollback)")
    print(f"Now on {tree_version(prev_dir)}" + ("" if ok else " (but it does not answer yet: mcp-gateway doctor)") +
          f". {cur_v} is skipped until a newer release; to hold the whole system on a version, pin it on the hub.")
    return 0 if ok else 1


def main(argv):
    cmd = argv[0] if argv else "status"
    if cmd == "selftest":
        v = tree_version(os.path.dirname(HERE)) or own_version()
        pa.get_platform()
        print(f"selftest ok {v}")
        return 0
    if cmd == "run":
        run()
        return 0
    if cmd == "check":
        trig = argv[argv.index("--trigger") + 1] if "--trigger" in argv else "manual"
        res = check(trig, force="--force" in argv)
        print(res)
        return 0 if res in ("none", "updated", "defer") else 1
    if cmd == "status":
        d = status()
        print(json.dumps(d, indent=2) if "--json" in argv else json.dumps(d))
        return 0
    if cmd == "rollback":
        return manual_rollback()
    print(__doc__)
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except pa.NotImplementedOnThisSystem as e:
        log("unsupported", reason=e)
        print(e, file=sys.stderr)
        sys.exit(3)
