"""`mcp-gateway devices`: the hub's computers, their names, footer and default."""

import datetime
import json
import os
import re

from .base import HOME, die, env_var, has_role, load, machine_name, read_env, save, slug, write_atomic, write_env
from .render import HUB_PREFS, MD_MODES, find_device, md_enabled, md_settings, render, web_yaml
from .services import restart
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# The gateway's last health check of each device.
def device_status_map():
    try:
        return {b["name"]: b for b in json.load(open(f"{HOME}/backend-status.json"))["backends"]}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


# What the "Ran on ..." footer would look like.
def md_footer_example(s, dev_label, allowed):
    if not md_settings(s)["footer"]:
        return "(footer is off: \"footer\": false in settings.json multidevice)"
    return f"Ran on {dev_label}. Allowed in this chat: {', '.join(allowed)}."


def md_prefs(s):
    """(default device id or "", mode) in effect: the website's choice (hub-prefs.json) wins over settings.json,
    the same rule as the daemon (gateway/devprefs.go)."""
    m = md_settings(s)
    d = find_device(s, m["default_device"]) if m["default_device"] else None
    mode = m["mode"] if m["mode"] in MD_MODES else "strict"
    try:
        f = json.load(open(HUB_PREFS))
    except FileNotFoundError:
        return d or "", mode
    except (OSError, ValueError):
        return d or "", mode   # the daemon moves a damaged file aside and uses settings.json too
    if isinstance(f, dict):
        if f.get("mode"):
            mode = f["mode"] if f["mode"] in MD_MODES else "strict"
        if f.get("default_device") or f.get("updated_by"):
            d = f.get("default_device") or ""
    return d or "", mode


