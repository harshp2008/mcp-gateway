#!/usr/bin/env python3
"""A sandbox laptop for trying real monitoring agents against the crash events (docs/AGENT-EVENTS.md).

    python3 -I tests/live_crash_watch_agent.py DIR [--without-asking]

Runs, in this process and only under DIR: a real sudo broker (fake sudo, fake loginctl and journal, fake log-in
helper; the same fakes as tests/unit_crash_watch.py) with its crash watch looking every second, its socket, the real
gateway/sudo_mcp.py, and a fake hub on 127.0.0.1 that serves them over MCP streamable HTTP. It writes DIR/hub.json
(url, token, device) for the watcher and then waits for commands, one file each in DIR/ctl/:
  crash     GNOME "crashes": the login screen and a crash line in the journal
  back      the owner is logged in again (what the fake log-in helper's success leads to)
  quit      stop
MCPGW_TEST_HUB_PORT fixes the fake hub's port, so a restarted sandbox keeps its URL.
Every event and every log-in run is appended to DIR/timeline.jsonl with its time, for the measurements. The
--without-asking flag turns "Log back in without asking" on with a held password, so an agent's ask logs in; without
it the ask is refused (needs the owner's tap). Nothing real is touched; the real broker and gateway are not used.
"""
import json
import os
import sys
import threading
import time

DIR = os.path.abspath(sys.argv[1])
os.makedirs(os.path.join(DIR, "ctl"), exist_ok=True)
os.environ["MCPGW_SUDO_TEST_CRASH_POLL"] = "1"
WITHOUT_ASKING = "--without-asking" in sys.argv[2:] or os.environ.get("WITHOUT_ASKING") == "1"
sys.argv = sys.argv[:1]
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import unit_crash_watch as U  # noqa: E402  (sets up the fakes in its own temp folder)

TIMELINE = os.path.join(DIR, "timeline.jsonl")


def mark(what, **kw):
    with open(TIMELINE, "a") as f:
        f.write(json.dumps(dict(kw, t=round(time.time(), 3), what=what)) + "\n")


def main():
    U.setUpModule()
    U.world(False)
    b = U.new_broker()
    b.crash_tick()
    if WITHOUT_ASKING:
        U.timer_on(b)
    orig_emit = b.events.emit

    def emit(name, data, t=None):
        ev = orig_emit(name, data, t)
        mark("event", name=name)
        return ev
    b.events.emit = emit
    orig_relogin = b._crash_relogin

    def relogin(req, pw, how):
        mark("log-in helper runs", how=how)
        out = orig_relogin(req, pw, how)
        if out.get("ok"):
            threading.Timer(3.0, lambda: (U.world(False), mark("owner session back (3 s after the helper)"))).start()
        return out
    b._crash_relogin = relogin
    threading.Thread(target=b.crash_watch, daemon=True).start()
    with open(os.path.join(DIR, "hub.json"), "w") as f:
        json.dump({"url": U.HUB_URL, "token": U.HUB_TOKEN, "device": "Main laptop"}, f)
    os.chmod(os.path.join(DIR, "hub.json"), 0o600)
    mark("ready", without_asking=WITHOUT_ASKING)
    print(f"ready: {U.HUB_URL} (DIR/hub.json)", flush=True)
    while True:
        for cmd in ("crash", "back", "quit"):
            p = os.path.join(DIR, "ctl", cmd)
            if os.path.exists(p):
                os.unlink(p)
                if cmd == "quit":
                    mark("quit")
                    U.tearDownModule()
                    return
                if cmd == "crash":                 # a new crash each time (a new incident), 40 s old so that the
                    U.CRASH[0]["__REALTIME_TIMESTAMP"] = str(int((time.time() - 40) * 1e6))   # 30 s grace is over
                U.world(cmd == "crash")
                mark(f"world: {cmd}")
        time.sleep(0.2)


if __name__ == "__main__":
    main()
