#!/usr/bin/env python3
"""Crash watch for monitoring agents (docs/AGENT-EVENTS.md): hear about a crash on a laptop in real time, from
another device, and ask for the log-in. Stdlib only.

  mcp-gateway crash-watch watch    [--events crash|all] [--offline-after S] [--fresh]   blocks; exits on an event
  mcp-gateway crash-watch login                                                       asks for the log-in
  mcp-gateway crash-watch wait-back [--timeout S]                                     until the owner is logged in
  mcp-gateway crash-watch status                                                      one look, no waiting
  mcp-gateway crash-watch serve    [--channel]        stdio MCP server fed by the same watch: the MCP events
                                                       extension (SEP-3415), or with --channel a Claude Code
                                                       channel (then the old initialize handshake, no events)

Where it gets the events (one of):
  --hub URL --device NAME   the hub's /mcp (tailnet), token from MCPGW_CRASH_WATCH_TOKEN or --token-file FILE; the
                            hub's static client (on the hub: mcp-gateway client add crash-watch, then trust it). The
                            watcher can live on any device of the tailnet: the hub, the other laptop.
  --config FILE             a JSON file {"url", "token", "device"} (mode 600) instead of the three above
  --local                   this laptop's own broker socket (~/.mcp-gateway/sudo.sock): tests, or a watcher on the
                            laptop itself (which dies with a kernel crash, so prefer another device)

Exit codes of watch: 0 an event (one JSON line on stdout), 3 the laptop stayed unreachable for --offline-after s,
2 setup or authorization problem. login: 0 logged in, 4 needs the owner's tap, 1 refused or failed. wait-back: 0 the
owner is logged in, 5 timed out. Nothing here holds or prints a password; the token is read, never printed.

Nothing here can log a laptop in by itself: `login` calls the laptop's log_back_in_after_crash, whose rules decide
(the owner's phone, or "Log back in without asking" while its timer runs; docs/REBOOT.md).
"""
import json
import os
import random
import socket
import sys
import threading
import time
import urllib.error
import urllib.request

WAIT = 240                  # seconds of one blocking call (the tool's own cap is 280)
RETRY_MIN, RETRY_MAX = 2.0, 30.0
STATE_DIR = os.environ.get("MCPGW_CRASH_WATCH_STATE",
                           os.path.join(os.path.expanduser("~"), ".cache", "mcpgw-crash-watch"))
EXIT_EVENT, EXIT_FAIL, EXIT_SETUP, EXIT_OFFLINE, EXIT_TAP, EXIT_TIMEOUT = 0, 1, 2, 3, 4, 5


class SetupError(Exception):
    """Wrong URL, token or device: retrying does not help."""


class Unreachable(Exception):
    """The hub or the laptop cannot be reached now (offline, restarting): retry."""


def parse_answer(text):
    """The JSON line wait_for_crash puts last in its answer (the hub may add a 'Ran on' line before it)."""
    for ln in reversed((text or "").splitlines()):
        ln = ln.strip()
        if ln.startswith("{") and ln.endswith("}"):
            try:
                d = json.loads(ln)
            except ValueError:
                continue
            if isinstance(d, dict) and "cursor" in d:
                return d
    return None


OFFLINE_WORDS = ("offline", "unreachable", "not reachable", "could not reach", "cannot reach", "connection refused",
                 "timed out", "timeout", "update needed", "restarting", "is down", "lost", "no route")


