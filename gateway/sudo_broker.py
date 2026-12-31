#!/usr/bin/env python3
"""MCP gateway sudo broker: run one root command after the owner approves it on the phone.

Why it exists: the gateway (and every shell a chat opens through it) runs with systemd's
NoNewPrivileges=yes, so `sudo` cannot work there at all. This broker is a separate user
service WITHOUT that flag. A chat asks it to run a command; the owner sees the exact command
on the Gateway phone app, types this computer's password (or approves with the cached one),
and the broker runs `sudo -S -k -- /bin/bash -c CMD`, feeding the password on a pipe.

Pieces (stdlib only):
  serve          the service: local unix socket (callers) + HTTP on this computer's Tailscale
                 address, port 8768 (the phone app only).
  run -- CMD     the client a chat uses:  mcp-gateway-sudo run -- apt install libfuse2t64
  run --action reboot-once   asks for the "reboot and log in once" helper (opt-in, see
                 docs/SUDO.md); refused unless that helper is installed.
  pair NAME      prints a pairing string for the phone app (token stored only as SHA-256).
  phones         lists paired phones;  unpair NAME  removes one.
  status         asks the running broker for its state (no secrets).
  self-update [TAG|BRANCH]  replaces the broker from your clone's origin; with no name, the newest release.
  features [NAME on|off]   this laptop's remote features (remote_restart, crash_login, camera_peek).
  crash-login keys | forget-key PHONE | mode relogin|reboot   the phones' crash log-in keys and the mode.
  crash-login without-asking off   turns off "log back in without asking" (0.1.6; on only from the phone).

Security rules (docs/SUDO.md has the full list):
  - The password is never written to disk, a log, a command line, an environment variable or
    any answer to a caller. It lives in memory only (cache TTL, default 10 minutes, per
    computer), and is dropped on wrong password, on "forget", on bypass off and on restart.
  - `sudo -k` on every run: sudo's own timestamp is never created, so nothing else running
    as this user can ride on an approval.
  - Callers: unix socket mode 600, peer uid must be this user; every request is shown on the
    phone with the exact command, and only the phone can say yes (unless bypass is on, which
    the owner turns on deliberately with a 25 s countdown).
  - What this does NOT stop (audit 2026-12-23, D1/D2; docs/SUDO.md "What it does NOT protect
    against"): any process running as this user, a chat's own shell included, can do far more
    than ask. It can rewrite this file and the user unit (both user-owned), restart the service
    and capture the password at the next approval; it can read every file the user owns (e.g.
    the hub approval token in ~/.mcp-gateway/remote-approvers/). Bypass auto-approves EVERY
    command, the reboot-once action included (since 2026-12-24); a per-chat grant never covers
    the reboot action. Treat "same user" as "can do what the owner can".
  - Phone: bearer token (32 random bytes, only its SHA-256 kept), HTTP bound to the Tailscale
    address only, requests from outside 100.64.0.0/10 refused. Bypass ON/OFF is kept in
    sudo-broker.json ("bypass_on"), the password never is: after a restart nothing runs on its
    own until the phone re-sends the password (POST /v1/resupply).
  - Bypass time limit (2026-12-23): bypass turns itself off `bypass_hours` after it was turned on
    (default 2, 0.5..24). Since 2026-12-24 the owner may set "none" (no limit): then only turning
    it off ends bypass. The end ("bypass_until") is persisted, so a restart keeps the same end;
    every request, /v1/info and a timer thread check it, and the turn-off is logged as
    "[bypass turned off: time limit]". Turning bypass on again starts a new period.
  - Several phones (2026-12-24): one bypass state for all of them; the first answer to a request
    wins; each phone arms its own countdown; no chat grant is made by an answer given while bypass
    is on; a wrong typed password drops the held one only when it is the same password.
  - Security audit 2026-12-23: the serving process is made non-dumpable (prctl PR_SET_DUMPABLE 0,
    core limit 0), so another process of the same user (a chat's shell) cannot read the password
    out of its memory with ptrace or /proc/PID/mem, and no core dump can hold it. Every password
    guess (answer, bypass confirm, resupply, check, pair) counts toward one lockout (5 wrong in
    10 min = 10 min locked). An approval WITHOUT a typed password ("cached") is accepted only
    from a phone that was already paired when the password was last supplied, so a token minted
    later (e.g. `mcp-gateway-sudo pair` run by a chat's shell) cannot ride on the cached password.
  - Per-chat approval (2026-12-23): a request may carry a chat tag that the gateway puts in the
    MCP call's _meta (the chat cannot choose it). When the phone approves a tagged request, later
    requests with the same tag run without asking for `chat_grant_hours` (default 12, 0 = off),
    as long as the password is still held. Only the tag's SHA-256 is stored. Never for
    reboot-once; never for the plain CLI (no tag). Same-user malware limit as bypass: it can talk
    to the socket, but it cannot learn another chat's tag from anything this broker keeps.
"""
import base64, hashlib, hmac, ipaddress, json, os, pwd, re, secrets, select, socket, socketserver, stat, struct
import subprocess
import sys, threading, time, unicodedata, uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

VERSION = "0.1.9"          # 0.1.1: bypass time limit; 0.1.2: no-limit, several phones; 0.1.3: expired stays expired
                           # 0.1.4: the block on helpers, features on/off, safe log-in after a crash
                           # 0.1.5: lengths in minutes, "until a time", server-side checks, undo/redo
                           # 0.1.6: "log back in without asking" (crash log-in asked for by an agent)
                           # 0.1.7: /v1/features: support level per feature, keyring and session (every login screen);
                           # sudo by full path, one counted lockout, grants for later requests only, root-owned mode
                           # 0.1.8: self-update with no name takes the newest release, never an older broker
                           # 0.1.9: /v1/whoami (phone name, joined hub) for the hub's Tailscale key helper
_TESTING = os.environ.get("MCPGW_SUDO_TEST_OWNER_OK") == "1"     # tests only (tests/unit_sudo_broker.sh)

# Root-owned mode (scripts/linux/root-broker/install.sh): this file, its state and its systemd unit belong to root, so a
# program running as the owner can no longer rewrite the broker, read its memory or edit what it trusts. It serves one
# user, named in ROOT_CONF, and still runs `sudo -S` AS that user, so approval stays "the owner's password".
ROOT_CONF = "/etc/mcpgw-sudo.conf"
ROOT_LIB = "/usr/local/lib/mcpgw-sudo"
ROOT_STATE = "/var/lib/mcpgw-sudo"
ROOT_SOCK = "/run/mcpgw-sudo/sudo.sock"


def read_root_owner(path=ROOT_CONF):
    """The passwd entry of the user a root-owned broker serves on this computer, or None."""
    try:
        with open(path) as f:
            who = pwd.getpwnam(f.read().strip())
        return who if who.pw_uid != 0 else None
    except (OSError, KeyError):
        return None


OWNER = None if (_TESTING and os.geteuid() != 0) else read_root_owner()
AS_ROOT = OWNER is not None and os.geteuid() == 0     # this process IS the root-owned broker (or its admin command)
if AS_ROOT:
    _TESTING = False                                    # no test seam works in the root-owned broker
    HOME = OWNER.pw_dir
    GATEWAY_DIR = os.path.join(HOME, ".mcp-gateway")   # the owner's gateway: only ever read, never written
    STATE = ROOT_STATE
    SOCK = ROOT_SOCK
else:
    HOME = os.path.expanduser("~")
    STATE = os.environ.get("MCPGW_HOME", os.path.join(HOME, ".mcp-gateway"))
    GATEWAY_DIR = STATE
    SOCK = ROOT_SOCK if OWNER else os.path.join(STATE, "sudo.sock")


def as_owner():
    """subprocess arguments that run a child as the owner. Empty in the ordinary user-level broker."""
    if not AS_ROOT:
        return {}
    run = f"/run/user/{OWNER.pw_uid}"
    return {"user": OWNER.pw_uid, "group": OWNER.pw_gid,
            "extra_groups": os.getgrouplist(OWNER.pw_name, OWNER.pw_gid),
            "env": {"HOME": OWNER.pw_dir, "USER": OWNER.pw_name, "LOGNAME": OWNER.pw_name, "SHELL": OWNER.pw_shell,
                    "PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": os.environ.get("LANG", "C.UTF-8"),
                    "XDG_RUNTIME_DIR": run, "DBUS_SESSION_BUS_ADDRESS": f"unix:path={run}/bus"}}


def owner_json(path, cap=1_000_000):
    """A JSON file from the owner's folder, read as data only: a plain file of theirs, no link followed, at most
    `cap` bytes. None when it is not that or does not parse."""
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid != (OWNER.pw_uid if AS_ROOT else os.getuid()) or st.st_size > cap:
            return None
        try:
            return json.loads(f.read(cap))
        except ValueError:
            return None


CONF = os.path.join(STATE, "sudo-broker.json")
LOG = os.path.join(STATE, "logs", "sudo.jsonl")
PORT = int(os.environ.get("MCPGW_SUDO_PORT", "8768"))
REQUEST_TTL = 120          # seconds a request waits for the phone
KEYRING_REQUEST_TTL = 600  # the "unlock the login keyring" request after a no-TPM auto-login waits longer
ARM_DELAY, ARM_WINDOW = int(os.environ.get("MCPGW_SUDO_ARM_DELAY", "25")), 120
REBOOT_HELPER = "/usr/local/sbin/mcpgw-reboot-once"


def _system_tool(name):
    """The system's own `name`, by full path, never the first one in PATH: a program running as the owner can put a
    look-alike `sudo` in a folder such as ~/.local/bin and receive the password. Tests use their fake one in PATH."""
    if _TESTING:
        return name
    paths = [d + "/" + name for d in ("/usr/bin", "/bin", "/usr/local/bin", "/usr/sbin")]
    return next((p for p in paths if os.path.exists(p)), paths[0])


SUDO, TAILSCALE = _system_tool("sudo"), _system_tool("tailscale")
if _TESTING and os.environ.get("MCPGW_SUDO_TEST_REBOOT_HELPER"):
    REBOOT_HELPER = os.environ["MCPGW_SUDO_TEST_REBOOT_HELPER"]
MAX_OUT = 200_000
# The "log back in after a crash" helper (restarts only the login screen) and the login backend's interface;
# both installed by scripts/linux/reboot-once/install.sh (docs/REBOOT.md).
RELOGIN_HELPER = "/usr/local/sbin/mcpgw-relogin-once"
LOGIN_BACKEND = "/usr/local/sbin/mcpgw-login-backend"
if _TESTING and os.environ.get("MCPGW_SUDO_TEST_RELOGIN_HELPER"):
    RELOGIN_HELPER = os.environ["MCPGW_SUDO_TEST_RELOGIN_HELPER"]
if _TESTING and os.environ.get("MCPGW_SUDO_TEST_LOGIN_BACKEND"):
    LOGIN_BACKEND = os.environ["MCPGW_SUDO_TEST_LOGIN_BACKEND"]
BOOTS = os.path.join(STATE, "boots.json")
# Remote features this laptop allows, each with its local on/off (sudo-broker.json "features"): (default, name).
# Turning one ON from the phone needs the typed password; turning one OFF never does.
FEATURES = {
    "remote_restart": (True, "restart and log in once (reboot_and_log_in_once)"),
    "crash_login": (False, "log back in after a crash"),
    "camera_peek": (False, "camera peek during a crash log-in"),
    "claude_permissions": (False, "Claude Code permission prompts on the phone"),
}
# Claude Code permission prompts (docs/PERMISSIONS.md): the hook asks, a phone answers Allow or Deny, nothing runs here
PERMISSION_TTL = 300       # default wait for the phone, seconds (the hook may ask for 10..3600)
PERMISSION_TTL_MAX = 3600
PERMISSION_MAX_PENDING = 6  # more at once are refused, so a runaway program cannot flood the phone
PERMISSION_TEXT_MAX = 20000  # characters the phone shows in full; a longer ask is refused, never cut and allowed
PERMISSION_KIND = "claude-permission"
CRASH_TTL = 600            # a crash log-in request waits this long for the phone
CRASH_ASKS = 3             # asked at most this many times per incident
CRASH_ASK_GAP = 0          # extra wait between asks, after one expired
CRASH_SETTLE = 30          # seconds at the login screen before asking
CRASH_POLL = 10
# Right after a shell crash, loginctl can still list the dying session as active for a few seconds (old laptop,
# 30 Dec 2026: crash 13:58:11, session gone 13:58:19). Being "logged in" only closes an incident once the crash is
# at least this old, so the dying session is never taken for the owner being back.
CRASH_CLOSE_GRACE = 30
CRASH_MAX_AGE = 6 * 3600   # a crash older than this is not asked about
# "Log back in without asking" (0.1.6, docs/plans/safe-login.md 3.8): a timer like bypass, only for the crash log-in,
# and only used when an AI agent asks through the gateway. Its length setting is crash_bypass_minutes (5 min..7 days, or
# "none" = no limit); the running period is crash_bypass_on/_since/_until (persisted; the password never is).
CRASH_BYPASS_DEFAULT_MIN = 60
CRASH_AGENT_WAIT = 90      # seconds an agent's ask waits for the phone to fill the password (no fingerprint)
CRASH_BYPASS_TIMEOUT_CMD = "[log back in without asking turned off: time limit]"
if _TESTING:
    CRASH_AGENT_WAIT = float(os.environ.get("MCPGW_SUDO_TEST_CRASH_AGENT_WAIT", CRASH_AGENT_WAIT))
    CRASH_SETTLE = float(os.environ.get("MCPGW_SUDO_TEST_CRASH_SETTLE", CRASH_SETTLE))
    CRASH_TTL = float(os.environ.get("MCPGW_SUDO_TEST_CRASH_TTL", CRASH_TTL))
    CRASH_POLL = float(os.environ.get("MCPGW_SUDO_TEST_CRASH_POLL", CRASH_POLL))
    CRASH_CLOSE_GRACE = float(os.environ.get("MCPGW_SUDO_TEST_CRASH_CLOSE_GRACE", CRASH_CLOSE_GRACE))


