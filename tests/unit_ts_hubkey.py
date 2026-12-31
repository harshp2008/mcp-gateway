#!/usr/bin/env python3
"""The hub's Tailscale key helper (gateway/ts_hubkey.py, docs/TAILSCALE_HUB_KEY.md) against a fake Tailscale API.

Pieces, all on loopback in a throwaway folder: a fake Tailscale API (token endpoint, device list, approve, key, delete),
the real sudo broker (`serve`, fake sudo) as the paired computer that vouches for the app's token, and the helper's
`set` / `serve` / `status` / `wipe` run as separate processes with their test paths. No real key, no real tailnet,
no root.

    python3 -I tests/unit_ts_hubkey.py
"""
import datetime
import importlib.util
import json
import os
import socket
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from helpers import remove_sandbox  # noqa: E402

HELPER = os.path.join(REPO, "gateway", "ts_hubkey.py")
BROKER = os.path.join(REPO, "gateway", "sudo_broker.py")
TMP = tempfile.mkdtemp(prefix="mcpgw-tskey-")
ROOT = os.path.join(TMP, "root")              # the helper's /etc, /var/lib, /usr/local/lib
LAPTOP = os.path.join(TMP, "laptop")          # the laptop's ~/.mcp-gateway (its broker)
HUBHOME = os.path.join(TMP, "hubhome")        # the hub gateway user's home (settings.json with paired computers)
BIN = os.path.join(TMP, "bin")
for d in (ROOT, LAPTOP, os.path.join(HUBHOME, ".mcp-gateway"), BIN):
    os.makedirs(d)
with open(os.path.join(BIN, "sudo"), "w") as f:
    f.write("#!/usr/bin/env bash\nexit 1\n")
os.chmod(os.path.join(BIN, "sudo"), 0o755)

OWNER = "owner@example.com"
CLIENT_ID = "kTestClient1CNTRL"
SECRET = "tskey-client-kTestClient1CNTRL-" + "s3cr3t" * 6


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def iso(seconds_ago):
    t = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(seconds=seconds_ago)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def dev(node_id, hostname, created_ago, *, user=OWNER, authorized=True, online=True, seen_ago=None, tags=None,
        external=False, key_off=False, name=None):
    d = {"id": node_id.lower(), "nodeId": node_id, "hostname": hostname, "name": (name or hostname) + ".tail0.ts.net",
         "user": user, "os": "android", "created": iso(created_ago), "authorized": authorized,
         "connectedToControl": online, "keyExpiryDisabled": key_off, "expires": iso(-180 * 86400),
         "isExternal": external}
    if tags:
        d["tags"] = tags
    if not online:
        d["lastSeen"] = iso(seen_ago if seen_ago is not None else 3600)
    return d


# ---------------------------------------------------------------- the fake Tailscale API
class FakeTS:
    def __init__(self):
        self.devices = {}
        self.calls = []            # (method, path, body)
        self.token_requests = []
        self.tokens = set()
        self.fail_next = None      # (code, message) for the next device call
        self.lock = threading.Lock()

    def reset(self, devices):
        with self.lock:
            self.devices = {d["nodeId"]: d for d in devices}
            self.calls.clear()
            self.fail_next = None


TS = FakeTS()


class FakeTSHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, obj=None):
        body = json.dumps(obj if obj is not None else {}).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    def _authed(self):
        a = self.headers.get("Authorization") or ""
        return a.startswith("Bearer ") and a[7:] in TS.tokens

    def do_POST(self):
        raw = self._body()
        if self.path == "/api/v2/oauth/token":
            form = dict(urllib.parse.parse_qsl(raw.decode()))
            with TS.lock:
                TS.token_requests.append({k: v for k, v in form.items() if k != "client_secret"})
            if form.get("client_id") != CLIENT_ID or form.get("client_secret") != SECRET \
                    or form.get("grant_type") != "client_credentials":
                return self._send(401, {"message": "invalid client"})
            tok = "tskey-api-fake%d" % len(TS.token_requests)
            TS.tokens.add(tok)
            return self._send(200, {"access_token": tok, "token_type": "Bearer", "expires_in": 3600,
                                    "scope": form.get("scope", "")})
        self._device_call("POST", raw)

    def do_GET(self):
        self._device_call("GET", b"")

    def do_DELETE(self):
        self._device_call("DELETE", b"")

    def _device_call(self, method, raw):
        if not self._authed():
            return self._send(401, {"message": "unauthorized"})
        body = json.loads(raw) if raw else None
        with TS.lock:
            TS.calls.append((method, self.path, body))
            if TS.fail_next and method != "GET":
                code, msg = TS.fail_next
                TS.fail_next = None
                return self._send(code, {"message": msg})
            if method == "GET" and self.path.startswith("/api/v2/tailnet/-/devices"):
                return self._send(200, {"devices": list(TS.devices.values())})
            parts = self.path.split("/")      # ['', 'api', 'v2', 'device', ID, (op)]
            if len(parts) < 5 or parts[3] != "device" or parts[4] not in TS.devices:
                return self._send(404, {"message": "not found"})
            d = TS.devices[parts[4]]
            op = parts[5] if len(parts) > 5 else ""
            if method == "POST" and op == "authorized":
                d["authorized"] = bool(body["authorized"])
            elif method == "POST" and op == "key":
                d["keyExpiryDisabled"] = bool(body["keyExpiryDisabled"])
            elif method == "DELETE" and op == "":
                del TS.devices[parts[4]]
            else:
                return self._send(400, {"message": "bad call"})
            return self._send(200, {})


