"""`mcp-gateway version` and `update`: what runs here and on the hub's computers, and the updater's commands."""

import datetime
import json
import os
import subprocess
import sys

from .base import EXE, HOME, PORT, die, has_role, http_get, load, load_module, save
from .render import SEMVER_RE, render, update_pin
from .services import restart, sctl
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# The installed version, or "".
def installed_version():
    try:
        return open(os.path.join(HOME, "VERSION")).read().strip()
    except OSError:
        return ""


HUB_INFO_STALE = 900   # a node asks its hub every 5 min; older than this, what the hub said may be out of date


def local_time(iso):
    """A UTC "2026-12-05T03:04:05Z" as this computer's clock; "?" if it is missing or not a time."""
    try:
        t = datetime.datetime.strptime(str(iso), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
    except ValueError:
        return "?"
    return t.astimezone().strftime("%Y-%m-%d %H:%M")


def device_version_text(d):
    """One computer's version as the hub knows it: current, the last known one of an offline computer (with when), or
    unknown. A computer that answered without a version is "from before versioning"; one never heard from is not."""
    v = d.get("version") or ""
    known = bool(v or d.get("protocol"))
    if not v:
        v = "unknown (from before versioning)" if known else "unknown (not seen yet)"
    down = d.get("state") == "down" and not d.get("update_needed")
    if known and (d.get("stale") or down):
        return f"{v} (last seen {local_time(d.get('last_seen'))}, {'offline' if down else 'not checked yet'})"
    return v + (" (offline)" if down else "")


def version_lines(s):
    """The `status` lines about versions: this computer, each computer of a hub, and every mismatch the gateway or
    updater knows of. What comes only from old data is said to be old."""
    out = []
    own = installed_version()
    code, body = http_get(f"http://127.0.0.1:{PORT}/version", timeout=2)
    info = {}
    if code == 200:
        try:
            info = json.loads(body)
        except ValueError:
            info = {}
    run = info.get("version")
    line = f"version: {own or 'unknown (installed before versioning)'}"
    if info:
        line += f"   protocol {info.get('protocol')}"
        if run and run != own:
            line += f"   (the running gateway reports {run}: restart pending or update in progress)"
    pin = info.get("pin") or update_pin(s)
    if pin:
        line += f"   pinned to {pin}"
    out.append(line)
    mism, old = [], []
    for d in info.get("devices") or []:
        dv = d.get("version") or ""
        name = d.get("label") or d.get("name")
        out.append(f"  {name}: {device_version_text(d)}")
        if d.get("update_needed"):
            mism.append(f"{name} needs an update (runs {dv or 'a version from before versioning'}, "
                        f"protocol {d.get('protocol')})")
        elif not (dv or d.get("protocol")) or dv == (run or own):
            continue   # never heard from: nothing to compare
        elif d.get("stale"):
            old.append(f"{name} last reported {dv or 'a version from before versioning'} "
                       f"(last seen {local_time(d.get('last_seen'))})")
        else:
            mism.append(f"{name} runs {dv or 'unknown (from before versioning)'}")
    try:
        st = json.load(open(os.path.join(HOME, "update-state.json")))
    except (OSError, ValueError):
        st = {}
    hub = st.get("hub") or {}
    try:
        age = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.strptime(
            str(hub.get("seen")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)).total_seconds()
    except ValueError:
        age = None
    hub_old = age is None or age > HUB_INFO_STALE
    if has_role(s, "node") and hub.get("version") and hub["version"] != own:
        if hub_old:
            old.append(f"the hub ran {hub['version']} when last reached ({local_time(hub.get('seen'))})")
        else:
            mism.append(f"the hub runs {hub['version']}")
    if hub.get("update_needed"):
        said = "the hub refuses this computer: " + (hub.get("message") or "update needed")
        (old if hub_old else mism).append(said + (f" (said {local_time(hub.get('seen'))})" if hub_old else ""))
    stale_note = "stale, may be out of date: " + "; ".join(old)
    if mism:
        out.append(f"version mismatch (this computer: {run or own or '?'}): " + "; ".join(mism) +
                   (f"; {stale_note}" if old else "") +
                   ". Each computer updates by itself at its next check (hub first); now: mcp-gateway update now")
    elif old:
        out.append(f"possible version mismatch (this computer: {run or own or '?'}), from {stale_note}. "
                   "It is checked again when that computer is reachable.")
    lc = st.get("last_check") or {}
    if lc:
        out.append(f"last update check: {lc.get('time')} ({lc.get('trigger')}): {lc.get('result')} - {lc.get('reason', '')}")
    return out


def cmd_version(_a):
    """This computer's version, wire protocol and system."""
    print(f"mcp-gateway {installed_version() or 'unknown (installed before versioning)'}")
    try:
        out = subprocess.run([os.path.join(HOME, "bin", "mcpproxyd" + EXE), "-version"], capture_output=True,
                             text=True, timeout=15).stdout.strip()
        print(out or "mcpproxyd: no answer")
    except OSError:
        print("mcpproxyd: not installed")
    try:
        print("system:", load_module("platform_adapter").describe())
    except SystemExit:
        pass


def cmd_update(a):
    """Versions and automatic updates: status | now [--force] | helper [--yes|--rollback] | pin VERSION | unpin | rollback | log"""
    sub = a[0] if a else "status"
    if sub == "helper":
        hu = load_module("helper_update")
        cli_p = os.path.join(HOME, "bin", "mcp-gateway")
        if not os.path.exists(cli_p):
            cli_p = os.path.realpath(__file__)
        sys.exit(hu.cli(a[1:], mcpgw_home=HOME, cli_path=cli_p))
    if sub not in ("status", "now", "pin", "unpin", "rollback", "log"):
        die_unknown("update subcommand", sub, KNOWN_SUBCOMMANDS["update"], "mcp-gateway update --help")
    up = load_module("updater")
    if sub == "status":
        s = load()
        for line in version_lines(s):
            print(line)
        d = up.status()
        print(f"system: {d['platform']}   files: {d['layout']}   release source: {d['source']}")
        lr = d.get("last_result") or {}
        if lr:
            print(f"last update: {lr.get('time')}: {lr.get('result')} {lr.get('version', '')} {lr.get('reason', '') or ''}".rstrip())
        for v, why in (d.get("bad") or {}).items():
            print(f"skipped here: {v} ({why})")
        if d.get("pending"):
            print(f"update in progress: to {d['pending'].get('target')} since {d['pending'].get('started')}")
        print(f"updater service: {sctl('is-active', 'mcp-gateway-updater.service').stdout.strip() or 'unknown'}"
              "   (checks at start, 1 min later, when the network comes back, every ~6 h, and when a peer differs)")
        hu = load_module("helper_update")
        for line in hu.format_status(hu.status(mcpgw_home=HOME)):
            print(line)
    elif sub == "now":
        res = up.check("manual", force="--force" in a)
        print({"updated": "Updated.", "rolled-back": "The new version was not healthy: rolled back (see: mcp-gateway update log).",
               "none": "Nothing to do.", "defer": "Waiting for the hub to update first.",
               "failed": "The check failed (see: mcp-gateway update log)."}.get(res, res))
        s = load()
        lc = (up.load_state().get("last_check") or {})
        if lc.get("reason"):
            print("  " + lc["reason"])
        sys.exit(0 if res in ("updated", "none", "defer") else 1)
    elif sub in ("pin", "unpin"):
        s = load()
        if sub == "pin":
            if len(a) < 2 or not SEMVER_RE.match(a[1]):
                die_usage("update pin VERSION   (like 0.1.0)")
            s.setdefault("update", {})["pin"] = a[1].lstrip("v")
        else:
            (s.get("update") or {}).pop("pin", None)
        save(s)
        render()
        restart(quiet=True)
        pin = update_pin(s)
        print(f"pinned to {pin}" if pin else "unpinned: every computer follows the latest release")
        if has_role(s, "hub"):
            print("The computers of this hub follow within about 5 minutes (they read the pin from the hub).")
        res = up.check("manual")
        print(f"this computer: {res}")
    elif sub == "rollback":
        sys.exit(up.manual_rollback())
    elif sub == "log":
        try:
            print("".join(open(os.path.join(HOME, "logs", "updater.log")).readlines()[-60:]), end="")
        except OSError:
            print("no updater log yet")