def _load_crash_login():
    """gateway/crash_login.py, from beside this file (python3 -I does not put this folder on sys.path)."""
    import importlib.util
    path = os.path.join(os.path.dirname(os.path.realpath(__file__)), "crash_login.py")
    if not os.path.exists(path):
        return None
    spec = importlib.util.spec_from_file_location("mcpgw_crash_login", path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


CL = _load_crash_login()


# This boot's id from the kernel: what was granted before a restart is told apart from what came after.
def boot_id():
    if _TESTING and os.environ.get("MCPGW_SUDO_TEST_BOOT_ID"):
        return os.environ["MCPGW_SUDO_TEST_BOOT_ID"]
    try:
        with open("/proc/sys/kernel/random/boot_id") as f:
            return f.read().strip()
    except OSError:
        return "unknown"


# When this computer started (epoch seconds).
def boot_time():
    if _TESTING and os.environ.get("MCPGW_SUDO_TEST_BOOT_TIME"):
        return float(os.environ["MCPGW_SUDO_TEST_BOOT_TIME"])
    try:
        with open("/proc/stat") as f:
            for ln in f:
                if ln.startswith("btime "):
                    return float(ln.split()[1])
    except OSError:
        pass
    return 0.0
TAILNET4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
DEFAULT_GRANT_HOURS = 12
MAX_GRANT_HOURS = 168
# Bypass time limit (2026-12-23, Harsh agreed): bypass turns itself off after `bypass_hours`.
# 2026-12-24, Harsh ("make it a setting"): the value "none" means no limit.
DEFAULT_BYPASS_HOURS = 2
NO_LIMIT = "none"
# 2026-12-25 (Harsh, app fix Q3: "isn't a set number restrictive? make it customisable"): any length in whole
# minutes, set with the minute keys; the old hour keys stay for older apps, with the same ranges.
MIN_BYPASS_MIN, MAX_BYPASS_MIN = 5, 7 * 24 * 60           # bypass_minutes: 5 min .. 7 days, or "none"
MIN_BYPASS_HOURS, MAX_BYPASS_HOURS = MIN_BYPASS_MIN / 60, MAX_BYPASS_MIN / 60
MAX_GRANT_MIN = 7 * 24 * 60                               # chat_grant_minutes: 0 (off) .. 7 days
MAX_CACHE_MIN = 24 * 60                                   # cache_minutes: 0 (until restart) .. 24 h
BYPASS_END_MIN, BYPASS_END_MAX = 5 * 60, 24 * 3600 + 60   # bypass_end ("until a time"): 5 min .. 24 h (+ countdown)
UNDO_TTL = 30.0            # an undo token lives this long (renewed by each undo/redo); memory only, never on disk
if _TESTING and os.environ.get("MCPGW_SUDO_TEST_UNDO_TTL"):
    UNDO_TTL = float(os.environ["MCPGW_SUDO_TEST_UNDO_TTL"])
BYPASS_TIMEOUT_CMD = "[bypass turned off: time limit]"


# A JSON number that is a real integer (true and false are not).
def is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def is_num(v):
    """A finite JSON number (never a bool, NaN or an infinity)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and v not in (float("inf"), float("-inf"))


def length_text(minutes):
    """A length for History and errors: "5 min", "2 h", "2 h 30 min", "3 d", "1 d 4 h 30 min"; None = "no limit"."""
    if minutes is None:
        return "no limit"
    m = int(round(minutes))
    d, rest = divmod(m, 24 * 60) if m > 24 * 60 else (0, m)      # "24 h", then "1 d 1 h"
    h, mm = divmod(rest, 60)
    parts = [f"{d} d"] if d else []
    if h:
        parts.append(f"{h} h")
    if mm:
        parts.append(f"{mm} min")
    return " ".join(parts) or "0 min"


# A time of day as people read it (HH:MM, local).
def clock_text(t):
    return time.strftime("%H:%M", time.localtime(t))
CHAT_TAG_RE = re.compile(r"[0-9a-f]{32}")      # what the gateway makes (gateway/chattag.go)


# ---- the block (docs/REBOOT.md "The block") ------------------------------------------------------------------
# Root helpers that may only run through their own dedicated, phone-approved action, never through plain sudo_run,
# bypass or not. A list, so a future helper of this kind is one more name. This text check is the friendly first
# layer (a clear message before anything is asked); the real block is in the helpers themselves
# (`mcpgw-login-backend guard`: they refuse unless sudo was asked by this broker to run exactly that helper).
BLOCKED_HELPERS = ("mcpgw-reboot-once", "mcpgw-relogin-once", "mcpgw-login-backend", "mcpgw-autologin-reset")
BLOCKED_DIR = "/usr/local/sbin"


def _brace_expand(tok):
    m = re.search(r"\{([^{}]*,[^{}]*)\}", tok)
    if not m:
        return [tok]
    out = []
    for part in m.group(1).split(","):
        out += _brace_expand(tok[:m.start()] + part + tok[m.end():])
    return out[:64]


def blocked_helper(cmd):
    """Name of a blocked helper that `cmd` names or could reach by a glob or brace, or None. Quotes and backslashes
    are ignored (`mcpgw-"reboot"-once`, `mcpgw\\-reboot-once`), so are $'' and "" pieces."""
    import fnmatch
    if not isinstance(cmd, str):
        return None
    flat = re.sub(r"\$'|\$\"|[\"'\\\\`]", "", cmd)
    for name in BLOCKED_HELPERS:
        if name in flat:
            return name
    for tok in re.split(r"[\s;|&()<>=]+", flat):
        for t in _brace_expand(tok):
            if t and any(n in t for n in BLOCKED_HELPERS):
                return next(n for n in BLOCKED_HELPERS if n in t)
            if not any(c in t for c in "*?["):
                continue
            base = t.rsplit("/", 1)[-1]
            for name in BLOCKED_HELPERS:
                if ((t.startswith("/") and fnmatch.fnmatchcase(f"{BLOCKED_DIR}/{name}", t))
                        or (base not in ("", "*") and fnmatch.fnmatchcase(name, base))):
                    return name
    return None


# How the app and History show the broker's own requests. An ordinary command must not be able to start like one.
RESERVED_STARTS = ("[reboot and log in once]", "[unlock the login keyring", "[log back in after a crash",
                   "[Claude Code")


# The current time (epoch seconds).
def now():
    return time.time()


def visible(s):
    """The text as shown to the owner (phone, history): invisible or direction-changing characters
    (Unicode Cf/Cc/Co/Cs/Zl/Zp, e.g. U+202E RIGHT-TO-LEFT OVERRIDE, U+200B, ESC, CR) are written
    as \\uXXXX, so a command cannot look different from what runs. Newline and tab are kept.
    Display only: the command that runs is never changed."""
    out = []
    for ch in s:
        if ch in "\n\t" or unicodedata.category(ch) not in ("Cf", "Cc", "Co", "Cs", "Zl", "Zp"):
            out.append(ch)
        else:
            out.append("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else "\\U%08x" % ord(ch))
    return "".join(out)


# Which input fields the phone shows for Claude Code's own tools, in order, with their labels. Any field not named
# here is still shown (under its own name), so nothing in the input is hidden from the owner.
_PERMISSION_FIELDS = {
    "Bash": (("command", "Command"), ("description", "Claude's description"), ("run_in_background", "In background"),
             ("timeout", "Time limit (ms)")),
    "PowerShell": (("command", "Command"), ("description", "Claude's description")),
    "Monitor": (("command", "Command"), ("description", "Claude's description")),
    "Edit": (("file_path", "File"), ("old_string", "Replace"), ("new_string", "With"), ("replace_all", "Every match")),
    "MultiEdit": (("file_path", "File"), ("edits", "Edits")),
    "Write": (("file_path", "File"), ("content", "New content")),
    "Read": (("file_path", "File"), ("offset", "From line"), ("limit", "Lines")),
    "NotebookEdit": (("notebook_path", "Notebook"), ("cell_id", "Cell"), ("edit_mode", "Change"),
                     ("new_source", "New source")),
    "WebFetch": (("url", "Address"), ("prompt", "Question")),
    "WebSearch": (("query", "Search"),),
}


def _field_text(v):
    if isinstance(v, str):
        return v
    return json.dumps(v, indent=2, ensure_ascii=False, sort_keys=True)


def permission_fields(tool, inp):
    """What the phone shows for one Claude Code permission prompt: [(label, text)], every input field included, each
    through visible() so no character can hide or reorder what is asked. tool is the tool's name, inp its input."""
    names = _PERMISSION_FIELDS.get(tool, ())
    out, seen = [], set()
    for key, label in names:
        if key in inp:
            out.append((label, visible(_field_text(inp[key]))))
            seen.add(key)
    for key in sorted(k for k in inp if k not in seen):
        out.append((visible(str(key)), visible(_field_text(inp[key]))))
    return out


def permission_call_key(tool, inp):
    """Names one tool call (its tool and exact input), to match a prompt with the PostToolUse that follows it."""
    return hashlib.sha256(json.dumps([tool, inp], sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def permission_summary(tool, inp):
    """One line for the notification and the history: the tool and its main argument."""
    for key in ("command", "file_path", "notebook_path", "url", "query"):
        if isinstance(inp.get(key), str):
            first = inp[key].strip().splitlines()[0] if inp[key].strip() else ""
            return visible(f"{tool}: {first}")[:300]
    return visible(tool)[:300]


# The name the phone shows for this computer.
def device_name():
    try:
        s = owner_json(os.path.join(GATEWAY_DIR, "settings.json"))
        for k in ("label", "device_label", "name"):
            if isinstance(s.get(k), str) and s[k]:
                return s[k]
    except Exception:
        pass
    return socket.gethostname()


# The broker's settings and paired phones, with defaults filled in.
def load_conf():
    try:
        with open(CONF) as f:
            c = json.load(f)
    except FileNotFoundError:
        c = {}
    c.setdefault("phones", [])
    c.setdefault("cache_minutes", 15)
    return c


# Write the settings atomically, readable by the owner only.
def save_conf(c):
    os.makedirs(STATE, exist_ok=True)
    tmp = CONF + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(c, f, indent=2)
        f.flush(); os.fsync(f.fileno())
    os.replace(tmp, CONF)


# Append one entry to the audit log (never the password).
def log_event(entry):
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(entry) + "\n")


# The last entries of the audit log, for the phone's history.
def read_log(limit):
    try:
        with open(LOG) as f:
            lines = f.readlines()[-limit:]
    except FileNotFoundError:
        return []
    out = []
    for ln in lines:
        try:
            out.append(json.loads(ln))
        except ValueError:
            pass
    return out


def clean_chat(tag, label):
    """(tag, label) from a socket request, or (None, None) when there is no well-formed tag."""
    if not isinstance(tag, str) or not CHAT_TAG_RE.fullmatch(tag):
        return None, None
    lab = label if isinstance(label, str) else ""
    lab = "".join(ch for ch in lab if ch.isprintable()).strip()[:60]
    return tag, (lab or "chat")


# What is stored for a chat's tag, so the file never holds the tag itself.
def tag_hash(tag):
    return hashlib.sha256(b"mcpgw-chat-grant\x00" + tag.encode()).hexdigest()


def phones_fp(conf):
    """Fingerprint of the paired phones: a grant made under one set of phones dies when it changes
    (pair or unpair, from the API or the CLI, which only edits the file)."""
    hs = sorted(str(p.get("token_sha256", "")) for p in conf.get("phones", []))
    return hashlib.sha256("\n".join(hs).encode()).hexdigest()



# ---- login keyring after an auto-login (reboot-once) --------------------------------------
# GDM's one-time auto-login has no password, so pam_gnome_keyring cannot unlock the "login"
# keyring and GNOME asks for the password on first use. When the broker gets the password (the
# phone re-sends it after a restart, or an approval carries it) and the keyring is locked, the
# broker unlocks it through gnome-keyring's own D-Bus method UnlockWithMasterPassword over a
# "plain" secret session on the user's session bus. The password never leaves this process
# except into gnome-keyring-daemon (same user), which is what a normal login does via PAM.
# Off switch: "unlock_keyring": false in sudo-broker.json.
_SECRETS = "org.freedesktop.secrets"
# Written by mcpgw-autologin-reset (root, on /run, so it is gone at the next boot) once a one-time auto-login was
# used. The in-session unlock runs only when it exists: on a normal boot the owner types the password at the login
# screen, and the broker must not unlock (or even start) the keyring before that.
AUTOLOGIN_USED = "/run/mcpgw/autologin-used"
_LOGIN = "/org/freedesktop/secrets/collection/login"


def _session_bus():
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    return Gio, GLib, Gio.bus_get_sync(Gio.BusType.SESSION, None)


def keyring_locked():
    """True/False for the login keyring's Locked property; None if it can't be read."""
    if AS_ROOT:
        return _keyring_child("status").get("locked")
    try:
        Gio, GLib, bus = _session_bus()
        r = bus.call_sync(_SECRETS, _LOGIN, "org.freedesktop.DBus.Properties", "Get",
                          GLib.Variant("(ss)", ("org.freedesktop.Secret.Collection", "Locked")),
                          GLib.VariantType("(v)"), Gio.DBusCallFlags.NONE, 5000, None)
        return bool(r.unpack()[0])
    except Exception:
        return None


def unlock_keyring(pw):
    """Unlock the login keyring with the login password. Returns True when it is unlocked after."""
    if AS_ROOT:
        return bool(_keyring_child("unlock", pw).get("unlocked"))
    try:
        Gio, GLib, bus = _session_bus()
        r = bus.call_sync(_SECRETS, "/org/freedesktop/secrets", "org.freedesktop.Secret.Service",
                          "OpenSession", GLib.Variant("(sv)", ("plain", GLib.Variant("s", ""))),
                          GLib.VariantType("(vo)"), Gio.DBusCallFlags.NONE, 5000, None)
        session = r.unpack()[1]
        try:
            secret = (session, b"", bytes(pw), "text/plain")
            bus.call_sync(_SECRETS, "/org/freedesktop/secrets",
                          "org.gnome.keyring.InternalUnsupportedGuiltRiddenInterface",
                          "UnlockWithMasterPassword",
                          GLib.Variant("(o(oayays))", (_LOGIN, secret)),
                          None, Gio.DBusCallFlags.NONE, 10000, None)
        finally:
            try:
                bus.call_sync(_SECRETS, session, "org.freedesktop.Secret.Session", "Close",
                              None, None, Gio.DBusCallFlags.NONE, 5000, None)
            except Exception:
                pass
        return keyring_locked() is False
    except Exception:
        return False


def _keyring_child(op, pw=None):
    """Root mode: the owner's session bus only lets the owner in, so a child running as them does the keyring call."""
    try:
        r = subprocess.run(["/usr/bin/python3", "-I", os.path.realpath(__file__), "keyring-helper", op],
                           input=bytes(pw) if pw else b"", capture_output=True, timeout=60, **as_owner())
        d = json.loads(r.stdout or b"{}")
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}


def cmd_keyring_helper(args):
    harden_process()
    op = args[0] if args else "status"
    out = {}
    if op == "status":
        out = {"running": _secrets_running(), "locked": keyring_locked()}
    elif op == "unlock":
        pw = bytearray(sys.stdin.buffer.read(4096))
        out = {"unlocked": unlock_keyring(pw)}
        for i in range(len(pw)):
            pw[i] = 0
    elif op == "close":
        out = {"closed": close_leftover_prompts()}
    print(json.dumps(out))


def _secrets_running():
    if AS_ROOT:
        return bool(_keyring_child("status").get("running"))
    try:
        Gio, GLib, bus = _session_bus()
        r = bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "NameHasOwner",
                          GLib.Variant("(s)", (_SECRETS,)), GLib.VariantType("(b)"), Gio.DBusCallFlags.NONE, 3000, None)
        return bool(r.unpack()[0])
    except Exception:
        return False


def close_leftover_prompts():
    """Backstop after the keyring was unlocked behind GNOME's back: an "Authentication required" prompt that an
    app opened while it was still locked stays on screen, though it is no longer needed. End this user's
    gcr-prompter so it closes; the app that asked gets "dismissed" and asks again on its next use, when the
    keyring is open. Returns how many were closed."""
    if AS_ROOT:
        return int(_keyring_child("close").get("closed") or 0)
    n, me = 0, os.getuid()
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            if os.stat(f"/proc/{pid}").st_uid != me:
                continue
            if open(f"/proc/{pid}/comm").read().strip() != "gcr-prompter":
                continue
            os.kill(int(pid), 15)
            n += 1
        except Exception:
            continue
    return n


_keyring_lock = threading.Lock()      # two phones re-sending the password at once unlock it once


def _owner_on_seat():
    """True when this user has a graphical session on a seat that is not closing (loginctl)."""
    me = str(OWNER.pw_uid if AS_ROOT else os.getuid())
    try:
        r = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, timeout=20)
        for ln in r.stdout.decode(errors="replace").splitlines():
            f = ln.split()
            if len(f) < 4 or f[1] != me or not f[3].startswith("seat"):
                continue
            p = subprocess.run(["loginctl", "show-session", f[0], "-p", "Type", "-p", "Class", "-p", "State"],
                               capture_output=True, timeout=20).stdout.decode(errors="replace")
            d = dict(x.split("=", 1) for x in p.splitlines() if "=" in x)
            if d.get("State") != "closing" and d.get("Class") == "user" and d.get("Type") in ("x11", "wayland", "mir"):
                return True
    except Exception:
        return False
    return False


# After an automatic login, unlock the login keyring with the password just supplied.
def unlock_keyring_if_locked(pw):
    try:
        with _keyring_lock:
            # old laptop, 30 Dec 2026: after a crash at the login screen the phone's re-send unlocked the keyring
            # with nobody logged in, because this boot's auto-login marker was still there
            if not os.path.exists(AUTOLOGIN_USED) or not _secrets_running() or not _owner_on_seat():
                return
            if keyring_locked() is not True:
                return
            ok = unlock_keyring(pw)
            log_event({"time": now(), "cmd": "[login keyring unlocked after auto-login]" if ok
                       else "[login keyring still locked: unlock failed]", "how": "keyring", "exit_code": None})
            if ok:
                time.sleep(0.5)
                closed = close_leftover_prompts()
                if closed:
                    log_event({"time": now(), "cmd": f"[closed {closed} leftover keyring prompt(s)]",
                               "how": "keyring", "exit_code": None})
    finally:
        for i in range(len(pw)):
            pw[i] = 0


