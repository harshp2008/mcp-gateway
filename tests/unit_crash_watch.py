#!/usr/bin/env python3
"""Crash events for monitoring agents, the watcher's side (gateway/crash_watch.py, docs/AGENT-EVENTS.md).

A real sudo broker runs in-process (fake sudo, fake loginctl and journal, fake log-in helper), behind its real socket
and the real gateway/sudo_mcp.py; a small fake hub serves that over MCP streamable HTTP (bearer token, sessions,
"Ran on" line, an offline switch, JSON or SSE answers). The watcher talks to it as it would to the real hub, both
in-process and as the real `crash_watch.py` program. No root, nothing real is touched.

    python3 -I tests/unit_crash_watch.py
"""
import hashlib
import importlib.util
import json
import os
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="mcpgw-cwatch-")
HOME = os.path.join(TMP, "home")
BIN = os.path.join(TMP, "bin")
os.makedirs(HOME)
os.makedirs(BIN)
SESSIONS = os.path.join(TMP, "sessions.json")
JOURNAL = os.path.join(TMP, "journal.json")
HELPER_LOG = os.path.join(TMP, "helper.log")


def write(path, text, mode=0o644):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


write(os.path.join(BIN, "sudo"), '#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; '
      '--) shift; break;; *) break;; esac; done\nIFS= read -r pw\n[ "$pw" = testpw ] || { echo "sudo: incorrect" >&2; '
      'exit 1; }\nexec "$@"\n', 0o755)
HELPER = os.path.join(TMP, "mcpgw-relogin-once")
write(HELPER, f'#!/usr/bin/env bash\nIFS= read -r pw\necho "relogin pwlen=${{#pw}}" >> {HELPER_LOG}\n', 0o755)
os.environ.update(MCPGW_HOME=HOME, MCPGW_SUDO_TEST_OWNER_OK="1", PATH=BIN + ":" + os.environ["PATH"],
                  MCPGW_SUDO_TEST_SESSIONS=SESSIONS, MCPGW_SUDO_TEST_JOURNAL=JOURNAL,
                  MCPGW_SUDO_TEST_RELOGIN_HELPER=HELPER, MCPGW_SUDO_TEST_CRASH_SETTLE="0",
                  MCPGW_SUDO_TEST_BOOT_ID="bootW-0000-1111", MCPGW_SUDO_TEST_BOOT_TIME=str(time.time() - 3600),
                  MCPGW_SUDO_TEST_LOGIN_BACKEND=os.path.join(TMP, "no-backend"),
                  MCPGW_CRASH_WATCH_STATE=os.path.join(TMP, "watch-state"))
os.environ.pop("MCPGW_SUDO_TEST_PREV_CLEAN", None)


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, "gateway", file))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sb = load("sudo_broker", "sudo_broker.py")
mcp = load("sudo_mcp", "sudo_mcp.py")
cw = load("crash_watch", "crash_watch.py")
CL = sb.CL
OWNER = None
T_CRASH = time.time() - 600
CRASH = [{"MESSAGE": "org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=6/ABRT",
          "SYSLOG_IDENTIFIER": "systemd", "__REALTIME_TIMESTAMP": str(int(T_CRASH * 1e6))}]
GREETER = [{"Name": "gdm", "Type": "wayland", "Class": "greeter", "State": "active", "Seat": "seat0"}]
HUB_TOKEN = secrets.token_urlsafe(24)
TAG = "b" * 32


def me():
    return {"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active", "Seat": "seat0"}


def world(crashed):
    write(SESSIONS, json.dumps(GREETER if crashed else GREETER + [me()]))
    write(JOURNAL, "\n".join(json.dumps(e) for e in (CRASH if crashed else [])) + "\n")


def new_broker(prev_clean=True):
    for f in ("boots.json", "crash-events.json"):
        p = os.path.join(HOME, f)
        if os.path.exists(p):
            os.unlink(p)
    conf = sb.load_conf()
    conf["features"] = {"crash_login": True}
    for k in ("crash_bypass_on", "crash_bypass_since", "crash_bypass_until"):
        conf.pop(k, None)
    sb.save_conf(conf)
    led = CL.Ledger(os.path.join(HOME, "boots.json"))
    led.start("bootA-9999")
    if prev_clean:
        led.stop("bootA-9999")
    b = sb.Broker()
    b.crash_start()
    sb.BROKER = b
    if os.path.exists(HELPER_LOG):
        os.unlink(HELPER_LOG)
    shutil.rmtree(os.environ["MCPGW_CRASH_WATCH_STATE"], ignore_errors=True)
    return b


