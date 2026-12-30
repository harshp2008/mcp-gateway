"""`mcp-gateway doctor`: a read-only check of everything, with the fix for each problem."""

import json
import os
import shutil
import subprocess
import sys

from .base import (CFG, CLI_FILE, ENVF, EXE, HOME, IS_WINDOWS, PORT, REQUIRED_ENV, SETTINGS, TRUST, _parse_env,
    glob_mod, has_role, http_get, load, load_module, machine_name, read_env, serve_config, tailscale_status)
from .devices import device_status_map, md_prefs
from .remote_approver import REMOTE_DIR
from .render import connect_window_off, md_enabled, md_labels, md_settings, web_yaml
from .services import sctl, services
from .trace import TRACE_FILE, trace_state
from .versions import installed_version


def scope_counts():
    """(chats with a device scope, with a computer chosen) from device-scopes.json; no ids are read out."""
    try:
        sc = json.load(open(f"{HOME}/device-scopes.json")).get("scopes") or {}
    except (OSError, ValueError, AttributeError):
        return 0, 0
    return len(sc), sum(1 for v in sc.values() if isinstance(v, dict) and v.get("allowed"))


# Doctor checks for using several computers.
def doctor_multidevice(s, rec, ts_status):
    m = md_settings(s)
    on = md_enabled(s)
    vals = ", ".join(f"{k}={json.dumps(v)}" for k, v in m.items())
    if on:
        rec("ok", f"multi-device: ON ({len(md_labels(s))} computers: {', '.join(md_labels(s))}). "
                  "It is a seatbelt against the wrong computer, not a security boundary.")
    else:
        why = ("\"enabled\": false in settings.json" if m["enabled"] is False else
               "turns on by itself when 2 or more devices are paired to a hub")
        rec("ok", f"multi-device: off ({why}); everything works as with one computer")
    rec("ok", f"multi-device settings (settings.json \"multidevice\"): {vals}")
    st = device_status_map()
    for d, spec in sorted((s.get("devices") or {}).items()):
        b = st.get(d, {})
        lab = spec.get("label") or d.upper()
        if b.get("state") == "down":
            seen = (b.get("last_seen") or "")[:16].replace("T", " ")
            rec("warn", f"computer {d} ({lab}): OFFLINE" + (f", last seen {seen}" if seen else ""),
                "start it, or check Tailscale on it (tailscale status)")
        else:
            rec("ok", f"computer {d} ({lab}): {'online' if b.get('state') == 'up' else 'not checked yet'}")
    if on:
        total, bound = scope_counts()
        rec("ok", f"chats with a device scope: {total} ({bound} with a computer chosen)")
        if ts_status not in (None, {}) and (has_role(s, "hub") or has_role(s, "node")):
            sc = serve_config()
            web = json.dumps(sc.get("Web") or {})
            if sc and "/device" not in web:
                rec("warn", "multi-device is on but the tailnet port does not carry /device yet (device popups and "
                            "device_whoami cannot reach this computer)", f"mcp-gateway role {s.get('role')}   (re-applies the tailnet paths)")
    try:
        dw = load_module("devwatch")
        w = dw.make_watch()
        for k, v in w.available().items():
            bad = v.startswith(("MISSING", "not available", "not supported"))
            rec("warn" if bad and on and m["watchdog"] else "ok", f"activity hint (devwatch) {k}: {v}",
                "nothing to do: the hub then relies on the popup" if bad else "")
    except SystemExit:
        rec("warn", "devwatch.py missing (activity hints off)", "./install.sh")
    on_t, until = trace_state()
    rec("ok", "debug trace: " + (f"ON until {until.astimezone().strftime('%Y-%m-%d %H:%M')} ({TRACE_FILE})" if on_t
                                 else "off (mcp-gateway debug trace on, to check what your apps send)"))
    try:
        load_module("devwatch_proxy").doctor(HOME, rec)
    except SystemExit:
        pass
    if sys.platform.startswith("win"):
        rec("warn", "Windows: the node role was written but NOT tested on a real Windows machine",
            "report problems; Linux is the tested platform")