# ---- sources ---------------------------------------------------------------------------------------------------
class LocalSource:
    """This laptop's broker socket (the same ops the gateway's sudo backend uses)."""

    def __init__(self, sock=None):
        home = os.environ.get("MCPGW_HOME", os.path.join(os.path.expanduser("~"), ".mcp-gateway"))
        self.sock = sock or os.path.join(home, "sudo.sock")
        self.name = "this laptop"

    def _ask(self, msg, wait):
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
            s.settimeout(wait)
            try:
                s.connect(self.sock)
            except OSError as e:
                raise Unreachable(f"the sudo broker is not running ({e.strerror or e})")
            s.sendall((json.dumps(msg) + "\n").encode())
            buf = b""
            try:
                while not buf.endswith(b"\n"):
                    chunk = s.recv(65536)
                    if not chunk:
                        break
                    buf += chunk
            except OSError as e:
                raise Unreachable(f"the sudo broker stopped answering ({e})")
        if not buf:
            raise Unreachable("the sudo broker closed the connection")
        return json.loads(buf)

    def wait(self, cursor, wait, all_events=False):
        r = self._ask({"op": "events", "cursor": cursor, "wait": wait, "crash_only": not all_events}, wait + 30)
        if r.get("error") == "bad_request":
            raise SetupError("this laptop's sudo broker is older than 0.1.7 and has no crash events "
                             "(mcp-gateway-sudo self-update main)")
        if "error" in r:
            raise SetupError(r["error"])
        return {"crashed": any(e.get("name") == "crash.at_login_screen" for e in r.get("events") or []),
                "events": r.get("events") or [], "cursor": r.get("cursor"), "truncated": r.get("truncated"),
                "state": r.get("state") or {}}

    def log_in(self):
        r = self._ask({"action": "crash-login"}, 90 + 240)
        if r.get("ok"):
            return True, f"logged back in after the crash ({r.get('mode', 'relogin')})"
        return False, "not logged in: " + str(r.get("error") or r.get("message") or r)


class HubSource:
    """The hub's MCP endpoint (streamable HTTP), as a static client. Calls the laptop's sudo tools through it."""

    def __init__(self, url, token, device=None, prefix="sudo_", timeout=WAIT + 60):
        self.url = url.rstrip("/")
        if not self.url.endswith("/mcp"):
            self.url += "/mcp"
        self.token, self.device, self.prefix, self.timeout = token, device, prefix, timeout
        self.sid, self.n = None, 0
        self.name = device or "the laptop"

    def _post(self, msg, timeout):
        h = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
             "Authorization": "Bearer " + self.token}
        if self.sid:
            h["Mcp-Session-Id"] = self.sid
        req = urllib.request.Request(self.url, data=json.dumps(msg).encode(), headers=h, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                if r.headers.get("Mcp-Session-Id"):
                    self.sid = r.headers["Mcp-Session-Id"]
                ctype = r.headers.get("Content-Type", "")
                body = r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            if e.code in (401, 403):
                raise SetupError(f"the hub refused the token (HTTP {e.code})")
            if e.code == 404 and self.sid:
                self.sid = None                      # the hub forgot the session (restart): start a new one
                raise Unreachable("the hub restarted (session gone)")
            raise Unreachable(f"HTTP {e.code} from the hub")
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise Unreachable(f"cannot reach the hub ({getattr(e, 'reason', e)})")
        if "id" not in msg:
            return None
        if "text/event-stream" in ctype:              # a streamed answer: the message with our id
            for ln in body.splitlines():
                if ln.startswith("data:"):
                    try:
                        m = json.loads(ln[5:].strip())
                    except ValueError:
                        continue
                    if isinstance(m, dict) and m.get("id") == msg["id"]:
                        return m
            raise Unreachable("the hub's stream ended without an answer")
        try:
            return json.loads(body) if body.strip() else None
        except ValueError:
            raise Unreachable("the hub sent something that is not JSON")

    def _request(self, method, params, timeout):
        self.n += 1
        return self._post({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params}, timeout)

    def _ensure(self):
        if self.sid:
            return
        r = self._request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                         "clientInfo": {"name": "mcpgw-crash-watch", "version": "1"}}, 60)
        if not isinstance(r, dict) or "result" not in r:
            raise SetupError(f"the hub did not accept the session: {(r or {}).get('error')}")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"}, 30)

    def call(self, tool, args, timeout=None):
        self._ensure()
        a = dict(args)
        if self.device:
            a["device"] = self.device
        r = self._request("tools/call", {"name": self.prefix + tool, "arguments": a}, timeout or self.timeout)
        if not isinstance(r, dict):
            raise Unreachable("no answer from the hub")
        if "error" in r:
            msg = str((r["error"] or {}).get("message", r["error"]))
            if any(w in msg.lower() for w in OFFLINE_WORDS):
                raise Unreachable(msg)
            raise SetupError(msg)
        res = r.get("result") or {}
        text = "\n".join(c.get("text", "") for c in res.get("content") or [] if isinstance(c, dict))
        return bool(res.get("isError")), text

    def wait(self, cursor, wait, all_events=False):
        args = {"timeout": wait, "all_events": bool(all_events)}
        if cursor:
            args["cursor"] = cursor
        err, text = self.call("wait_for_crash", args, wait + 60)
        d = parse_answer(text)
        if d is not None and not err:
            return d
        low = text.lower()
        if "unknown tool" in low or "not found" in low and "tool" in low:
            raise SetupError("the laptop's gateway has no wait_for_crash (it needs sudo broker 0.1.7): " + text[:300])
        if any(w in low for w in OFFLINE_WORDS):
            raise Unreachable(text[:300])
        raise SetupError(text[:300])

    def log_in(self):
        err, text = self.call("log_back_in_after_crash", {}, 90 + 240 + 60)
        if not err and "logged back in" in text:
            return True, text.strip()
        if any(w in text.lower() for w in OFFLINE_WORDS) and "needs_tap" not in text:
            raise Unreachable(text[:300])
        return False, text.strip()