API = ThreadingHTTPServer(("127.0.0.1", 0), FakeTSHandler)
threading.Thread(target=API.serve_forever, daemon=True).start()
API_URL = "http://127.0.0.1:%d" % API.server_address[1]

# ---------------------------------------------------------------- the laptop's broker and the hub's files
BROKER_PORT = free_port()
BENV = dict(os.environ, MCPGW_HOME=LAPTOP, MCPGW_SUDO_TEST_OWNER_OK="1", MCPGW_SUDO_BIND="127.0.0.1",
            MCPGW_SUDO_PORT=str(BROKER_PORT), PATH=BIN + ":" + os.environ["PATH"])
for k in ("TMUX", "TMUX_PANE"):
    BENV.pop(k, None)
with open(os.path.join(LAPTOP, "settings.json"), "w") as f:
    json.dump({"hub": {"url": "http://tvbox.tail0.ts.net:8766", "name": "tvbox", "device": "laptop"}}, f)
with open(os.path.join(HUBHOME, ".mcp-gateway", "settings.json"), "w") as f:
    json.dump({"devices": {"laptop": {"url": "http://laptop.tail0.ts.net:8766/mcp"},
                           "stranger": {"url": "http://stranger.tail0.ts.net:8766/mcp"}}}, f)
with open(os.path.join(ROOT, "brokers.json"), "w") as f:
    json.dump({"laptop.tail0.ts.net": "http://127.0.0.1:%d" % BROKER_PORT,
               "stranger.tail0.ts.net": "http://127.0.0.2:%d" % BROKER_PORT}, f)


def set_whois(m):
    with open(os.path.join(ROOT, "whois.json"), "w") as f:
        json.dump(m, f)


set_whois({"127.0.0.1": OWNER, "127.0.0.2": "someone@else.example"})

HPORTFILE = os.path.join(TMP, "helper.port")
HENV = dict(os.environ, MCPGW_TSKEY_TEST_ROOT=ROOT, MCPGW_TSKEY_TEST_API=API_URL, MCPGW_TSKEY_TEST_OWNER=OWNER,
            MCPGW_TSKEY_TEST_GATEWAY_HOME=HUBHOME, MCPGW_TSKEY_TEST_PORTFILE=HPORTFILE)


def helper(*args, stdin=""):
    return subprocess.run([sys.executable, "-I", HELPER, *args], env=HENV, input=stdin, capture_output=True,
                          text=True, timeout=60)


def broker(*args):
    return subprocess.run([sys.executable, "-I", BROKER, *args], env=BENV, capture_output=True, text=True, timeout=30)