def doctor_hub(s, rec):
    """Hub: reachable by its devices on the tailnet, pairing open, its website, its devices."""
    url = (s.get("tailnet_url") or "").rstrip("/")
    if not url:
        rec("FAIL", "the hub has no tailnet address yet: devices cannot reach or join it", "mcp-gateway role hub")
    else:
        code, body = http_get(url + "/pair/info", timeout=8)
        if code == 200:
            rec("ok", f"devices can reach the hub and join it: {url}")
        else:
            rec("FAIL", f"the hub's tailnet address does not answer ({url}/pair/info: HTTP {code})",
                "mcp-gateway role hub   (re-applies `tailscale serve` for the hub's paths)")
        if web_yaml(s):
            rec("ok", f"hub website (tailnet only): {url}/hub/  (Add device, approvals, chats, settings)")
        elif s.get("web") is False:
            rec("ok", "hub website off (\"web\": false in settings.json)")
    devs = s.get("devices") or {}
    if not devs:
        rec("warn", "no laptop is paired to this hub yet", "on the laptop: mcp-gateway setup laptop   (code here: mcp-gateway pair)")
    else:
        rec("ok", f"{len(devs)} computer(s) paired: " + ", ".join(sorted(devs)))
        if len(devs) >= 2:
            d, _mode = md_prefs(s)
            if not d:
                rec("warn", "no default computer: a chat that does not say which computer is asked every time",
                    'mcp-gateway devices default NAME   (or the website\'s Settings)')
    if not s.get("backends") and not devs:
        rec("warn", "this hub has no tools and no devices: Claude would see nothing", "mcp-gateway pair")


# Doctor checks for a computer joined to a hub.
def doctor_node(s, rec):
    hub = s.get("hub") or {}
    var = "CLIENT_TOKEN_" + f"hub-{hub.get('name') or ''}"[:31].upper().replace("-", "_")
    if read_env().get(var):
        rec("ok", f"the hub's credential is here (this computer is '{hub.get('device') or machine_name(s)}' on the hub)")
    else:
        rec("FAIL", "the hub's credential is missing here: the hub cannot call this computer",
            "get a code on the hub (mcp-gateway pair), then here: mcp-gateway setup laptop")


# Doctor checks for approval popups on this and other computers.
def doctor_approvals(s, rec):
    remotes = sorted(os.path.basename(f)[:-4] for f in glob_mod(os.path.join(REMOTE_DIR, "*.env")))
    for n in remotes:
        act = sctl("is-active", f"mcp-gateway-approver-{n}.service").stdout.strip()
        if act == "active":
            rec("ok", f"this computer shows the popups of the hub '{n}'")
        else:
            rec("warn", f"the popups of the hub '{n}' are set up here but not running ({act or 'stopped'}); they need "
                        "you logged in to the desktop", f"systemctl --user restart mcp-gateway-approver-{n}")
    if s.get("approver") == "remote" and has_role(s, "hub"):
        rec("ok", "this hub's popups are answered on another computer (`setup laptop` there shows them); with none "
                  "running, every request that needs a click is refused")
    if not remotes and s.get("approver") != "remote":
        rec("ok", "approval popups are shown on this computer (see the service line above)")


# Doctor checks for the automatic updater.
def doctor_updates(s, rec, mine):
    if not mine or IS_WINDOWS:
        rec("ok", "updater: no service for this home (test home or Windows)")
        return
    act = sctl("is-active", "mcp-gateway-updater.service").stdout.strip()
    en = sctl("is-enabled", "mcp-gateway-updater.service").stdout.strip()
    if act == "active" and en == "enabled":
        rec("ok", "updater running: this computer keeps itself on the latest release (mcp-gateway update)")
    elif en == "disabled":
        rec("warn", "updater turned off: this computer stays on its version", "systemctl --user enable --now mcp-gateway-updater")
    else:
        rec("FAIL", f"updater not running ({act or 'stopped'}, {en or 'not installed'})",
            "systemctl --user enable --now mcp-gateway-updater   (why: mcp-gateway update log)")