# ---- the watch ---------------------------------------------------------------------------------------------------
def state_path(src):
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in (src.name or "laptop"))[:60]
    return os.path.join(STATE_DIR, f"{safe}.json")


def load_cursor(src):
    try:
        with open(state_path(src)) as f:
            c = json.load(f).get("cursor")
        return c if isinstance(c, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def save_cursor(src, cursor):
    if not cursor:
        return
    os.makedirs(STATE_DIR, exist_ok=True)
    p = state_path(src)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"cursor": cursor, "saved": time.time()}, f)
    os.replace(tmp, p)


def watch(src, all_events=False, offline_after=0.0, cursor=None, out=print, clock=time.time, sleep=time.sleep,
          on_wait=None):
    """Block until an event (or the laptop stayed unreachable for offline_after s, when that is > 0).
    Returns (exit code, the event dict for stdout)."""
    down_since, delay = None, RETRY_MIN
    while True:
        try:
            # No cursor yet: one look that returns at once (an open crash answers it), so the position is saved
            # before the long wait; a watcher killed while waiting, run again, still hears a crash from meanwhile.
            r = src.wait(cursor, WAIT if cursor else 0, all_events=all_events)
        except Unreachable as e:
            t = clock()
            down_since = down_since or t
            if offline_after and t - down_since >= offline_after:
                return EXIT_OFFLINE, {"name": "laptop.unreachable", "laptop": src.name,
                                      "since": round(down_since, 1), "seconds": round(t - down_since, 1),
                                      "reason": str(e)[:300], "cursor": cursor,
                                      "next": "the laptop may have crashed hard or lost power: run watch again; "
                                              "after it boots, the unclean restart comes as a crash"}
            sleep(delay + random.uniform(0, delay / 4))
            delay = min(delay * 2, RETRY_MAX)
            continue
        down_since, delay = None, RETRY_MIN
        if on_wait:
            on_wait(r)
        evs = r.get("events") or []
        cursor = r.get("cursor") or cursor
        if evs and (all_events or r.get("crashed")):
            ev = next((e for e in reversed(evs) if e.get("name") == "crash.at_login_screen"), evs[-1])
            st = {k: v for k, v in (r.get("state") or {}).items() if k not in ("open_crash", "cursor")}
            slim = [{k: v for k, v in e.items() if k not in ("seq", "time", "cursor")} for e in evs]
            return EXIT_EVENT, {"name": ev.get("name"), "laptop": src.name, "event": slim[evs.index(ev)],
                                **({"other_events": [e for e in slim if e["eventId"] != ev.get("eventId")]}
                                   if len(evs) > 1 else {}),
                                "cursor": cursor, "state": st,
                                "next": "crash: run `mcp-gateway crash-watch login` (or call "
                                        "log_back_in_after_crash), then `wait-back`, then `watch` again"
                                if ev.get("name") == "crash.at_login_screen" else "run watch again"}


def wait_back(src, timeout=300.0, clock=time.time, sleep=time.sleep):
    """Until the owner is in a graphical session again (the broker's crash watch looks every 10 s)."""
    end = clock() + timeout
    cursor, last = None, None
    while clock() < end:
        try:
            # the first look returns at once: the owner may be back already (bug 6 of record 2026-12-30_1557)
            r = src.wait(cursor, min(20, max(1, int(end - clock()))) if cursor else 0, all_events=True)
        except Unreachable:
            sleep(2)                                  # the login screen restarting can cut the link for a while
            continue
        cursor = r.get("cursor") or cursor
        last = {k: v for k, v in (r.get("state") or {}).items() if k != "cursor"}
        if last.get("logged_in") is True:
            return EXIT_EVENT, last
    return EXIT_TIMEOUT, last