# The running broker: pending requests, the password held in memory, chat grants, bypass and the crash log-in.
class Broker:
    def __init__(self):
        self.lock = threading.Condition()
        self.pending = {}            # id -> request dict
        self._pw = None              # bytearray, memory only
        self._pw_expires = 0.0
        self._pw_phones = frozenset()   # token hashes of the phones paired when the password was supplied
        self.conf = load_conf()
        self.bypass = bool(self.conf.get("bypass_on", False))   # persisted; the password never is
        # When bypass turns itself off (epoch s, persisted, so a restart keeps the same end) and when it
        # was turned on (a shorter bypass_hours setting also shortens the running period).
        self.bypass_until = self._num(self.conf.get("bypass_until"))
        self.bypass_since = self._num(self.conf.get("bypass_since"))
        self.bypass_by_end = bool(self.conf.get("bypass_by_end", False))   # turned on "until a time"
        self.arms = {}               # phone -> (confirm_after, arm_expires): each phone has its own countdown
        self._told = {}              # phone -> ids in the last /v1/pending answer it got
        # Undo/redo (rule 15, docs/SUDO.md "Undo"): token -> record, memory only, never on disk
        self.undos = {}
        # what ran without asking in this bypass period (the app's one summary notification per laptop)
        self.bypass_ran, self.bypass_recent, self.bypass_last = 0, [], None
        if self.bypass and self.bypass_since:
            for e in read_log(5000):
                if e.get("how") == "bypass" and float(e.get("time") or 0) >= self.bypass_since:
                    self._count_bypass_run(e.get("cmd"))
        with self.lock:
            # No end is right only for a period turned on with "no limit" (that one has a bypass_since).
            unlimited = self.bypass_hours() is None and self.bypass_since is not None
            if self.bypass and self.bypass_until is None and not unlimited:
                # State file from before the time limit (bypass_on true, no bypass_until): the limit starts
                # now, at load time, not at the unknown moment bypass was turned on (docs/SUDO.md).
                t = now()
                secs = self.bypass_seconds()
                text = self._hours_text() if secs is not None else length_text(60 * DEFAULT_BYPASS_HOURS)
                self.bypass_since, self.bypass_until = t, t + (secs or 3600.0 * DEFAULT_BYPASS_HOURS)
                self._persist_bypass(True)
                log_event({"time": t, "cmd": f"[bypass time limit added: turns off in {text}]",
                           "how": "timer", "exit_code": None})
            self._bypass_check()     # broker was down past the end: off now, logged
        # per-chat grants: [{id, tag_sha256, label, created, expires, phones_fp}] (persisted, no tag, no password)
        self.grants = [g for g in self.conf.get("chat_grants", [])
                       if isinstance(g, dict) and isinstance(g.get("tag_sha256"), str)
                       and float(g.get("expires", 0)) > now()]
        # crash log-in (docs/plans/safe-login.md): boot ledger, asks per incident, nonces already used
        self._ledger, self._boot_id, self._prev_unclean = None, "", False
        self._at_login_since = None
        self._crash_asks = {}
        self._used_nonces = set()
        self._crash_denied = set()   # incidents he said "Not now" to: an agent's ask then needs his tap again
        # "Log back in without asking" (0.1.6): the running period, persisted like bypass (the password never is)
        self.crash_bypass_on = bool(self.conf.get("crash_bypass_on", False))
        self.crash_bypass_since = self._num(self.conf.get("crash_bypass_since"))
        self.crash_bypass_until = self._num(self.conf.get("crash_bypass_until"))
        with self.lock:
            self._crash_bypass_check()      # the broker was down past the end: off now, logged
        self._camera_lock = threading.Lock()
        self._backend_cache = {}
        import getpass
        self._owner = OWNER.pw_name if AS_ROOT else getpass.getuser()

    # ---- password cache -------------------------------------------------
    # Is the password still held (an expired one is wiped here)?
    def cached(self):
        if self._pw is not None and now() >= self._pw_expires:
            self.forget()
        return self._pw is not None

    # Wipe the held password from memory.
    def forget(self):
        if self._pw is not None:
            for i in range(len(self._pw)):
                self._pw[i] = 0
        self._pw = None
        self._pw_expires = 0.0
        self._pw_phones = frozenset()

    # Hold the password for the chosen time, tied to the phones paired now.
    def remember(self, pw):
        self.forget()
        self._pw = bytearray(pw.encode())
        if self.conf.get("unlock_keyring", True) and not os.environ.get("MCPGW_SUDO_TEST_OWNER_OK"):
            threading.Thread(target=unlock_keyring_if_locked, args=(bytearray(self._pw),), daemon=True).start()
        self._pw_phones = frozenset(str(p.get("token_sha256", "")) for p in load_conf().get("phones", []))
        m = int(self.conf.get("cache_minutes", 15))
        # held while bypass is on; else 0 = until turned off / restart
        self._pw_expires = float("inf") if (m <= 0 or self.bypass) else now() + 60 * m

    # ---- bypass time limit (callers hold self.lock, except in __init__) -------------
    @staticmethod
    def _num(v):
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None

    def bypass_minutes(self):
        """The length setting in whole minutes, or None for no limit. `bypass_minutes` (0.1.5) wins over the old
        `bypass_hours`; both are written on each change, so an older broker (a rollback) reads the same length."""
        v = self.conf.get("bypass_minutes")
        if v == NO_LIMIT:
            return None
        if is_int(v):
            return max(MIN_BYPASS_MIN, min(v, MAX_BYPASS_MIN))
        v = self.conf.get("bypass_hours")
        if v == NO_LIMIT:
            return None
        h = self._num(v)
        if h is None:
            return 60 * DEFAULT_BYPASS_HOURS
        return max(MIN_BYPASS_MIN, min(int(round(h * 60)), MAX_BYPASS_MIN))

    def bypass_hours(self):
        """The length setting in hours, or None for no limit."""
        m = self.bypass_minutes()
        return None if m is None else m / 60.0

    # The bypass length as sent to phones ("no limit" has its own value).
    def bypass_minutes_wire(self):
        m = self.bypass_minutes()
        return NO_LIMIT if m is None else m

    # The same in hours, for older apps.
    def bypass_hours_wire(self):
        h = self.bypass_hours()
        return NO_LIMIT if h is None else h

    def shown_bypass_hours(self):
        """`bypass_hours` as /v1/info gives it. While bypass is on it is the length of the period that is running,
        so no screen shows a length other than the one in effect (a longer length set meanwhile is kept and used
        by the next turn-on, which needs the password)."""
        if not self.bypass or self.bypass_since is None:
            return self.bypass_hours_wire()
        if self.bypass_until is None:
            return NO_LIMIT
        return round((self.bypass_until - self.bypass_since) / 3600.0, 4)

    def shown_bypass_minutes(self):
        """`bypass_minutes` as /v1/info gives it: the running period's length while on (see shown_bypass_hours)."""
        if not self.bypass or self.bypass_since is None:
            return self.bypass_minutes_wire()
        if self.bypass_until is None:
            return NO_LIMIT
        return int(round((self.bypass_until - self.bypass_since) / 60.0))

    def bypass_seconds(self):
        """Length of a bypass period turned on now, or None for no limit."""
        h = self.bypass_hours()
        if h is None:
            return None
        t = os.environ.get("MCPGW_SUDO_TEST_BYPASS_SECONDS") if _TESTING else None
        return float(t) if t else 3600.0 * h

    def _hours_text(self):
        return length_text(self.bypass_minutes())

    def _count_bypass_run(self, cmd):
        self.bypass_ran += 1
        self.bypass_recent = (self.bypass_recent + [str(cmd or "")[:200]])[-5:]

    def _end_period(self):
        """Bypass is going off: keep what this period ran for the app's summary notification."""
        self.bypass_last = {"ended": now(), "ran": self.bypass_ran, "recent": list(self.bypass_recent)}
        self.bypass_ran, self.bypass_recent = 0, []

    def _bypass_check(self):
        """Turn bypass off once its time is up (every request, /v1/info and the timer call this).
        Returns True when it just turned off."""
        if not self.bypass or self.bypass_until is None or now() < self.bypass_until:
            return False
        self.arms.clear()
        self._end_period()
        self.bypass = False
        self._persist_bypass(False)
        self._back_to_window()
        log_event({"time": now(), "cmd": BYPASS_TIMEOUT_CMD, "how": "timer", "exit_code": None})
        self.lock.notify_all()
        return True

    def _back_to_window(self):
        """After bypass goes off, a held password drops back to the normal approval window."""
        m = int(self.conf.get("cache_minutes", 15))
        if self._pw is not None and self._pw_expires == float("inf") and m > 0:
            self._pw_expires = now() + 60 * m

    def bypass_timer(self):
        """Background thread: turns bypass off at bypass_until even when nothing asks the broker.
        Sleeps until the end (or 60 s); a bypass change wakes it through notify_all."""
        with self.lock:
            while True:
                self._bypass_check()
                self._crash_bypass_check()
                left = (self.bypass_until - now()) if (self.bypass and self.bypass_until) else 60.0
                if self.crash_bypass_on and self.crash_bypass_until:
                    left = min(left, self.crash_bypass_until - now())
                self.lock.wait(timeout=max(0.2, min(60.0, left)))

    # ---- per-chat grants (callers hold self.lock) ----------------------------
    def grant_minutes(self):
        """How long one approval trusts a chat, in whole minutes (0 = off). `chat_grant_minutes` (0.1.5) wins over
        the old `chat_grant_hours`; both are written on each change."""
        v = self.conf.get("chat_grant_minutes")
        if is_int(v):
            return max(0, min(v, MAX_GRANT_MIN))
        try:
            return 60 * max(0, min(int(self.conf.get("chat_grant_hours", DEFAULT_GRANT_HOURS)), MAX_GRANT_HOURS))
        except (TypeError, ValueError):
            return 60 * DEFAULT_GRANT_HOURS

    def grant_hours(self):
        """The trust length for apps before 0.7.2, which read whole hours: a length that is not whole hours is
        rounded, never to 0 while trust is on (0 would read as off)."""
        m = self.grant_minutes()
        return 0 if m <= 0 else max(1, int(round(m / 60.0)))

    # How long a chat allowed now stays allowed.
    def grant_seconds(self):
        m = self.grant_minutes()
        if m <= 0:
            return 0
        t = os.environ.get("MCPGW_SUDO_TEST_GRANT_SECONDS") if _TESTING else None
        return int(t) if t else 60 * m

    def _expiry(self, g):
        # a shorter setting also shortens grants made before it. While trust is off the only grants left are ones
        # an Undo put back ("paused": none of them is used until the length is back); they keep their own end.
        s = self.grant_seconds()
        if s <= 0:
            return float(g.get("expires", 0))
        return min(float(g.get("expires", 0)), float(g.get("created", 0)) + s)

    def _live_grants(self):
        if self.grant_minutes() <= 0:
            return []
        fp, t = phones_fp(load_conf()), now()
        return [g for g in self.grants if self._expiry(g) > t and g.get("phones_fp") == fp]

    # The unexpired grant of this chat, if it has one.
    def live_grant(self, tag):
        if not tag:
            return None
        h = tag_hash(tag)
        for g in self._live_grants():
            if hmac.compare_digest(g["tag_sha256"], h):
                return g
        return None

    def _persist_grants(self):
        t = now()
        self.grants = [g for g in self.grants if self._expiry(g) > t]
        conf = load_conf(); conf["chat_grants"] = self.grants; save_conf(conf); self.conf = conf

    # Let this chat run further commands without asking, for the set time.
    def add_grant(self, tag, label):
        if not tag or self.grant_minutes() <= 0:
            return None
        h, t = tag_hash(tag), now()
        self.grants = [g for g in self.grants if g.get("tag_sha256") != h]
        g = {"id": uuid.uuid4().hex[:12], "tag_sha256": h, "label": label or "chat", "created": t,
             "expires": t + self.grant_seconds(), "phones_fp": phones_fp(load_conf())}
        self.grants.append(g)
        self._persist_grants()
        return g

    # End one chat's grant, or all of them.
    def revoke_grants(self, gid=None):
        before = len(self.grants)
        self.grants = [] if gid is None else [g for g in self.grants if g.get("id") != gid]
        n = before - len(self.grants)
        if n or gid is None:
            self._persist_grants()
        return n

    def grants_view(self):
        """Live trusts; while trust is off, the ones an Undo put back, marked paused (they work again once a
        length is set back, until their own end)."""
        with self.lock:
            if self.grant_minutes() <= 0:
                fp, t = phones_fp(load_conf()), now()
                return [{"id": g["id"], "chat": g.get("label"), "created": g.get("created"),
                         "expires": self._expiry(g), "paused": True}
                        for g in self.grants if self._expiry(g) > t and g.get("phones_fp") == fp]
            return [{"id": g["id"], "chat": g.get("label"), "created": g.get("created"),
                     "expires": self._expiry(g)} for g in self._live_grants()]

    # ---- sudo -------------------------------------------------------------
    def _sudo(self, argv, pw, cwd=None, timeout=600, pass_on=False):
        """Run argv under sudo with the password on stdin. pass_on=True sends the password a second time, for the
        command itself (only the reboot-once helper, which seals it to the TPM for the one auto-login)."""
        p = subprocess.Popen([SUDO, "-S", "-k", "-p", ""] + argv, stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=cwd or HOME, **as_owner())
        try:
            data = pw.encode() if isinstance(pw, str) else bytes(pw)
            out, err = p.communicate(data + b"\n" + (data + b"\n" if pass_on else b""), timeout=timeout)
        except subprocess.TimeoutExpired:
            p.kill(); out, err = p.communicate()
            return 124, out, err + b"\n[mcpgw-sudo] timed out\n"
        return p.returncode, out, err

    # Is this the right sudo password?
    def check_password(self, pw):
        """(ok, sudo's message). The only place a password is tested, so the shared lockout cannot be walked around:
        checks run one at a time, each is counted before the next may start, and none runs while locked (Locked)."""
        if any(c in pw for c in "\r\n\0"):          # sudo reads one line: the rest would reach the command
            return False, "bad characters in the password"
        with _guess_lock:
            left = lockout_left()
            if left:
                raise Locked(left)
            rc, _, err = self._sudo(["--", "/bin/true"], pw, timeout=20)
            note_password_result(rc == 0)
        return rc == 0, err.decode(errors="replace")

    # Run an approved request and return its output.
    def execute(self, req, pw):
        if req["action"] == "keyring":
            # nothing to run as root: the approval already checked and stored the password, and remember()
            # started the keyring unlock
            return {"exit_code": 0, "stdout": "", "stderr": ""}
        argv = (["--", REBOOT_HELPER] if req["action"] == "reboot-once"
                else ["--", "/bin/bash", "-c", req["cmd"]])
        seal = req["action"] == "reboot-once" and self.conf.get("seal_for_autologin", True)
        rc, out, err = self._sudo(argv, pw, cwd=req["cwd"], timeout=req["timeout"], pass_on=seal)
        return {"exit_code": rc,
                "stdout": out[-MAX_OUT:].decode(errors="replace"),
                "stderr": err[-MAX_OUT:].decode(errors="replace")}

    # ---- after a one-time auto-login ---------------------------------------------
    def autologin_watch(self, force=False):
        """In the first 10 minutes after boot, wait for the reset service's marker (a one-time auto-login was
        used). Then make sure the login keyring gets unlocked: with the password already held, unlock it now;
        without it (no TPM, nothing sealed, bypass off so the phone sent nothing), put a request on the phone,
        "[unlock the login keyring after the auto-login]", whose approval carries the password. If the keyring is
        already unlocked (the TPM path worked), do nothing."""
        if _TESTING and not os.environ.get("MCPGW_SUDO_TEST_AUTOLOGIN_MARKER"):
            return
        marker = os.environ.get("MCPGW_SUDO_TEST_AUTOLOGIN_MARKER") if _TESTING else AUTOLOGIN_USED
        try:
            up = float(open("/proc/uptime").read().split()[0])
        except Exception:
            up = 0.0
        if not _TESTING and up > 600 and not force:      # force: after a crash log-in (no reboot)
            return
        if force and CL is not None:
            # a marker may be left from an earlier auto-login in this boot: wait for the new session first
            for _ in range(90):
                ss = self._sessions()
                if ss and CL.owner_logged_in(ss, self._owner):
                    break
                time.sleep(2)
            else:
                return
            time.sleep(8)
        for _ in range(300):
            if os.path.exists(marker):
                break
            time.sleep(2)
        else:
            return
        time.sleep(1)
        if not _TESTING and (not _secrets_running() or keyring_locked() is not True):
            return
        with self.lock:
            held = bytearray(self._pw) if self.cached() else None
        if held is not None:
            if not _TESTING:
                unlock_keyring_if_locked(held)
            return
        log_event({"time": now(), "cmd": "[login keyring locked after the auto-login: asking the phone]",
                   "how": "keyring", "exit_code": None})
        self.submit("", HOME, 30, "keyring", "broker (auto-login keyring)")

    # ---- requests ------------------------------------------------------------
    def _auto(self, req):
        """How a request may run with no phone answer: "bypass", "chat" (a live grant for its tag), or None.
        Bypass covers reboot-once too (Harsh, 2026-12-24: "when bypass is on, no phone approval for
        reboot"); a chat grant never does. Caller holds self.lock."""
        self._bypass_check()
        if not self.cached():
            return None
        if req["action"] == "keyring":
            return "cached"
        if self.bypass:
            return "bypass"
        if req["action"] == "reboot-once":
            return None
        # only requests made after the approval: one already waiting was never shown as part of it
        g = self.live_grant(req["chat"]) if req.get("chat") else None
        if g and req.get("requested_at", 0) >= float(g.get("created", 0)):
            return "chat"
        return None

    # Take a new request: run it at once if something already allows it, else wait for a phone to answer.
    def submit(self, cmd, cwd, timeout, action, caller, chat=None, chat_label=None):
        if action == "run":
            if cmd.lstrip().startswith(RESERVED_STARTS):
                log_event({"time": now(), "cmd": "\\ " + visible(cmd), "how": "blocked", "exit_code": None,
                           "caller": caller, "chat": chat_label if chat else None})
                return {"error": "blocked: a command may not start like one of the broker's own requests "
                                 "(it would be drawn as a reboot, keyring or crash log-in request)"}
            hit = blocked_helper(cmd)
            if hit:
                log_event({"time": now(), "cmd": visible(cmd), "how": "blocked", "exit_code": None,
                           "caller": caller, "chat": chat_label if chat else None})
                return {"error": f"blocked: {hit} only runs through its own phone-approved action "
                                 "(reboot_and_log_in_once, or the crash log-in), never through sudo_run "
                                 "(docs/REBOOT.md \"The block\")"}
        req = {"id": uuid.uuid4().hex[:16], "cmd": cmd, "cwd": cwd, "action": action,
               "timeout": timeout, "caller": caller, "requested_at": now(),
               "expires_at": now() + (KEYRING_REQUEST_TTL if action == "keyring" else REQUEST_TTL), "answer": None,
               "chat": chat, "chat_label": chat_label if chat else None}
        with self.lock:
            auto = self._auto(req)
            if auto:
                how = auto
            else:
                self.pending[req["id"]] = req
                self.lock.notify_all()
                while req["answer"] is None and now() < req["expires_at"]:
                    if self._auto(req):
                        break                     # the phone re-sent the password, or approved this chat
                    self.lock.wait(timeout=1.0)
                self.pending.pop(req["id"], None)
                ans = req["answer"]
                if ans is None:
                    ans = self._auto(req)
                if ans is None:
                    how = "expired"
                elif ans == "deny":
                    how = "denied"
                else:
                    how = ans        # "phone" or "cached"
            label = req["chat_label"]
            if how in ("expired", "denied"):
                log_event({"time": now(), "cmd": self._shown(req), "how": how, "exit_code": None, "chat": label})
                return {"error": how}
            if not self.cached():
                return {"error": "no_password"}
            pw = bytearray(self._pw)          # copy, so the lock is not held while it runs
        try:
            result = self.execute(req, pw)
        finally:
            for i in range(len(pw)):
                pw[i] = 0
        log_event({"time": now(), "cmd": self._shown(req), "how": how,
                   "exit_code": result["exit_code"], "caller": caller, "chat": label})
        if how == "bypass":
            with self.lock:
                self._count_bypass_run(self._shown(req))
        result["approved_by"] = how
        return result

    @staticmethod
    def _shown(req):
        if req["action"] == "reboot-once":
            return "[reboot and log in once]"
        if req["action"] == "keyring":
            return "[unlock the login keyring after the auto-login]"
        if req["action"] == "crash-login":
            return "[log back in after a crash]"
        return visible(req["cmd"])

    # ---- Claude Code permission prompts (docs/PERMISSIONS.md) ----------------------------------------------------
    def permission_ask(self, ask, caller, alive=lambda: True):
        """A Claude Code PermissionRequest hook asks the owner's phone. Answers {"decision": "allow"|"deny"} only when
        a phone tapped Allow or Deny for this very request; otherwise {"decision": None, "error": ...} and the hook
        gives Claude Code no decision, so its own prompt shows. Never covered by bypass, a chat grant or a held
        password; runs nothing; needs no password. alive() is False once the hook hung up (the owner answered on the
        laptop, or Claude Code gave up): the request is then taken off the phone at once."""
        if not self.features()["claude_permissions"]:
            return {"decision": None, "error": "off: on the laptop run  mcp-gateway-sudo features claude_permissions on"}
        if not isinstance(ask, dict):
            return {"decision": None, "error": "bad_request"}
        tool, inp = ask.get("tool"), ask.get("input")
        if not isinstance(tool, str) or not tool.strip() or len(tool) > 200 or not isinstance(inp, dict):
            return {"decision": None, "error": "bad_request"}

        def s(key, cap=4096):
            v = ask.get(key)
            return visible(v)[:cap] if isinstance(v, str) and v.strip() else None
        fields = permission_fields(tool, inp)
        cwd, session = s("cwd"), s("session_id", 200)
        if sum(len(a) + len(b) for a, b in fields) + len(cwd or "") > PERMISSION_TEXT_MAX:
            return {"decision": None, "error": "too_long: answer it on the laptop"}
        try:
            wait = int(ask.get("wait", PERMISSION_TTL))
        except (TypeError, ValueError):
            wait = PERMISSION_TTL
        wait = min(max(wait, 10), PERMISSION_TTL_MAX)
        summary = permission_summary(tool, inp)
        perm = {"tool": visible(tool), "fields": [{"label": a, "text": b} for a, b in fields], "summary": summary,
                "session_id": session, "session_name": s("session_name", 200), "agent": s("agent", 200),
                "mode": s("mode", 40), "asked_by": caller}
        req = {"id": uuid.uuid4().hex[:16], "cmd": f"[Claude Code] {summary}", "cwd": cwd or "", "action": PERMISSION_KIND,
               "timeout": wait, "caller": caller, "requested_at": now(), "expires_at": now() + wait, "answer": None,
               "chat": None, "chat_label": None, "permission": perm,
               "session_key": str(ask.get("session_id") or ""), "call_key": permission_call_key(tool, inp)}
        with self.lock:
            if sum(1 for r in self.pending.values() if r["action"] == PERMISSION_KIND) >= PERMISSION_MAX_PENDING:
                return {"decision": None, "error": "busy: too many permission prompts are waiting"}
            self.pending[req["id"]] = req
            self.lock.notify_all()
            how, next_switch_look = "expired", now() + 2
            while now() < req["expires_at"]:
                if req["answer"] is not None:     # "off" when the switch was turned off meanwhile: no decision
                    how = {"allow": "allowed", "deny": "denied", "settled": "settled"}.get(
                        req["answer"], "withdrawn")
                    break
                self.lock.release()
                try:
                    up = alive()
                    if up and now() >= next_switch_look:     # the laptop CLI writes the switch straight to the file
                        up = self.features()["claude_permissions"]
                        next_switch_look = now() + 2
                finally:
                    self.lock.acquire()
                if req["answer"] is not None:
                    continue                      # answered while we looked: that answer counts
                if not up:
                    how = "withdrawn"
                    break
                self.lock.wait(timeout=0.5)
            self.pending.pop(req["id"], None)
            self.lock.notify_all()                # phones long-polling learn that it is gone
        log_event({"time": now(), "cmd": req["cmd"], "how": how, "exit_code": None, "caller": caller,
                   "session": session})
        if how == "allowed":
            return {"decision": "allow", "id": req["id"]}
        if how == "denied":
            return {"decision": "deny", "id": req["id"]}
        return {"decision": None, "error": how, "id": req["id"]}

    def permission_settled(self, session, tool=None, inp=None):
        """Claude Code moved on (the owner answered the prompt on the laptop, the turn ended or the session closed):
        take that session's waiting prompts off the phone. With tool and inp, only the prompt for that very call, so
        another prompt of the same session (calls run in parallel) stays. Their hooks get no decision. A program that
        sends this can only take prompts off the phone, never answer one."""
        if not isinstance(session, str) or not session:
            return {"ok": False, "error": "bad_request"}
        key = permission_call_key(tool, inp) if isinstance(tool, str) and isinstance(inp, dict) else None
        n = 0
        with self.lock:
            for r in self.pending.values():
                if (r["action"] == PERMISSION_KIND and r["answer"] is None and r["session_key"] == session
                        and (key is None or r["call_key"] == key)):
                    r["answer"] = "settled"
                    n += 1
            if n:
                self.lock.notify_all()
        return {"ok": True, "withdrawn": n}

    def phone_may_use_cache(self, phone):
        """A cached-password approval only from a phone paired when the password was supplied.
        phone=None (internal callers, tests of old API) keeps the old rule. Caller holds self.lock."""
        if phone is None:
            return True
        return any(hmac.compare_digest(phone, h) for h in self._pw_phones)

    # A phone approves or denies a pending request.
    def answer(self, rid, action, password, grant=True, phone=None):
        with self.lock:
            req = self.pending.get(rid)
            if req is not None and req["action"] == PERMISSION_KIND:
                return self._permission_answer(req, action, phone)
        checked = None
        if action == "approve" and password:
            checked, _ = self.check_password(password)     # outside the lock (takes ~1 s)
        with self.lock:
            self._bypass_check()
            req = self.pending.get(rid)
            # the first answer wins: a second phone is told the request is gone (apps know "expired")
            if req is None or now() >= req["expires_at"] or req["answer"] is not None:
                return {"ok": False, "error": "expired"}
            self._told.get(phone, set()).discard(rid)     # this phone already knows
            if req["action"] == "crash-login":
                # only a signed answer (POST /v1/crash-login/answer) can answer it, approve or deny
                return {"ok": False, "error": "needs_signed_answer"}
            if action == "deny":
                req["answer"] = "deny"
                self.lock.notify_all()
                return {"ok": True}
            if action != "approve":
                return {"ok": False, "error": "bad_action"}
            how = "cached"
            if password:
                if not checked:
                    # drop the held password only when it is the one just refused (it changed on the
                    # computer); another phone's typo or old saved password must not cancel it
                    if self._pw is not None and hmac.compare_digest(bytes(self._pw), password.encode()):
                        self.forget()
                    return {"ok": False, "error": "wrong_password"}
                self.remember(password)
                how = "phone"
            elif not self.cached() or not self.phone_may_use_cache(phone):
                return {"ok": False, "error": "password_needed"}
            req["answer"] = how
            out = {"ok": True}
            # No grant while bypass is on: such an answer is the app re-sending the password by itself (app
            # 0.3.1 does not send grant:false), and a grant would outlive bypass.
            if grant and not self.bypass and req.get("chat") and req["action"] != "reboot-once":
                g = self.add_grant(req["chat"], req["chat_label"])
                if g:
                    out["chat_grant"] = {"id": g["id"], "chat": g["label"], "expires": g["expires"]}
                    log_event({"time": now(), "cmd": f"[chat {g['label']} approved for "
                               f"{length_text(self.grant_minutes())}]", "how": how, "exit_code": None,
                               "chat": g["label"]})
                    # one step (you asked for both): Undo removes the trust; the command itself is in the past
                    out["undo"] = self._new_undo(phone, "trust", [self._step_trust(g)],
                                                 cannot_undo="The command already ran and can't be undone.")
            self.lock.notify_all()
            return out

    def _permission_answer(self, req, action, phone):
        """Allow or Deny for a Claude Code permission prompt: a tap, nothing else. No password is read or kept, no
        chat grant is made and bypass plays no part. The first answer wins. Caller holds self.lock."""
        if now() >= req["expires_at"] or req["answer"] is not None:
            return {"ok": False, "error": "expired"}
        if action not in ("approve", "deny"):
            return {"ok": False, "error": "bad_action"}
        self._told.get(phone, set()).discard(req["id"])
        req["answer"] = "allow" if action == "approve" else "deny"
        self.lock.notify_all()
        # Undo: an Allow lets Claude Code run the tool at once; that is in the past and can't be undone
        return {"ok": True, "cannot_undo": "Claude Code went ahead at once; this can't be undone."
                if action == "approve" else None}

    @staticmethod
    def _seen_by(r, kinds):
        """Whether a phone that understands these request kinds may see r. A Claude Code permission prompt goes only
        to an app that says it can show one (?kinds=claude-permission): an older app would draw it as a sudo request."""
        return r["action"] != PERMISSION_KIND or PERMISSION_KIND in kinds

    # The waiting requests as this phone should see them.
    def pending_view(self, phone=None, kinds=()):
        with self.lock:
            self._crash_bypass_check()
            c = self.cached() and self.phone_may_use_cache(phone)
            hours = 0 if self.bypass else self.grant_hours()
            minutes = 0 if self.bypass else self.grant_minutes()
            out = []
            for r in self.pending.values():
                if now() >= r["expires_at"] or r["answer"] is not None or not self._seen_by(r, kinds):
                    continue
                if r["action"] == PERMISSION_KIND:
                    # no password, no trust: needs_password False also keeps any app's bypass auto-answer away
                    out.append({"id": r["id"], "cmd": r["cmd"], "cwd": r["cwd"], "action": r["action"],
                                "requested_at": r["requested_at"], "expires_at": r["expires_at"],
                                "needs_password": False, "chat": None, "grant_hours": 0, "grant_minutes": 0,
                                "permission": r["permission"]})
                    continue
                v = {"id": r["id"], "cmd": self._shown(r), "cwd": r["cwd"], "action": r["action"],
                     "requested_at": r["requested_at"], "expires_at": r["expires_at"],
                     "needs_password": not c, "chat": r.get("chat_label"),
                     "grant_hours": hours if (r.get("chat") and r["action"] not in ("reboot-once", "crash-login"))
                     else 0}
                v["grant_minutes"] = minutes if v["grant_hours"] else 0
                if r["action"] == "crash-login":
                    f = self.features()
                    v.update(needs_password=True, nonce=r["nonce"], crash=r["crash"], laptop=device_name(),
                             camera=f["camera_peek"], mode=self.crash_mode(), asked_by=r.get("asked_by"),
                             fill_nonce=r.get("fill_nonce") if self.crash_bypass_on else None,
                             bypass_until=self.crash_bypass_until if self.crash_bypass_on else None)
                out.append(v)
            return out

    def wait_pending(self, wait, phone=None, kinds=()):
        """Long poll. Returns at once when something waits, and also when what this phone was last told
        about is gone (another phone answered it), so it can take its notification down. Only requests this
        phone may see count (kinds), so a hidden one never turns an older app's long poll into a busy loop."""
        end = now() + max(0, min(wait, 30))
        with self.lock:
            while now() < end:
                live = {r["id"] for r in self.pending.values()
                        if now() < r["expires_at"] and r["answer"] is None and self._seen_by(r, kinds)}
                if live or self._told.get(phone):
                    break
                self.lock.wait(timeout=min(1.0, max(0.05, end - now())))
            view = self.pending_view(phone, kinds)
            self._told[phone] = {r["id"] for r in view}
        return view

    # Everything the phone's screen for this computer shows.
    def info(self, phone=None):
        with self.lock:
            self._bypass_check()
            c = self.cached()
            arm = self.arms.get(phone)
            return {"device": device_name(), "version": VERSION,
                    "bypass": {"on": self.bypass, "ready": bool(self.bypass and c),
                               "confirm_after": arm[0] if arm else None,
                               "arm_expires": arm[1] if arm else None,
                               "until": self.bypass_until if self.bypass else None,
                               "since": self.bypass_since if self.bypass else None,
                               "by_end": bool(self.bypass and self.bypass_by_end),
                               "ran": self.bypass_ran if self.bypass else 0,
                               "recent": list(self.bypass_recent) if self.bypass else [],
                               "last": self.bypass_last},
                    "bypass_hours": self.shown_bypass_hours(),
                    "bypass_minutes": self.shown_bypass_minutes(),
                    "bypass_no_limit": True,          # this broker accepts bypass_hours "none"
                    # 0.1.5: any length in minutes, "until a time", undo/redo (the app shows Custom… only then)
                    "custom_lengths": True,
                    "limits": {"bypass_minutes": [MIN_BYPASS_MIN, MAX_BYPASS_MIN],
                               "chat_grant_minutes": [0, MAX_GRANT_MIN], "cache_minutes": [0, MAX_CACHE_MIN],
                               "bypass_end_seconds": [BYPASS_END_MIN, BYPASS_END_MAX]},
                    "undo": True,
                    # Claude Code permission prompts (docs/PERMISSIONS.md): shown to apps asking ?kinds=claude-permission
                    "claude_permissions": True,
                    "cache": {"minutes": int(self.conf.get("cache_minutes", 15)), "cached": c,
                              "expires_in": (-1 if self._pw_expires == float("inf") else
                                             int(max(0, self._pw_expires - now()))) if c else 0},
                    "reboot_once_installed": os.path.exists(REBOOT_HELPER),
                    "features": self.features(),
                    "crash_login": {"available": CL is not None, "mode": self.crash_mode(),
                                    "key": bool(self._crash_key(phone)), "bypass": self.crash_bypass_view()},
                    "chat_grants": {"hours": self.grant_hours(), "minutes": self.grant_minutes(),
                                    "active": len(self._live_grants())}}

    # ---- remote features, per laptop (docs/REBOOT.md "Turning features on and off") ----------------------------
    def features(self):
        """{name: on} from sudo-broker.json, read fresh each time (the local CLI writes the file)."""
        f = load_conf().get("features") or {}
        return {k: bool(f.get(k, d)) for k, (d, _) in FEATURES.items()}

    # Turn an optional feature on or off.
    def set_feature(self, name, on, how):
        if name not in FEATURES:
            return {"ok": False, "error": "unknown_feature"}
        with self.lock:
            conf = load_conf()
            conf.setdefault("features", {})[name] = bool(on)
            save_conf(conf)
            self.conf = conf
            if not on and name == "claude_permissions":
                for q in self.pending.values():
                    if q["action"] == PERMISSION_KIND and q["answer"] is None:
                        q["answer"] = "off"     # the hook gets no decision: Claude Code shows its own prompt
            if not on and name == "crash_login":
                for rid in [r for r, q in self.pending.items() if q["action"] == "crash-login"]:
                    self.pending.pop(rid, None)
                if self.crash_bypass_on:         # off means off: nothing is left that could log in without asking
                    self.crash_bypass_on = False
                    self._persist_crash_bypass()
                    log_event({"time": now(), "cmd": "[log back in without asking turned off: the crash log-in is "
                               "off]", "how": how, "exit_code": None})
                self.lock.notify_all()
        log_event({"time": now(), "cmd": f"[{FEATURES[name][1]} turned {'on' if on else 'off'}]", "how": how,
                   "exit_code": None})
        return {"ok": True, "features": self.features()}

    def backend_status(self, mode=None):
        """What the login backend says about this computer (support level), cached 5 min. Runs no root."""
        mode = mode or self.crash_mode()
        c = self._backend_cache.get(mode)
        if c and now() - c[0] < 300:
            return c[1]
        st = {"installed": False, "supported": False, "level": "experimental",
              "level_text": "Experimental / not tested", "reason": "the reboot helper is not installed here "
              "(mcp-gateway setup reboot)"}
        if os.path.exists(LOGIN_BACKEND):
            try:
                r = subprocess.run(["/usr/bin/python3", "-I", LOGIN_BACKEND, "status", "--mode", mode],
                                   capture_output=True, timeout=30, **as_owner())
                d = json.loads(r.stdout or b"{}")
                st = {k: d.get(k) for k in ("supported", "level", "level_text", "reason", "backend",
                                            "display_manager", "keyring", "tested_on", "armed", "tpm2", "built",
                                            "keyring_unlock", "keyring_level", "keyring_level_text", "session",
                                            "os", "platform")}
                st["installed"] = bool(d.get("installed"))
            except (OSError, ValueError, subprocess.TimeoutExpired):
                pass
        self._backend_cache[mode] = (now(), st)
        return st

    # ---- safe log-in after a crash (docs/plans/safe-login.md) --------------------------------------------------
    # How to get back in after a crash: log in again, or restart and log in once.
    def crash_mode(self):
        m = load_conf().get("crash_login_mode", "relogin")
        if m == "relogin" and not os.path.exists(RELOGIN_HELPER) and os.path.exists(REBOOT_HELPER):
            return "reboot"
        return m if m in ("relogin", "reboot") else "relogin"

    def _sessions(self):
        """The owner's view of loginctl: [{Name, Type, Class, State, Seat}]."""
        if _TESTING and os.environ.get("MCPGW_SUDO_TEST_SESSIONS"):
            with open(os.environ["MCPGW_SUDO_TEST_SESSIONS"]) as f:
                return json.load(f)
        out = []
        try:
            r = subprocess.run(["loginctl", "list-sessions", "--no-legend"], capture_output=True, timeout=20)
            for ln in r.stdout.decode(errors="replace").splitlines():
                sid = (ln.split() or [""])[0]
                if not sid:
                    continue
                p = subprocess.run(["loginctl", "show-session", sid, "-p", "Name", "-p", "Type", "-p", "Class",
                                    "-p", "State", "-p", "Seat"], capture_output=True, timeout=20)
                out.append(dict(x.split("=", 1) for x in p.stdout.decode(errors="replace").splitlines() if "=" in x))
        except (OSError, subprocess.TimeoutExpired):
            return None          # unknown: never ask on a guess
        return out

    def _user_journal(self):
        if _TESTING and os.environ.get("MCPGW_SUDO_TEST_JOURNAL"):
            with open(os.environ["MCPGW_SUDO_TEST_JOURNAL"]) as f:
                return CL.parse_journal_json(f.read())
        try:
            # root's own `--user` journal is not the owner's: there, pick the owner's entries by the trusted _UID field
            whose = [f"_UID={OWNER.pw_uid}"] if AS_ROOT else []
            r = subprocess.run(["journalctl"] + ([] if AS_ROOT else ["--user"]) +
                               ["-b", "-o", "json", "--no-pager", "-n", "5000",
                                "--output-fields=MESSAGE,SYSLOG_IDENTIFIER,__REALTIME_TIMESTAMP,_EXE"] + whose,
                               capture_output=True, timeout=30)
            return CL.parse_journal_json(r.stdout.decode(errors="replace"))
        except (OSError, subprocess.TimeoutExpired):
            return []

    def _prev_boot_clean_in_journal(self):
        if _TESTING:
            v = os.environ.get("MCPGW_SUDO_TEST_PREV_CLEAN")
            return None if v is None else v == "1"
        try:
            r = subprocess.run(["journalctl", "-b", "-1", "-n", "40", "-o", "cat", "--no-pager"],
                               capture_output=True, timeout=30)
            return CL.clean_end_in_journal(r.stdout.decode(errors="replace")) if r.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            return None

    def crash_start(self):
        """Record this boot in the ledger (at serve start) and decide whether the previous one ended uncleanly."""
        if CL is None:
            return
        self._ledger = CL.Ledger(BOOTS)
        self._boot_id = boot_id()
        prev = self._ledger.start(self._boot_id, t=boot_time())
        unclean = prev is not None and not prev.get("clean_stop")
        if unclean and self._prev_boot_clean_in_journal() is True:
            unclean = False             # the journal shows a normal shutdown (the broker was just not stopped)
        self._prev_unclean = unclean

    # Note a clean stop, so the next start is not counted as a crash.
    def crash_stop(self):
        if self._ledger is not None:
            self._ledger.stop(self._boot_id)

    def _incident(self):
        """The newest reason to ask, or None: a shell/session crash in this boot, else an unclean previous boot."""
        t = now()
        bt = boot_time()
        crash = CL.find_session_crash(self._user_journal(), since=max(bt, t - CRASH_MAX_AGE),
                                      unit_ok=None if _TESTING else CL.installed_unit)
        if crash:
            return {"id": f"{self._boot_id[:8]}:s:{int(crash['at'])}", "kind": "session", "at": crash["at"],
                    "text": crash["text"]}
        if self._prev_unclean and t - bt < CRASH_MAX_AGE:
            return {"id": f"{self._boot_id[:8]}:b", "kind": "boot", "at": bt,
                    "text": "The laptop restarted without shutting down (a crash, a freeze or a power cut) "
                            f"at about {time.strftime('%H:%M', time.localtime(bt))}"}
        return None

    def crash_tick(self):
        """One look (the crash watch calls this every CRASH_POLL s): ask the phone when the feature is on, nobody is
        logged in, something crashed, and that was not asked about yet. Only this can create a crash request."""
        if CL is None or self._ledger is None:
            return None
        t = now()
        with self.lock:
            for rid, r in list(self.pending.items()):
                if r["action"] == "crash-login" and t >= r["expires_at"]:
                    self.pending.pop(rid, None)
                    log_event({"time": t, "cmd": "[log back in after a crash]", "how": "expired", "exit_code": None})
        sessions = self._sessions()
        if sessions is None:
            return None
        user = self._owner
        if CL.owner_logged_in(sessions, user):
            self._at_login_since = None
            inc = self._incident()
            if inc and not self._ledger.closed(inc["id"]) and t - inc["at"] >= CRASH_CLOSE_GRACE:
                self._ledger.close(inc["id"])         # he is back: never ask, never log in for this one again
            self._prev_unclean = False
            with self.lock:
                gone = [rid for rid, r in self.pending.items() if r["action"] == "crash-login"]
                for rid in gone:
                    self.pending.pop(rid, None)
                if gone:
                    log_event({"time": t, "cmd": "[log back in after a crash]", "how": "withdrawn",
                               "exit_code": None})
                    self.lock.notify_all()
            return None
        if self._at_login_since is None:
            self._at_login_since = t
        if not self.features()["crash_login"] or t - self._at_login_since < CRASH_SETTLE:
            return None
        inc = self._incident()
        if not inc or self._ledger.handled(inc["id"]):
            return None
        with self.lock:
            if any(r["action"] == "crash-login" for r in self.pending.values()):
                return None
            asks, last = self._crash_asks.get(inc["id"], (0, 0.0))
            if asks >= CRASH_ASKS:
                self._ledger.mark(inc["id"])
                return None
            if asks and t - last < CRASH_TTL + CRASH_ASK_GAP:
                return None
            rid = self._new_crash_request(inc, t)["id"]
            self._crash_asks[inc["id"]] = (asks + 1, t)
        log_event({"time": t, "cmd": f"[log back in after a crash: asking the phone] {inc['text']}",
                   "how": "crash-watch", "exit_code": None})
        return rid

    def _new_crash_request(self, inc, t, asked_by=None):
        """A crash log-in request for a detected incident (callers hold the lock). Only the crash watch and an agent's
        ask for an incident the watch detects make one; neither ever logs in by itself."""
        rid = uuid.uuid4().hex[:16]
        req = {"id": rid, "cmd": "", "cwd": HOME, "action": "crash-login", "timeout": 120,
               "caller": "broker (crash watch)", "requested_at": t, "expires_at": t + CRASH_TTL,
               "answer": None, "chat": None, "chat_label": None, "nonce": secrets.token_hex(32),
               "crash": {"kind": inc["kind"], "at": inc["at"], "text": inc["text"]}, "incident": inc["id"],
               "asked_by": asked_by, "fill_nonce": None, "result": None}
        self.pending[rid] = req
        self.lock.notify_all()
        return req

    # Background loop that looks for a crashed desktop.
    def crash_watch(self):
        while True:
            try:
                self.crash_tick()
            except Exception as e:            # never let the watch die
                print(f"mcpgw-sudo: crash watch: {e}", file=sys.stderr, flush=True)
            time.sleep(CRASH_POLL)

    def _crash_key(self, phone):
        k = (load_conf().get("crash_keys") or {}).get(phone or "")
        return k if isinstance(k, dict) and k.get("spki") else None

    def crash_set_key(self, phone, spki_b64, password):
        """Register (or rotate) this phone's signing key. Needs the token (the caller) and the typed password."""
        if CL is None:
            return {"ok": False, "error": "crash_login_unavailable"}
        try:
            spki = base64.b64decode(spki_b64 or "", validate=True)
            CL.parse_spki(spki)
        except (ValueError, TypeError):
            return {"ok": False, "error": "bad_key"}
        if not password:
            return {"ok": False, "error": "password_needed"}
        ok, _ = self.check_password(password)
        if not ok:
            return {"ok": False, "error": "wrong_password"}
        kid = CL.key_id(spki)
        with self.lock:
            conf = load_conf()
            name = next((p.get("name") for p in conf.get("phones", []) if p.get("token_sha256") == phone), "phone")
            conf.setdefault("crash_keys", {})[phone] = {"spki": base64.b64encode(spki).decode(), "key_id": kid,
                                                        "set_at": now(), "phone": name}
            save_conf(conf)
            self.conf = conf
        log_event({"time": now(), "cmd": f"[crash log-in key set for {name}: {kid}]", "how": "phone",
                   "exit_code": None})
        return {"ok": True, "key_id": kid}

    # The crash log-in state as this phone should see it.
    def crash_view(self, phone):
        f = self.features()
        k = self._crash_key(phone)
        with self.lock:
            bp = self.crash_bypass_view()
        return {"on": f["crash_login"], "camera": f["camera_peek"], "mode": self.crash_mode(),
                "key_id": k["key_id"] if k else None, "laptop": device_name(),
                "backend": self.backend_status(), "bypass": bp}

    def crash_answer(self, phone, rid, decision, password, sig_b64, kid):
        """The phone's signed answer to a crash log-in request (docs/plans/safe-login.md 3.5)."""
        if CL is None:
            return {"ok": False, "error": "crash_login_unavailable"}
        if not self.features()["crash_login"]:
            return {"ok": False, "error": "feature_off"}
        left = lockout_left()
        if left:
            return {"ok": False, "error": "locked", "retry_after": left}
        if decision not in ("approve", "deny"):
            return {"ok": False, "error": "bad_decision"}
        with self.lock:
            req = self.pending.get(rid)
            if req is None or req["action"] != "crash-login":
                return {"ok": False, "error": "not_found"}
            if now() >= req["expires_at"]:
                return {"ok": False, "error": "expired"}
            if req["nonce"] in self._used_nonces:
                return {"ok": False, "error": "already_answered"}
            key = self._crash_key(phone)
            if not key:
                return {"ok": False, "error": "no_key"}
            try:
                sig = base64.b64decode(sig_b64 or "", validate=True)
                spki = base64.b64decode(key["spki"])
            except (ValueError, TypeError):
                sig, spki = b"", b""
            text = CL.signed_text(device_name(), rid, req["nonce"], decision, req["expires_at"])
            if kid != key["key_id"] or not CL.verify(spki, text, sig):
                note_password_result(False)       # a forged answer counts like a wrong password
                log_event({"time": now(), "cmd": "[log back in after a crash]", "how": "bad-signature",
                           "exit_code": None})
                return {"ok": False, "error": "bad_signature"}
            if decision == "deny":
                self._used_nonces.add(req["nonce"])
                self.pending.pop(rid, None)
                self._ledger.mark(req["incident"])
                self._crash_denied.add(req["incident"])
                req["result"] = {"error": "denied"}
                self.lock.notify_all()
                log_event({"time": now(), "cmd": "[log back in after a crash]", "how": "denied", "exit_code": None})
                return {"ok": True}
            if not password:
                return {"ok": False, "error": "password_needed"}
        ok, _ = self.check_password(password)         # outside the lock (about 1 s)
        if not ok:
            return {"ok": False, "error": "wrong_password"}
        with self.lock:
            req = self.pending.get(rid)
            if req is None or req["nonce"] in self._used_nonces:
                return {"ok": False, "error": "already_answered"}
            if now() >= req["expires_at"]:
                return {"ok": False, "error": "expired"}
            self._used_nonces.add(req["nonce"])
            self.pending.pop(rid, None)
            self._ledger.mark(req["incident"])
            self.lock.notify_all()
            self.remember(password)
        return self._crash_relogin(req, bytearray(password.encode()), "phone-signed")

    def _crash_relogin(self, req, pw, how):
        """Run the log-in helper for a crash request that was just taken out of `pending` (its nonce burned), with pw
        (a bytearray, wiped here). Checks once more that nobody is logged in; closes the incident when the helper
        works; hands the result to an agent waiting on this request."""
        try:
            sessions = self._sessions()
            if sessions and CL.owner_logged_in(sessions, self._owner):
                log_event({"time": now(), "cmd": "[log back in after a crash]", "how": "already-logged-in",
                           "exit_code": None})
                out = {"ok": False, "error": "already_logged_in"}
            else:
                mode = self.crash_mode()
                helper = RELOGIN_HELPER if mode == "relogin" else REBOOT_HELPER
                if not os.path.exists(helper):
                    out = {"ok": False, "error": "helper_not_installed"}
                else:
                    rc, _, err = self._sudo(["--", helper], pw, timeout=180, pass_on=True)
                    who = f" for {req['asked_by']}" if req.get("asked_by") and how != "phone-signed" else ""
                    log_event({"time": now(), "cmd": f"[log back in after a crash ({mode}){who}]", "how": how,
                               "exit_code": rc, "chat": req.get("asked_by") if how != "phone-signed" else None})
                    if rc == 0:
                        self._ledger.close(req["incident"])
                        if mode == "relogin":
                            threading.Thread(target=self.autologin_watch, kwargs={"force": True}, daemon=True).start()
                    out = {"ok": rc == 0, "exit_code": rc, "mode": mode,
                           "message": err[-1000:].decode(errors="replace").strip()}
        finally:
            for i in range(len(pw)):
                pw[i] = 0
        with self.lock:
            req["result"] = dict(out, how=how)
            self.lock.notify_all()
        return out

    def crash_camera(self, rid):
        """One JPEG from the webcam, only for a pending crash request and only with camera peek on. Nothing is
        written anywhere: the picture goes from the grabber's pipe to the reply."""
        if not self.features()["camera_peek"]:
            return None, "camera_off"
        with self.lock:
            req = self.pending.get(rid)
            if req is None or req["action"] != "crash-login" or now() >= req["expires_at"]:
                return None, "not_found"
            first = not req.get("camera_seen")
            req["camera_seen"] = True
        if first:
            log_event({"time": now(), "cmd": "[camera peek for the crash log-in]", "how": "phone", "exit_code": None})
        dev = str(load_conf().get("camera_device") or "/dev/video0")
        cmd = (os.environ["MCPGW_SUDO_TEST_CAMERA_CMD"].split() if _TESTING and
               os.environ.get("MCPGW_SUDO_TEST_CAMERA_CMD") else
               ["ffmpeg", "-hide_banner", "-loglevel", "error", "-f", "v4l2", "-i", dev, "-frames:v", "1",
                "-q:v", "6", "-f", "image2pipe", "-vcodec", "mjpeg", "-"])
        if not self._camera_lock.acquire(timeout=10):
            return None, "camera_busy"
        try:
            r = subprocess.run(cmd, capture_output=True, timeout=12, **as_owner())
        except (OSError, subprocess.TimeoutExpired):
            return None, "camera_failed"
        finally:
            self._camera_lock.release()
        if r.returncode != 0 or not r.stdout.startswith(b"\xff\xd8"):
            return None, "camera_failed"
        return r.stdout, None

    # ---- "Log back in without asking" (0.1.6, docs/plans/safe-login.md 3.8) --------------------------------------
    # Harsh, 26 Dec 13:49 IST: a timer like the others, the last choice (No limit) marked dangerous. While it runs, a
    # crash log-in that an AI agent asks for through the gateway goes through without his tap. It never logs in just
    # because something crashed: with no agent asking, the phone still waits for his Log back in. Callers of the
    # _crash_bypass_* helpers hold self.lock.
    def crash_bypass_minutes(self):
        """The length setting in whole minutes, or None for no limit."""
        v = self.conf.get("crash_bypass_minutes")
        if v == NO_LIMIT:
            return None
        if is_int(v):
            return max(MIN_BYPASS_MIN, min(v, MAX_BYPASS_MIN))
        return CRASH_BYPASS_DEFAULT_MIN

    def _crash_bypass_seconds(self, minutes):
        if minutes is None:
            return None
        t = os.environ.get("MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS") if _TESTING else None
        return float(t) if t else 60.0 * minutes

    def _persist_crash_bypass(self):
        if not self.crash_bypass_on:
            self.crash_bypass_since = self.crash_bypass_until = None
        conf = load_conf()
        conf["crash_bypass_on"] = bool(self.crash_bypass_on)
        conf["crash_bypass_since"], conf["crash_bypass_until"] = self.crash_bypass_since, self.crash_bypass_until
        save_conf(conf); self.conf = conf

    def _crash_bypass_check(self):
        """Turn it off once its time is up, or when the laptop's own CLI turned it off in the state file
        (`mcp-gateway-sudo crash-login without-asking off`). Returns True when it just turned off."""
        if not self.crash_bypass_on:
            return False
        local_off = not load_conf().get("crash_bypass_on", False)
        if not local_off and (self.crash_bypass_until is None or now() < self.crash_bypass_until):
            return False
        self.crash_bypass_on = False
        self._persist_crash_bypass()
        for r in self.pending.values():
            if r["action"] == "crash-login":
                r["fill_nonce"] = None            # an ask still waiting for the phone's fill is not filled any more
        if not local_off:
            log_event({"time": now(), "cmd": CRASH_BYPASS_TIMEOUT_CMD, "how": "timer", "exit_code": None})
        self.lock.notify_all()
        return True

    def crash_bypass_view(self):
        """The timer as /v1/info and /v1/crash-login give it. Caller holds the lock."""
        self._crash_bypass_check()
        m = self.crash_bypass_minutes()
        on = self.crash_bypass_on
        return {"on": on, "since": self.crash_bypass_since if on else None,
                "until": self.crash_bypass_until if on else None,
                "minutes": NO_LIMIT if m is None else m,
                "limits": [MIN_BYPASS_MIN, MAX_BYPASS_MIN]}

    def _crash_bypass_state(self):
        return {"on": self.crash_bypass_on, "since": self.crash_bypass_since, "until": self.crash_bypass_until,
                "minutes": self.conf.get("crash_bypass_minutes")}

    def _crash_bypass_put(self, st):
        self.crash_bypass_on, self.crash_bypass_since, self.crash_bypass_until = st["on"], st["since"], st["until"]
        conf = load_conf()
        if st["minutes"] is None:
            conf.pop("crash_bypass_minutes", None)
        else:
            conf["crash_bypass_minutes"] = st["minutes"]
        save_conf(conf); self.conf = conf
        self._persist_crash_bypass()
        self.lock.notify_all()

    def _crash_bypass_text(self, st):
        if not st["on"]:
            return "off"
        return "with no limit" if st["until"] is None else f"until {clock_text(st['until'])}"

    def _step_crash_bypass(self, before, after, text):
        """One step of the user's own change to the timer (rule 15). Undo puts the state from before back; a period
        whose end has passed meanwhile is not put back (that time is gone) and says so. Redo mirrors it."""
        def put(st, what):
            if st["on"] and st["until"] is not None and now() >= st["until"]:
                return False, "undo_past", (f"It would have ended at {clock_text(st['until'])}: can't be "
                                            f"{'undone' if what == 'undo' else 'redone'}.")
            if st["on"] and not self.features()["crash_login"]:
                return False, "feature_off", "Log back in after a crash is turned off on this laptop."
            self._crash_bypass_put(st)
            log_event({"time": now(), "cmd": f"[log back in without asking: {self._crash_bypass_text(st)}]",
                       "how": "phone", "exit_code": None})
            return True, None, ("Asks you again before an agent logs in." if not st["on"] else
                                "An agent can log in without asking " + self._crash_bypass_text(st) + ".")

        return {"by": "you", "text": text, "undo": lambda: put(before, "undo"), "redo": lambda: put(after, "redo")}

    def crash_bypass_action(self, action, minutes=None, password="", phone=None):
        """POST /v1/crash-login/bypass. action "on" (minutes: 5..10080 or "none"; null = the length setting) or
        "off". Turning it on, or giving the running period more time, needs the typed (or filled) password, checked
        with sudo and counted in the lockout; a shorter time and off never do. The length setting is kept like
        bypass_minutes. Every change returns an Undo token (one step: the user's own action)."""
        if CL is None:
            return {"ok": False, "error": "crash_login_unavailable"}
        if action not in ("on", "off"):
            return {"ok": False, "error": "bad_action"}
        if action == "on":
            if minutes is not None and minutes != NO_LIMIT and (not is_int(minutes) or
                                                                not MIN_BYPASS_MIN <= minutes <= MAX_BYPASS_MIN):
                return {"ok": False, "error": f"minutes must be {MIN_BYPASS_MIN}..{MAX_BYPASS_MIN} or \"{NO_LIMIT}\""}
            if not self.features()["crash_login"]:
                return {"ok": False, "error": "feature_off"}
        with self.lock:
            self._crash_bypass_check()
            t = now()
            before = self._crash_bypass_state()
            if action == "off":
                if not self.crash_bypass_on:
                    return {"ok": True}           # already off: nothing done, nothing to undo
                self.crash_bypass_on = False
                for r in self.pending.values():
                    if r["action"] == "crash-login":
                        r["fill_nonce"] = None
                self._persist_crash_bypass()
                self.lock.notify_all()
                after = self._crash_bypass_state()
                log_event({"time": t, "cmd": "[log back in without asking turned off]", "how": "phone",
                           "exit_code": None})
                return {"ok": True, "undo": self._new_undo(phone, "crash_bypass", [self._step_crash_bypass(
                    before, after, "Turned off log back in without asking")])}
            m = self.crash_bypass_minutes() if minutes is None else (None if minutes == NO_LIMIT else minutes)
            secs = self._crash_bypass_seconds(m)
            end = None if secs is None else t + secs
            # less time for the running period: applied at once, no password, counted from when it was turned on
            shorter = (self.crash_bypass_on and end is not None and self.crash_bypass_since is not None and
                       (self.crash_bypass_until is None or self.crash_bypass_since + secs < self.crash_bypass_until))
        if shorter:
            with self.lock:
                if not self.crash_bypass_on:
                    return {"ok": False, "error": "changed"}
                self.crash_bypass_until = max(now(), self.crash_bypass_since + secs)
                if minutes is not None:
                    conf = load_conf(); conf["crash_bypass_minutes"] = minutes; save_conf(conf); self.conf = conf
                self._persist_crash_bypass()
                self.lock.notify_all()
                after = self._crash_bypass_state()
                log_event({"time": now(), "cmd": f"[log back in without asking: until "
                           f"{clock_text(self.crash_bypass_until)}]", "how": "phone", "exit_code": None})
                return {"ok": True, "until": self.crash_bypass_until, "undo": self._new_undo(
                    phone, "crash_bypass", [self._step_crash_bypass(before, after, "Shortened log back in without "
                                                                                   "asking")])}
        if not password:
            return {"ok": False, "error": "password_needed"}
        left = lockout_left()
        if left:
            return {"ok": False, "error": "locked", "retry_after": left}
        ok, _ = self.check_password(password)           # outside the lock
        if not ok:
            return {"ok": False, "error": "wrong_password"}
        with self.lock:
            t = now()
            before = self._crash_bypass_state()
            secs = self._crash_bypass_seconds(m)
            self.crash_bypass_on, self.crash_bypass_since = True, t
            self.crash_bypass_until = None if secs is None else t + secs
            if minutes is not None:
                conf = load_conf(); conf["crash_bypass_minutes"] = minutes; save_conf(conf); self.conf = conf
            self._persist_crash_bypass()
            self.lock.notify_all()
            after = self._crash_bypass_state()
            text = self._crash_bypass_text(after)
            log_event({"time": t, "cmd": f"[log back in without asking turned on {text}]", "how": "phone",
                       "exit_code": None})
            return {"ok": True, "until": self.crash_bypass_until, "undo": self._new_undo(
                phone, "crash_bypass", [self._step_crash_bypass(before, after, "Turned on log back in without "
                                                                               "asking")])}

    def crash_agent_ask(self, caller, chat=None, chat_label=None, wait=None):
        """An AI agent asks, through the gateway's sudo backend (the local socket), to log the laptop back in after a
        crash. Nothing happens unless the laptop is at the login screen after a crash the broker detected itself.
        Timer off (or he said Not now to this crash, or the ask did not come through the gateway with a chat tag):
        the phone is asked (a request appears, as from the crash watch) and the agent is told it needs his tap.
        Timer on: the broker's held password logs in at once; without one, the request is marked for the phone to
        fill from its saved copy with no fingerprint, and the ask waits up to CRASH_AGENT_WAIT s for that."""
        if CL is None or self._ledger is None:
            return {"error": "crash_login_unavailable"}
        if not self.features()["crash_login"]:
            return {"error": "log back in after a crash is turned off on this laptop "
                             "(at the laptop: mcp-gateway-sudo features crash_login on)"}
        sessions = self._sessions()
        if sessions is None:
            return {"error": "cannot tell who is logged in (loginctl failed): nothing done"}
        if CL.owner_logged_in(sessions, self._owner):
            return {"error": "already_logged_in: someone is logged in to the desktop, nothing done"}
        inc = self._incident()
        if not inc or self._ledger.closed(inc["id"]):
            return {"error": "no_crash: the laptop did not detect a crash it is waiting on, so it does not log in "
                             "(a plain log-out never counts)"}
        who = (chat_label or "an AI agent") if chat else None
        held = None
        with self.lock:
            self._crash_bypass_check()
            auto = bool(self.crash_bypass_on and chat and inc["id"] not in self._crash_denied)
            t = now()
            req = next((r for r in self.pending.values() if r["action"] == "crash-login" and t < r["expires_at"]),
                       None)
            if auto and self.cached():
                held = bytearray(self._pw)
                if req is None:
                    req = self._new_crash_request(inc, t, asked_by=who)
                req["asked_by"] = who
                self._used_nonces.add(req["nonce"])
                self.pending.pop(req["id"], None)
                self._ledger.mark(inc["id"])
                self.lock.notify_all()
            else:
                label = who or "a program on this laptop (not through the gateway)"
                if req is None:
                    req = self._new_crash_request(inc, t, asked_by=label)
                else:
                    req["asked_by"] = label
                if auto:
                    req["fill_nonce"] = secrets.token_hex(32)     # fresh for each ask: an old fill never fits
                self.lock.notify_all()
        if held is not None:
            r = self._crash_relogin(req, held, "agent-bypass")
            return dict(r, approved_by="log back in without asking (the password the laptop held)")
        if not auto:
            log_event({"time": now(), "cmd": "[log back in after a crash: asked for, waiting for your tap]",
                       "how": "agent", "exit_code": None, "chat": chat_label if chat else None})
            return {"error": "needs_tap: the owner's phone is asked; it logs in only after they tap Log back in "
                             "(Log back in without asking is off" + (", or they said Not now to this crash"
                                                                       if inc["id"] in self._crash_denied else "")
                             + "). Ask the owner to tap it.", "request": req["id"], "expires_at": req["expires_at"]}
        log_event({"time": now(), "cmd": "[log back in after a crash: asked for, the phone fills the password]",
                   "how": "agent", "exit_code": None, "chat": chat_label})
        end = now() + (CRASH_AGENT_WAIT if wait is None else wait)
        with self.lock:
            while req.get("result") is None and now() < end:
                self.lock.wait(timeout=min(1.0, max(0.05, end - now())))
            res = req.get("result")
        if res is None:
            return {"error": "phone_did_not_answer: the laptop has no password in memory and the owner's phone did "
                             "not fill it in time (it must be online and unlocked). The request stays on the phone.",
                    "request": req["id"], "expires_at": req["expires_at"]}
        if res.get("error") and not res.get("exit_code"):
            return {"error": res["error"]}
        return dict(res, approved_by="log back in without asking (the phone filled the saved password)"
                    if res.get("how") == "phone-fill" else "the owner (fingerprint on the phone)")

    def crash_fill(self, phone, rid, fill_nonce, password):
        """POST /v1/crash-login/fill: the phone's saved password for a crash request an agent asked for while the
        timer runs, sent with no fingerprint. Needs: a paired phone's token (checked before this), this phone set up
        for the crash log-in (a key), the timer on, the request's current fill nonce (single use, new for each ask),
        and the right password (sudo, lockout). Without an agent's ask there is no fill nonce, so it never fills."""
        if CL is None:
            return {"ok": False, "error": "crash_login_unavailable"}
        if not self.features()["crash_login"]:
            return {"ok": False, "error": "feature_off"}
        left = lockout_left()
        if left:
            return {"ok": False, "error": "locked", "retry_after": left}

        def look():
            self._crash_bypass_check()
            if not self.crash_bypass_on:
                return None, "timer_off"
            req = self.pending.get(rid)
            if req is None or req["action"] != "crash-login":
                return None, "not_found"
            if now() >= req["expires_at"]:
                return None, "expired"
            if req["nonce"] in self._used_nonces:
                return None, "already_answered"
            fn = req.get("fill_nonce")
            if not fn:
                return None, "not_asked"
            if not isinstance(fill_nonce, str) or not hmac.compare_digest(fill_nonce.encode(), fn.encode()):
                return None, "bad_fill"
            if not self._crash_key(phone):
                return None, "no_key"
            return req, None
        with self.lock:
            req, err = look()
            if err == "bad_fill":
                note_password_result(False)        # a guessed or replayed fill counts like a wrong password
                log_event({"time": now(), "cmd": "[log back in after a crash]", "how": "bad-fill", "exit_code": None})
            if err:
                return {"ok": False, "error": err}
        if not password:
            return {"ok": False, "error": "password_needed"}
        ok, _ = self.check_password(password)         # outside the lock (about 1 s)
        if not ok:
            return {"ok": False, "error": "wrong_password"}
        with self.lock:
            req, err = look()
            if err:
                return {"ok": False, "error": "already_answered" if err in ("not_found", "bad_fill") else err}
            self._used_nonces.add(req["nonce"])
            self.pending.pop(rid, None)
            self._ledger.mark(req["incident"])
            self.lock.notify_all()
        return self._crash_relogin(req, bytearray(password.encode()), "phone-fill")

    def _persist_bypass(self, on):
        if not on:
            self.bypass_until = self.bypass_since = None
            self.bypass_by_end = False
        conf = load_conf(); conf["bypass_on"] = bool(on)
        conf["bypass_until"], conf["bypass_since"] = self.bypass_until, self.bypass_since
        conf["bypass_by_end"] = bool(on and self.bypass_by_end)
        save_conf(conf); self.conf = conf

    def resupply(self, password):
        """After a restart with bypass on, the phone sends the password back (POST /v1/resupply)."""
        ok, _ = self.check_password(password)
        if not ok:
            return {"ok": False, "error": "wrong_password"}
        with self.lock:
            self._bypass_check()
            self.remember(password)
            if self.bypass:
                self._pw_expires = float("inf")
            self.lock.notify_all()
        log_event({"time": now(), "cmd": "[password re-sent by the phone]", "how": "phone", "exit_code": None})
        return {"ok": True}

    @staticmethod
    def bad_bypass_end(end, t):
        """The error text for a `bypass_end` ("until a time") that is not 5 min to 24 h from t, else None."""
        if not is_num(end) or not (t + BYPASS_END_MIN <= end <= t + BYPASS_END_MAX):
            return "bypass_end must be 5 min to 24 h from now"
        return None

    # Turn bypass (run without asking) on, confirm it with the password, or turn it off.
    def bypass_action(self, action, password="", phone=None, end=None):
        # Harsh's rule (2026-12-23): bypass is never on without a working password. `confirm` must carry the
        # sudo password; it is checked with sudo and kept in memory for as long as bypass stays on.
        # end (0.1.5, confirm only): turn on "until a time" (epoch s) instead of for the length setting; the
        # length setting itself is not changed.
        ok_pw = None
        if action == "confirm":
            if end is not None:
                err = self.bad_bypass_end(end, now())
                if err:
                    return {"ok": False, "error": err}
            with self.lock:
                arm = self.arms.get(phone)
                armed = bool(arm) and arm[0] <= now() <= arm[1]
            if not armed:
                return {"ok": False, "error": "not_armed_or_too_early"}
            if not password:
                return {"ok": False, "error": "password_needed"}
            ok_pw, _ = self.check_password(password)       # outside the lock
        with self.lock:
            t = now()
            if action == "arm":
                arm = self.arms[phone] = (t + ARM_DELAY, t + ARM_WINDOW)
                return {"confirm_after": arm[0], "arm_expires": arm[1]}
            if action == "confirm":
                arm = self.arms.get(phone)
                if not arm or t < arm[0] or t > arm[1]:
                    return {"ok": False, "error": "not_armed_or_too_early"}
                if not ok_pw:
                    return {"ok": False, "error": "wrong_password"}
                if end is not None and end <= t:
                    return {"ok": False, "error": "bypass_end must be 5 min to 24 h from now"}
                self.remember(password)
                self._pw_expires = float("inf")            # held while bypass is on
                self.arms.pop(phone, None)
                self.bypass = True
                # every turn-on starts a new period (also when it was already on), with a fresh count
                self.bypass_ran, self.bypass_recent = 0, []
                if end is not None:
                    self.bypass_since, self.bypass_until, self.bypass_by_end = t, float(end), True
                    length = f"until {clock_text(end)}"
                else:
                    secs = self.bypass_seconds()
                    self.bypass_since, self.bypass_until = t, None if secs is None else t + secs
                    self.bypass_by_end = False
                    length = "with no limit" if secs is None else f"for {self._hours_text()}"
                self._persist_bypass(True)
                self.lock.notify_all()                     # wakes the timer for the new end
                log_event({"time": t, "cmd": f"[bypass turned on {length}]", "how": "phone", "exit_code": None})
                return {"ok": True, "until": self.bypass_until}
            if action == "off":
                self.arms.clear()
                if not self.bypass:
                    return {"ok": True}                    # already off: nothing done, nothing to undo
                prev = {"since": self.bypass_since, "until": self.bypass_until, "by_end": self.bypass_by_end,
                        "ran": self.bypass_ran, "recent": list(self.bypass_recent)}
                held_before = self._pw is not None and self._pw_expires == float("inf")
                self._end_period()
                self.bypass = False
                self._persist_bypass(False)
                self._back_to_window()
                # the broker's own follow-up: a held password dropped back to its normal window
                follow_up = held_before and self._pw is not None and self._pw_expires != float("inf")
                self.lock.notify_all()
                log_event({"time": t, "cmd": "[bypass turned off]", "how": "phone", "exit_code": None})
                steps = ([self._step_window()] if follow_up else []) + [self._step_bypass_off(prev, not follow_up)]
                return {"ok": True, "undo": self._new_undo(phone, "bypass_off", steps)}
            return {"ok": False, "error": "bad_action"}

    # ---- undo / redo (rule 15: undo follows who did what; docs/SUDO.md "Undo") ------------------------------
    # One token per action, for the phone that did it, kept in memory only for UNDO_TTL seconds (each undo or
    # redo renews it). Its steps are in undo order: an automatic follow-up of the broker comes first, the user's
    # own action last; redo goes back the other way. Time that has passed is never put back. Callers hold the lock.
    def _new_undo(self, phone, kind, steps, cannot_undo=None):
        t = now()
        self.undos = {k: v for k, v in self.undos.items() if v["expires"] > t}
        tok = secrets.token_hex(16)
        self.undos[tok] = {"phone": phone, "kind": kind, "steps": steps, "undone": 0, "expires": t + UNDO_TTL,
                           "cannot_undo": cannot_undo}
        out = {"token": tok, "expires": t + UNDO_TTL,
               "steps": [{"step": i + 1, "by": s["by"], "text": s["text"]} for i, s in enumerate(steps)]}
        if cannot_undo:
            out["cannot_undo"] = cannot_undo
        return out

    def undo_redo(self, token, step, phone, redo=False):
        """POST /v1/undo (redo=False) or /v1/redo: one step of an action made by this phone."""
        with self.lock:
            self._bypass_check()
            t = now()
            rec = self.undos.get(token) if isinstance(token, str) else None
            if rec is None or rec["phone"] != phone:
                return {"ok": False, "error": "undo_unknown"}
            if rec["expires"] <= t:
                self.undos.pop(token, None)
                return {"ok": False, "error": "undo_expired"}
            n = len(rec["steps"])
            want = rec["undone"] if redo else rec["undone"] + 1
            if not is_int(step) or step != want or not 1 <= step <= n:
                return {"ok": False, "error": "undo_wrong_step", "next": want if 1 <= want <= n else None}
            s = rec["steps"][step - 1]
            ok, err, text = (s["redo"] if redo else s["undo"])()
            if not ok:
                return {"ok": False, "error": err, "text": text}
            rec["undone"] += -1 if redo else 1
            rec["expires"] = t + UNDO_TTL
            if not redo and rec["cannot_undo"]:
                text = rec["cannot_undo"] + " " + text
            log_event({"time": t, "cmd": f"[you {'redid' if redo else 'undid'}: {s['text'].lower()}]", "how": "phone",
                       "exit_code": None})
            u = rec["undone"]
            return {"ok": True, "text": text, "step": step, "steps": n, "expires": rec["expires"],
                    "next_undo": u + 1 if u < n else None, "next_redo": u if u > 0 else None}

    def _step_window(self):
        """Follow-up of Turn off: a held password went back to its normal approval window."""
        m = int(self.conf.get("cache_minutes", 15))

        def undo():
            if not self.cached():
                return False, "needs_password", "The password is no longer held: nothing to put back."
            self._pw_expires = float("inf")
            return True, None, "Password held again."

        def redo():
            if not self.cached():
                return False, "needs_password", "The password is no longer held."
            self._back_to_window()
            return True, None, f"Password back to its {length_text(m)} window."
        return {"by": "auto", "text": f"Password back to its {length_text(m)} window", "undo": undo, "redo": redo}

    def _step_bypass_off(self, prev, whole):
        """The user's Turn off. Undo turns bypass back on with its ORIGINAL end (never a new one), with no countdown
        and no password dialog, only while the password is still held (spec deviation D4). whole: no follow-up step,
        so a redo also does the follow-up (a no-op then)."""
        until = prev["until"]

        def undo():
            if self.bypass:
                return False, "undo_conflict", "Asking is already off again."
            if until is not None and now() >= until:
                return False, "undo_past", f"Bypass would have ended at {clock_text(until)}: can't be undone."
            if not self.cached():
                return False, "needs_password", "Needs your password."
            self.bypass, self.bypass_since, self.bypass_until = True, prev["since"], until
            self.bypass_by_end = prev["by_end"]
            # the same period again: its count goes on (what asked while it was off is not counted)
            self.bypass_ran, self.bypass_recent, self.bypass_last = prev["ran"], list(prev["recent"]), None
            self._pw_expires = float("inf")
            self._persist_bypass(True)
            self.lock.notify_all()
            return True, None, ("Not asking again, no limit." if until is None
                                else f"Not asking again until {clock_text(until)}.")

        def redo():
            if not self.bypass or self.bypass_since != prev["since"]:
                return False, "undo_conflict", "Bypass has changed since: nothing redone."
            self.arms.clear()
            self._end_period()
            self.bypass = False
            self._persist_bypass(False)
            if whole:
                self._back_to_window()
            self.lock.notify_all()
            return True, None, "Asking again."
        return {"by": "you", "text": "Turned off not asking", "undo": undo, "redo": redo}

    def _step_grants(self, removed, by, text, paused=False):
        """Trusts removed (a revoke by the user, or the broker's follow-up of trust set to Off). Undo puts back each
        one with its own original end; one whose end has passed stays gone and is said so."""
        removed = [dict(g) for g in removed]
        ids = {g["id"] for g in removed}

        def undo():
            t, back, past = now(), 0, 0
            have = {g.get("tag_sha256") for g in self.grants}
            for g in removed:
                if self._expiry(g) <= t:
                    past += 1
                    continue
                back += 1
                if g["tag_sha256"] not in have:     # a newer trust of the same chat stays as it is
                    self.grants.append(dict(g))
            self._persist_grants()
            if not back and past:
                return False, "undo_past", (f"{past} chat{'s' if past > 1 else ''} had already ended and "
                                            "can't be undone.")
            msg = f"{back} chat{'s' if back != 1 else ''} trusted again" + (
                " (paused while trust is off)" if paused or self.grant_minutes() <= 0 else "") + "."
            if past:
                msg += f" {past} had already ended and can't be undone."
            return True, None, msg

        def redo():
            self.grants = [g for g in self.grants if g.get("id") not in ids]
            self._persist_grants()
            return True, None, text + "."
        return {"by": by, "text": text, "undo": undo, "redo": redo}

    def _step_trust(self, g):
        """Approve + trust: the trust part (the command is in the past). One step."""
        g = dict(g)

        def undo():
            self.grants = [x for x in self.grants if x.get("id") != g["id"]]
            self._persist_grants()
            return True, None, "Trust for this chat removed."

        def redo():
            if self._expiry(g) <= now():
                return False, "undo_past", (f"That trust would have ended at {clock_text(self._expiry(g))}: "
                                            "can't be redone.")
            self.grants = [x for x in self.grants if x.get("tag_sha256") != g["tag_sha256"]] + [dict(g)]
            self._persist_grants()
            return True, None, "Chat trusted again."
        return {"by": "you", "text": f"Trusted {g.get('label') or 'chat'}", "undo": undo, "redo": redo}

    def _step_setting(self, before, after, text):
        """A settings change by the user: conf keys before -> after (only the keys given)."""
        def put(vals):
            conf = load_conf()
            for k, v in vals.items():
                if v is None:
                    conf.pop(k, None)
                else:
                    conf[k] = v
            save_conf(conf); self.conf = conf

        def undo():
            put(before)
            return True, None, "Setting put back."

        def redo():
            put(after)
            return True, None, text + "."
        return {"by": "you", "text": text, "undo": undo, "redo": redo}

    # ---- settings (POST /v1/settings) ----------------------------------------------------------------------
    def set_settings(self, body, phone=None):
        """Validates every value (type, range, one key per setting) before changing anything; the app's own check
        is only for its message. Errors are {"ok": false, "error": text} (HTTP 200)."""
        if not isinstance(body, dict):
            return {"ok": False, "error": "nothing to set"}
        m, gh, gm = body.get("cache_minutes"), body.get("chat_grant_hours"), body.get("chat_grant_minutes")
        bh, bm = body.get("bypass_hours"), body.get("bypass_minutes")
        if all(v is None for v in (m, gh, gm, bh, bm)):
            return {"ok": False, "error": "nothing to set"}
        if bh is not None and bm is not None:
            return {"ok": False, "error": "send bypass_minutes or bypass_hours, not both"}
        if gh is not None and gm is not None:
            return {"ok": False, "error": "send chat_grant_minutes or chat_grant_hours, not both"}
        if bh is not None and bh != NO_LIMIT and (not is_num(bh) or not (MIN_BYPASS_HOURS <= bh <= MAX_BYPASS_HOURS)
                                                  or round(bh * 60) < MIN_BYPASS_MIN):
            return {"ok": False, "error": f"bypass_hours must be {MIN_BYPASS_HOURS:.4g}..{MAX_BYPASS_HOURS:g} or "
                                          f"\"{NO_LIMIT}\""}
        if bm is not None and bm != NO_LIMIT and (not is_int(bm) or not MIN_BYPASS_MIN <= bm <= MAX_BYPASS_MIN):
            return {"ok": False, "error": f"bypass_minutes must be {MIN_BYPASS_MIN}..{MAX_BYPASS_MIN} or \"{NO_LIMIT}\""}
        if m is not None and (not is_int(m) or not 0 <= m <= MAX_CACHE_MIN):
            return {"ok": False, "error": f"cache_minutes must be 0..{MAX_CACHE_MIN}"}
        if gh is not None and (not is_int(gh) or not 0 <= gh <= MAX_GRANT_HOURS):
            return {"ok": False, "error": f"chat_grant_hours must be 0..{MAX_GRANT_HOURS}"}
        if gm is not None and (not is_int(gm) or not 0 <= gm <= MAX_GRANT_MIN):
            return {"ok": False, "error": f"chat_grant_minutes must be 0..{MAX_GRANT_MIN}"}
        if bh is not None:
            bm = NO_LIMIT if bh == NO_LIMIT else int(round(bh * 60))
        if gh is not None:
            gm = gh * 60
        undo = None
        with self.lock:
            old_gm = self.grant_minutes()
            conf = load_conf()
            before = {k: conf.get(k) for k in ("chat_grant_minutes", "chat_grant_hours")}
            if m is not None:
                conf["cache_minutes"] = m
            if gm is not None:
                conf["chat_grant_minutes"] = gm
                conf["chat_grant_hours"] = 0 if gm <= 0 else max(1, int(round(gm / 60.0)))
            if bm is not None:
                conf["bypass_minutes"] = bm
                conf["bypass_hours"] = NO_LIMIT if bm == NO_LIMIT else round(bm / 60.0, 6)
            save_conf(conf); self.conf = conf
            if bm is not None and self.bypass and self.bypass_since:
                # a shorter length also shortens the running period (a period with no limit too); a longer
                # one, or no limit, never extends it
                secs = self.bypass_seconds()
                end = None if secs is None else self.bypass_since + secs
                if end is not None and (self.bypass_until is None or end < self.bypass_until):
                    self.bypass_until = end
                    self._persist_bypass(True)
                    self.lock.notify_all()
                self._bypass_check()
            if gm == 0 and old_gm > 0:
                # off means off: the broker's follow-up revokes every trust (Undo can put them back, paused)
                t = now()
                removed = [g for g in self.grants if self._expiry(g) > t]
                self.revoke_grants()
                after = {"chat_grant_minutes": 0, "chat_grant_hours": 0}
                steps = ([self._step_grants(removed, "auto", f"Removed trust from {len(removed)} chat"
                                            f"{'s' if len(removed) != 1 else ''}", paused=True)] if removed else [])
                steps.append(self._step_setting(before, after, "Trust a chat set to off"))
                undo = self._new_undo(phone, "trust_off", steps)
            elif gm == 0:
                self.revoke_grants()
            if m is not None and self.cached():      # cached() first: an expired password stays forgotten
                self._pw_expires = float("inf") if (m <= 0 or self.bypass) else now() + 60 * m
            out = {"ok": True, "cache_minutes": int(self.conf.get("cache_minutes", 15)),
                   "chat_grant_hours": self.grant_hours(), "chat_grant_minutes": self.grant_minutes(),
                   "bypass_hours": self.bypass_hours_wire(), "bypass_minutes": self.bypass_minutes_wire(),
                   "bypass_until": self.bypass_until if self.bypass else None}
            if undo:
                out["undo"] = undo
            bm_text = self._hours_text() if bm is not None else ""
        if m is not None:
            log_event({"time": now(), "cmd": f"[approval window set to {m or 'until off'} min]", "how": "phone",
                       "exit_code": None})
        if gm is not None:
            log_event({"time": now(), "cmd": f"[per-chat approval set to {length_text(gm) if gm else 'off'}]",
                       "how": "phone", "exit_code": None})
        if bm is not None:
            log_event({"time": now(), "cmd": f"[bypass length set to {bm_text}]", "how": "phone", "exit_code": None})
        return out

    def revoke(self, body, phone=None):
        """POST /v1/grants/revoke: {"id": ...} or {"all": true}. One step for Undo."""
        gid = body.get("id") if isinstance(body, dict) else None
        with self.lock:
            t = now()
            if isinstance(body, dict) and body.get("all") is True:
                removed = [g for g in self.grants if self._expiry(g) > t]
                n = self.revoke_grants()
                text = f"Revoked {len(removed)} chat{'s' if len(removed) != 1 else ''}"
            elif isinstance(gid, str) and gid:
                removed = [g for g in self.grants if g.get("id") == gid and self._expiry(g) > t]
                n = self.revoke_grants(gid)
                if not n:
                    return {"ok": False, "error": "not_found"}
                text = f"Revoked {removed[0].get('label') or 'chat'}" if removed else "Revoked a chat"
            else:
                return {"ok": False, "error": "id or all needed"}
            out = {"ok": True, "revoked": n}
            if removed:
                out["undo"] = self._new_undo(phone, "revoke", [self._step_grants(removed, "you", text)])
        log_event({"time": now(), "cmd": f"[per-chat approval revoked ({n})]", "how": "phone", "exit_code": None})
        return out