def md_set_prefs(s, default=None, mode=None):
    """Write a choice to settings.json AND hub-prefs.json (so it wins over an older website choice)."""
    cur_d, cur_m = md_prefs(s)
    new = {"default_device": cur_d if default is None else default, "mode": cur_m if mode is None else mode,
           "updated_by": "cli", "updated": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    md = s.setdefault("multidevice", {})
    md["default_device"], md["mode"] = new["default_device"], new["mode"]
    write_atomic(HUB_PREFS, json.dumps(new, indent=2) + "\n")
    try:
        os.chmod(HUB_PREFS, 0o600)
    except OSError:
        pass
    save(s); render(); restart()


# `devices`: the computers behind a hub, their order, default and mode.
def cmd_devices(a):
    s = load()
    sub = a[0] if a else "list"
    devs = s.get("devices") or {}
    if sub == "list":
        if not devs and not has_role(s, "hub"):
            print("(no devices paired; on a hub: mcp-gateway pair)")
            return
        st = device_status_map()
        on = md_enabled(s)
        print(f"multi-device: {'ON' if on else 'off'}"
              + ("" if on else ("  (turns on by itself once 2 or more devices are paired)" if md_settings(s)["enabled"] == "auto"
                                else "  (\"enabled\": false in settings.json)")))
        if s.get("backends") and on:
            hl = md_settings(s)["hub_label"] or machine_name(s).upper()
            print(f"  {machine_name(s):20} {'online':8} {hl:16} (this hub itself)")
        for d, spec in sorted(devs.items()):
            b = st.get(d, {})
            seen = (b.get("last_seen") or "")[:19].replace("T", " ")
            state = {"up": "online", "down": "OFFLINE"}.get(b.get("state"), "unknown")
            print(f"  {d:20} {state:8} {spec.get('label') or d.upper():16} {spec.get('url')}"
                  + (f"   last seen {seen}" if seen else ""))
        if not devs:
            print("  (no devices paired yet: mcp-gateway pair)")
        if devs and has_role(s, "hub"):
            dd, mode = md_prefs(s)
            dl = (devs.get(dd, {}).get("label") or dd.upper()) if dd else "(none: a chat that does not report its computer is asked)"
            print(f"\ndefault computer: {dl}\nmode: {mode}"
                  + ("  (chats move between these computers with no popup)" if mode == "relaxed"
                     else "  (a popup for every new computer in a chat)"))
            if web_yaml(s):
                print(f"website (tailnet only): {s['tailnet_url'].rstrip('/')}/hub/")
        if devs and on:
            first = sorted(devs.items())[0]
            lab = first[1].get("label") or first[0].upper()
            print("\nEvery tool result ends with a line like:\n  " + md_footer_example(s, lab, [lab]))
    elif sub == "rename":
        if len(a) < 3:
            die_usage('devices rename NAME "Display name"   e.g. devices rename laptop-1 "Laptop 1"')
        d = find_device(s, a[1])
        label = " ".join(a[2:]).strip()
        if label and d is None and slug(a[1]) == machine_name(s):
            s.setdefault("multidevice", {})["hub_label"] = label[:40]
            save(s); render(); restart()
            print(f"this hub is now shown as \"{label[:40]}\"")
            return
        if d is None:
            die(f"no device called '{a[1]}' (see: mcp-gateway devices list)")
        if not label or len(label) > 40 or not re.fullmatch(r"[A-Za-z0-9 ._()'-]+", label):
            die("display name: 1-40 letters, digits, spaces or . _ ( ) ' -")
        s["devices"][d]["label"] = label
        save(s); render(); restart()
        print(f"device '{d}' is now shown as \"{label}\" in popups, footers and devices_list.")
        print("Open chats keep the old name in their tool list until they reconnect.")
    elif sub in ("forget", "remove"):
        if len(a) < 2:
            die_usage(f"devices {sub} NAME --yes   (see: mcp-gateway devices list)")
        d = find_device(s, a[1])
        if d is None:
            die(f"no device called '{a[1]}' (see: mcp-gateway devices list)")
        if "--yes" not in a:
            die(f"This removes '{d}' from this hub: its tools disappear from every chat and the hub forgets its credential.\n"
                f"To do it, run:  mcp-gateway devices {sub} {d} --yes")
        spec = s["devices"].pop(d)
        env = read_env(); env.pop(spec.get("token_var") or env_var("DEVICE_TOKEN_", d), None); write_env(env)
        save(s); render(); restart()
        print(f"device '{d}' removed from this hub. On that device you can also revoke the hub:\n"
              f"  mcp-gateway trust revoke client:hub-{machine_name(s)}")
    elif sub == "default":
        if len(a) < 2:
            die_usage('devices default NAME | none   (the computer a chat runs on when it does not report its own)')
        if a[1].lower() in ("none", "off", ""):
            md_set_prefs(s, default="")
            print("no default computer: a chat that does not report its computer is asked which one.")
            return
        d = find_device(s, " ".join(a[1:]))
        if d is None:
            die(f"no device called '{' '.join(a[1:])}' (see: mcp-gateway devices list)")
        md_set_prefs(s, default=d)
        print(f"default computer: {devs[d].get('label') or d.upper()}. New chats that do not report their computer run there.")
    elif sub == "mode":
        if len(a) < 2:
            die_usage("devices mode relaxed | strict\n  relaxed: a chat moves between your enrolled computers with no popup\n"
                      "  strict:  a popup on the computer for every new computer in a chat")
        if a[1] not in MD_MODES:
            die_unknown("devices mode", a[1], MD_MODES, "mcp-gateway devices mode --help")
        md_set_prefs(s, mode=a[1])
        print(f"mode: {a[1]}")
    elif sub == "footer":
        d = find_device(s, a[1]) if len(a) > 1 else (sorted(devs)[0] if devs else None)
        lab = (devs.get(d, {}).get("label") or (d or "").upper()) if d else machine_name(s).upper()
        print(md_footer_example(s, lab, [lab]))
    else:
        die_unknown("devices subcommand", sub, KNOWN_SUBCOMMANDS["devices"], "mcp-gateway devices --help")