# ---- the MCP events bridge (stdio): for Claude Code on the watcher's device -------------------------------------
EVENTS_EXT = "io.modelcontextprotocol/events"
MODERN = "2026-07-28"
EVENT_DESCRIPTORS = [
    {"name": "crash.at_login_screen",
     "description": "The laptop is at the login screen after a crash it detected (GNOME crashed, or an unclean "
                    "restart). Ask for the log-in with the request_log_in tool; the owner's rules decide.",
     "delivery": ["push", "poll"], "inputSchema": {"type": "object", "properties": {}},
     "payloadSchema": {"type": "object", "properties": {
         "laptop": {"type": "string"}, "incident": {"type": "string"}, "kind": {"type": "string"},
         "crash_at": {"type": "integer"}, "text": {"type": "string"}, "without_asking": {"type": "boolean"}}}},
    {"name": "laptop.changed",
     "description": "Anything else about the watched laptop: its broker started (it booted), a crash log-in started "
                    "or failed, the owner is back, or the laptop became unreachable or reachable again (seen from "
                    "this device).",
     "delivery": ["push", "poll"], "inputSchema": {"type": "object", "properties": {}},
     "payloadSchema": {"type": "object"}},
]


class Bridge:
    """A stdio MCP server fed by the watch loop. Speaks 2026-07-28 (server/discover) and the legacy initialize.
    Events go out as the events extension's push (events/stream), its poll (events/poll), and, with --channel, as a
    Claude Code channel notification. Its own buffer gives local cursors ("b<n>")."""

    KEEP = 100

    def __init__(self, src, channel=False, offline_after=60.0, write=None, legacy=False):
        self.src, self.channel, self.offline_after, self.legacy = src, channel, offline_after, legacy
        self.cv = threading.Condition()
        self.buf, self.n = [], 0
        self.streams = {}            # request id -> {"name", "hb"}
        self.state = {}
        self._out_lock = threading.Lock()
        self._write = write or self._stdout
        self.stopped = False
        self._pushed = set()         # upstream eventIds already sent

    @staticmethod
    def _stdout(line):
        sys.stdout.write(line + "\n")
        sys.stdout.flush()

    TRACE = os.environ.get("MCPGW_CRASH_WATCH_TRACE")      # a file for every message in and out (debugging)

    def trace(self, way, obj):
        if self.TRACE:
            with open(self.TRACE, "a") as f:
                f.write(f"{time.time():.3f} {way} {json.dumps(obj, separators=(',', ':'))[:2000]}\n")

    def send(self, obj):
        with self._out_lock:
            self.trace("OUT", obj)
            self._write(json.dumps(obj, separators=(",", ":")))

    # the watch feeding the buffer
    def push(self, upstream_name, data, upstream=None):
        kind = "crash.at_login_screen" if upstream_name == "crash.at_login_screen" else "laptop.changed"
        if (upstream or {}).get("eventId"):
            self._pushed = (self._pushed | {upstream["eventId"]}) if len(self._pushed) < 500 else {upstream["eventId"]}
        with self.cv:
            self.n += 1
            t = time.time()
            ev = {"eventId": (upstream or {}).get("eventId") or f"local-{self.n}", "name": kind,
                  "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t * 1000) % 1000:03d}Z",
                  "data": dict(data, event=upstream_name), "cursor": f"b{self.n}", "_n": self.n}
            self.buf = (self.buf + [ev])[-self.KEEP:]
            streams = dict(self.streams)
            self.cv.notify_all()
        wire = {k: v for k, v in ev.items() if k != "_n"}
        for rid, sub in streams.items():
            if sub["name"] == kind:
                self.send({"jsonrpc": "2.0", "method": "notifications/events/event",
                           "params": dict(wire, _meta={"io.modelcontextprotocol/subscriptionId": rid})})
        if self.channel:
            d = ev["data"]
            if kind == "crash.at_login_screen":
                text = (f"{self.src.name} is at the login screen: {d.get('text', 'it crashed')}. "
                        "To get the desktop back, call the request_log_in tool (the owner's rules decide).")
            else:
                text = f"{self.src.name}: {upstream_name}"
            self.send({"jsonrpc": "2.0", "method": "notifications/claude/channel",
                       "params": {"content": text, "meta": {"event": upstream_name.replace(".", "_"),
                                                            "laptop": str(self.src.name)}}})
        return ev

    def watch_loop(self):
        cursor, down_since, told_down = None, None, False
        delay = RETRY_MIN
        while not self.stopped:
            try:
                # the first look returns at once (it gives the cursor and an open crash); then long waits
                r = self.src.wait(cursor, 60 if cursor else 0, all_events=True)
            except SetupError as e:
                self.push("watch.error", {"laptop": self.src.name, "error": str(e)[:300]})
                time.sleep(RETRY_MAX)
                continue
            except Unreachable as e:
                t = time.time()
                down_since = down_since or t
                if not told_down and t - down_since >= self.offline_after:
                    told_down = True
                    self.push("laptop.unreachable", {"laptop": self.src.name, "since": round(down_since),
                                                     "reason": str(e)[:200]})
                time.sleep(delay + random.uniform(0, delay / 4))
                delay = min(delay * 2, RETRY_MAX)
                continue
            if told_down:
                self.push("laptop.reachable", {"laptop": self.src.name, "seconds_down": round(time.time() - down_since)})
            down_since, told_down, delay = None, False, RETRY_MIN
            self.state = r.get("state") or {}
            first = cursor is None
            cursor = r.get("cursor") or cursor
            evs = r.get("events") or []
            if first and not evs and self.state.get("open_crash"):
                oc = self.state["open_crash"]          # the watch started during a crash: say so once
                self.push(oc.get("name", "crash.at_login_screen"), oc.get("data") or {}, oc)
            for e in evs:
                if e.get("eventId") and e.get("eventId") in self._pushed:
                    continue                           # never twice (bug 7 of record 2026-12-30_1557)
                self.push(e.get("name", "?"), e.get("data") or {}, e)

    # MCP
    def _caps(self):
        caps = {"tools": {}, "extensions": {EVENTS_EXT: {}}}
        if self.channel:
            caps["experimental"] = {"claude/channel": {}}
        return caps

    INSTRUCTIONS = ("This server watches a laptop for crashes. When the laptop is at the login screen after a crash "
                    "you get a crash.at_login_screen event (subscribe to it) or, as a channel, a <channel> message. "
                    "Then call request_log_in once (the owner's rules decide: their phone, or 'Log back in without "
                    "asking'); if it says the owner must tap, tell the user and do not retry in a loop. "
                    "crash_watch_status shows the laptop now.")

    TOOLS = [
        {"name": "crash_watch_status", "description": "The watched laptop now: logged in or at the login screen, "
                                                      "an open crash, 'Log back in without asking' on or off.",
         "inputSchema": {"type": "object", "properties": {}}},
        {"name": "request_log_in", "description": "Ask the watched laptop to log the owner back in after the crash "
                                                  "it detected (its log_back_in_after_crash). Its rules decide; it "
                                                  "never logs in after a plain log-out. Call once per crash.",
         "inputSchema": {"type": "object", "properties": {}}},
    ]

    def _result(self, modern, res):
        if modern:
            res = dict(res, resultType="complete")
        return res

    def handle(self, m):
        meth, p, rid = m.get("method"), m.get("params") or {}, m.get("id")
        modern = isinstance(p.get("_meta"), dict) and p["_meta"].get("io.modelcontextprotocol/protocolVersion") \
            == MODERN
        if meth == "notifications/cancelled":
            req = p.get("requestId")
            with self.cv:
                sub = self.streams.pop(req, None)
            if sub is not None:
                self.send({"jsonrpc": "2.0", "id": req, "result": {
                    "resultType": "complete", "_meta": {"io.modelcontextprotocol/subscriptionId": req}}})
            return
        if rid is None:
            return
        if meth == "server/discover" and self.legacy:
            return self.send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}})
        if meth == "server/discover":
            ver = p.get("_meta", {}).get("io.modelcontextprotocol/protocolVersion")
            if ver and ver != MODERN:
                return self.send({"jsonrpc": "2.0", "id": rid, "error": {
                    "code": -32022, "message": "Unsupported protocol version",
                    "data": {"supported": [MODERN, "2025-11-25"], "requested": ver}}})
            return self.send({"jsonrpc": "2.0", "id": rid, "result": {
                "resultType": "complete", "supportedVersions": [MODERN], "capabilities": self._caps(),
                "_meta": {"io.modelcontextprotocol/serverInfo": {"name": "mcpgw-crash-watch", "version": "1"}},
                "instructions": self.INSTRUCTIONS, "ttlMs": 3600000, "cacheScope": "private"}})
        if meth == "initialize":
            return self.send({"jsonrpc": "2.0", "id": rid, "result": {
                "protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": self._caps(),
                "serverInfo": {"name": "mcpgw-crash-watch", "version": "1"}, "instructions": self.INSTRUCTIONS}})
        if meth == "ping":
            return self.send({"jsonrpc": "2.0", "id": rid, "result": self._result(modern, {})})
        if meth == "tools/list":
            return self.send({"jsonrpc": "2.0", "id": rid, "result": self._result(modern, {"tools": self.TOOLS})})
        if meth == "tools/call":
            threading.Thread(target=self._tool, args=(rid, p, modern), daemon=True).start()
            return
        if meth == "events/list":
            return self.send({"jsonrpc": "2.0", "id": rid, "result": {"resultType": "complete",
                                                                       "events": EVENT_DESCRIPTORS}})
        if meth in ("events/poll", "events/stream"):
            name = p.get("name")
            if name not in [d["name"] for d in EVENT_DESCRIPTORS]:
                return self.send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32023,
                                                                         "message": f"no event type {name!r}"}})
            cur = p.get("cursor")
            with self.cv:
                n = self.n if not cur else (int(cur[1:]) if isinstance(cur, str) and cur[1:].isdigit() else -1)
                bad = n < 0 or n > self.n
                n = self.n if bad else n
                first = self.buf[0]["_n"] if self.buf else self.n + 1
                trunc = bad or n < first - 1
                if meth == "events/stream":
                    self.streams[rid] = {"name": name}
                evs = [{k: v for k, v in e.items() if k != "_n"} for e in self.buf
                       if e["_n"] > n and e["name"] == name]
                now_cursor = f"b{self.n}"
            if meth == "events/poll":
                cap = p.get("maxEvents")
                more = isinstance(cap, int) and 0 < cap < len(evs)
                if more:
                    evs = evs[:cap]
                return self.send({"jsonrpc": "2.0", "id": rid, "result": {
                    "resultType": "complete", "events": evs, "cursor": evs[-1]["cursor"] if more else now_cursor,
                    "truncated": trunc, "hasMore": more, "nextPollMs": 5000}})
            hb = p.get("heartbeatMs") if isinstance(p.get("heartbeatMs"), int) else 30000
            hb = min(max(hb, 5000), 300000)
            self.streams[rid]["hb"] = hb
            self.send({"jsonrpc": "2.0", "method": "notifications/events/active", "params": {
                "cursor": now_cursor, "truncated": trunc, "heartbeatMs": hb,
                "_meta": {"io.modelcontextprotocol/subscriptionId": rid}}})
            for e in evs:                               # replay after the client's cursor
                self.send({"jsonrpc": "2.0", "method": "notifications/events/event",
                           "params": dict(e, _meta={"io.modelcontextprotocol/subscriptionId": rid})})
            threading.Thread(target=self._heartbeat, args=(rid, hb), daemon=True).start()
            return
        if meth == "events/subscribe":
            return self.send({"jsonrpc": "2.0", "id": rid, "error": {
                "code": -32026, "message": "webhook delivery is not offered: use events/stream or events/poll"}})
        if meth == "events/unsubscribe":
            return self.send({"jsonrpc": "2.0", "id": rid, "result": {"resultType": "complete"}})
        self.send({"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": "method not found"}})

    def _heartbeat(self, rid, hb):
        while True:
            time.sleep(hb / 1000.0)
            with self.cv:
                if rid not in self.streams or self.stopped:
                    return
                cur = f"b{self.n}"
            self.send({"jsonrpc": "2.0", "method": "notifications/events/heartbeat",
                       "params": {"cursor": cur, "_meta": {"io.modelcontextprotocol/subscriptionId": rid}}})

    def _tool(self, rid, p, modern):
        name = p.get("name")
        try:
            if name == "crash_watch_status":
                st = self.state or {}
                text = json.dumps(st) if st else "not reached the laptop yet"
                err = False
            elif name == "request_log_in":
                ok, text = self.src.log_in()
                err = not ok
            else:
                text, err = f"unknown tool {name}", True
        except (Unreachable, SetupError) as e:
            text, err = f"not done: {e}", True
        self.send({"jsonrpc": "2.0", "id": rid, "result": self._result(
            modern, {"content": [{"type": "text", "text": text}], "isError": err})})

    def serve(self, stdin=None):
        threading.Thread(target=self.watch_loop, daemon=True, name="crash-watch").start()
        for line in (stdin or sys.stdin):
            try:
                m = json.loads(line)
            except ValueError:
                continue
            if isinstance(m, dict):
                self.trace("IN", m)
                self.handle(m)
        self.stopped = True


