"""settings.json -> config.yaml and gateway.env: what the gateway reads, including the multi-device blocks."""

import json
import os
import re
import secrets
import socket
import stat
import sys

from .base import (CFG, EXE, HOME, IS_WINDOWS, PORT, TRUST, ensure_secrets, env_var, has_role, load, machine_name,
    read_env, save, slug, write_atomic, write_env)


# Hub resilience settings: optional top-level keys of settings.json, passed to the
# hub as written. Unset = the hub's default (docs/UPDATES.md lists them).
RESILIENCE_DURATIONS = ("device_probe_interval", "device_probe_timeout", "device_retry_for", "device_lost_after",
                        "call_timeout")


GO_DURATION = re.compile(r"(\d+(\.\d+)?(ms|s|m|h))+")


def resilience_yaml(s):
    """The extra `resilience:` lines. A bad value is said and left out (the hub then uses its default): render
    runs at every service start, so it must never stop the gateway over one of these."""
    out = []
    for k in RESILIENCE_DURATIONS:
        v = s.get(k)
        if v is None:
            continue
        if isinstance(v, str) and GO_DURATION.fullmatch(v) and re.search(r"[1-9]", v):
            out.append(f"  {k}: {v}")
        else:
            print(f'settings.json: ignoring "{k}": {v!r} is not a duration such as "5s" or "15m"', file=sys.stderr)
    n = s.get("device_down_after")
    if n is not None:
        if type(n) is int and n >= 1:
            out.append(f"  device_down_after: {n}")
        else:
            print(f'settings.json: ignoring "device_down_after": {n!r} is not a whole number of 1 or more',
                  file=sys.stderr)
    return out


def backend_cwd_yaml(b, spec):
    """`cwd`: the folder the server (and its parent process) runs in. `~` is expanded here."""
    cwd = spec.get("cwd")
    if cwd is None or cwd == "":
        return []
    if not isinstance(cwd, str):
        print(f'settings.json: ignoring "cwd" of backend {b}: it must be a folder path', file=sys.stderr)
        return []
    cwd = os.path.expanduser(cwd)
    if not os.path.isdir(cwd):      # kept anyway: the gateway marks just this backend down and says why
        print(f'settings.json: backend {b}: cwd "{cwd}" does not exist or is not a folder', file=sys.stderr)
    return ["    cwd: " + json.dumps(cwd, ensure_ascii=False)]


def backend_probe_yaml(b, spec):
    """`probe`: {"tool": NAME, "arguments": {...}, "interval": "5m"}, a cheap read-only call the health check makes.
    A bad one is said and left out: render runs at every service start and must not stop the gateway."""
    p = spec.get("probe")
    if p is None:
        return []
    why = None
    if not isinstance(p, dict) or not isinstance(p.get("tool"), str) or not p["tool"]:
        why = 'it needs a "tool" name'
    elif not isinstance(p.get("arguments", {}), dict):
        why = '"arguments" must be an object'
    elif "interval" in p and not (isinstance(p["interval"], str) and GO_DURATION.fullmatch(p["interval"])):
        why = '"interval" must be a duration such as "30s" or "5m"'
    if why:
        print(f'settings.json: ignoring "probe" of backend {b}: {why}', file=sys.stderr)
        return []
    keep = {k: p[k] for k in ("tool", "arguments", "interval") if k in p}
    return ["    probe: " + json.dumps(keep, ensure_ascii=False)]


def desktop_ssh_agent():
    """The desktop's SSH agent socket (GNOME's gcr, older gnome-keyring), when it exists.

    0.1.3: the user manager's SSH_AUTH_SOCK can point at gpg-agent, which holds no keys on GNOME, so `ssh`
    from a chat's shell failed ("Permission denied (publickey)") while the same command worked in a
    terminal. Only set for the terminal backend, only when the setting has no SSH_AUTH_SOCK of its own
    (`backend add terminal ... ` with env, or settings.json, overrides it). Undo: delete this function's call.
    """
    if IS_WINDOWS:
        return ""
    run = os.environ.get("XDG_RUNTIME_DIR")      # set by systemd for the service; no guess without it
    if not run:
        return ""
    for p in (f"{run}/gcr/ssh", f"{run}/keyring/ssh"):
        try:
            if stat.S_ISSOCK(os.stat(p).st_mode):
                return p
        except OSError:
            pass
    return ""


