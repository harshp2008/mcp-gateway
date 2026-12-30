"""`mcp-gateway desktop`: wiring Claude Desktop (and device_whoami in Claude Code) to the gateway."""

import datetime
import json
import os
import shutil
import subprocess
import sys
import time

from .backends import KNOWN_BACKENDS
from .base import HOME, PORT, ask, die, has_role, load, machine_name, read_env, save, slug
from .render import render
from .services import restart


# ---------------------------------------------------------------- Claude Desktop
DESKTOP_CFG = os.path.expanduser("~/.config/Claude/claude_desktop_config.json")


# The running Claude Desktop processes.
def desktop_pids():
    out = subprocess.run(["ps", "-eo", "pid,comm", "--no-headers"], capture_output=True, text=True).stdout
    return [int(l.split()[0]) for l in out.splitlines() if l.split()[1:] == ["claude-desktop"]]


def preset_of(spec):
    """Which built-in backend preset (terminal/figcraft) does this Desktop entry duplicate?"""
    base = os.path.basename((spec.get("command") or "")) + " " + " ".join(spec.get("args") or [])
    if "open-terminal" in base:
        return "terminal"
    if "figcraft" in base:
        return "figcraft"
    return None


# Is this MCP server entry one that points at a gateway?
def is_gateway_entry(name, spec):
    blob = json.dumps(spec)
    return name.startswith("mcp-") or "127.0.0.1:%d" % PORT in blob or ".ts.net" in blob and "mcp-remote" in blob


def close_desktop(yes, again):
    """Ask, then close Claude Desktop. Returns (may_edit_config, was_running)."""
    pids = desktop_pids()
    if not pids:
        return True, False
    print("\nClaude Desktop is running and must be closed to change its config.")
    print("Check it first: no chat/task running, nothing unsaved (it will be reopened afterwards).")
    if not ask("Close Claude Desktop now?", False, yes):
        print(f"Not touching Desktop. Re-run `{again}` when ready."); return False, True
    for pid in pids:
        try: os.kill(pid, 15)
        except ProcessLookupError: pass
    for _ in range(30):
        if not desktop_pids(): break
        time.sleep(0.5)
    if desktop_pids():
        if ask("Still running. Force-quit it?", False, yes):
            for pid in desktop_pids():
                try: os.kill(pid, 9)
                except ProcessLookupError: pass
            time.sleep(1)
        else:
            print("Aborted, nothing changed."); return False, True
    return True, True


# Start Claude Desktop again.
def open_desktop():
    exe = shutil.which("claude-desktop")
    if exe:
        subprocess.Popen([exe], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
        print("Claude Desktop relaunched.")
    else:
        print("Start Claude Desktop yourself (launcher not found).")


def write_desktop_cfg(cfg):
    """Back up, write atomically, read back; any failure puts the backup back."""
    bak = DESKTOP_CFG + ".bak." + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    shutil.copy2(DESKTOP_CFG, bak)
    tmp = DESKTOP_CFG + ".tmp"
    try:
        with open(tmp, "w") as f:
            os.chmod(tmp, 0o600)
            f.write(json.dumps(cfg, indent=2)); f.flush(); os.fsync(f.fileno())
        os.replace(tmp, DESKTOP_CFG)
        json.load(open(DESKTOP_CFG))
    except BaseException:
        shutil.copy2(bak, DESKTOP_CFG)
        print(f"Writing the Claude Desktop config failed; restored it from {bak}", file=sys.stderr)
        raise


# ---------------------------------------------------------------- wiring device_whoami into the Claude apps
WHOAMI_NAME = "device-whoami"


# Is this the real install (not a test or second home)?
def default_home():
    return os.path.realpath(HOME) == os.path.realpath(os.path.expanduser("~/.mcp-gateway"))


def whoami_wanted(s):
    """A device of a hub, or a hub someone sits at. A test home never edits the real apps' configs."""
    if not default_home():
        return False
    if has_role(s, "node"):
        return True
    return (has_role(s, "hub") and s.get("approver") != "remote"
            and bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.path.exists(DESKTOP_CFG)))