# ---- command line --------------------------------------------------------------------------------------------
def _opts(argv):
    o, rest, i = {}, [], 0
    flags = {"--local", "--fresh", "--channel", "--legacy-protocol"}
    while i < len(argv):
        a = argv[i]
        if a in flags:
            o[a[2:]] = True
        elif a.startswith("--") and i + 1 < len(argv):
            o[a[2:]] = argv[i + 1]
            i += 1
        else:
            rest.append(a)
        i += 1
    return o, rest


def source_from(o):
    if o.get("local"):
        return LocalSource(o.get("socket"))
    if o.get("config"):
        try:
            with open(os.path.expanduser(o["config"])) as f:
                c = json.load(f)
            o = dict({"hub": c.get("url"), "device": c.get("device")}, **o)
            if c.get("token") and not o.get("token-file"):
                os.environ["MCPGW_CRASH_WATCH_TOKEN"] = str(c["token"])
        except (OSError, ValueError, AttributeError) as e:
            raise SetupError(f"cannot read the config file: {e}")
    url = o.get("hub") or os.environ.get("MCPGW_CRASH_WATCH_HUB")
    if not url:
        raise SetupError("say where to watch: --hub URL --device NAME (or --local on the laptop itself)")
    tok = os.environ.get("MCPGW_CRASH_WATCH_TOKEN", "")
    if o.get("token-file"):
        try:
            with open(os.path.expanduser(o["token-file"])) as f:
                tok = f.read().strip()
        except OSError as e:
            raise SetupError(f"cannot read the token file: {e}")
    if not tok:
        raise SetupError("no token: set MCPGW_CRASH_WATCH_TOKEN or --token-file FILE (on the hub: mcp-gateway "
                         "client add crash-watch, then mcp-gateway client token crash-watch)")
    return HubSource(url, tok, o.get("device") or os.environ.get("MCPGW_CRASH_WATCH_DEVICE"),
                     prefix=o.get("tool-prefix", "sudo_"))