def timer_on(b):
    with b.lock:
        b.crash_bypass_on, b.crash_bypass_since, b.crash_bypass_until = True, time.time(), time.time() + 3600
        b._persist_crash_bypass()                 # as the phone's POST /v1/crash-login/bypass leaves it
        b.remember("testpw")


# ---- the fake hub ------------------------------------------------------------------------------------------------
class Hub:
    offline = False
    sse = False
    calls = []
    sessions = set()


class HubHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None, sid=None):
        body = b"" if obj is None else json.dumps(obj).encode()
        if obj is not None and Hub.sse:
            body = b"event: message\ndata: " + body + b"\n\n"
        self.send_response(code)
        self.send_header("Content-Type", "text/event-stream" if Hub.sse else "application/json")
        if sid:
            self.send_header("Mcp-Session-Id", sid)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.headers.get("Authorization") != "Bearer " + HUB_TOKEN:
            return self._send(401, {"error": "unauthorized"})
        m = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        meth, p = m.get("method"), m.get("params") or {}
        if meth == "initialize":
            sid = secrets.token_hex(8)
            Hub.sessions.add(sid)
            return self._send(200, {"jsonrpc": "2.0", "id": m["id"], "result": {
                "protocolVersion": "2025-06-18", "capabilities": {"tools": {}}, "serverInfo": {"name": "hub"}}}, sid)
        if self.headers.get("Mcp-Session-Id") not in Hub.sessions:
            return self._send(404, {"error": "unknown session"})
        if "id" not in m:
            return self._send(202)
        if meth != "tools/call":
            return self._send(200, {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "nf"}})
        args = dict(p.get("arguments") or {})
        dev = args.pop("device", None)
        name = p.get("name", "")
        Hub.calls.append((name, dev))
        if dev != "Main laptop":
            text, err = f"unknown device {dev}", True
        elif Hub.offline:
            text, err = "Device Main laptop is offline (last seen 12 s ago). Start it, or check Tailscale.", True
        elif not name.startswith("sudo_"):
            text, err = f"unknown tool {name}", True
        else:
            # the hub tags the chat (gateway/chattag.go) and prefixes "Ran on"
            text, err = mcp.call(name[5:], args, {"mcpgw/chat": TAG, "mcpgw/chat_label": "crash-watch #b1"})
            text = "Ran on Main laptop.\n" + text
        self._send(200, {"jsonrpc": "2.0", "id": m["id"], "result": {
            "content": [{"type": "text", "text": text}], "isError": err}})


def setUpModule():
    global OWNER, HUB, HUB_URL, SOCKSRV
    import getpass
    OWNER = getpass.getuser()
    world(False)
    new_broker()
    path = os.path.join(TMP, "sudo.sock")
    SOCKSRV = sb.LocalServer(path, sb.LocalHandler)
    threading.Thread(target=SOCKSRV.serve_forever, daemon=True).start()
    mcp.SOCK = path
    HUB = ThreadingHTTPServer(("127.0.0.1", int(os.environ.get("MCPGW_TEST_HUB_PORT", "0"))), HubHandler)
    HUB.daemon_threads = True
    threading.Thread(target=HUB.serve_forever, daemon=True).start()
    HUB_URL = f"http://127.0.0.1:{HUB.server_address[1]}"


def tearDownModule():
    HUB.shutdown()
    SOCKSRV.shutdown()
    shutil.rmtree(TMP, ignore_errors=True)


def hub_src():
    return cw.HubSource(HUB_URL, HUB_TOKEN, "Main laptop")


def crash_soon(b, after=0.3):
    def go():
        time.sleep(after)
        world(True)
        b.crash_tick()
    th = threading.Thread(target=go, daemon=True)
    th.start()
    return th