# The MCP server entry that tells a chat which computer it is typed on.
def whoami_entry():
    # No MCPGW_WHOAMI_DEVICE: the server reads this computer's device name from settings.json.
    return {"command": "python3", "args": ["-I", f"{HOME}/bin/mcp-gateway", "whoami-server"]}


# Is that entry already there unchanged?
def same_entry(spec):
    want = whoami_entry()
    return bool(spec) and all(spec.get(k) == v for k, v in want.items()) and not spec.get("env")


# Claude Code's configuration file.
def claude_code_cfg():
    d = os.environ.get("CLAUDE_CONFIG_DIR")
    return os.path.join(d or os.path.expanduser("~"), ".claude.json")


# The whoami entry in it, if any.
def claude_code_entry():
    try:
        return (json.load(open(claude_code_cfg())).get("mcpServers") or {}).get(WHOAMI_NAME)
    except (OSError, ValueError, AttributeError):
        return None


# Add the whoami server to Claude Code.
def wire_claude_code():
    path, exe = claude_code_cfg(), shutil.which("claude")
    if not exe or not os.path.isfile(path):
        print(f"Claude Code: skipped ({'no `claude` command on PATH' if not exe else path + ' not found'}).")
        return
    old = claude_code_entry()
    if same_entry(old):
        print(f"Claude Code: {WHOAMI_NAME} already there."); return
    bak = path + ".bak." + datetime.datetime.now().strftime("%Y%m%d%H%M%S")
    shutil.copy2(path, bak)
    want = whoami_entry()
    try:
        if old:
            subprocess.run([exe, "mcp", "remove", WHOAMI_NAME, "-s", "user"], capture_output=True, text=True, timeout=60)
        r = subprocess.run([exe, "mcp", "add", WHOAMI_NAME, "-s", "user", "--", want["command"], *want["args"]],
                           capture_output=True, text=True, timeout=60)
        ok, why = r.returncode == 0 and same_entry(claude_code_entry()), (r.stderr or r.stdout).strip()[:200]
    except (OSError, subprocess.TimeoutExpired) as e:
        ok, why = False, str(e)
    if ok:
        print(f"Claude Code: added {WHOAMI_NAME} ({path}; backup {bak}).")
    else:
        shutil.copy2(bak, path)
        print(f"Claude Code: could not add {WHOAMI_NAME}; restored {path}. {why}")


# Add the whoami server to Claude Desktop.
def wire_whoami_desktop(yes):
    if not os.path.exists(DESKTOP_CFG) and not shutil.which("claude-desktop"):
        print("Claude Desktop not found - skipping."); return
    try:
        cfg = json.load(open(DESKTOP_CFG)) if os.path.exists(DESKTOP_CFG) else {}
    except ValueError:
        die(f"{DESKTOP_CFG} is not valid JSON; fix it first")
    if same_entry((cfg.get("mcpServers") or {}).get(WHOAMI_NAME)):
        print(f"Claude Desktop: {WHOAMI_NAME} already there."); return
    print(f"\nClaude Desktop config: {DESKTOP_CFG}\n  will add:    {WHOAMI_NAME}  (tells the hub which computer a chat is on)")
    go, running = close_desktop(yes, "mcp-gateway desktop --whoami-only")
    if not go:
        return
    try:
        if not os.path.exists(DESKTOP_CFG):
            os.makedirs(os.path.dirname(DESKTOP_CFG), exist_ok=True)
            open(DESKTOP_CFG, "w").write("{}")
        cfg = json.load(open(DESKTOP_CFG))     # Desktop may rewrite it on exit
        cfg.setdefault("mcpServers", {})[WHOAMI_NAME] = whoami_entry()
        write_desktop_cfg(cfg)
        print(f"Claude Desktop configured: {WHOAMI_NAME}")
    finally:
        if running:
            open_desktop()


