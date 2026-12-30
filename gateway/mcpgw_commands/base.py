"""Paths and constants of this install, settings.json and gateway.env, and small helpers every command uses."""

import datetime
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys


# bin/mcp-gateway sets this to its own path right after loading the package.
CLI_FILE = ""


HOME = os.environ.get("MCPGW_HOME") or os.path.expanduser("~/.mcp-gateway")


SETTINGS = f"{HOME}/settings.json"


ENVF = f"{HOME}/gateway.env"


CFG = f"{HOME}/config.yaml"


TRUST = f"{HOME}/trusted.json"


PORT = int(os.environ.get("MCPGW_PORT") or 8765)   # override only for side-by-side test instances


IS_WINDOWS = os.name == "nt"


EXE = ".exe" if IS_WINDOWS else ""


RESERVED = {"gateway"}   # the gateway's own tools (gateway_status) use this prefix


# `mcp-gateway connect CLIENT`: every accepted spelling -> the app it means (connect.py, helptext.py)
CLIENT_ALIASES = {"claude": "claude", "claude.ai": "claude", "claude-ai": "claude", "claude-desktop": "claude",
                  "desktop": "claude", "claude-code": "claude-code", "code": "claude-code", "gemini": "gemini",
                  "other": "other", "any": "other", "generic": "other"}


# Exit with an error message.
def die(m):
    sys.exit("error: " + m)


def die_usage(m):
    """Usage or unknown-command error: exit 2 (clap convention)."""
    print("error: " + m, file=sys.stderr)
    sys.exit(2)


def suggest(bad, choices, n=3, cutoff=0.5):
    import difflib
    hits = difflib.get_close_matches(str(bad), sorted(set(choices)), n=n, cutoff=cutoff)
    if not hits:
        return ""
    if len(hits) == 1:
        return f"\n\nDid you mean '{hits[0]}'?"
    return "\n\nDid you mean one of: " + ", ".join(hits) + "?"


def die_unknown(kind, bad, choices, help_hint="mcp-gateway help"):
    die_usage(f"unknown {kind} '{bad}'{suggest(bad, choices)}\nSee: {help_hint}")


def _flag_value(args, flag, default=None, help_hint=""):
    """Return value after `flag` (or `flag=VALUE`); exit 2 if the flag is missing its value."""
    for i, x in enumerate(args):
        if x == "--":
            break
        if x == flag:
            if i + 1 >= len(args) or args[i + 1] == "--":
                hint = f" (see: {help_hint})" if help_hint else ""
                die_usage(f"{flag} needs a value{hint}")
            return args[i + 1]
        if x.startswith(flag + "="):
            val = x.split("=", 1)[1]
            if not val:
                hint = f" (see: {help_hint})" if help_hint else ""
                die_usage(f"{flag} needs a value{hint}")
            return val
    return default


def write_atomic(path, data, mode=0o600):
    """temp file + fsync + rename + dir fsync: a power cut leaves the old or the new file, never a torn one."""
    d = os.path.dirname(path) or "."
    os.makedirs(d, exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, mode)
    os.replace(tmp, path)
    try:
        fd = os.open(d, os.O_RDONLY)
        os.fsync(fd)
        os.close(fd)
    except OSError:
        pass


def quarantine(path):
    """Move an unreadable file aside (kept for inspection, never deleted)."""
    q = f"{path}.corrupt-{datetime.datetime.now().strftime('%Y%m%dT%H%M%S')}"
    os.replace(path, q)
    return q


def load_json_file(path, default, what):
    """Read a JSON state file. Torn/corrupt -> restore the .bak if it is good, else move it aside and start from default."""
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (ValueError, UnicodeDecodeError):
        pass
    bak = path + ".bak"
    q = quarantine(path)
    try:
        with open(bak) as f:
            data = json.load(f)
        write_atomic(path, json.dumps(data, indent=2))
        print(f"warning: {what} ({path}) was corrupt; moved to {q} and restored the last good copy", file=sys.stderr)
        return data
    except (FileNotFoundError, ValueError, UnicodeDecodeError):
        print(f"warning: {what} ({path}) was corrupt and had no good backup; moved to {q}, starting empty", file=sys.stderr)
        return default


# A name made safe for ids and hostnames.
def slug(s):
    s = re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
    return s[:30] or "pc"


# settings.json with defaults filled in.
def load():
    s = load_json_file(SETTINGS, None, "settings")
    if s is None:
        s = {}
    s.setdefault("name", "")
    s.setdefault("public_url", "")
    s.setdefault("backends", {})
    s.setdefault("clients", [])
    s.setdefault("devices", {})
    s.setdefault("role", "standalone")
    return s