BROKER = None

# ---------------------------------------------------------------- pairing by password (over Tailscale)
# Harsh's rule (2026-12-23): over Tailscale no code is needed: the phone sends this computer's sudo password
# once; if sudo accepts it, the phone is paired. The tailnet proves the computer is his (only his signed-in
# nodes can be reached), the password proves the phone's owner owns the computer. A caller must be a node of
# the SAME Tailscale user as this computer (tailscale whois), never just any tailnet address.
PAIR_MAX_FAILS, PAIR_WINDOW, PAIR_LOCK = 5, 600, 600
_pair_fails, _pair_locked_until = [], 0.0
_pair_lock = threading.Lock()


def _ts_json(args):
    # `--json` must come right after the subcommand: `tailscale whois IP --json` is refused ("too many arguments")
    out = subprocess.run([TAILSCALE, args[0], "--json"] + args[1:], capture_output=True, text=True, timeout=10)
    return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else None


def same_tailnet_owner(ip):
    """True when `ip` is a node signed in as the same Tailscale user as this computer."""
    if _TESTING:                                              # tests only (sandbox on 127.0.0.1)
        return True
    try:
        me = _ts_json(["status", "--self"])
        who = _ts_json(["whois", ip])
        mine = str(me["Self"]["UserID"])
        theirs = str(who["UserProfile"]["ID"])
        return bool(mine) and mine == theirs
    except Exception:
        return False