# `desktop`: move Claude Desktop's local servers behind the gateway and connect it.
def cmd_desktop(args):
    yes = "--yes" in args
    keep = "--keep-duplicates" in args
    s = load()
    whoami = whoami_wanted(s)
    if whoami:
        wire_claude_code()
    if "--whoami-only" in args:
        if whoami:
            wire_whoami_desktop(yes)
        else:
            print("device_whoami is only for a device of a hub, or a hub with a screen. Nothing changed.")
        return
    if not os.path.exists(DESKTOP_CFG) and not shutil.which("claude-desktop"):
        print("Claude Desktop not found - skipping (https://claude.ai/download)."); return
    if not os.path.exists(DESKTOP_CFG):
        os.makedirs(os.path.dirname(DESKTOP_CFG), exist_ok=True)
        open(DESKTOP_CFG, "w").write("{}")
    try:
        cfg = json.load(open(DESKTOP_CFG))
    except ValueError:
        die(f"{DESKTOP_CFG} is not valid JSON; fix it first")
    s = load(); n = machine_name(s); key = f"mcp-{n}"
    servers = cfg.setdefault("mcpServers", {})

    # token for Desktop (created once)
    cvar = "CLIENT_TOKEN_CLAUDE_DESKTOP"
    if "claude-desktop" not in s["clients"]:
        s["clients"].append("claude-desktop"); save(s); render()
    tok = read_env()[cvar]

    # other servers already configured in Desktop -> import into the gateway
    importable, dupes, skipped = {}, [], []
    for name, spec in list(servers.items()):
        if name == key or is_gateway_entry(name, spec) or "whoami-server" in (spec.get("args") or []):
            continue
        if "command" not in spec:
            skipped.append(name); continue
        pre = preset_of(spec)
        if pre:
            dupes.append(name)               # covered by a built-in preset
            if pre not in s["backends"] and pre in KNOWN_BACKENDS:
                importable[pre] = {"command": KNOWN_BACKENDS[pre][1](), **KNOWN_BACKENDS[pre][2]}
        else:
            importable[slug(name)] = {"command": [spec["command"]] + list(spec.get("args") or []),
                                      **({"env": spec["env"]} if spec.get("env") else {})}
            dupes.append(name)
    print(f"\nClaude Desktop config: {DESKTOP_CFG}")
    print(f"  will add:    {key}  (-> this gateway)")
    if whoami: print(f"  will add:    {WHOAMI_NAME}  (tells the hub which computer a chat is on)")
    if importable: print("  will import into the gateway:", ", ".join(importable))
    if skipped: print("  can't import (not a local command server, left untouched):", ", ".join(skipped))
    remove = False
    if dupes and not keep:
        print("  these are now ALSO reachable through the gateway (duplicates):", ", ".join(dupes))
        remove = ask("Move the duplicates out of Claude Desktop (reversible, kept under _disabledMcpServers)?", True, yes)

    go, running = close_desktop(yes, "mcp-gateway desktop")
    if not go:
        return
    try:
        # Desktop may rewrite config on exit: re-read
        try: cfg = json.load(open(DESKTOP_CFG)); servers = cfg.setdefault("mcpServers", {})
        except ValueError: pass

        # apply
        for b, spec in importable.items():
            s["backends"][b] = spec
        save(s); render(); restart()
        servers[key] = {"command": "npx", "args": ["-y", "mcp-remote", f"http://127.0.0.1:{PORT}/mcp",
                        "--header", "Authorization: Bearer ${GW_AUTH}"], "env": {"GW_AUTH": tok}}
        if whoami:
            servers[WHOAMI_NAME] = whoami_entry()
        if remove:
            dis = cfg.setdefault("_disabledMcpServers", {})
            for name in dupes:
                if name in servers: dis[name] = servers.pop(name)
        write_desktop_cfg(cfg)
    except BaseException:
        if running:
            open_desktop()        # never leave the user without the app they had open
        raise
    print(f"Claude Desktop configured: {key}" + (f" + {WHOAMI_NAME}" if whoami else "")
          + (f"; moved out: {', '.join(dupes)}" if remove else ""))
    if running or ask("Open Claude Desktop now?", True, yes):
        open_desktop()
        print("First use pops an approval on this PC -> 'Trust this client'.")