def render(quiet=False):
    """settings.json -> gateway.env + config.yaml (both written atomically; runs at every service start)."""
    s = load()
    if has_role(s, "hub"):
        fold_pair_results(s)
    env = read_env()
    ensure_secrets(env)
    name = machine_name(s)
    env["MCP_SERVER_NAME"] = f"mcp-{name}"
    env["MCP_LABEL"] = f"{name.upper()} (hostname {socket.gethostname()})"
    if s.get("public_url"):
        env["MCP_PUBLIC_URL"] = s["public_url"]
    else:
        env.pop("MCP_PUBLIC_URL", None)
    if md_enabled(s):
        env["MCP_INSTRUCTIONS"] = (
            f"This is a hub ({name.upper()}) that fronts several computers: {', '.join(md_labels(s))}. "
            "Every tool has ONE name and an optional `device` argument. A chat uses one computer unless the user "
            "names another: never guess the computer. If a tool result says no computer is chosen yet and gives a "
            "session code, call device_whoami with that code if you have that tool (search your tools for it), then "
            "repeat the call; if you do not have it, do what that result says (repeat the call to use the user's "
            "default computer, or ask the user if there is none). "
            "Every result starts with \"Ran on <computer>\"; tell the user which computer it ran on. "
            "devices_probe asks every computer one read-only question (does a path exist, list a folder, first lines "
            "of a file, hostname) in one call. "
            "Call devices_list to see the computers and which one this chat uses.")
    elif s.get("devices"):
        env["MCP_INSTRUCTIONS"] = (
            f"This is a hub ({name.upper()}) that fronts several computers. Every tool name starts with the device it "
            "runs on and its description says [RUNS ON: <device>]. Use only the tools of the computer the user asked "
            f"for. Tools without a device prefix run on the hub itself ({name.upper()}). Call gateway_status to see "
            "which devices are online.")
    else:
        env.pop("MCP_INSTRUCTIONS", None)
    pin = update_pin(s)
    if pin:
        env["MCPGW_UPDATE_PIN"] = pin
    else:
        env.pop("MCPGW_UPDATE_PIN", None)
    for c in s["clients"]:
        env.setdefault("CLIENT_TOKEN_" + c.upper().replace("-", "_"), secrets.token_urlsafe(32))
    q = json.dumps
    y = ["# generated by `mcp-gateway render` - edit with the CLI, not by hand",
         f"role: {s.get('role') or 'standalone'}",
         f"listen: 127.0.0.1:{PORT}", "", "inbound:", "  mode: static", "  token: ${MCPPROXY_TOKEN}"]
    if s["clients"]:
        y.append("  tokens:")
        y += [f"    {c}: ${{CLIENT_TOKEN_{c.upper().replace('-', '_')}}}" for c in s["clients"]]
    y += ["", "backends:" + ("" if (s["backends"] or s.get("devices")) else " {}")]
    for b, spec in s["backends"].items():
        y += [f"  {b}:", "    transport: stdio", "    command: " + q(spec["command"])]
        y += backend_cwd_yaml(b, spec) + backend_probe_yaml(b, spec)
        if spec.get("optional"):
            y.append("    optional: true")
        if spec.get("hint"):
            y.append("    hint: " + q(spec["hint"]))
        if spec.get("precheck"):
            y.append("    precheck: " + q(spec["precheck"]))
        envs = dict(spec.get("env", {}))
        if b == "terminal":
            envs.setdefault("OPEN_TERMINAL_API_KEY", "${OPEN_TERMINAL_API_KEY}")
            sock = desktop_ssh_agent()
            if sock and "SSH_AUTH_SOCK" not in envs:
                envs["SSH_AUTH_SOCK"] = sock
        if envs:
            y.append("    env:")
            for k, v in envs.items():
                if not v.startswith("${"):
                    var = re.sub(r"[^A-Z0-9]", "_", f"BACKEND_{b}_{k}".upper())
                    env[var] = v
                    v = "${" + var + "}"
                y.append(f"      {k}: {v}")
    for d, spec in (s.get("devices") or {}).items():
        tv = spec.get("token_var") or env_var("DEVICE_TOKEN_", d)
        y += [f"  {d}:", "    transport: streamable-http", "    kind: device", "    url: " + q(spec["url"]),
              "    label: " + q(spec.get("label") or d.upper())]
        if spec.get("health_url"):
            y.append("    health_url: " + q(spec["health_url"]))
        y += ["    headers:", f"      Authorization: \"Bearer ${{{tv}}}\""]
    y += ["", "policy:"]
    if "terminal" in s["backends"]:
        y += [f"  command_guard_bin: {HOME}/bin/dcg{EXE}", "  command_guard_tools:",
              "    - terminal/run_command", "    - terminal/send_process_input", "    - terminal/send_user_terminal_input"]
    y += ["  session_approval: true", "  session_ttl: 1h", f"  session_trust_file: {TRUST}", "  approval_tools:", "",
          "approvals:", "  timeout: 5m", "  api_token: ${MCPPROXY_APPROVAL_TOKEN}", "", f"wal_dir: {HOME}/sessions", "",
          "resilience:", f"  backend_timeout: {s.get('backend_timeout', '10s')}", "  retry_max: 5m",
          f"  status_file: {HOME}/backend-status.json", f"  catalog_dir: {HOME}/catalogs",
          f"  device_state_file: {HOME}/device-state.json",
          "  approver_heartbeat: 20s", f"  notify: {'false' if s.get('notify') is False else 'true'}"]
    y += resilience_yaml(s)
    if s.get("public_url"):
        y += ["", "auth_server:", f"  issuer: {s['public_url']}", f"  signing_key_file: {HOME}/oauth-signing-key.pem",
              f"  clients_file: {HOME}/oauth-clients.json", f"  refresh_file: {HOME}/oauth-refresh.json",
              "  access_token_ttl: 12h"]
        y += auth_extra_yaml(s)
    y += multidevice_yaml(s, name)
    y += web_yaml(s)
    y += ["", "trace:", f"  dir: {HOME}/debug"]
    if has_role(s, "hub"):
        y += ["", "pairing:", f"  codes_dir: {PAIR_CODES}", f"  results_dir: {PAIR_RESULTS}",
              f"  hub_name: {q(name)}",
              f"  join_url: {q(s.get('tailnet_url') or os.environ.get('MCPGW_TAILNET_URL', ''))}"]
    write_env(env)
    write_atomic(CFG, "\n".join(y) + "\n")
    return s