USAGE = __doc__.split("Where it gets")[0].strip()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip())
        return 0
    cmd, (o, _) = argv[0], _opts(argv[1:])
    try:
        src = source_from(o)
        if cmd == "watch":
            cursor = o.get("cursor") or (None if o.get("fresh") else load_cursor(src))
            code, ev = watch(src, all_events=o.get("events") == "all",
                             offline_after=float(o.get("offline-after") or 0),
                             cursor=cursor, on_wait=lambda r: save_cursor(src, r.get("cursor")))
            save_cursor(src, ev.get("cursor"))
            print(json.dumps(ev), flush=True)
            return code
        if cmd == "login":
            ok, text = src.log_in()
            print(text, flush=True)
            return EXIT_EVENT if ok else (EXIT_TAP if "needs_tap" in text else EXIT_FAIL)
        if cmd == "wait-back":
            code, st = wait_back(src, float(o.get("timeout") or 300))
            print(json.dumps({"logged_in": code == EXIT_EVENT, "state": st}), flush=True)
            return code
        if cmd == "status":
            r = src.wait(None, 0, all_events=True)
            print(json.dumps({"state": r.get("state"), "cursor": r.get("cursor")}), flush=True)
            return 0
        if cmd == "serve":
            # Claude Code 2.1.358 registers a channel only after the old initialize handshake: with 2026-07-28
            # (server/discover) its notifications are dropped (record 2026-12-30_1557). So --channel speaks legacy
            # (no events extension then; use serve without --channel for MCP events).
            Bridge(src, channel=bool(o.get("channel")), offline_after=float(o.get("offline-after") or 60),
                   legacy=bool(o.get("legacy-protocol") or o.get("channel"))).serve()
            return 0
        print(USAGE, file=sys.stderr)
        return EXIT_SETUP
    except SetupError as e:
        print(f"crash-watch: {e}", file=sys.stderr, flush=True)
        return EXIT_SETUP
    except Unreachable as e:
        print(f"crash-watch: {e}", file=sys.stderr, flush=True)
        return EXIT_OFFLINE
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
