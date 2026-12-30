"""`mcp-gateway devwatch`: the activity hint and the optional web-chat proxy (gateway/devwatch*.py)."""

import json
import re
import sys

from .base import HOME, die, has_role, http_get, load, load_module, save
from .render import md_settings
from .whoami import whoami_target
from .base import die_unknown
from .helptext import KNOWN_SUBCOMMANDS


# The extra AI chat sites from settings.
def devwatch_hosts(s):
    extra = [h for h in ((s.get("devwatch") or {}).get("ai_hosts_extra") or [])
             if isinstance(h, str) and re.fullmatch(r"[A-Za-z0-9.-]{3,100}", h)]
    return extra


# The gateway host that the activity watch looks for.
def devwatch_gateway_host(s):
    from urllib.parse import urlparse
    if has_role(s, "node") and (s.get("hub") or {}).get("url"):
        return urlparse(s["hub"]["url"]).hostname or ""
    return urlparse(s.get("public_url") or "").hostname or ""


def devwatch_report(p):
    """Send one hint payload to the hub (or to this hub itself). Returns the hub's message."""
    s = load()
    url, tok, me = whoami_target(s)
    if url is None:
        raise RuntimeError(tok)
    body = dict(p)
    if me:
        body["device"] = me
    rc, raw = http_get(url, timeout=10, data=json.dumps(body).encode(), method="POST",
                       headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    if rc != 200:
        raise RuntimeError(f"hub answered HTTP {rc}")
    res = json.loads(raw)
    if not res.get("ok"):
        raise RuntimeError(res.get("message") or "refused")
    return res.get("message")


# `devwatch`: turn the "in use elsewhere" signals on or off and show them.
def cmd_devwatch(a):
    sub = a[0] if a else "status"
    if sub in ("proxy", "chrome"):
        if sub == "proxy" and len(a) >= 2 and a[1] not in ("setup", "start", "stop", "status", "teardown", "serve"):
            die_unknown("devwatch proxy subcommand", a[1], ("setup", "start", "stop", "status", "teardown"),
                        "mcp-gateway devwatch proxy --help")
        def set_switch(on):
            st = load()
            st.setdefault("devwatch", {})["proxy"] = bool(on)
            save(st)
        return load_module("devwatch_proxy").cli(a, HOME, load(), die, devwatch_report, set_switch)
    dw = load_module("devwatch")
    s = load()
    hosts = dw.AI_HOSTS + devwatch_hosts(s)
    w = dw.make_watch(hosts, devwatch_gateway_host(s))
    if sub == "status":
        print(f"devwatch on {w.os_name}: a HINT of which computer you are chatting on (never decides alone).")
        for k, v in w.available().items():
            print(f"  {k}: {v}")
        facts = w.sample()
        sc, sig = dw.score(facts)
        print(f"  score now: {sc}  signals: {', '.join(sig) or '(none)'}")
        print("  sent to the hub: " + json.dumps(dw.payload(sc, sig, w.os_name)))
        url, why, _ = whoami_target(s)
        print("  reports go to: " + (url if url else f"nowhere ({why})"))
        if not md_settings(s)["watchdog"]:
            print("  watchdog is OFF (\"watchdog\": false in settings.json multidevice)")
    elif sub == "once":
        sc, sig = dw.score(w.sample())
        p = dw.payload(sc, sig, w.os_name)
        print(json.dumps(p))
        try:
            print("hub: " + str(devwatch_report(p)))
        except Exception as e:  # noqa: BLE001
            die(f"not sent: {e}")
    elif sub == "run":
        if not md_settings(s)["watchdog"]:
            print("devwatch: off (\"watchdog\": false in settings.json multidevice)")
            return
        if whoami_target(s)[0] is None or not isinstance(w, dw.LinuxWatch):
            print("devwatch: nothing to do here (" + (whoami_target(s)[1] if whoami_target(s)[0] is None else "unsupported OS") + ")")
            return
        dw.run_loop(devwatch_report, w, log=lambda m: print(m, file=sys.stderr, flush=True))
    else:
        die_unknown("devwatch subcommand", sub, KNOWN_SUBCOMMANDS["devwatch"], "mcp-gateway devwatch --help")