# ---------------------------------------------------------------- multi-device settings
# settings.json "multidevice": {...}. Every key is optional; these are the defaults.
MD_DEFAULTS = {
    "enabled": "auto",        # "auto" = on when 2+ devices are paired to this hub; true / false to force
    "footer": True,           # "Ran on <computer>. Allowed in this chat: ..." under every result
    "picker_seconds": 60,     # how long the "Use THIS computer?" popups wait (no answer = nothing runs)
    "first_call": "popup",    # a chat with no computer is always answered at once with a session code; "popup" also
                              # shows "Use THIS computer?" on every online computer meanwhile, "code" shows none
    "code_seconds": 900,      # lifetime of the session code in a refusal (single use; 15 minutes)
    "init_code_hours": 12,    # lifetime of the session code in the hub's instructions (single use, kept across hub restarts)
    "sticky_hours": 4,        # name the last computer of the same sign-in as a suggestion in the refusal (0 = off);
                              # never used to choose it
    "scope_idle_hours": 336,  # forget a chat's computer after this long without use (14 days; was 12 h until
                              # 0.1.4, which made chats lose their computer overnight)
    "watchdog": True,         # collect the activity hints of `mcp-gateway devwatch` (shown in gateway_status; never chooses)
    "hint_high": 0.7,         # activity-hint thresholds, kept for old configs: hints never choose a computer
    "hint_low": 0.3,
    "resume": True,           # a chat keeps its computer across a hub restart
    "hub_label": "",          # display name of the hub itself as a computer (default: its name)
    "default_device": "",     # the computer a chat runs on when it does not report its own (device_whoami);
                              # a choice, never "last used". "" = none (the chat is asked). The website can change it.
    "mode": "relaxed",        # "relaxed": a chat moves between ENROLLED computers with no popup; "strict": a popup
                              # for every new computer in a chat. Either way only `pair` / the website enrols one.
    "popup_delay_seconds": 20,  # strict mode: how long a new chat may take to report its computer (device_whoami)
                              # before the "Use THIS computer?" popups show (0 = at once)
}


MD_MODES = ("relaxed", "strict")


REPO_URL = "https://github.com/harshp2008/mcp-gateway"   # what a fresh computer clones (the website's Add-a-device page)