# Doctor checks for the optional parts (sudo from the phone, web-chat proxy).
def doctor_optional(s, rec, mine):
    lib = os.path.expanduser("~/.local/lib/mcpgw-sudo/sudo_broker.py")
    if mine and os.path.exists("/etc/mcpgw-sudo.conf"):       # scripts/linux/root-broker: a system service
        up = subprocess.run(["systemctl", "is-active", "mcpgw-sudo.service"], capture_output=True, text=True)
        if up.stdout.strip() == "active":
            rec("ok", "sudo broker running, root-owned (sudo approved on the phone; docs/SUDO.md)")
        else:
            rec("FAIL", "the root-owned sudo broker is not running",
                "sudo systemctl restart mcpgw-sudo   (why: journalctl -u mcpgw-sudo -n 30)")
    elif os.path.exists(lib):
        act = sctl("is-active", "mcp-gateway-sudo.service").stdout.strip() if mine else "unknown"
        if act == "active":
            rec("ok", "sudo broker running (sudo approved on the phone; docs/SUDO.md)")
        else:
            rec("FAIL", f"sudo broker installed but not running ({act or 'stopped'})",
                "systemctl --user restart mcp-gateway-sudo   (why: journalctl --user -u mcp-gateway-sudo -n 30)")
        try:
            import filecmp
            here = os.path.dirname(os.path.realpath(CLI_FILE))
            src = next((p for p in (os.path.join(os.path.dirname(here), "gateway", "sudo_broker.py"),
                                    os.path.join(HOME, "sudo_broker.py")) if os.path.isfile(p)), None)
            if src and not filecmp.cmp(src, lib, shallow=False):
                rec("warn", "the sudo broker differs from this release's (it is not updated by the updater)",
                    "mcp-gateway setup laptop   (offers to update it; phones and settings are kept)")
        except OSError:
            pass
        if "sudo" not in (s.get("backends") or {}):
            rec("warn", "the sudo broker runs, but chats cannot reach it (no 'sudo' tool server)",
                "mcp-gateway setup laptop")
        if os.path.exists("/usr/local/sbin/mcpgw-reboot-once"):
            rec("ok", "'reboot and log in once' installed (asked on the phone, unless bypass is on)")
        else:
            rec("ok", "'reboot and log in once' not installed (optional: mcp-gateway setup laptop)")
    else:
        rec("ok", "sudo broker not installed (optional: mcp-gateway setup laptop --sudo-broker yes)")
    if shutil.which("adb"):
        rec("ok", "adb present: phones plugged in here get the Gateway app updated (mcp-gateway setup app)")
    else:
        rec("ok", "adb not installed (only needed to install the phone app from here: mcp-gateway setup app)")