# Store it, keeping a copy of the last good one.
def save(s):
    os.makedirs(HOME, exist_ok=True)
    if os.path.exists(SETTINGS):
        try:
            json.load(open(SETTINGS))          # only back up a good copy
            shutil.copy2(SETTINGS, SETTINGS + ".bak")
        except (ValueError, OSError):
            pass
    write_atomic(SETTINGS, json.dumps(s, indent=2) + "\n")


# This computer's id-style name.
def machine_name(s):
    return slug(s.get("name") or socket.gethostname())


REQUIRED_ENV = ("MCPPROXY_TOKEN", "MCPPROXY_APPROVAL_TOKEN")


def _parse_env(path):
    d = {}
    for line in open(path):
        if "=" in line and not line.startswith("#"):
            k, v = line.rstrip("\n").split("=", 1)
            d[k] = v.strip('"')
    return d


def read_env():
    """gateway.env holds the secrets. If it lost them (torn by a power cut) but the backup has them,
    use the backup: regenerating would silently break every static-token client."""
    try:
        d = _parse_env(ENVF)
    except FileNotFoundError:
        d = {}
    except (OSError, UnicodeDecodeError):
        d = {}
    if all(d.get(k) for k in REQUIRED_ENV):
        return d
    try:
        b = _parse_env(ENVF + ".bak")
    except (OSError, UnicodeDecodeError):
        return d
    if all(b.get(k) for k in REQUIRED_ENV):
        b.update({k: v for k, v in d.items() if v})
        if os.path.exists(ENVF):
            quarantine(ENVF)
        print(f"warning: {ENVF} was missing secrets; restored them from {ENVF}.bak", file=sys.stderr)
        return b
    return d


# Write gateway.env.
def write_env(d):
    out = []
    for k, v in d.items():
        v = str(v).replace('"', "'").replace("\n", " ")
        out.append(f'{k}="{v}"\n' if re.search(r"[ ()\'$`\\]", v) else f"{k}={v}\n")
    write_atomic(ENVF, "".join(out))
    if all(d.get(k) for k in REQUIRED_ENV):
        write_atomic(ENVF + ".bak", "".join(out))


# Create any missing token.
def ensure_secrets(env):
    for k in ("MCPPROXY_TOKEN", "MCPPROXY_APPROVAL_TOKEN", "OPEN_TERMINAL_API_KEY"):
        env.setdefault(k, secrets.token_urlsafe(32))


# Is this computer a hub, node or standalone?
def has_role(s, r):
    return r in (s.get("role") or "standalone").split("+")


# The environment variable name for a client or device.
def env_var(prefix, name):
    return prefix + re.sub(r"[^A-Z0-9]", "_", name.upper())


# A yes/no question on the terminal.
def ask(q, default=False, yes=False):
    if yes:
        return True
    try:
        tty = open("/dev/tty")
    except OSError:
        return default
    sys.stdout.write(f"{q} [{'Y/n' if default else 'y/N'}] "); sys.stdout.flush()
    a = tty.readline().strip().lower()
    return default if not a else a.startswith("y")


# Print the start of one numbered step.
def step(i, n, what):
    print(f"[{i}/{n}] {what} ...", end=" ", flush=True)


# ---------------------------------------------------------------- devwatch (activity hint) and the optional proxy
def load_module(name):
    """Load gateway/<name>.py: installed next to the CLI's home (HOME/<name>.py) or from the repo checkout."""
    import importlib.util
    here = os.path.dirname(os.path.realpath(CLI_FILE))
    for p in (os.path.join(os.path.dirname(here), f"{name}.py"), os.path.join(os.path.dirname(here), "gateway", f"{name}.py"),
              os.path.join(HOME, f"{name}.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location(name, p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    die(f"{name}.py is missing; re-run ./install.sh")


# ---------------------------------------------------------------- doctor
# A small HTTP request that returns (status, body) and does not raise.
def http_get(url, timeout=5, headers=None, data=None, method=None):
    import urllib.request, urllib.error
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception as e:  # noqa: BLE001 - any failure is "unreachable"
        return 0, str(e).encode()


# `tailscale status`, or None without Tailscale.
def tailscale_status():
    if not shutil.which("tailscale"):
        return None
    try:
        r = subprocess.run(["tailscale", "status", "--json"], capture_output=True, text=True, timeout=10)
        return json.loads(r.stdout)
    except Exception:  # noqa: BLE001
        return {}


# What tailscale serve and funnel currently expose.
def serve_config():
    try:
        r = subprocess.run(["tailscale", "serve", "status", "--json"], capture_output=True, text=True, timeout=10)
        return json.loads(r.stdout or "{}")
    except Exception:  # noqa: BLE001
        return {}


# Files matching a pattern.
def glob_mod(p):
    import glob
    return glob.glob(p)


# Print a titled block.
def section(title, lines):
    bar = "-" * 72
    print(f"\n{bar}\n {title}\n{bar}")
    for l in lines:
        print(l)