HUB_PREFS = f"{HOME}/hub-prefs.json"   # what the website (or `devices default/mode`) chose; wins over settings.json


# The several-computers settings with defaults.
def md_settings(s):
    m = s.get("multidevice") if isinstance(s.get("multidevice"), dict) else {}
    out = dict(MD_DEFAULTS)
    for k, v in m.items():
        if k not in MD_DEFAULTS:
            continue
        d = MD_DEFAULTS[k]
        if k == "enabled" and (isinstance(v, bool) or v == "auto"):
            out[k] = v
        elif isinstance(d, bool) and isinstance(v, bool):
            out[k] = v
        elif isinstance(d, (int, float)) and not isinstance(d, bool) and isinstance(v, (int, float)) and not isinstance(v, bool):
            out[k] = v
        elif isinstance(d, str) and k != "enabled" and isinstance(v, str):
            out[k] = v
    return out


def md_enabled(s):
    """Same rule as the gateway (cmd/mcpproxyd/devices.go multiDeviceOn): on when 2+ devices are paired."""
    e = md_settings(s)["enabled"]
    if isinstance(e, bool):
        return e
    return len(s.get("devices") or {}) >= 2


# The names of the computers a chat can choose from.
def md_labels(s):
    out = [(spec.get("label") or d.upper()) for d, spec in sorted((s.get("devices") or {}).items())]
    if s.get("backends"):
        out.append(md_settings(s)["hub_label"] or machine_name(s).upper())
    return sorted(out)


# That section of config.yaml.
def multidevice_yaml(s, name):
    m = md_settings(s)
    q = json.dumps
    y = ["", "multidevice:"]
    if isinstance(m["enabled"], bool):
        y.append(f"  enabled: {'true' if m['enabled'] else 'false'}")
    sticky = "-1s" if m["sticky_hours"] <= 0 else f"{int(m['sticky_hours'] * 60)}m"
    y += [f"  hub_device: {q(name)}", f"  hub_label: {q(m['hub_label'] or name.upper())}",
          f"  scope_file: {HOME}/device-scopes.json", f"  sticky_file: {HOME}/device-sticky.json",
          f"  scope_idle: {max(1, int(m['scope_idle_hours'] * 60))}m",
          f"  sticky_ttl: {sticky}",
          f"  picker_timeout: {min(300, max(5, int(m['picker_seconds'])))}s",
          f"  code_ttl: {min(3600, max(10, int(m['code_seconds'])))}s",
          f"  init_code_ttl: {int(min(72, max(1, float(m['init_code_hours']))) * 60)}m",
          f"  code_file: {HOME}/device-codes.json",
          f"  first_call: {'code' if m['first_call'] == 'code' else 'popup'}",
          f"  footer: {'true' if m['footer'] else 'false'}",
          f"  watchdog: {'true' if m['watchdog'] else 'false'}",
          f"  resume: {'true' if m['resume'] else 'false'}",
          f"  hint_high: {min(1.0, max(0.05, float(m['hint_high'])))}",
          f"  hint_low: {min(1.0, max(0.01, float(m['hint_low'])))}",
          f"  mode: {m['mode'] if m['mode'] in MD_MODES else 'strict'}",
          f"  prefs_file: {HUB_PREFS}",
          f"  popup_delay: {int(min(120, max(0, m['popup_delay_seconds'])) * 1000) or 1}ms"]
    d = find_device(s, m["default_device"]) if m["default_device"] else None
    if d:
        y.append(f"  default_device: {q(d)}")
    return y


def web_yaml(s):
    """The hub's website (/hub on the tailnet-only port). On for a hub with a tailnet URL; "web": false turns it off.
    settings.json "web_allowed_logins": ["me@example.com"] limits it to those Tailscale logins (default: anyone
    signed in to this tailnet; tagged machines never have a login and are always refused). "repo_branch": "x" makes
    the Add-a-device page clone that branch (default: the repository's default branch)."""
    origin = (s.get("tailnet_url") or "").rstrip("/")
    if not has_role(s, "hub") or s.get("web") is False or not origin.startswith("https://"):
        return []
    q = json.dumps
    y = ["", "web:", f"  origin: {q(origin)}", f"  repo_url: {q(s.get('repo_url') or REPO_URL)}", "  restart_on_join: true"]
    br = s.get("repo_branch")
    if isinstance(br, str) and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]{0,99}", br):   # the branch a fresh computer clones
        y.append(f"  repo_branch: {q(br)}")
    if s.get("public_url"):
        y.append(f"  connector_url: {q(s['public_url'].rstrip('/') + '/mcp')}")
    logins = [x for x in (s.get("web_allowed_logins") or []) if isinstance(x, str) and x.strip()]
    if logins:
        y.append("  allowed_logins:")
        y += [f"    - {q(x.strip())}" for x in logins]
    return y


