"""`mcp-gateway status` and `uninstall`."""

import datetime
import json
import os
import shutil
import subprocess
import time

from .access import cmd_trust
from .base import ENVF, HOME, SETTINGS, ask, load, machine_name
from .desktop import DESKTOP_CFG, WHOAMI_NAME, claude_code_entry, default_home, desktop_pids
from .services import sctl
from .tailnet import FUNNEL_PATHS, FUNNEL_PORT, HUB_TAILNET_PATHS, LEGACY_FUNNEL_PORTS, TAILNET_PATHS, TAILNET_PORT
from .versions import version_lines


# `uninstall`: remove services, links and settings (with --dry-run and keep options).
def cmd_uninstall(args):
    yes, dry = "--yes" in args, "--dry-run" in args
    keep_data, keep_desktop = "--keep-data" in args, "--keep-desktop" in args
    s = load()
    n = machine_name(s); key = f"mcp-{n}"
    unit_dir = os.path.expanduser("~/.config/systemd/user")
    units = [f"{unit_dir}/mcp-gateway.service", f"{unit_dir}/mcp-gateway-approver.service",
             f"{unit_dir}/mcp-gateway-updater.service"]
    try:
        mine = HOME in open(units[0]).read()      # the installed service belongs to THIS home
    except FileNotFoundError:
        mine = False
    link = os.path.expanduser("~/.local/bin/mcp-gateway")
    safe_home = (os.path.isfile(SETTINGS) or os.path.isfile(ENVF)) and os.path.realpath(HOME) not in ("/", os.path.expanduser("~"))
    plan = []
    if mine: plan.append("stop + disable the mcp-gateway, approval-popup and updater services, delete their unit files")
    if mine and s.get("public_url") and shutil.which("tailscale"):
        plan.append("turn OFF only this gateway's Tailscale Funnel/serve paths (ports 443/10000/8766; other Tailscale settings untouched)")
    desk = False
    if not keep_desktop and os.path.exists(DESKTOP_CFG):
        try:
            c = json.load(open(DESKTOP_CFG))
            desk = key in c.get("mcpServers", {}) or (default_home() and WHOAMI_NAME in c.get("mcpServers", {}))
        except ValueError:
            pass
        if desk:
            plan.append(f"remove '{key}' from Claude Desktop and put back any servers moved to _disabledMcpServers (closes + reopens Desktop)")
    code = default_home() and not keep_desktop and bool(claude_code_entry())
    if code: plan.append(f"remove '{WHOAMI_NAME}' from Claude Code")
    if os.path.islink(link): plan.append(f"remove {link}")
    if not keep_data and safe_home: plan.append(f"DELETE {HOME} (config, tokens, trust list, OAuth signing key, logs, the extension folder)")
    if keep_data: plan.append(f"keep {HOME} (--keep-data)")
    if not plan:
        print("nothing to remove for this install."); return
    print("This will:"); [print("  -", x) for x in plan]
    print("Not touched: Tailscale, open-terminal, Go, dcg's own hook in Claude Code settings, the cloned repo, your Gemini connector.")
    if dry: print("\n(dry run - nothing changed)"); return
    if not ask("Continue?", False, yes): print("Aborted."); return

    # 1) Funnel: only our paths
    if mine and s.get("public_url") and shutil.which("tailscale"):
        for port in (FUNNEL_PORT,) + LEGACY_FUNNEL_PORTS:
            for pth in FUNNEL_PATHS:
                subprocess.run(["tailscale", "funnel", f"--https={port}", f"--set-path={pth}", "off"],
                               capture_output=True, text=True, timeout=60)
        if s.get("tailnet_url"):
            for pth in TAILNET_PATHS + HUB_TAILNET_PATHS:
                subprocess.run(["tailscale", "serve", f"--https={TAILNET_PORT}", f"--set-path={pth}", "off"],
                               capture_output=True, text=True, timeout=60)
        print("funnel/serve paths of this gateway turned off")
    # 2) Claude Desktop
    if desk:
        pids = desktop_pids()
        proceed = True
        if pids:
            print("Claude Desktop is running and must be closed (check no chat/task is running).")
            proceed = ask("Close Claude Desktop now?", False, yes)
            if proceed:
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
                        proceed = False
        if proceed:
            c = json.load(open(DESKTOP_CFG))
            srv = c.setdefault("mcpServers", {})
            srv.pop(key, None)
            if default_home():
                srv.pop(WHOAMI_NAME, None)
            dis = c.get("_disabledMcpServers", {})
            for name in list(dis):
                if name not in srv:
                    srv[name] = dis.pop(name)      # restore what we moved aside
            if not dis: c.pop("_disabledMcpServers", None)
            shutil.copy(DESKTOP_CFG, DESKTOP_CFG + ".bak." + datetime.datetime.now().strftime("%Y%m%d%H%M%S"))
            tmp = DESKTOP_CFG + ".tmp"
            open(tmp, "w").write(json.dumps(c, indent=2)); os.chmod(tmp, 0o600); os.replace(tmp, DESKTOP_CFG)
            print(f"Claude Desktop: removed {key}, restored servers that were moved aside")
            if pids and shutil.which("claude-desktop"):
                subprocess.Popen([shutil.which("claude-desktop")], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                print("Claude Desktop reopened")
        else:
            print("Skipped Claude Desktop (still has the gateway entry; re-run: mcp-gateway uninstall)")
    if code:
        exe = shutil.which("claude")
        if exe:
            subprocess.run([exe, "mcp", "remove", WHOAMI_NAME, "-s", "user"], capture_output=True, text=True, timeout=60)
            print(f"Claude Code: removed {WHOAMI_NAME}")
    # 3) services
    if mine:
        for u in ("mcp-gateway-updater", "mcp-gateway-approver", "mcp-gateway"):
            sctl("disable", "--now", u + ".service")
        for f in units:
            try: os.remove(f)
            except FileNotFoundError: pass
        sctl("daemon-reload")
        print("services removed")
    # 4) symlink + data (last: this script lives in HOME, fine on Linux)
    if os.path.islink(link):
        os.remove(link)
    if not keep_data and safe_home:
        shutil.rmtree(HOME)
        print(f"deleted {HOME}")
    print("\nDone. Remember to: delete the connector in Gemini, and remove the Chrome extension at chrome://extensions if you loaded it.")


# `status`: versions, backends and services.
def cmd_status(_):
    s = load()
    print(f"name: mcp-{machine_name(s)}   url: {s.get('public_url') or '(local only)'}")
    for line in version_lines(s):
        print(line)
    for u in ("mcp-gateway", "mcp-gateway-approver", "mcp-gateway-updater"):
        print(f"{u}: {sctl('is-active', u + '.service').stdout.strip()}")
    print("backends:", ", ".join(s["backends"]) or "(none)")
    print("clients:", ", ".join(s["clients"]) or "(none - OAuth/mcp-remote only)")
    cmd_trust(["list"])