class Unit(unittest.TestCase):
    def test_parse_answer_skips_the_ran_on_line(self):
        self.assertEqual(cw.parse_answer('Ran on X.\nno crash\n{"crashed":false,"cursor":"a.1"}')["cursor"], "a.1")
        self.assertIsNone(cw.parse_answer("Device X is offline"))
        self.assertIsNone(cw.parse_answer('{"not":"ours"}'))

    def test_watch_retries_then_reports_offline(self):
        class Down:
            name = "L"

            def wait(self, *a, **k):
                raise cw.Unreachable("Device L is offline")
        clock = [0.0]

        def sleep(s):
            clock[0] += s
        code, ev = cw.watch(Down(), offline_after=60, clock=lambda: clock[0], sleep=sleep)
        self.assertEqual(code, cw.EXIT_OFFLINE)
        self.assertEqual(ev["name"], "laptop.unreachable")
        self.assertGreaterEqual(ev["seconds"], 60)

    def test_watch_comes_back_without_offline_after(self):
        seq = [cw.Unreachable("offline")] * 3 + [{"crashed": True, "cursor": "j.5", "state": {},
                                                  "events": [{"name": "crash.at_login_screen", "data": {}}]}]

        class Flaky:
            name = "L"

            def wait(self, *a, **k):
                x = seq.pop(0)
                if isinstance(x, Exception):
                    raise x
                return x
        code, ev = cw.watch(Flaky(), clock=time.time, sleep=lambda s: None)
        self.assertEqual((code, ev["name"], ev["cursor"]), (0, "crash.at_login_screen", "j.5"))


class OverTheHub(unittest.TestCase):
    def setUp(self):
        Hub.offline, Hub.sse = False, False
        world(False)
        self.b = new_broker()
        self.b.crash_tick()

    def test_a_crash_wakes_the_watch_and_the_log_in_follows_the_rules(self):
        src = hub_src()
        t0 = time.time()
        crash_soon(self.b)
        code, ev = cw.watch(src)
        took = time.time() - t0
        self.assertEqual(code, 0)
        self.assertEqual(ev["name"], "crash.at_login_screen")
        self.assertEqual(ev["event"]["data"]["kind"], "session")
        self.assertLess(took, 10)
        print(f"\n    crash watch look -> watcher over the hub woken: {(took - 0.3) * 1000:.0f} ms", file=sys.stderr)
        ok, text = src.log_in()                                    # timer off: refused, his tap needed
        self.assertFalse(ok)
        self.assertIn("needs_tap", text)
        self.assertFalse(os.path.exists(HELPER_LOG))
        timer_on(self.b)
        ok, text = src.log_in()
        self.assertTrue(ok, text)
        world(False)
        threading.Timer(0.3, self.b.crash_tick).start()
        code, st = cw.wait_back(src, timeout=10)
        self.assertEqual(code, 0)
        self.assertTrue(st["logged_in"])
        self.assertIn(("sudo_wait_for_crash", "Main laptop"), Hub.calls)

    def test_wait_back_answers_at_once_when_he_is_back_already(self):
        t0 = time.time()
        code, st = cw.wait_back(hub_src(), timeout=30)
        self.assertEqual(code, 0)
        self.assertLess(time.time() - t0, 2)                       # not one 20 s wait first

    def test_sse_answers_work_too(self):
        Hub.sse = True
        world(True)
        self.b.crash_tick()
        code, ev = cw.watch(hub_src())
        self.assertEqual((code, ev["name"]), (0, "crash.at_login_screen"))

    def test_rearmed_watch_is_not_woken_by_the_same_crash(self):
        src = hub_src()
        world(True)
        self.b.crash_tick()
        code, ev = cw.watch(src)                                  # no cursor: the open crash at once
        self.assertEqual(code, 0)
        cw.WAIT = 1
        try:
            r = src.wait(ev["cursor"], 1)
            self.assertEqual(r["events"], [])                     # with the cursor: only a new one
        finally:
            cw.WAIT = 240

    def test_offline_then_the_unclean_boot_comes_as_a_crash(self):
        Hub.offline = True
        code, ev = cw.watch(hub_src(), offline_after=0.5, sleep=lambda s: time.sleep(0.1))
        self.assertEqual((code, ev["name"]), (cw.EXIT_OFFLINE, "laptop.unreachable"))
        # the watch runs on (no offline-after): the laptop boots after a kernel crash, the broker sees the unclean boot
        out = {}
        th = threading.Thread(target=lambda: out.update(r=cw.watch(hub_src(), sleep=lambda s: time.sleep(0.1))))
        th.start()
        time.sleep(0.5)
        world(False)
        write(SESSIONS, json.dumps(GREETER))
        write(JOURNAL, "\n")
        b2 = new_broker(prev_clean=False)
        Hub.offline = False
        b2.crash_tick()
        th.join(10)
        code, ev = out["r"]
        self.assertEqual(code, 0)
        self.assertEqual(ev["event"]["data"]["kind"], "boot")

    def test_wrong_token_or_device_is_a_setup_error(self):
        with self.assertRaises(cw.SetupError):
            cw.HubSource(HUB_URL, "wrong", "Main laptop").wait(None, 0)
        with self.assertRaises(cw.SetupError):
            cw.HubSource(HUB_URL, HUB_TOKEN, "Toaster").wait(None, 0)

    def test_hub_restart_forgets_the_session_and_the_watch_carries_on(self):
        src = hub_src()
        src.wait(None, 0)
        Hub.sessions.clear()
        with self.assertRaises(cw.Unreachable):
            src.wait(None, 0)
        self.assertIn("cursor", src.wait(None, 0))               # a new session by itself