def cmd_doctor(args):
    """Read-only health check, grouped by part (this computer, its role, approvals, updates, sudo, phone).
    One line per check, green ok / yellow warn / red FAIL on a terminal; every FAIL and warn names the command
    that fixes it. --no-probe skips starting the tool servers, --json is for scripts (each check has a section)."""
    as_json = "--json" in args
    probe = "--no-probe" not in args
    s = load()
    results = []
    color = sys.stdout.isatty() and not os.environ.get("NO_COLOR") and os.environ.get("TERM", "") not in ("", "dumb")
    cur = {"section": ""}

    def sec(name):
        cur["section"] = name
        cur["shown"] = False

    def rec(status, what, fix=""):
        results.append({"status": status, "check": what, "fix": fix, "section": cur["section"]})
        if not as_json:
            if cur["section"] and not cur.get("shown"):
                print(("\n\x1b[1m" + cur["section"] + "\x1b[0m") if color else f"\n== {cur['section']}")
                cur["shown"] = True
            tag = {"ok": "ok  ", "FAIL": "FAIL", "warn": "warn"}[status]
            if color:
                tag = {"ok": "\x1b[32mok  \x1b[0m", "FAIL": "\x1b[1;31mFAIL\x1b[0m", "warn": "\x1b[33mwarn\x1b[0m"}[status]
            print(f"{tag}  {what}" + (f"\n        fix: {fix}" if fix and status != "ok" else ""))

    roles = (s.get("role") or "standalone").split("+")
    if not as_json:
        print(f"mcp-gateway doctor: {machine_name(s)}, role {s.get('role') or 'standalone'}, version "
              f"{installed_version() or '?'}")
    sec("This computer: services")

    if IS_WINDOWS:
        rec("warn", "Windows: this node was set up by install.ps1, which is written but NOT tested on a real Windows machine",
            "if something here fails, use a Linux computer as the device, or report what you see")
        sv = services()
        for u in ("mcp-gateway", "mcp-gateway-approver"):
            running, _, words = sv.state(u)
            if running:
                rec("ok", f"{u}: running (Scheduled Task, starts at logon)")
            else:
                rec("FAIL", f"{u}: {words}", f"schtasks /Run /TN {u}   (or re-run install.ps1)")
    unit_dir = os.path.expanduser("~/.config/systemd/user")
    unit = f"{unit_dir}/mcp-gateway.service"
    mine = os.path.exists(unit) and HOME in open(unit).read()
    remote_ok = s.get("approver") == "remote"
    for u in (() if IS_WINDOWS else ("mcp-gateway", "mcp-gateway-approver")):
        if u == "mcp-gateway-approver" and remote_ok:
            rec("ok", "approvals are answered from another computer (settings.json \"approver\": \"remote\"); "
                "with that computer off, every request that needs a click is refused at once")
            continue
        if not mine:
            rec("warn", f"{u}: no service installed for {HOME}", "./install.sh")
            continue
        act = sctl("is-active", u + ".service").stdout.strip()
        en = sctl("is-enabled", u + ".service").stdout.strip()
        if act == "active" and en == "enabled":
            rec("ok", f"{u}: running, starts at boot")
        elif act != "active":
            note = " (it needs you logged in to the desktop)" if u.endswith("approver") else ""
            rec("FAIL", f"{u}: {act or 'not running'}{note}",
                f"systemctl --user restart {u}   (why: journalctl --user -u {u} -n 30)")
        else:
            rec("FAIL", f"{u}: running but not started at boot ({en})", f"systemctl --user enable {u}")
    user = os.environ.get("USER", "")
    if IS_WINDOWS:
        rec("warn", "Windows: the gateway starts when you log in, not at boot (Scheduled Task at logon)",
            "stay logged in on this computer while you want to use it")
    else:
        r = subprocess.run(["loginctl", "show-user", user, "-p", "Linger"], capture_output=True, text=True)
        if "Linger=yes" in r.stdout:
            rec("ok", "linger on (services start at boot, before anyone logs in)")
        else:
            rec("FAIL", "linger off: the gateway only starts after you log in", f"loginctl enable-linger {user or '$USER'}")
    sec("This computer: the gateway")
    code, body = http_get(f"http://127.0.0.1:{PORT}/healthz", timeout=3)
    if code == 200:
        rec("ok", f"gateway answers on 127.0.0.1:{PORT}")
    else:
        rec("FAIL", f"gateway does not answer on 127.0.0.1:{PORT} ({body.decode(errors='replace')[:80]})",
            "systemctl --user restart mcp-gateway   (why: mcp-gateway logs)")
    exe = f"{HOME}/bin/mcpproxyd{EXE}"
    if os.path.exists(exe):
        r = subprocess.run([exe, "-config", CFG, "-env-file", ENVF, "-check"], capture_output=True, text=True, timeout=30)
        try:
            for c in (json.loads(r.stdout or "[]") or []):
                if c["ok"]:
                    rec("ok", f"{c['name']}: {c['detail']}")
                elif c["name"].startswith("backend "):      # "backend NAME cwd" / "backend NAME probe"
                    _, name, key = c["name"].split(" ", 2)
                    rec("FAIL", f"{c['name']}: {c['detail']}",
                        f'fix "{key}" of {name} in {SETTINGS}, then: mcp-gateway backend restart {name}')
                elif c["name"].startswith("config"):
                    rec("FAIL", f"{c['name']}: {c['detail']}", "mcp-gateway render && mcp-gateway restart")
                elif "trust" in c["name"]:
                    rec("FAIL", f"{c['name']}: {c['detail']} (nobody is trusted: every client gets a popup)",
                        "mcp-gateway trust reset   (keeps the bad file aside; approve your clients again)")
                elif "signing key" in c["name"]:
                    rec("FAIL", f"{c['name']}: {c['detail']}",
                        "mcp-gateway restart   (the gateway sets a corrupt key aside and makes a new one; clients sign in again)")
                else:
                    rec("FAIL", f"{c['name']}: {c['detail']}", "mcp-gateway restart   (the gateway sets corrupt files aside by itself)")
        except ValueError:
            rec("FAIL", "cannot validate config: " + (r.stderr.strip()[:200] or "no output"), "mcp-gateway render && mcp-gateway restart")
    else:
        rec("FAIL", f"{exe} missing", "./install.sh")
    try:
        shared = [k for k in json.load(open(TRUST)) if k.startswith("oauth:https://") and "#" not in k]
    except (OSError, ValueError, AttributeError):
        shared = []
    for k in shared:
        rec("warn", f"trust list has {k}: an app's shared identity (every account of that app uses it); "
                    "the gateway ignores it", f"mcp-gateway trust revoke {k}")
    try:
        json.load(open(SETTINGS))
        rec("ok", f"settings {SETTINGS}: readable")
    except FileNotFoundError:
        rec("FAIL", f"settings {SETTINGS}: missing", "./install.sh")
    except ValueError:
        rec("FAIL", f"settings {SETTINGS}: corrupt", "mcp-gateway status   (any command restores the last good copy)")
    try:
        envd = _parse_env(ENVF)
    except OSError:
        envd = {}
    if all(envd.get(k) for k in REQUIRED_ENV):
        rec("ok", f"secrets {ENVF}: present")
    else:
        rec("FAIL", f"secrets {ENVF}: missing or incomplete", "mcp-gateway restart   (restores them from gateway.env.bak if it can)")
    if probe and os.path.exists(exe):
        sec("Tools (backends) and devices")
        r = subprocess.run([exe, "-config", CFG, "-env-file", ENVF, "-probe"], capture_output=True, text=True, timeout=120)
        try:
            for b in (json.loads(r.stdout or "[]") or []):    # "null" when there is nothing to probe
                what = ("device " if b["kind"] == "device" else "backend ") + b["name"]
                if b["ok"]:
                    rec("ok", f"{what}: starts and answers ({b['ms']} ms)")
                else:
                    last = f" | last output: {b['stderr'][-1]}" if b.get("stderr") else ""
                    hint = b.get("hint") or ("start the device or check Tailscale on it" if b["kind"] == "device"
                                             else "run its command by hand to see why (mcp-gateway backend list)")
                    rec("warn" if b.get("optional") else "FAIL", f"{what}: {b['reason']}{last}", hint)
        except ValueError:
            rec("FAIL", "backend probe failed: " + r.stderr.strip()[:200], "mcp-gateway logs")
    sec("Tailscale and public access")
    st = tailscale_status()
    if st is None:
        rec("FAIL" if s.get("public_url") else "warn", "tailscale not installed (needed for web apps and other devices)",
            "curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up")
    else:
        bs = st.get("BackendState")
        if bs == "Running":
            rec("ok", "tailscale connected (" + ((st.get("Self") or {}).get("DNSName") or "").rstrip(".") + ")")
        else:
            rec("FAIL", f"tailscale is {bs or 'not running'}", "sudo tailscale up")
        en = "enabled" if IS_WINDOWS else subprocess.run(["systemctl", "is-enabled", "tailscaled"], capture_output=True, text=True).stdout.strip()
        if en == "enabled":
            rec("ok", "tailscaled starts at boot")
        else:
            rec("FAIL", f"tailscaled is {en or 'not enabled'} at boot", "sudo systemctl enable --now tailscaled")
        if s.get("public_url"):
            from urllib.parse import urlparse
            u = urlparse(s["public_url"])
            hp = f"{u.hostname}:{u.port or 443}"
            sc = serve_config()
            handlers = ((sc.get("Web") or {}).get(hp) or {}).get("Handlers") or {}
            if (sc.get("AllowFunnel") or {}).get(hp) and "/mcp" in handlers:
                rec("ok", f"funnel on for {s['public_url']}/mcp (tailscaled keeps it across reboots)")
            else:
                rec("FAIL", f"funnel not set for {hp}/mcp", "mcp-gateway funnel")
            code, _ = http_get(s["public_url"] + "/.well-known/oauth-protected-resource", timeout=8)
            if code == 200:
                rec("ok", "public URL answers: " + s["public_url"])
            else:
                rec("FAIL", f"public URL does not answer (HTTP {code})", "mcp-gateway funnel")
        if has_role(s, "node") and (s.get("hub") or {}).get("url"):
            code, _ = http_get(s["hub"]["url"].rstrip("/") + "/healthz", timeout=8)
            if code == 200:
                rec("ok", "hub reachable over the tailnet: " + s["hub"]["url"])
            else:
                rec("FAIL", "hub not reachable: " + s["hub"]["url"], "tailscale status   (both machines must be on the same tailnet and online)")
    if s.get("public_url"):
        sec("Tailscale and public access")
        if connect_window_off(s):
            rec("warn", "connect window off: anyone who has the public URL can raise a sign-in popup on your computers",
                f'remove "oauth": {{"connect_window": false}} from {SETTINGS}, then: mcp-gateway restart')
        else:
            rec("ok", "connect window on: new apps sign in only after `mcp-gateway connect open`")
    if "hub" in roles:
        sec("Role: hub")
        doctor_hub(s, rec)
    if "node" in roles:
        sec("Role: device of the hub " + ((s.get("hub") or {}).get("name") or "?"))
        doctor_node(s, rec)
    sec("Approvals")
    doctor_approvals(s, rec)
    sec("Several computers (multi-device)")
    doctor_multidevice(s, rec, st)
    sec("Updates")
    doctor_updates(s, rec, mine)
    sec("Optional: sudo from the phone, reboot once, phone app")
    doctor_optional(s, rec, mine)
    sec("Desktop alerts")
    if shutil.which("notify-send"):
        rec("ok", "notify-send present (desktop alert when a backend goes down)")
    else:
        rec("warn", "notify-send missing: no desktop alerts (everything else works)", "sudo apt install libnotify-bin")
    fails = [x for x in results if x["status"] == "FAIL"]
    if as_json:
        print(json.dumps({"ok": not fails, "checks": results}, indent=2))
    else:
        if color:
            print("\n\x1b[1;32mALL GOOD\x1b[0m" if not fails else
                  f"\n\x1b[1;31m{len(fails)} problem(s).\x1b[0m Run the fix line under each FAIL, then: mcp-gateway doctor")
        else:
            print("\nALL GOOD" if not fails else f"\n{len(fails)} problem(s). Run the fix line under each FAIL, then: mcp-gateway doctor")
    sys.exit(1 if fails else 0)