_computers_cache = (0.0, [])


def gateway_computers():
    """Other computers of the same Tailscale user that run this broker: [{name, host}] (cached 60 s).
    Lets the phone list computers by their friendly names instead of making the owner type host names."""
    global _computers_cache
    if now() - _computers_cache[0] < 60:
        return _computers_cache[1]
    found = []
    try:
        st = _ts_json(["status"])
        me = str(st["Self"]["UserID"])
        cands = [st["Self"]] + list((st.get("Peer") or {}).values())
        for p in cands:
            if str(p.get("UserID")) != me or not p.get("Online", True) or p.get("OS") not in ("linux", "windows", "macOS"):
                continue
            ip = (p.get("TailscaleIPs") or [""])[0]
            host = (p.get("DNSName") or "").rstrip(".") or ip
            try:
                import urllib.request
                with urllib.request.urlopen(f"http://{ip}:{PORT}/v1/hello", timeout=1.5) as r:
                    h = json.loads(r.read() or b"{}")
                if h.get("service") == "mcpgw-sudo":
                    found.append({"name": h.get("device") or host.split(".")[0], "host": host, "ip": ip})
            except Exception:
                pass
    except Exception:
        pass
    _computers_cache = (now(), found)
    return found


_guess_lock = threading.Lock()


class Locked(Exception):
    """A password check was asked for while the lockout runs."""

    def __init__(self, retry_after):
        super().__init__("locked")
        self.retry_after = retry_after