class TheProgram(unittest.TestCase):
    """crash_watch.py as the real program, the way a Claude Code background task runs it."""

    def setUp(self):
        Hub.offline, Hub.sse = False, False
        world(False)
        self.b = new_broker()
        self.b.crash_tick()
        self.env = dict(os.environ, MCPGW_CRASH_WATCH_TOKEN=HUB_TOKEN)

    def run_cli(self, *args, wait=True):
        argv = [sys.executable, "-I", os.path.join(REPO, "gateway", "crash_watch.py"), *args, "--hub", HUB_URL,
                "--device", "Main laptop"]
        p = subprocess.Popen(argv, env=self.env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: p.poll() is None and (p.kill(), p.wait()))    # never leave a watcher behind
        if not wait:
            return p
        out, err = p.communicate(timeout=90)
        return p.returncode, out, err

    def test_watch_exits_on_the_crash_with_one_json_line(self):
        p = self.run_cli("watch", wait=False)
        time.sleep(1.0)
        self.assertIsNone(p.poll())                               # armed and waiting
        t0 = time.time()
        world(True)
        self.b.crash_tick()
        out, _ = p.communicate(timeout=90)
        took = time.time() - t0
        self.assertEqual(p.returncode, 0)
        ev = json.loads(out)
        self.assertEqual(ev["name"], "crash.at_login_screen")
        self.assertLess(took, 10)
        print(f"\n    crash watch look -> background program exited: {took * 1000:.0f} ms", file=sys.stderr)
        self.assertNotIn(HUB_TOKEN, out)
        code, out, _ = self.run_cli("login")
        self.assertEqual(code, cw.EXIT_TAP)                       # timer off
        timer_on(self.b)
        code, out, _ = self.run_cli("login")
        self.assertEqual(code, 0, out)
        self.assertIn("logged back in", out)

    def test_killed_watcher_rearmed_later_still_hears_a_crash_from_while_it_was_dead(self):
        p = self.run_cli("watch", wait=False)
        time.sleep(1.0)
        p.send_signal(signal.SIGTERM)                             # the watcher dies
        p.communicate(timeout=10)
        self.assertNotEqual(p.returncode, 0)
        world(True)
        self.b.crash_tick()                                       # the crash happens while nobody watches
        world(False)
        self.b._open_crash = None                                 # and is over again (so "open" does not answer)
        code, out, _ = self.run_cli("watch")                      # re-armed with the saved cursor
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["name"], "crash.at_login_screen")

    def test_no_token_bad_token(self):
        self.env.pop("MCPGW_CRASH_WATCH_TOKEN")
        code, _, err = self.run_cli("status")
        self.assertEqual(code, cw.EXIT_SETUP)
        self.assertIn("no token", err)
        self.env["MCPGW_CRASH_WATCH_TOKEN"] = "nope"
        code, _, err = self.run_cli("watch")
        self.assertEqual(code, cw.EXIT_SETUP)
        self.assertIn("refused the token", err)

    def test_status(self):
        code, out, _ = self.run_cli("status")
        self.assertEqual(code, 0)
        st = json.loads(out)["state"]
        self.assertTrue(st["logged_in"])
        self.assertIsNone(st["open_crash"])