def auth_extra_yaml(s):
    """OAuth extras from settings.json (section H). All optional; the daemon's defaults apply when absent:
    CIMD on, allowlist = claude.ai, DCR clients unused for 30 days pruned.
      "oauth_client_mode": "dcr"   turns CIMD off (clients must register automatically)
      "cimd_hosts": ["example.com"] extra hosts allowed to publish client identity documents
      "dcr_prune_days": 0           never prune registered clients
      "oauth": {"connect_window": false}   new sign-ins without opening a connect window first (default: on)"""
    y = []
    if s.get("oauth_client_mode") == "dcr":
        y.append("  cimd: false")
    if connect_window_off(s):
        y.append("  connect_window: false")
    hosts = [h for h in (s.get("cimd_hosts") or []) if isinstance(h, str) and re.fullmatch(r"[A-Za-z0-9.-]+", h)]
    if hosts:
        y += ["  cimd_hosts:"] + [f"    - {h.lower()}" for h in hosts]
    if isinstance(s.get("dcr_prune_days"), int) and s["dcr_prune_days"] >= 0:
        y.append(f"  dcr_prune_days: {s['dcr_prune_days']}")
    return y


PAIR_CODES = f"{HOME}/pairing/codes"


PAIR_RESULTS = f"{HOME}/pairing/results"


def fold_pair_results(s):
    """Hub: devices paired by the gateway (POST /pair/register) wait in pairing/results/<name>.json.
    Move each into settings (device) + gateway.env (its token). Idempotent; returns the names folded."""
    import glob
    done = []
    for f in sorted(glob.glob(f"{PAIR_RESULTS}/*.json")):
        try:
            r = json.load(open(f))
            name = slug(r["name"])
            token = r["token"]
        except (ValueError, KeyError, OSError):
            print(f"warning: unreadable pairing result {f}; ignored", file=sys.stderr)
            continue
        var = env_var("DEVICE_TOKEN_", name)
        env = read_env()
        env[var] = token
        write_env(env)
        s.setdefault("devices", {})[name] = {"url": r["url"], "health_url": r.get("health_url", ""),
                                             "label": r.get("label") or name.upper(), "token_var": var,
                                             "paired_at": r.get("paired_at", "")}
        save(s)
        os.remove(f)          # its token now lives only in gateway.env (mode 600)
        done.append(name)
    return done


# ---------------------------------------------------------------- versions and updates
SEMVER_RE = re.compile(r"^v?[0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}(-[0-9A-Za-z.-]{1,40})?(\+[0-9A-Za-z.-]{1,40})?$")


# The pinned version, or "".
def update_pin(s):
    u = s.get("update") if isinstance(s.get("update"), dict) else {}
    p = str(u.get("pin") or "").strip()
    return p.lstrip("v") if SEMVER_RE.match(p) else ""


def find_device(s, name):
    """A paired device by id or display name ("Laptop 1" = "laptop-1"); None if unknown."""
    n = re.sub(r"[^a-z0-9]", "", (name or "").lower())
    for d, spec in (s.get("devices") or {}).items():
        if n and n in (re.sub(r"[^a-z0-9]", "", d), re.sub(r"[^a-z0-9]", "", (spec.get("label") or "").lower())):
            return d
    return None


# ---------------------------------------------------------------- the connect window (audit D5)
# A hub's /authorize is on the public internet (Funnel) and every new sign-in raises an approval popup, so a
# stranger could add the hub's URL in their own Claude account and get a popup that looks like the owner's own.
# With the connect window on (the default), /authorize raises a popup only while the owner has opened a window;
# outside it the browser gets a plain page and nobody is asked. Refresh tokens and connected chats need no window.
# The gateway keeps the window in memory (a restart closes it); these commands talk to it over the approvals API.

def connect_window_off(s):
    """settings.json "oauth": {"connect_window": false} turns the gate off (default on)."""
    o = s.get("oauth")
    return isinstance(o, dict) and o.get("connect_window") is False