def lockout_left():
    """Seconds left of the shared password lockout (0 = not locked)."""
    with _pair_lock:
        return max(0, int(_pair_locked_until - now() + 0.999)) if now() < _pair_locked_until else 0


def note_password_result(ok):
    """Count one password guess made through any endpoint toward the shared lockout."""
    global _pair_locked_until
    t = now()
    with _pair_lock:
        if ok:
            _pair_fails.clear()
            return
        _pair_fails[:] = [f for f in _pair_fails if t - f < PAIR_WINDOW] + [t]
        if len(_pair_fails) >= PAIR_MAX_FAILS:
            _pair_locked_until = t + PAIR_LOCK
            _pair_fails.clear()


def guarded_password_call(password, fn):
    """Run fn() (which checks `password` with sudo) under the shared lockout: refused while locked. The counting is
    done by Broker.check_password itself. No password = nothing is guessed, so fn() runs as before."""
    if not password:
        return fn()
    left = lockout_left()
    if left:
        return {"ok": False, "error": "locked", "retry_after": left}
    try:
        return fn()
    except Locked as e:                     # it locked while this one was waiting its turn
        return {"ok": False, "error": "locked", "retry_after": e.retry_after}


def body_length(headers, cap):
    """Content-Length as an int in 0..cap, or None (missing counts as 0; negative or junk = None,
    so rfile.read(-1) can never wait for the end of the stream)."""
    raw = headers.get("Content-Length")
    if raw is None or raw == "":
        return 0
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= cap else None