class FakeSource:
    name = "Main laptop"

    def __init__(self):
        self.q = []
        self.cv = threading.Condition()
        self.asked = 0

    def wait(self, cursor, wait, all_events=False):
        with self.cv:
            if not self.q:
                self.cv.wait(timeout=min(wait, 0.2))
            evs, self.q = self.q, []
        return {"events": evs, "cursor": "x", "state": {"logged_in": not evs}}

    def feed(self, e):
        with self.cv:
            self.q.append(e)
            self.cv.notify_all()

    def log_in(self):
        self.asked += 1
        return False, "not logged in: needs_tap: ask the owner"


class TheBridge(unittest.TestCase):
    """`crash-watch serve`: the MCP events extension (SEP-3415) and a Claude Code channel, over stdio."""

    META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28", "io.modelcontextprotocol/clientCapabilities": {}}

    def setUp(self):
        self.out = []
        self.cv = threading.Condition()
        self.src = FakeSource()

        def w(line):
            with self.cv:
                self.out.append(json.loads(line))
                self.cv.notify_all()
        self.br = cw.Bridge(self.src, channel=True, write=w)
        threading.Thread(target=self.br.watch_loop, daemon=True).start()
        self.addCleanup(setattr, self.br, "stopped", True)

    def take(self, pred, timeout=5):
        end = time.time() + timeout
        with self.cv:
            while True:
                for m in self.out:
                    if pred(m):
                        self.out.remove(m)
                        return m
                if time.time() > end:
                    self.fail(f"not sent; sent: {self.out}")
                self.cv.wait(0.1)

    def req(self, rid, method, params=None):
        self.br.handle({"jsonrpc": "2.0", "id": rid, "method": method, "params": dict(params or {}, _meta=self.META)})
        return self.take(lambda m: m.get("id") == rid and ("result" in m or "error" in m))

    def test_discover_says_events_and_channel(self):
        r = self.req("d", "server/discover")["result"]
        self.assertEqual(r["supportedVersions"], ["2026-07-28"])
        self.assertIn("io.modelcontextprotocol/events", r["capabilities"]["extensions"])
        self.assertIn("claude/channel", r["capabilities"]["experimental"])
        self.assertEqual(r["resultType"], "complete")
        self.br.handle({"jsonrpc": "2.0", "id": "x", "method": "server/discover",
                        "params": {"_meta": {"io.modelcontextprotocol/protocolVersion": "2099-01-01"}}})
        self.assertEqual(self.take(lambda m: m.get("id") == "x")["error"]["code"], -32022)
        legacy = self.req(1, "initialize", {"protocolVersion": "2025-11-25"})["result"]
        self.assertEqual(legacy["protocolVersion"], "2025-11-25")
        names = [e["name"] for e in self.req(2, "events/list")["result"]["events"]]
        self.assertEqual(names, ["crash.at_login_screen", "laptop.changed"])

    def test_legacy_protocol_refuses_discover_so_the_client_uses_initialize(self):
        br = cw.Bridge(self.src, channel=True, legacy=True, write=lambda line: self.out.append(json.loads(line)))
        br.handle({"jsonrpc": "2.0", "id": "d", "method": "server/discover", "params": {"_meta": self.META}})
        self.assertEqual(self.take(lambda m: m.get("id") == "d")["error"]["code"], -32601)
        br.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-11-25"}})
        r = self.take(lambda m: m.get("id") == 1)["result"]
        self.assertIn("claude/channel", r["capabilities"]["experimental"])

    def test_stream_pushes_the_crash_and_the_channel_says_it(self):
        self.br.handle({"jsonrpc": "2.0", "id": 7, "method": "events/stream",
                        "params": {"name": "crash.at_login_screen", "arguments": {}, "cursor": None,
                                   "heartbeatMs": 5000, "_meta": self.META}})
        act = self.take(lambda m: m.get("method") == "notifications/events/active")
        self.assertEqual(act["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"], 7)
        self.src.feed({"name": "laptop.started", "eventId": "j-1", "data": {"laptop": "Main laptop"}})
        self.src.feed({"name": "crash.at_login_screen", "eventId": "j-2",
                       "data": {"laptop": "Main laptop", "text": "GNOME crashed at 16:40", "incident": "i1"}})
        ev = self.take(lambda m: m.get("method") == "notifications/events/event")
        self.assertEqual((ev["params"]["name"], ev["params"]["eventId"]), ("crash.at_login_screen", "j-2"))
        self.assertEqual(ev["params"]["_meta"]["io.modelcontextprotocol/subscriptionId"], 7)
        ch = self.take(lambda m: m.get("method") == "notifications/claude/channel"
                       and m["params"]["meta"]["event"] == "crash_at_login_screen")
        self.assertIn("GNOME crashed", ch["params"]["content"])
        # the laptop.started event went to no crash stream
        self.assertFalse(any(m.get("method") == "notifications/events/event" for m in self.out))
        self.br.handle({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 7}})
        fin = self.take(lambda m: m.get("id") == 7)
        self.assertEqual(fin["result"]["resultType"], "complete")

    def test_the_open_crash_and_the_same_event_are_sent_once(self):
        class Open(FakeSource):
            def wait(self, cursor, wait, all_events=False):
                ev = {"name": "crash.at_login_screen", "eventId": "j-5", "data": {"incident": "i5"}}
                if cursor is None:                         # first look: the crash is open (and comes as an event)
                    return {"events": [ev], "cursor": "x", "state": {"open_crash": ev, "logged_in": False}}
                time.sleep(0.05)
                return {"events": [ev], "cursor": "x", "state": {"open_crash": ev}}     # repeated by mistake
        out = []
        br = cw.Bridge(Open(), channel=True, write=lambda line: out.append(json.loads(line)))
        threading.Thread(target=br.watch_loop, daemon=True).start()
        time.sleep(0.5)
        br.stopped = True
        chans = [m for m in out if m.get("method") == "notifications/claude/channel"]
        self.assertEqual(len(chans), 1, chans)
        self.assertTrue(chans[0]["params"]["content"].startswith("Main laptop is at the login screen"))

    def test_poll_with_cursors(self):
        r = self.req(1, "events/poll", {"name": "crash.at_login_screen", "arguments": {}, "cursor": None})["result"]
        self.assertEqual(r["events"], [])
        cur = r["cursor"]
        self.src.feed({"name": "crash.at_login_screen", "eventId": "j-9", "data": {"incident": "i9"}})
        self.take(lambda m: m.get("method") == "notifications/claude/channel")
        r = self.req(2, "events/poll", {"name": "crash.at_login_screen", "arguments": {}, "cursor": cur})["result"]
        self.assertEqual([e["eventId"] for e in r["events"]], ["j-9"])
        r2 = self.req(3, "events/poll", {"name": "crash.at_login_screen", "arguments": {}, "cursor": r["cursor"]})
        self.assertEqual(r2["result"]["events"], [])
        bad = self.req(4, "events/poll", {"name": "nope", "arguments": {}, "cursor": None})
        self.assertEqual(bad["error"]["code"], -32023)
        self.assertTrue(self.req(5, "events/poll", {"name": "laptop.changed", "cursor": "zzz"})["result"]["truncated"])
        self.assertEqual(self.req(6, "events/subscribe", {"name": "crash.at_login_screen"})["error"]["code"], -32026)

    def test_request_log_in_tool(self):
        tools = [t["name"] for t in self.req(1, "tools/list")["result"]["tools"]]
        self.assertEqual(tools, ["crash_watch_status", "request_log_in"])
        r = self.req(2, "tools/call", {"name": "request_log_in", "arguments": {}})["result"]
        self.assertTrue(r["isError"])
        self.assertIn("needs_tap", r["content"][0]["text"])
        self.assertEqual(self.src.asked, 1)

    def test_unreachable_and_back_are_events_seen_from_this_device(self):
        class Down(FakeSource):
            down = True

            def wait(self, cursor, wait, all_events=False):
                if self.down:
                    raise cw.Unreachable("Device Main laptop is offline")
                return super().wait(cursor, wait, all_events)
        src = Down()
        br = cw.Bridge(src, channel=True, offline_after=0.2, write=lambda line: self.out.append(json.loads(line)))
        cw_min = cw.RETRY_MIN
        cw.RETRY_MIN = 0.1
        try:
            threading.Thread(target=br.watch_loop, daemon=True).start()
            self.take(lambda m: m.get("method") == "notifications/claude/channel"
                      and m["params"]["meta"]["event"] == "laptop_unreachable", timeout=5)
            src.down = False
            self.take(lambda m: m.get("method") == "notifications/claude/channel"
                      and m["params"]["meta"]["event"] == "laptop_reachable", timeout=5)
        finally:
            br.stopped = True
            cw.RETRY_MIN = cw_min


if __name__ == "__main__":
    unittest.main(verbosity=1)