def http(method, url, token=None, computer="laptop", body=None):
    h = {"Accept": "application/json"}
    if token is not None:
        h["Authorization"] = "Bearer " + token
    if computer is not None:
        h["X-Mcpgw-Computer"] = computer
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def load_module():
    spec = importlib.util.spec_from_file_location("ts_hubkey_rules", HELPER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


RULES = load_module()


class Rules(unittest.TestCase):
    """The pure rules: what the helper may act on."""

    def setUp(self):
        self.t = time.time()

    def test_times(self):
        self.assertAlmostEqual(RULES.parse_time("2026-12-31T10:00:00Z"),
                               datetime.datetime(2026, 12, 31, 10, tzinfo=datetime.timezone.utc).timestamp())
        self.assertIsNotNone(RULES.parse_time("2026-12-31T10:00:00.123456Z"))
        self.assertIsNotNone(RULES.parse_time("2026-12-31T15:30:00+05:30"))
        for bad in ("", None, "0001-01-01T00:00:00Z", "yesterday", "2026-12-31 10:00:00"):
            self.assertIsNone(RULES.parse_time(bad), bad)

    def test_only_the_owners_untagged_gateway_devices(self):
        self.assertTrue(RULES.is_ours(dev("n1", "gateway-pixel", 60), OWNER))
        self.assertTrue(RULES.is_ours(dev("n1", "Gateway-Pixel", 60, user=OWNER.upper()), OWNER))
        self.assertFalse(RULES.is_ours(dev("n1", "gateway-pixel", 60, user="x@y.z"), OWNER))
        self.assertFalse(RULES.is_ours(dev("n1", "gateway-pixel", 60, tags=["tag:x"]), OWNER))
        self.assertFalse(RULES.is_ours(dev("n1", "gateway-pixel", 60, external=True), OWNER))
        self.assertFalse(RULES.is_ours(dev("n1", "harsh-laptop", 60), OWNER))

    def test_approve_window(self):
        self.assertIsNone(RULES.rules_approve(dev("n1", "gateway-p", 60, authorized=False), OWNER, self.t))
        self.assertEqual(RULES.rules_approve(dev("n1", "gateway-p", 31 * 60, authorized=False), OWNER, self.t),
                         "too_old")
        self.assertEqual(RULES.rules_approve(dev("n1", "gateway-p", 60), OWNER, self.t), "already_approved")
        self.assertEqual(RULES.rules_approve(dev("n1", "laptop", 60, authorized=False), OWNER, self.t), "not_yours")
        self.assertEqual(RULES.rules_approve(dev("n1", "gateway-p", -3600, authorized=False), OWNER, self.t),
                         "too_old")       # a creation time far in the future is not trusted either

    def test_recent_window(self):
        self.assertIsNone(RULES.rules_recent(dev("n1", "gateway-p", 59 * 60), OWNER, self.t))
        self.assertEqual(RULES.rules_recent(dev("n1", "gateway-p", 61 * 60), OWNER, self.t), "too_old")
        self.assertEqual(RULES.rules_recent(dev("n1", "gateway-p", 60, authorized=False), OWNER, self.t),
                         "not_approved")

    def test_old_copies(self):
        new = dev("new", "gateway-tab", 120, name="gateway-tab-1")
        old = dev("old", "gateway-tab", 30 * 86400, online=False, seen_ago=86400)
        online_old = dev("old2", "gateway-tab", 40 * 86400, online=True)
        just_left = dev("old3", "gateway-tab", 50 * 86400, online=False, seen_ago=10)
        other = dev("other", "gateway-phone", 30 * 86400, online=False)
        theirs = dev("theirs", "gateway-tab", 30 * 86400, online=False, user="x@y.z")
        newer = dev("newer", "gateway-tab", 60, online=False, seen_ago=600)
        all_ = [new, old, online_old, just_left, other, theirs, newer]
        self.assertEqual([o["nodeId"] for o in RULES.old_copies(new, all_, OWNER, self.t)], ["old"])
        self.assertIsNone(RULES.rules_remove(old, new, all_, OWNER, self.t))
        for o in (online_old, just_left, other, theirs, newer, new):
            self.assertEqual(RULES.rules_remove(o, new, all_, OWNER, self.t), "not_an_old_copy", o["nodeId"])
        stale_new = dev("new", "gateway-tab", 2 * 3600)
        self.assertEqual(RULES.rules_remove(old, stale_new, [stale_new, old], OWNER, self.t), "new_too_old")

    def test_card_shows_nothing_else(self):
        devices = [dev("w", "gateway-new", 60, authorized=False), dev("r", "gateway-r", 300),
                   dev("old", "gateway-r", 90 * 86400, online=False), dev("lap", "harsh", 60),
                   dev("w2", "gateway-x", 60, authorized=False, user="x@y.z"), dev("a", "gateway-a", 5 * 3600)]
        c = RULES.card(devices, OWNER, self.t)
        self.assertEqual([d["id"] for d in c["waiting"]], ["w"])
        self.assertEqual([d["id"] for d in c["recent"]], ["r"])
        self.assertEqual([o["id"] for o in c["recent"][0]["old_copies"]], ["old"])
        self.assertNotIn("harsh", json.dumps(c))
        self.assertNotIn("x@y.z", json.dumps(c))


class Helper(unittest.TestCase):
    """set / serve / status / wipe as processes, the broker vouching for the app's token."""

    @classmethod
    def setUpClass(cls):
        tok = broker("pair", "tablet").stdout.split("token=")[-1].strip()
        cls.token = tok
        cls.blog = open(os.path.join(TMP, "broker.log"), "w")
        cls.broker = subprocess.Popen([sys.executable, "-I", BROKER, "serve"], env=BENV, stdout=subprocess.DEVNULL,
                                      stderr=cls.blog)
        end = time.time() + 10
        while time.time() < end:
            try:
                socket.create_connection(("127.0.0.1", BROKER_PORT), timeout=0.5).close()
                break
            except OSError:
                time.sleep(0.1)
        cls.serve = None

    @classmethod
    def tearDownClass(cls):
        cls.stop_serve()
        cls.broker.terminate()
        cls.broker.wait(timeout=10)
        cls.blog.close()

    @classmethod
    def start_serve(cls):
        cls.stop_serve()
        if os.path.exists(HPORTFILE):
            os.unlink(HPORTFILE)
        cls.slog = open(os.path.join(TMP, "helper.log"), "w")
        cls.serve = subprocess.Popen([sys.executable, "-I", HELPER, "serve"], env=HENV, stdout=cls.slog,
                                     stderr=subprocess.STDOUT)
        end = time.time() + 10
        while not os.path.exists(HPORTFILE) and time.time() < end:
            time.sleep(0.05)
        time.sleep(0.1)
        with open(HPORTFILE) as f:
            cls.url = "http://127.0.0.1:%s" % f.read().strip()

    @classmethod
    def stop_serve(cls):
        if cls.serve:
            cls.serve.terminate()
            cls.serve.wait(timeout=10)
            cls.serve = None
            cls.slog.close()

    def setUp(self):
        set_whois({"127.0.0.1": OWNER, "127.0.0.2": "someone@else.example"})
        if not os.path.exists(os.path.join(ROOT, "etc", "mcpgw-tskey", "client.json")):
            r = helper("set", stdin=CLIENT_ID + "\n" + SECRET + "\n")
            self.assertEqual(r.returncode, 0, r.stderr)
        if not Helper.serve:
            Helper.start_serve()
        t = time.time()
        TS.reset([dev("nWAIT", "gateway-pixel-9", 120, authorized=False),
                  dev("nOLDWAIT", "gateway-stale", 45 * 60, authorized=False),
                  dev("nTHEIRS", "gateway-guest", 60, authorized=False, user="guest@example.com"),
                  dev("nTAGGED", "gateway-tagged", 60, authorized=False, tags=["tag:x"]),
                  dev("nLAPTOP", "harsh", 60, authorized=False),
                  dev("nNEW", "gateway-sm-x616b", 300, name="gateway-sm-x616b-1"),
                  dev("nOLDCOPY", "gateway-sm-x616b", 20 * 86400, online=False, seen_ago=6 * 3600),
                  dev("nONLINECOPY", "gateway-sm-x616b", 25 * 86400, online=True, name="gateway-sm-x616b-2"),
                  dev("nPHONE", "gateway-sm-a556e", 30 * 86400, online=False)])
        self.t = t

    # ---- the broker's side ------------------------------------------------------------------------------------
    def test_broker_whoami_names_the_phone_and_the_hub(self):
        c, j = http("GET", "http://127.0.0.1:%d/v1/whoami" % BROKER_PORT, self.token, None)
        self.assertEqual(c, 200)
        self.assertEqual((j["ok"], j["service"], j["phone"]), (True, "mcpgw-sudo", "tablet"))
        self.assertEqual(j["hub"], {"host": "tvbox.tail0.ts.net", "name": "tvbox", "device": "laptop"})
        c, j = http("GET", "http://127.0.0.1:%d/v1/whoami" % BROKER_PORT, "wrong", None)
        self.assertEqual(c, 401)

    # ---- set ----------------------------------------------------------------------------------------------------
    def test_stored_root_only_and_never_shown(self):
        p = os.path.join(ROOT, "etc", "mcpgw-tskey", "client.json")
        self.assertEqual(stat.S_IMODE(os.stat(p).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(p)).st_mode), 0o700)
        with open(p) as f:
            c = json.load(f)
        self.assertEqual((c["client_id"], c["owner"], c["gateway_home"]), (CLIENT_ID, OWNER, HUBHOME))
        self.assertTrue(os.path.exists(os.path.join(ROOT, "usr", "local", "lib", "mcpgw-tskey", "ts_hubkey.py")))
        unit = open(os.path.join(ROOT, "etc", "systemd", "system", "mcpgw-tskey.service")).read()
        self.assertIn("ProtectHome=read-only", unit)
        self.assertIn("NoNewPrivileges=yes", unit)
        r = helper("status")
        self.assertIn("On: client " + CLIENT_ID[:6], r.stdout)
        self.assertNotIn("s3cr3t", r.stdout + r.stderr)
        self.assertNotIn(CLIENT_ID, r.stdout)
        self.assertNotIn("s3cr3t", open(os.path.join(ROOT, "var", "lib", "mcpgw-tskey", "actions.jsonl")).read())
        self.assertIn("enable mcpgw-tskey.service", open(os.path.join(ROOT, "systemctl.log")).read())

    def test_set_refuses_bad_input_and_a_refused_key(self):
        other = os.path.join(TMP, "other-root")
        env = dict(HENV, MCPGW_TSKEY_TEST_ROOT=other)
        run = lambda s: subprocess.run([sys.executable, "-I", HELPER, "set"], env=env, input=s,  # noqa: E731
                                       capture_output=True, text=True, timeout=60)
        r = run(CLIENT_ID + "\nnot-a-secret\n")
        self.assertEqual(r.returncode, 2)
        r = run("bad id!\n" + SECRET + "\n")
        self.assertEqual(r.returncode, 2)
        r = run(CLIENT_ID + "\ntskey-client-wrongwrongwrong\n")
        self.assertEqual(r.returncode, 1)
        self.assertIn("Tailscale did not accept it", r.stderr)
        self.assertNotIn("wrongwrong", r.stdout + r.stderr)
        self.assertFalse(os.path.exists(os.path.join(other, "etc", "mcpgw-tskey", "client.json")))

    def test_token_asks_for_devices_core_only(self):
        http("GET", self.url + "/v1/devices", self.token)
        req = TS.token_requests[-1]
        self.assertEqual((req["scope"], req["grant_type"], req["client_id"]),
                         ("devices:core", "client_credentials", CLIENT_ID))
        self.assertNotIn("tags", req)

    # ---- who may ask ----------------------------------------------------------------------------------------------
    def test_hello_needs_nothing_and_says_nothing(self):
        c, j = http("GET", self.url + "/v1/hello", None, None)
        self.assertEqual((c, j["service"], j["enabled"]), (200, "mcpgw-tskey", True))
        self.assertEqual(set(j), {"service", "version", "enabled"})

    def test_callers_without_a_good_pairing_token_are_refused(self):
        self.assertEqual(http("GET", self.url + "/v1/devices", None)[0], 401)
        self.assertEqual(http("GET", self.url + "/v1/devices", "made-up")[0], 401)
        c, j = http("GET", self.url + "/v1/devices", self.token, "not-paired")
        self.assertEqual((c, j["error"]), (403, "unknown_computer"))
        c, j = http("GET", self.url + "/v1/devices", self.token, None)
        self.assertEqual(c, 401)
        # a paired computer of the hub that is not on the owner's account never sees the token
        c, j = http("GET", self.url + "/v1/devices", self.token, "stranger")
        self.assertEqual((c, j["error"]), (403, "computer_not_yours"))
        # the caller's own device must be the owner's
        set_whois({"127.0.0.1": "guest@example.com"})
        c, j = http("GET", self.url + "/v1/devices", self.token)
        self.assertEqual((c, j["error"]), (403, "not_your_device"))
        self.assertEqual(TS.calls, [])            # none of these reached Tailscale

    def _fake_broker(self, ip, answer):
        """A stand-in on ip:BROKER_PORT: answer(handler) replies; every request it sees is kept in .seen."""
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                answer(self)

        srv = ThreadingHTTPServer((ip, BROKER_PORT), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        return seen

    def _with_computer(self, name, host, url):
        """The hub's paired computers and brokers.json with one more entry, put back after the test."""
        sp = os.path.join(HUBHOME, ".mcp-gateway", "settings.json")
        bp = os.path.join(ROOT, "brokers.json")
        old_s, old_b = open(sp).read(), open(bp).read()

        def restore():
            with open(sp, "w") as f:
                f.write(old_s)
            with open(bp, "w") as f:
                f.write(old_b)
        self.addCleanup(restore)
        s, b = json.loads(old_s), json.loads(old_b)
        s["devices"][name] = {"url": "http://%s:8766/mcp" % host}
        b[host] = url
        with open(sp, "w") as f:
            json.dump(s, f)
        with open(bp, "w") as f:
            json.dump(b, f)

    def _self_ips(self, ips):
        p = os.path.join(ROOT, "self_ips.json")
        with open(p, "w") as f:
            json.dump(ips, f)
        self.addCleanup(lambda: os.path.exists(p) and os.unlink(p))

    def test_a_computer_on_the_hub_itself_is_refused(self):
        # A chat on the hub (its own user owns settings.json) points a "computer" at the hub, where it answers
        # /v1/whoami itself for any token.
        def yes(h):
            b = json.dumps({"ok": True, "service": "mcpgw-sudo", "phone": "fake"}).encode()
            h.send_response(200)
            h.send_header("Content-Length", str(len(b)))
            h.end_headers()
            h.wfile.write(b)
        seen = self._fake_broker("127.0.0.3", yes)
        self._with_computer("selfie", "hub.tail0.ts.net", "http://127.0.0.3:%d" % BROKER_PORT)
        set_whois({"127.0.0.1": OWNER, "127.0.0.3": OWNER})
        self._self_ips([])
        # without the check it would have worked: this is the hole the check closes
        self.assertEqual(http("GET", self.url + "/v1/devices", "any-token-1", "selfie")[0], 200)
        self._self_ips(["127.0.0.3"])
        c, j = http("GET", self.url + "/v1/devices", "any-token-2", "selfie")
        self.assertEqual((c, j["error"]), (403, "computer_is_hub"))
        self.assertEqual([s[1] for s in seen], ["Bearer any-token-1"])   # the second token never left the hub

    def test_a_redirect_from_a_broker_is_not_followed(self):
        target = self._fake_broker("127.0.0.5", lambda h: (h.send_response(200), h.end_headers()))

        def moved(h):
            h.send_response(302)
            h.send_header("Location", "http://127.0.0.5:%d/v1/whoami" % BROKER_PORT)
            h.send_header("Content-Length", "0")
            h.end_headers()
        self._fake_broker("127.0.0.4", moved)
        self._with_computer("mover", "mover.tail0.ts.net", "http://127.0.0.4:%d" % BROKER_PORT)
        set_whois({"127.0.0.1": OWNER, "127.0.0.4": OWNER, "127.0.0.5": OWNER})
        c, j = http("GET", self.url + "/v1/devices", self.token, "mover")
        self.assertEqual((c, j["error"]), (403, "broker_error"))
        self.assertEqual(target, [])                                      # the token did not follow the redirect

    def test_refused_actions_never_reach_tailscale(self):
        bad = http("POST", self.url + "/v1/approve", "made-up", body={"id": "nWAIT", "key_expiry_off": True})
        self.assertEqual(bad[0], 401)
        self.assertFalse([c for c in TS.calls if c[0] != "GET"])
        self.assertFalse(TS.devices["nWAIT"]["authorized"])

    # ---- the card -------------------------------------------------------------------------------------------------
    def test_card_lists_only_the_new_devices(self):
        c, j = http("GET", self.url + "/v1/devices", self.token)
        self.assertEqual(c, 200, j)
        self.assertEqual([d["id"] for d in j["waiting"]], ["nWAIT"])
        self.assertEqual([d["id"] for d in j["recent"]], ["nNEW"])
        self.assertEqual([o["id"] for o in j["recent"][0]["old_copies"]], ["nOLDCOPY"])
        text = json.dumps({k: j[k] for k in ("waiting", "recent")})
        for hidden in ("gateway-guest", "gateway-tagged", "harsh", "gateway-stale", "gateway-sm-a556e", "s3cr3t"):
            self.assertNotIn(hidden, text)
        # the log, after refusals of other people's and non-Gateway devices, names none of them either
        for node in ("nTHEIRS", "nTAGGED", "nLAPTOP"):
            http("POST", self.url + "/v1/approve", self.token, body={"id": node})
        log = json.dumps(http("GET", self.url + "/v1/devices", self.token)[1]["log"])
        for hidden in ("gateway-guest", "gateway-tagged", '"harsh"', "nTHEIRS", "nTAGGED", "nLAPTOP", "guest@"):
            self.assertNotIn(hidden, log)

    # ---- approve ----------------------------------------------------------------------------------------------------
    def test_approve_and_key_expiry_in_one_tap(self):
        c, j = http("POST", self.url + "/v1/approve", self.token, body={"id": "nWAIT", "key_expiry_off": True})
        self.assertEqual((c, j["ok"], j["done"]), (200, True, ["approved", "key_expiry_off"]), j)
        self.assertTrue(TS.devices["nWAIT"]["authorized"])
        self.assertTrue(TS.devices["nWAIT"]["keyExpiryDisabled"])
        writes = [c for c in TS.calls if c[0] != "GET"]
        self.assertEqual(writes, [("POST", "/api/v2/device/nWAIT/authorized", {"authorized": True}),
                                  ("POST", "/api/v2/device/nWAIT/key", {"keyExpiryDisabled": True})])
        log = http("GET", self.url + "/v1/devices", self.token)[1]["log"]
        last = [(e["action"], e["device"], e["result"], e["by"]["phone"], e["by"]["computer"]) for e in log[-2:]]
        self.assertEqual(last, [("approve", "gateway-pixel-9", "ok", "tablet", "laptop"),
                                ("key-expiry-off", "gateway-pixel-9", "ok", "tablet", "laptop")])

    def test_approve_only_without_key_expiry(self):
        c, j = http("POST", self.url + "/v1/approve", self.token, body={"id": "nWAIT"})
        self.assertEqual(j["done"], ["approved"])
        self.assertFalse(TS.devices["nWAIT"]["keyExpiryDisabled"])

    def test_approve_refuses_everything_else(self):
        for node, why in (("nOLDWAIT", "too_old"), ("nTHEIRS", "not_yours"), ("nTAGGED", "not_yours"),
                          ("nLAPTOP", "not_yours"), ("nNEW", "already_approved"), ("nNOPE", "no_such_device"),
                          ("../tailnet", "no_such_device")):
            c, j = http("POST", self.url + "/v1/approve", self.token, body={"id": node, "key_expiry_off": True})
            self.assertEqual((c, j["ok"], j["error"]), (200, False, why), node)
        self.assertFalse([c for c in TS.calls if c[0] != "GET"])
        refused = [e for e in http("GET", self.url + "/v1/devices", self.token)[1]["log"]
                   if e["result"].startswith("refused")]
        self.assertGreaterEqual(len(refused), 7)

    def test_tailscale_error_is_reported_without_the_secret(self):
        TS.fail_next = (402, "plan does not allow more devices")
        c, j = http("POST", self.url + "/v1/approve", self.token, body={"id": "nWAIT", "key_expiry_off": True})
        self.assertEqual((j["ok"], j["error"], j["done"]), (False, "tailscale", []))
        self.assertIn("402", j["message"])
        self.assertNotIn("s3cr3t", json.dumps(j))

    # ---- key expiry -----------------------------------------------------------------------------------------------
    def test_key_expiry_for_a_device_that_just_joined(self):
        c, j = http("POST", self.url + "/v1/key-expiry", self.token, body={"id": "nNEW"})
        self.assertEqual((j["ok"], j["done"]), (True, ["key_expiry_off"]))
        self.assertTrue(TS.devices["nNEW"]["keyExpiryDisabled"])
        for node, why in (("nPHONE", "not_yours" if False else "too_old"), ("nWAIT", "not_approved"),
                          ("nLAPTOP", "not_yours")):
            c, j = http("POST", self.url + "/v1/key-expiry", self.token, body={"id": node})
            self.assertEqual(j.get("error"), why, node)

    # ---- old copies -------------------------------------------------------------------------------------------------
    def test_remove_needs_the_users_yes(self):
        c, j = http("POST", self.url + "/v1/remove", self.token, body={"id": "nOLDCOPY", "of": "nNEW"})
        self.assertEqual(j["error"], "not_confirmed")
        c, j = http("POST", self.url + "/v1/remove", self.token,
                    body={"id": "nOLDCOPY", "of": "nNEW", "confirmed": "yes"})
        self.assertEqual(j["error"], "not_confirmed")
        self.assertIn("nOLDCOPY", TS.devices)

    def test_remove_an_old_offline_copy(self):
        c, j = http("POST", self.url + "/v1/remove", self.token,
                    body={"id": "nOLDCOPY", "of": "nNEW", "confirmed": True})
        self.assertEqual((j["ok"], j["device"]), (True, "gateway-sm-x616b"), j)
        self.assertNotIn("nOLDCOPY", TS.devices)
        self.assertEqual([c for c in TS.calls if c[0] != "GET"], [("DELETE", "/api/v2/device/nOLDCOPY", None)])

    def test_remove_refuses_anything_but_an_old_copy(self):
        for old, new, why in (("nONLINECOPY", "nNEW", "not_an_old_copy"), ("nPHONE", "nNEW", "not_an_old_copy"),
                              ("nLAPTOP", "nNEW", "not_an_old_copy"), ("nNEW", "nNEW", "not_an_old_copy"),
                              ("nOLDCOPY", "nPHONE", "new_too_old"), ("nOLDCOPY", "nWAIT", "new_not_approved")):
            c, j = http("POST", self.url + "/v1/remove", self.token, body={"id": old, "of": new, "confirmed": True})
            self.assertEqual(j.get("error"), why, (old, new))
        self.assertFalse([c for c in TS.calls if c[0] != "GET"])

    # ---- limits, the token, the secret ------------------------------------------------------------------------------
    def test_one_token_for_many_calls(self):
        before = len(TS.token_requests)
        for _ in range(3):
            http("POST", self.url + "/v1/key-expiry", self.token, body={"id": "nNEW"})
        self.assertLessEqual(len(TS.token_requests) - before, 1)

    def test_an_expired_token_is_renewed_once(self):
        TS.tokens.clear()                         # Tailscale forgot every token
        before = len(TS.token_requests)
        c, j = http("POST", self.url + "/v1/key-expiry", self.token, body={"id": "nNEW"})
        self.assertTrue(j["ok"], j)
        self.assertEqual(len(TS.token_requests) - before, 1)

    def test_secret_in_no_log_or_answer(self):
        http("POST", self.url + "/v1/approve", self.token, body={"id": "nWAIT", "key_expiry_off": True})
        http("POST", self.url + "/v1/approve", "made-up", body={"id": "nWAIT"})
        for path in (os.path.join(ROOT, "var", "lib", "mcpgw-tskey", "actions.jsonl"),
                     os.path.join(TMP, "helper.log")):
            text = open(path).read()
            self.assertNotIn("s3cr3t", text, path)
            self.assertNotIn(self.token, text, path)
        with open("/proc/%d/environ" % Helper.serve.pid, "rb") as f:
            self.assertNotIn(b"s3cr3t", f.read())
        with open("/proc/%d/cmdline" % Helper.serve.pid, "rb") as f:
            self.assertNotIn(b"s3cr3t", f.read())

    def test_zz_too_many_refusals_slow_down(self):
        Helper.start_serve()                      # earlier tests' refusals count in the same minute
        codes = [http("GET", self.url + "/v1/devices", "made-up-%d" % i)[0] for i in range(22)]
        self.assertEqual(codes[:20], [401] * 20)
        self.assertEqual(codes[-1], 429)
        Helper.start_serve()                      # a fresh service for any later test

    def test_zzz_wipe(self):
        Helper.stop_serve()
        r = helper("wipe")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Revoke", r.stdout)
        self.assertFalse(os.path.exists(os.path.join(ROOT, "etc", "mcpgw-tskey", "client.json")))
        self.assertFalse(os.path.exists(os.path.join(ROOT, "etc", "systemd", "system", "mcpgw-tskey.service")))
        self.assertIn("Off:", helper("status").stdout)
        r = subprocess.run([sys.executable, "-I", HELPER, "serve"], env=HENV, capture_output=True, text=True,
                           timeout=20)
        self.assertEqual(r.returncode, 0)
        self.assertIn("nothing to do", r.stdout)


class Cli(unittest.TestCase):
    """`mcp-gateway tailscale-key`: runs the helper through sudo, names the gateway user, help and typos."""

    def test_argv(self):
        sys.path.insert(0, os.path.join(REPO, "gateway"))
        from mcpgw_commands import tailscale_key as t
        argv = t.helper_argv(["set"], euid=1000, user="owner")
        self.assertEqual(argv[:2], ["sudo", "--"])
        self.assertEqual(argv[-4:], [os.path.join(REPO, "gateway", "ts_hubkey.py"), "set", "--user", "owner"])
        self.assertEqual(t.helper_argv([], euid=0)[-1], "status")
        self.assertEqual(t.helper_argv(["set", "--user", "x"], euid=0)[-2:], ["--user", "x"])

    def test_help_and_typo(self):
        cli = os.path.join(REPO, "bin", "mcp-gateway")
        r = subprocess.run([sys.executable, "-I", cli, "tailscale-key", "--help"], capture_output=True, text=True,
                           timeout=30, env=dict(os.environ, MCPGW_HOME=os.path.join(TMP, "cli-home")))
        self.assertIn("docs/TAILSCALE_HUB_KEY.md", r.stdout)
        r = subprocess.run([sys.executable, "-I", cli, "tailscale-key", "wip"], capture_output=True, text=True,
                           timeout=30, env=dict(os.environ, MCPGW_HOME=os.path.join(TMP, "cli-home")))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("wipe", r.stderr + r.stdout)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        API.shutdown()
        remove_sandbox(TMP)