def tries_left():
    with _pair_lock:
        return 0 if now() < _pair_locked_until else max(PAIR_MAX_FAILS - len(_pair_fails), 0)


def check_with_lockout(ip, password):
    """(ok, reply). Shares the pairing lockout: 5 wrong in 10 min locks both for 10 min."""
    left = lockout_left()
    if left:
        return False, {"ok": False, "error": "locked", "retry_after": left}
    if not password:
        return False, {"ok": False, "error": "password_needed"}
    try:
        ok, _ = BROKER.check_password(password)
    except Locked as e:
        return False, {"ok": False, "error": "locked", "retry_after": e.retry_after}
    if not ok:
        return False, {"ok": False, "error": "wrong_password", "tries_left": tries_left()}
    return True, {"ok": True}


# Pair a phone of the same tailnet owner that knows the sudo password.
def pair_by_password(ip, password, phone):
    t = now()
    left = lockout_left()
    if left:
        return 200, {"ok": False, "error": "locked", "retry_after": left}
    if not same_tailnet_owner(ip):
        return 200, {"ok": False, "error": "not_your_tailnet"}
    if not password:
        return 200, {"ok": False, "error": "password_needed"}
    try:
        ok, _ = BROKER.check_password(password)
    except Locked as e:
        return 200, {"ok": False, "error": "locked", "retry_after": e.retry_after}
    if not ok:
        log_event({"time": t, "cmd": f"[pairing refused: wrong password, from {ip}]", "how": "denied",
                   "exit_code": None})
        return 200, {"ok": False, "error": "wrong_password", "tries_left": tries_left()}
    name = (phone or "phone")[:40]
    tok = secrets.token_urlsafe(32)
    with BROKER.lock:                          # two phones pairing at once must both stay paired
        conf = load_conf()
        conf["phones"] = [p for p in conf["phones"] if p.get("name") != name]
        conf["phones"].append({"name": name, "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                               "added": int(t), "how": "password", "from": ip})
        save_conf(conf)
        BROKER.revoke_grants()                 # pairing changed: every per-chat approval ends
    log_event({"time": t, "cmd": f"[phone paired: {name}]", "how": "phone", "exit_code": None})
    return 200, {"ok": True, "token": tok, "device": device_name()}


# ---------------------------------------------------------------- local callers
# Requests from programs on this computer, over the owner-only unix socket.
class LocalHandler(socketserver.StreamRequestHandler):
    # One request per connection; callers running as another user are ignored.
    def handle(self):
        cred = self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
        pid, uid, _ = struct.unpack("3i", cred)
        if uid not in ((OWNER.pw_uid, 0) if AS_ROOT else (os.getuid(),)):
            return
        try:
            msg = json.loads(self.rfile.readline(1_000_000) or b"{}")
        except ValueError:
            return self._send({"error": "bad_request"})
        if msg.get("op") == "status":
            return self._send(BROKER.info())
        action = msg.get("action", "run")
        cmd = msg.get("cmd", "")
        if action == "reboot-once":
            if not os.path.exists(REBOOT_HELPER):
                return self._send({"error": "reboot_once_not_installed"})
            if not BROKER.features()["remote_restart"]:
                return self._send({"error": "remote restart is turned off on this laptop "
                                            "(on the laptop: mcp-gateway-sudo features remote_restart on)"})
            cmd = ""
        elif action == "crash-login":
            # 0.1.6: an AI agent asks (gateway tool log_back_in_after_crash); only the chat tag the gateway sets counts
            chat, label = clean_chat(msg.get("chat"), msg.get("chat_label"))
            if chat and not _from_gateway(pid):
                chat, label = None, None            # not the gateway: his phone is asked, as for any local program
            return self._send(BROKER.crash_agent_ask(_caller(pid), chat=chat, chat_label=label))
        elif action == PERMISSION_KIND:
            # a Claude Code PermissionRequest hook on this laptop (gateway/permission_hook.py). A chat through the
            # gateway may not send one: what it shows would come from the chat, not from a Claude Code session here.
            if _gateway_tool(pid):
                return self._send({"decision": None, "error": "refused: not from the gateway's sudo tool"})
            return self._send(BROKER.permission_ask(msg.get("permission"), _caller(pid), alive=self._alive))
        elif action == PERMISSION_KIND + "-settled":
            m = msg.get("settled") if isinstance(msg.get("settled"), dict) else {}
            return self._send(BROKER.permission_settled(m.get("session_id"), m.get("tool"), m.get("input")))
        elif action != "run" or not isinstance(cmd, str) or not cmd.strip():
            return self._send({"error": "bad_request"})
        cwd = msg.get("cwd") if isinstance(msg.get("cwd"), str) and os.path.isdir(msg["cwd"]) else HOME
        timeout = int(min(max(int(msg.get("timeout", 600)), 5), 3600))
        chat, label = clean_chat(msg.get("chat"), msg.get("chat_label"))
        self._send(BROKER.submit(cmd, cwd, timeout, action, caller=_caller(pid), chat=chat, chat_label=label))

    def _send(self, obj):
        try:
            self.wfile.write((json.dumps(obj) + "\n").encode())
        except OSError:
            pass                                  # the caller hung up first; nothing to tell it

    def _alive(self):
        """False once the caller closed its end (a readable socket with nothing left to read)."""
        try:
            r, _, _ = select.select([self.request], [], [], 0)
            return not r or self.request.recv(1, socket.MSG_PEEK) != b""
        except OSError:
            return False


def _from_gateway(pid):
    """True when the process asking is sudo_mcp.py started by this user's gateway (mcpproxyd under ~/.mcp-gateway).
    A chat tag from any other local program is dropped, so that ask is shown on the phone like any local request."""
    if _TESTING and not os.environ.get("MCPGW_SUDO_TEST_CHECK_CALLER"):
        return True
    return _gateway_tool(pid)


def _gateway_tool(pid):
    """The /proc check behind _from_gateway, with no test shortcut: pid is sudo_mcp.py under the gateway's mcpproxyd."""
    try:
        with open(f"/proc/{pid}/cmdline", "rb") as f:
            argv = f.read().split(b"\0")
        if not any(a.endswith(b"/sudo_mcp.py") for a in argv):
            return False
        with open(f"/proc/{pid}/stat") as f:
            st = f.read()
        parent = int(st[st.rindex(")") + 2:].split()[1])
        exe = os.readlink(f"/proc/{parent}/exe").removesuffix(" (deleted)")
    except (OSError, ValueError, IndexError):
        return False
    return os.path.basename(exe) == "mcpproxyd" and exe.startswith(os.path.realpath(GATEWAY_DIR) + os.sep)


def _caller(pid):
    try:
        with open(f"/proc/{pid}/cgroup") as f:
            cg = f.read().strip().rsplit("/", 1)[-1]
    except OSError:
        cg = "?"
    return f"pid {pid} ({cg})"


# The threaded unix-socket server.
class LocalServer(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


# ---------------------------------------------------------------- phone API
def token_hash(header):
    """The paired phone's token hash for this Authorization header, or None."""
    if not header or not header.startswith("Bearer "):
        return None
    h = hashlib.sha256(header[7:].strip().encode()).hexdigest()
    conf = load_conf()
    ok = False
    for p in conf["phones"]:
        ok |= hmac.compare_digest(h, str(p.get("token_sha256", "")))
    return h if ok else None


def phone_name(h):
    """The name a paired phone gave at pairing, by its token hash."""
    for p in load_conf()["phones"]:
        if hmac.compare_digest(h or "", str(p.get("token_sha256", ""))):
            return str(p.get("name") or "phone")[:40]
    return "phone"


def joined_hub():
    """{host, name, device} of the hub this computer is joined to (settings.json `hub`), or None."""
    s = owner_json(os.path.join(GATEWAY_DIR, "settings.json"))
    hub = (s or {}).get("hub") if isinstance(s, dict) else None
    if not isinstance(hub, dict) or not hub.get("url"):
        return None
    try:
        host = urlparse(str(hub["url"])).hostname
    except ValueError:
        host = None
    if not host:
        return None
    return {"host": host, "name": str(hub.get("name") or "hub")[:64], "device": str(hub.get("device") or "")[:64]}


# The HTTP API for paired phones, served on the tailnet address only.
class PhoneHandler(BaseHTTPRequestHandler):
    server_version = "mcpgw-sudo/" + VERSION

    def log_message(self, *a):
        pass

    def _peer_ok(self):
        try:
            ip = ipaddress.ip_address(self.client_address[0])
        except ValueError:
            return False
        return ip in TAILNET4 or ip in TAILNET6 or ip.is_loopback

    def _reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _auth(self):
        if not self._peer_ok():
            self._reply(403, {"ok": False, "error": "not_tailnet"}); return False
        self.phone = token_hash(self.headers.get("Authorization"))
        if self.phone is None:
            self._reply(401, {"ok": False, "error": "unauthorized"}); return False
        return True

    def do_GET(self):
        if urlparse(self.path).path == "/v1/hello":
            if not self._peer_ok():
                return self._reply(403, {"ok": False, "error": "not_tailnet"})
            body = {"service": "mcpgw-sudo", "device": device_name(), "version": VERSION}
            if "computers=1" in (urlparse(self.path).query or ""):
                body["computers"] = gateway_computers()
            return self._reply(200, body)
        if not self._auth():
            return
        u = urlparse(self.path); q = parse_qs(u.query)
        if u.path == "/v1/whoami":
            # 0.1.9: which phone this token is (the hub's Tailscale key helper checks a token here before it acts,
            # docs/TAILSCALE_HUB_KEY.md) and which hub this computer is joined to (the app finds the helper there).
            # Read only: no state changes, nothing logged.
            return self._reply(200, {"ok": True, "service": "mcpgw-sudo", "device": device_name(),
                                     "phone": phone_name(self.phone), "hub": joined_hub()})
        if u.path == "/v1/info":
            return self._reply(200, BROKER.info(self.phone))
        if u.path == "/v1/pending":
            wait = float(q.get("wait", ["0"])[0] or 0)
            kinds = tuple(k for v in q.get("kinds", []) for k in v.split(","))
            return self._reply(200, {"requests": BROKER.wait_pending(wait, self.phone, kinds)})
        if u.path == "/v1/log":
            limit = max(1, min(int(q.get("limit", ["50"])[0] or 50), 500))
            entries = [{k: e.get(k) for k in ("time", "cmd", "how", "exit_code", "chat")} for e in read_log(limit)]
            return self._reply(200, {"entries": entries})
        if u.path == "/v1/grants":
            return self._reply(200, {"grants": BROKER.grants_view(), "hours": BROKER.grant_hours()})
        if u.path == "/v1/features":
            # Status only (the app's switches come later): each feature's on/off, the login backend's support
            # level per mode (Tested / Experimental / not tested, and why not), and how a change is allowed:
            # turning ON from the phone needs the laptop password, turning OFF never needs anything.
            reboot, relogin = BROKER.backend_status("reboot"), BROKER.backend_status("relogin")
            crash = reboot if BROKER.crash_mode() == "reboot" else relogin
            return self._reply(200, {"features": BROKER.features(),
                                     "names": {k: v[1] for k, v in FEATURES.items()},
                                     "support": {"remote_restart": {k: reboot.get(k) for k in
                                                                    ("supported", "level", "level_text", "reason")},
                                                 "crash_login": {k: crash.get(k) for k in
                                                                 ("supported", "level", "level_text", "reason")}},
                                     "change": {"on": "password", "off": "none"},
                                     "reboot": reboot, "relogin": relogin,
                                     "crash_login": BROKER.crash_view(self.phone)})
        if u.path == "/v1/crash-login":
            return self._reply(200, BROKER.crash_view(self.phone))
        if u.path == "/v1/crash-login/camera":
            jpeg, err = BROKER.crash_camera(str(q.get("id", [""])[0]))
            if err:
                return self._reply(200, {"ok": False, "error": err})
            # JSON with the picture in base64: the app's client speaks JSON only (no-store, never written anywhere)
            return self._reply(200, {"ok": True, "jpeg": base64.b64encode(jpeg).decode(), "at": now()})
        self._reply(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        p0 = urlparse(self.path).path
        if p0 == "/v1/pair":                    # the one call without a token: see pair_by_password
            if not self._peer_ok():
                return self._reply(403, {"ok": False, "error": "not_tailnet"})
            n = body_length(self.headers, 4096)
            if n is None:
                return self._reply(400, {"ok": False, "error": "bad_length"})
            try:
                body = json.loads(self.rfile.read(n) or b"{}")
            except ValueError:
                return self._reply(400, {"ok": False, "error": "bad_json"})
            code, r = pair_by_password(self.client_address[0], str(body.get("password") or ""),
                                       str(body.get("phone") or "phone"))
            body.clear()
            return self._reply(code, r)
        if p0 == "/v1/hello":                   # discovery: no secrets, tells the app this is a gateway computer
            if not self._peer_ok():
                return self._reply(403, {"ok": False, "error": "not_tailnet"})
            return self._reply(200, {"service": "mcpgw-sudo", "device": device_name(), "version": VERSION})
        if not self._auth():
            return
        n = body_length(self.headers, 65536)
        if n is None:
            return self._reply(400, {"ok": False, "error": "bad_length"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
        except ValueError:
            return self._reply(400, {"ok": False, "error": "bad_json"})
        p = urlparse(self.path).path
        if p == "/v1/answer":
            pw = body.get("password") or ""
            pw = pw if (isinstance(pw, str) and body.get("action") == "approve") else ""
            r = guarded_password_call(pw, lambda: BROKER.answer(
                str(body.get("id", "")), body.get("action"), pw,
                grant=body.get("grant", True) is not False, phone=self.phone))
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/bypass":
            pw = str(body.get("password") or "") if body.get("action") == "confirm" else ""
            end = body.get("bypass_end") if body.get("action") == "confirm" else None
            r = guarded_password_call(pw, lambda: BROKER.bypass_action(body.get("action"), pw, phone=self.phone,
                                                                       end=end))
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/resupply":
            pw = str(body.get("password") or "")
            if not pw:
                return self._reply(200, {"ok": False, "error": "password_needed"})
            r = guarded_password_call(pw, lambda: BROKER.resupply(pw))
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        try:
            return self._post_more(p, body)
        except Locked as e:
            return self._reply(200, {"ok": False, "error": "locked", "retry_after": e.retry_after})

    def _post_more(self, p, body):
        if p == "/v1/crash-login/answer":
            pw = body.get("password") or ""
            pw = pw if (isinstance(pw, str) and body.get("decision") == "approve") else ""
            r = BROKER.crash_answer(self.phone, str(body.get("id", "")), body.get("decision"), pw,
                                    str(body.get("signature") or ""), str(body.get("key_id") or ""))
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/crash-login/bypass":
            pw = str(body.get("password") or "") if body.get("action") == "on" else ""
            r = BROKER.crash_bypass_action(body.get("action"), body.get("minutes"), pw, phone=self.phone)
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/crash-login/fill":
            pw = body.get("password") or ""
            pw = pw if isinstance(pw, str) else ""
            r = BROKER.crash_fill(self.phone, str(body.get("id", "")), body.get("fill_nonce"), pw)
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/crash-login/key":
            pw = str(body.get("password") or "")
            r = guarded_password_call(pw, lambda: BROKER.crash_set_key(self.phone, str(body.get("public_key") or ""),
                                                                       pw))
            pw = None
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/features":
            # ON needs the typed password (checked, counted in the lockout); OFF never needs one
            name, on = str(body.get("name") or ""), body.get("on")
            if name not in FEATURES or not isinstance(on, bool):
                return self._reply(200, {"ok": False, "error": "bad_request"})
            if not on:
                return self._reply(200, BROKER.set_feature(name, False, "phone"))
            pw = str(body.get("password") or "")
            body.pop("password", None)
            if not pw:
                return self._reply(200, {"ok": False, "error": "password_needed"})

            def turn_on():
                ok, _ = BROKER.check_password(pw)
                return BROKER.set_feature(name, True, "phone") if ok else {"ok": False, "error": "wrong_password"}
            r = guarded_password_call(pw, turn_on)
            pw = None
            return self._reply(200, r)
        if p == "/v1/check":
            ok, r = check_with_lockout(self.client_address[0], str(body.get("password") or ""))
            body.pop("password", None)
            return self._reply(200, r)
        if p == "/v1/settings":
            # cache_minutes: minutes the password stays cached after an approval (0 = until turned off)
            # chat_grant_minutes (0.1.5) / chat_grant_hours (old): how long one approval trusts a chat (0 = off)
            # bypass_minutes (0.1.5) / bypass_hours (old): how long bypass stays on before it turns itself off, or
            # "none" = no limit; JSON null means "not set". Validation: Broker.set_settings.
            return self._reply(200, BROKER.set_settings(body, self.phone))
        if p == "/v1/grants/revoke":
            return self._reply(200, BROKER.revoke(body, self.phone))
        if p in ("/v1/undo", "/v1/redo"):
            return self._reply(200, BROKER.undo_redo(body.get("token"), body.get("step"), self.phone,
                                                      redo=p == "/v1/redo"))
        if p == "/v1/forget":
            with BROKER.lock:
                BROKER.forget()
                BROKER.revoke_grants()           # forget = no approval of any kind is left
            return self._reply(200, {"ok": True})
        self._reply(404, {"ok": False, "error": "not_found"})


# This computer's tailnet address, which the phone API binds to.
def tailscale_ip():
    if os.environ.get("MCPGW_SUDO_BIND"):
        return os.environ["MCPGW_SUDO_BIND"]
    out = subprocess.run([TAILSCALE, "ip", "-4"], capture_output=True, text=True, timeout=10)
    ip = out.stdout.strip().splitlines()[0] if out.stdout.strip() else ""
    if not ip:
        raise SystemExit("mcpgw-sudo: no Tailscale address yet (is Tailscale up?)")
    return ip


# This computer's tailnet DNS name (the address if there is none).
def tailscale_name():
    try:
        out = subprocess.run([TAILSCALE, "status", "--self", "--json"], capture_output=True,
                             text=True, timeout=10)
        return json.loads(out.stdout)["Self"]["DNSName"].rstrip(".")
    except Exception:
        return tailscale_ip()


# ---------------------------------------------------------------- commands
PR_SET_DUMPABLE = 4


def harden_process():
    """Make this process non-dumpable and turn core dumps off.

    The sudo password lives in this process's memory. On a computer where
    kernel.yama.ptrace_scope is 0, any other process of the same user (for example a chat's shell
    started by the gateway) could attach with ptrace or read /proc/PID/mem and take it; and a
    crash (or a signal sent on purpose) could write it into a core dump / apport report.
    PR_SET_DUMPABLE 0 makes /proc/PID/mem, /proc/PID/environ and ptrace need CAP_SYS_PTRACE, and
    disables core dumps. Returns True when prctl succeeded (best effort elsewhere)."""
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    except (ImportError, ValueError, OSError):
        pass
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        libc = ctypes.CDLL(None, use_errno=True)
        return libc.prctl(PR_SET_DUMPABLE, 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def root_only(path):
    """True when the file and every folder above it belong to root and nobody else can write them."""
    while True:
        st = os.stat(path)
        if st.st_uid != 0 or st.st_mode & 0o022:
            return False
        parent = os.path.dirname(path)
        if parent == path:
            return True
        path = parent


def clean_import(old):
    """What is carried from the user-level broker's settings into the root-owned one: the paired phones, their crash
    log-in keys and three fixed choices. Never bypass, chat trust, features or lengths: any program of the owner's
    could have written that file, so everything that widens approval is turned on again from the phone."""
    old = old if isinstance(old, dict) else {}
    phones = []
    for p in old.get("phones") or []:
        if isinstance(p, dict) and re.fullmatch(r"[0-9a-f]{64}", str(p.get("token_sha256", ""))):
            phones.append({"name": visible(str(p.get("name", "phone")))[:40], "token_sha256": p["token_sha256"],
                           "added": int(p["added"]) if is_num(p.get("added")) else 0})
    out = {"phones": phones}
    hashes = {p["token_sha256"] for p in phones}
    keys = old.get("crash_keys") if isinstance(old.get("crash_keys"), dict) else {}
    out["crash_keys"] = {h: k for h, k in keys.items() if h in hashes and isinstance(k, dict)}
    if old.get("crash_login_mode") in ("relogin", "reboot"):
        out["crash_login_mode"] = old["crash_login_mode"]
    if re.fullmatch(r"/dev/video[0-9]{1,3}", str(old.get("camera_device", ""))):
        out["camera_device"] = old["camera_device"]
    if isinstance(old.get("unlock_keyring"), bool):
        out["unlock_keyring"] = old["unlock_keyring"]
    return out


def cmd_import_state(args):
    """Root mode, once, run by the installer: bring the paired phones over from the user-level broker."""
    if not AS_ROOT:
        raise SystemExit("mcpgw-sudo: import-state is run by the root-broker installer (as root)")
    if load_conf()["phones"]:
        print("already has paired phones: nothing imported"); return
    found = owner_json(os.path.join(GATEWAY_DIR, "sudo-broker.json"))
    new = clean_import(found)
    if not new["phones"]:
        print("no paired phone to bring over: pair one with  sudo mcp-gateway-sudo pair"); return
    print("Paired devices found in your old settings. Any program of yours could have added one, so read them:")
    for p in new["phones"]:
        print(f"  {p['name']:40} added {time.strftime('%Y-%m-%d %H:%M', time.localtime(p['added']))}")
    keep = "--keep-phones" in args
    if not keep and "--no-phones" not in args and sys.stdin.isatty():
        keep = input("Keep all of these paired? [y/N] ").strip().lower() == "y"
    if not keep:
        new["phones"], new["crash_keys"] = [], {}
    conf = load_conf()
    conf.update(new)
    save_conf(conf)
    log_event({"time": now(), "cmd": f"[moved to the root-owned broker: {len(new['phones'])} paired device(s) kept]",
               "how": "cli", "exit_code": None})
    print(f"kept {len(new['phones'])}; 'never ask', chat trust and the features are off until turned on again")


# `serve`: run the broker.
def cmd_serve():
    global BROKER
    if OWNER and not AS_ROOT:
        raise SystemExit("mcpgw-sudo: the broker on this computer is root-owned (systemctl status mcpgw-sudo); "
                         "not starting a second one")
    if AS_ROOT and not root_only(os.path.realpath(__file__)):
        raise SystemExit("mcpgw-sudo: refusing to run as root from a file that others can change")
    if not harden_process():
        print("mcpgw-sudo: warning: could not make the process non-dumpable", file=sys.stderr, flush=True)
    BROKER = Broker()
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    if AS_ROOT:
        os.makedirs(os.path.dirname(SOCK), mode=0o755, exist_ok=True)     # root's folder: nobody else can put a
        os.chmod(os.path.dirname(SOCK), 0o755)                            # socket of their own at this path
    if os.path.exists(SOCK):
        os.unlink(SOCK)
    old = os.umask(0o177)
    local = LocalServer(SOCK, LocalHandler)
    os.umask(old)
    os.chmod(SOCK, 0o600)
    if AS_ROOT:
        os.chown(SOCK, OWNER.pw_uid, OWNER.pw_gid)
    bind = tailscale_ip()
    phone = ThreadingHTTPServer((bind, PORT), PhoneHandler)
    phone.daemon_threads = True
    threading.Thread(target=local.serve_forever, daemon=True).start()
    threading.Thread(target=BROKER.bypass_timer, daemon=True, name="bypass-timer").start()
    threading.Thread(target=BROKER.autologin_watch, daemon=True, name="autologin-watch").start()
    BROKER.crash_start()
    threading.Thread(target=BROKER.crash_watch, daemon=True, name="crash-watch").start()

    def _term(*_):
        # a stop by systemd (shutdown, restart, update) is a clean end of this boot for the crash ledger
        try:
            BROKER.crash_stop()
        finally:
            os._exit(0)
    import signal
    signal.signal(signal.SIGTERM, _term)
    print(f"mcpgw-sudo {VERSION}: socket {SOCK}, phone API http://{bind}:{PORT}", flush=True)
    phone.serve_forever()


def _ask(msg, wait):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(wait)
    try:
        s.connect(SOCK)
    except OSError:
        raise SystemExit("mcpgw-sudo: the sudo broker is not running "
                         "(systemctl --user status mcp-gateway-sudo)")
    s.sendall((json.dumps(msg) + "\n").encode())
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
    return json.loads(buf or b"{}")


# `run`: ask the broker to run a command as root and print the result.
def cmd_run(args):
    action = "run"
    timeout = 600
    while args and args[0].startswith("--") and args[0] != "--":
        a = args.pop(0)
        if a == "--action":
            action = args.pop(0)
        elif a == "--timeout":
            timeout = int(args.pop(0))
    if args and args[0] == "--":
        args.pop(0)
    cmd = " ".join(args)
    if action == "run" and not cmd:
        raise SystemExit("usage: mcp-gateway-sudo run [--timeout S] -- COMMAND...")
    print("mcpgw-sudo: waiting for approval on the phone (2 minutes)...", file=sys.stderr, flush=True)
    r = _ask({"action": action, "cmd": cmd, "cwd": os.getcwd(), "timeout": timeout},
             REQUEST_TTL + timeout + 30)
    if "error" in r:
        print(f"mcpgw-sudo: not run: {r['error']}", file=sys.stderr)
        sys.exit(126)
    sys.stdout.write(r.get("stdout", "")); sys.stderr.write(r.get("stderr", ""))
    print(f"mcpgw-sudo: approved by {r.get('approved_by')}, exit {r['exit_code']}", file=sys.stderr)
    sys.exit(r["exit_code"])


RELEASE_TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)")      # a release; a pre-release (v1.2.3-rc1) is not one


def release_tags(repo):
    """-> {tag name: commit} of the release tags on origin."""
    out = subprocess.run(["git", "-C", repo, "ls-remote", "--tags", "origin"], check=True, capture_output=True,
                         text=True, timeout=120).stdout
    tags = {}
    for line in out.splitlines():
        sha, ref = line.split("\t", 1)
        name = ref.removeprefix("refs/tags/")
        peeled = name.endswith("^{}")                   # the commit of an annotated tag
        name = name.removesuffix("^{}")
        if RELEASE_TAG.fullmatch(name) and (peeled or name not in tags):
            tags[name] = sha
    return tags


def version_of(source):
    """The VERSION a broker file declares, as numbers; () when it declares none."""
    m = re.search(rb'^VERSION = "(\d+(?:\.\d+)*)"', source, re.M)
    return tuple(int(n) for n in m.group(1).split(b".")) if m else ()


def cmd_self_update(args):
    """self-update [TAG or BRANCH]: replace this file, and sudo_mcp.py beside it, with gateway/ from the clone's
    origin; restart the service. With no name: the newest release tag, and never an older broker than this one."""
    repo = os.environ.get("MCPGW_SUDO_REPO", os.path.join(HOME, "Documents", "GITHUB PROJECTS", "mcp-gateway"))
    want = args[0] if args else None
    tags = release_tags(repo) if want is None or RELEASE_TAG.fullmatch(want) else {}
    if want is None:
        if not tags:
            raise SystemExit("mcpgw-sudo: nothing changed: origin has no release tag (vX.Y.Z); name a branch: "
                             "mcp-gateway-sudo self-update BRANCH")
        tag = max(tags, key=lambda t: tuple(map(int, RELEASE_TAG.fullmatch(t).groups())))
        print(f"newest release: {tag}")
    else:
        tag = want if want in tags else None
    subprocess.run(["git", "-C", repo, "fetch", "-q", "origin", f"refs/tags/{tag}" if tag else want],
                   check=True, timeout=120)
    ref = tags[tag] if tag else f"origin/{want}"        # a tag by the commit origin names, not a local tag
    if want is None:
        theirs = subprocess.run(["git", "-C", repo, "--no-pager", "show", f"{ref}:gateway/sudo_broker.py"],
                                check=True, capture_output=True, timeout=60).stdout
        if version_of(theirs) < version_of(f'VERSION = "{VERSION}"'.encode()):
            old = ".".join(map(str, version_of(theirs))) or "with no version"
            raise SystemExit(f"mcpgw-sudo: nothing changed: the newest release ({tag}) has broker {old}, older than "
                             f"this one ({VERSION}). To install it anyway: mcp-gateway-sudo self-update {tag}")
    me = os.path.realpath(__file__)
    mcp = os.path.join(os.path.dirname(me), "sudo_mcp.py")
    changed = []
    for name, path in (("sudo_broker.py", me), ("sudo_mcp.py", mcp),
                       ("crash_login.py", os.path.join(os.path.dirname(me), "crash_login.py"))):
        if not os.path.exists(path) and name != "crash_login.py":
            continue
        got = subprocess.run(["git", "-C", repo, "--no-pager", "show", f"{ref}:gateway/{name}"],
                             check=name != "crash_login.py", capture_output=True, timeout=60)
        if got.returncode != 0:
            continue              # a branch from before 0.1.4 has no crash_login.py: keep what is here
        new = got.stdout
        compile(new, name, "exec")                               # refuse a broken file (before writing any)
        if not os.path.exists(path):
            changed.append((path, new))         # new file beside the broker (crash_login.py since 0.1.4)
            continue
        with open(path, "rb") as f:
            if f.read() != new:
                changed.append((path, new))
    if not changed:
        print("already up to date"); return
    for path, new in changed:
        tmp = path + ".new"
        with open(tmp, "wb") as f:
            f.write(new)
        os.chmod(tmp, 0o755); os.replace(tmp, path)
    subprocess.run(["systemctl", "--user", "restart", "mcp-gateway-sudo"], check=False, timeout=60)
    print("updated and restarted")
    if any(path == mcp for path, _ in changed):
        print("a running gateway loads the new sudo tool after: mcp-gateway backend restart sudo")


# `pair`: make a token for a new phone.
def cmd_pair(args):
    name = args[0] if args else "phone"
    tok = secrets.token_urlsafe(32)
    c = load_conf()
    c["phones"] = [p for p in c["phones"] if p.get("name") != name]
    c["phones"].append({"name": name, "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                        "added": int(now())})
    c["chat_grants"] = []          # pairing changed (the running broker also checks the phones' fingerprint)
    save_conf(c)
    # Shown in the phone's history: a phone paired from a shell (by anyone running as this user) is visible.
    log_event({"time": now(), "cmd": f"[phone paired from the command line: {name[:40]}]", "how": "cli",
               "exit_code": None})
    dev = device_name().replace(" ", "%20")
    print("Paste this into the Gateway app (Add computer). It is shown once; it works until "
          f"`mcp-gateway-sudo unpair {name}`:")
    print(f"mcpgw-sudo://{tailscale_name()}:{PORT}?device={dev}&token={tok}")


def cmd_features(args):
    """features                 list this laptop's remote features and whether each is on
    features NAME on|off     set one here, at the laptop (no phone needed: you are at the laptop)"""
    conf = load_conf()
    f = conf.get("features") or {}
    if not args:
        for k, (d, text) in FEATURES.items():
            print(f"{k:15} {'on ' if f.get(k, d) else 'off'}  {text}")
        return
    if len(args) != 2 or args[0] not in FEATURES or args[1] not in ("on", "off"):
        print("usage: mcp-gateway-sudo features [NAME on|off]   (names: " + ", ".join(FEATURES) + ")", file=sys.stderr)
        sys.exit(2)
    conf.setdefault("features", {})[args[0]] = args[1] == "on"
    save_conf(conf)
    log_event({"time": now(), "cmd": f"[{FEATURES[args[0]][1]} turned {args[1]} at the laptop]", "how": "cli",
               "exit_code": None})
    print(f"{args[0]} {args[1]}")


def cmd_crash_login(args):
    """crash-login keys | forget-key PHONE | mode relogin|reboot | without-asking off"""
    conf = load_conf()
    keys = conf.get("crash_keys") or {}
    if args[:1] == ["keys"] or not args:
        for k in keys.values():
            print(f"{k.get('phone', '?'):20} {k.get('key_id')}  set "
                  f"{time.strftime('%Y-%m-%d %H:%M', time.localtime(k.get('set_at', 0)))}")
        if not keys:
            print("no phone has a crash log-in key yet (the Gateway app adds one when you turn the feature on)")
        print(f"mode: {conf.get('crash_login_mode', 'relogin')}")
        until = conf.get("crash_bypass_until")
        print("log back in without asking: " + (("on, no limit" if until is None else f"on until {clock_text(until)}")
                                                if conf.get("crash_bypass_on") else "off"))
        return
    if args == ["without-asking", "off"]:
        # only off here: turning it on needs the phone and the password (POST /v1/crash-login/bypass)
        was = bool(conf.get("crash_bypass_on"))
        conf["crash_bypass_on"], conf["crash_bypass_until"], conf["crash_bypass_since"] = False, None, None
        save_conf(conf)
        if was:
            log_event({"time": now(), "cmd": "[log back in without asking turned off]", "how": "cli", "exit_code": None})
        print("log back in without asking: off")
        return
    if args[0] == "forget-key" and len(args) == 2:
        conf["crash_keys"] = {h: k for h, k in keys.items() if k.get("phone") != args[1]}
        save_conf(conf)
        log_event({"time": now(), "cmd": f"[crash log-in key removed for {args[1][:40]}]", "how": "cli",
                   "exit_code": None})
        print("removed")
        return
    if args[0] == "mode" and len(args) == 2 and args[1] in ("relogin", "reboot"):
        conf["crash_login_mode"] = args[1]
        save_conf(conf)
        print(f"mode: {args[1]}")
        return
    print("usage: mcp-gateway-sudo crash-login [keys | forget-key PHONE | mode relogin|reboot | without-asking off]",
          file=sys.stderr)
    sys.exit(2)


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__); return
    c, rest = a[0], a[1:]
    if OWNER and not AS_ROOT and c in ("pair", "phones", "unpair", "features", "crash-login", "import-state"):
        print(f"mcpgw-sudo: the broker is root-owned here, so this needs sudo:  sudo mcp-gateway-sudo {c}",
              file=sys.stderr)
        sys.exit(1)
    if OWNER and c == "self-update":
        raise SystemExit("mcpgw-sudo: the root-owned broker does not update itself from your clone (that would run a "
                         "file your programs can change as root). Update the clone, read the change, then run "
                         "sudo scripts/linux/root-broker/install.sh again")
    if c == "serve":
        cmd_serve()
    elif c == "keyring-helper":
        cmd_keyring_helper(rest)
    elif c == "import-state":
        cmd_import_state(rest)
    elif c == "run":
        cmd_run(rest)
    elif c == "self-update":
        cmd_self_update(rest)
    elif c == "pair":
        cmd_pair(rest)
    elif c == "phones":
        for p in load_conf()["phones"]:
            print(p["name"], time.strftime("%Y-%m-%d %H:%M", time.localtime(p.get("added", 0))))
    elif c == "unpair":
        conf = load_conf()
        gone = {p.get("token_sha256") for p in conf["phones"] if p.get("name") == (rest[0] if rest else "")}
        conf["phones"] = [p for p in conf["phones"] if p.get("name") != (rest[0] if rest else "")]
        conf["crash_keys"] = {k: v for k, v in (conf.get("crash_keys") or {}).items() if k not in gone}
        conf["chat_grants"] = []
        save_conf(conf)
        log_event({"time": now(), "cmd": f"[phone unpaired from the command line: {(rest[0] if rest else '')[:40]}]",
                   "how": "cli", "exit_code": None})
        print("removed; restart not needed")
    elif c == "status":
        print(json.dumps(_ask({"op": "status"}, 10), indent=2))
    elif c == "features":
        cmd_features(rest)
    elif c == "crash-login":
        cmd_crash_login(rest)
    elif c == "--version":
        print(VERSION)
    else:
        print(__doc__); sys.exit(2)


if __name__ == "__main__":
    main()
