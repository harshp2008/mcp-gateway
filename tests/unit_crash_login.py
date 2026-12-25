#!/usr/bin/env python3
"""Safe log-in after a crash (docs/plans/safe-login.md): the P-256 verifier, crash detection on the real journal lines of
25 Dec 2026, the boot ledger, and the broker's whole flow over its HTTP API (in-process, loopback, fake sudo, fake
loginctl and journal, fake helpers). No root, nothing real is touched.

    python3 -I tests/unit_crash_login.py
"""
import base64
import hashlib
import http.client
import importlib.util
import json
import os
import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="mcpgw-crash-")
HOME = os.path.join(TMP, "home")
BIN = os.path.join(TMP, "bin")
os.makedirs(HOME)
os.makedirs(BIN)
SESSIONS = os.path.join(TMP, "sessions.json")
JOURNAL = os.path.join(TMP, "journal.json")
HELPER_LOG = os.path.join(TMP, "helper.log")


def CL_read(path):
    with open(path, "rb") as f:
        return f.read()


def write(path, text, mode=0o644):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


write(os.path.join(BIN, "sudo"), '#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; '
      '--) shift; break;; *) break;; esac; done\nIFS= read -r pw\n[ "$pw" = testpw ] || { echo "sudo: incorrect" >&2; '
      'exit 1; }\nexec "$@"\n', 0o755)
HELPER = os.path.join(TMP, "mcpgw-relogin-once")
write(HELPER, f'#!/usr/bin/env bash\nIFS= read -r pw\necho "relogin argv=$# pwlen=${{#pw}}" >> {HELPER_LOG}\n'
      'echo "login screen restarting" >&2\n', 0o755)
os.environ.update(MCPGW_HOME=HOME, MCPGW_SUDO_TEST_OWNER_OK="1", PATH=BIN + ":" + os.environ["PATH"],
                  MCPGW_SUDO_TEST_SESSIONS=SESSIONS, MCPGW_SUDO_TEST_JOURNAL=JOURNAL,
                  MCPGW_SUDO_TEST_RELOGIN_HELPER=HELPER, MCPGW_SUDO_TEST_CRASH_SETTLE="0",
                  MCPGW_SUDO_TEST_BOOT_ID="bootB-0000-1111", MCPGW_SUDO_TEST_BOOT_TIME=str(time.time() - 3600),
                  MCPGW_SUDO_TEST_LOGIN_BACKEND=os.path.join(TMP, "no-backend"))
os.environ.pop("MCPGW_SUDO_TEST_PREV_CLEAN", None)

spec = importlib.util.spec_from_file_location("sudo_broker", os.path.join(REPO, "gateway", "sudo_broker.py"))
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)
CL = sb.CL

# ---- a phone key: plain ECDSA P-256 signing for the tests (the app uses Android Keystore) ----------------------


class PhoneKey:
    def __init__(self):
        self.d = secrets.randbelow(CL.N - 1) + 1
        x, y = CL._mul(self.d, CL.G)
        self.spki = CL.SPKI_PREFIX + b"\x04" + x.to_bytes(32, "big") + y.to_bytes(32, "big")

    def sign(self, msg, high_s=False):
        e = int.from_bytes(hashlib.sha256(msg).digest(), "big")
        while True:
            k = secrets.randbelow(CL.N - 1) + 1
            r = CL._mul(k, CL.G)[0] % CL.N
            s = pow(k, -1, CL.N) * (e + r * self.d) % CL.N
            if r and s:
                break
        if high_s and s < CL.N // 2:
            s = CL.N - s

        def i(v):
            b = v.to_bytes((v.bit_length() + 8) // 8, "big")
            return b"\x02" + bytes([len(b)]) + b
        body = i(r) + i(s)
        return b"\x30" + bytes([len(body)]) + body

    @property
    def spki_b64(self):
        return base64.b64encode(self.spki).decode()


# ---- the real lines of 25 Dec 2026 (user journal, Main laptop) ----------------------------------------------------
T_CRASH = time.time() - 600


def jline(msg, ident="systemd", at=None):
    return {"MESSAGE": msg, "SYSLOG_IDENTIFIER": ident, "__REALTIME_TIMESTAMP": str(int((at or T_CRASH) * 1e6))}


CRASH_LINES = [
    jline("GNOME Shell crashed with signal 5", "gnome-shell", T_CRASH - 94),
    jline("org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP"),
    jline("Stopped target gnome-session-wayland@ubuntu.target - GNOME Wayland Session (session: ubuntu)."),
]
LOGOUT_LINES = [
    jline("Stopping org.gnome.Shell@wayland.service - GNOME Shell on Wayland..."),
    jline("Stopped org.gnome.Shell@wayland.service - GNOME Shell on Wayland."),
    jline("Stopped target gnome-session-wayland@ubuntu.target - GNOME Wayland Session (session: ubuntu)."),
    jline("mcp-gateway-sudo.service: Failed with result 'oom-kill'."),       # not a shell or session unit
]
GREETER = [{"Name": "gdm", "Type": "wayland", "Class": "greeter", "State": "active", "Seat": "seat0"}]
OWNER = None   # set in setUpModule (the user running the tests)


def set_world(sessions=None, journal=None):
    write(SESSIONS, json.dumps(GREETER if sessions is None else sessions))
    write(JOURNAL, "\n".join(json.dumps(e) for e in (CRASH_LINES if journal is None else journal)) + "\n")


class P256(unittest.TestCase):
    def test_openssl_signature(self):
        if not shutil.which("openssl"):
            self.skipTest("no openssl")
        d = tempfile.mkdtemp(dir=TMP)
        k, pub, msg, sig = (os.path.join(d, n) for n in ("k.pem", "pub.der", "m", "sig"))
        subprocess.run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", k], check=True,
                       capture_output=True)
        subprocess.run(["openssl", "ec", "-in", k, "-pubout", "-outform", "DER", "-out", pub], check=True,
                       capture_output=True)
        write(msg, "mcpgw-crash-login-v1\nharsh\nabc\nnonce\napprove\n123")
        subprocess.run(["openssl", "dgst", "-sha256", "-sign", k, "-out", sig, msg], check=True)
        spki, s, m = (CL_read(x) for x in (pub, sig, msg))
        self.assertTrue(CL.verify(spki, m, s))
        self.assertFalse(CL.verify(spki, m.replace(b"approve", b"deny"), s))

    def test_own_signatures(self):
        k, other = PhoneKey(), PhoneKey()
        m = b"hello"
        self.assertTrue(CL.verify(k.spki, m, k.sign(m)))
        self.assertTrue(CL.verify(k.spki, m, k.sign(m, high_s=True)))     # ECDSA allows both s
        self.assertFalse(CL.verify(other.spki, m, k.sign(m)))
        self.assertFalse(CL.verify(k.spki, b"hellO", k.sign(m)))

    def test_junk_is_refused(self):
        k = PhoneKey()
        sig = k.sign(b"x")
        for bad in (b"", b"\x30\x00", sig[:-1], sig + b"\x00", b"\x30\x06\x02\x01\x00\x02\x01\x01"):
            self.assertFalse(CL.verify(k.spki, b"x", bad), bad)
        self.assertFalse(CL.verify(b"junk", b"x", sig))
        with self.assertRaises(ValueError):
            CL.parse_spki(k.spki[:-1] + bytes([k.spki[-1] ^ 1]))       # off the curve

    def test_key_id(self):
        k = PhoneKey()
        self.assertEqual(CL.key_id(k.spki), hashlib.sha256(k.spki).hexdigest()[:16])

    def test_signed_text(self):
        self.assertEqual(CL.signed_text("harsh", "r1", "n1", "approve", 1766643938.9),
                         b"mcpgw-crash-login-v1\nharsh\nr1\nn1\napprove\n1766643938")


class Detection(unittest.TestCase):
    def test_real_crash_of_25_dec(self):
        c = CL.find_session_crash(CRASH_LINES)
        self.assertIsNotNone(c)
        self.assertTrue(c["text"].startswith("GNOME crashed at "))
        self.assertAlmostEqual(c["at"], T_CRASH, delta=1)

    def test_plain_logout_is_not_a_crash(self):
        self.assertIsNone(CL.find_session_crash(LOGOUT_LINES))

    def test_since(self):
        self.assertIsNone(CL.find_session_crash(CRASH_LINES, since=T_CRASH + 1))

    def test_other_desktops(self):
        for m in ("plasma-kwin_wayland.service: Main process exited, code=dumped, status=11/SEGV",
                  "org.gnome.Shell@x11.service: Failed with result 'core-dump'.",
                  "gnome-session-manager@ubuntu.service: Main process exited, code=killed, status=9/KILL"):
            self.assertIsNotNone(CL.find_session_crash([jline(m)]), m)

    def test_journal_json_parse(self):
        txt = json.dumps(CRASH_LINES[1]) + "\nnot json\n\n"
        self.assertEqual(len(CL.parse_journal_json(txt)), 1)

    def test_logged_in(self):
        me = {"Name": "harsh", "Type": "wayland", "Class": "user", "State": "active", "Seat": "seat0"}
        self.assertFalse(CL.owner_logged_in(GREETER, "harsh"))
        self.assertTrue(CL.owner_logged_in(GREETER + [me], "harsh"))
        self.assertFalse(CL.owner_logged_in([dict(me, State="closing")], "harsh"))
        self.assertFalse(CL.owner_logged_in([dict(me, Name="guest")], "harsh"))
        self.assertFalse(CL.owner_logged_in([{"Name": "harsh", "Type": "tty", "Class": "user", "Seat": ""}], "harsh"))

    def test_clean_end(self):
        self.assertTrue(CL.clean_end_in_journal("...\nReached target System Shutdown.\nJournal stopped\n"))
        self.assertFalse(CL.clean_end_in_journal("kernel: usb 3-2: new device\n"))
        self.assertIsNone(CL.clean_end_in_journal(""))

    def test_ledger(self):
        p = os.path.join(TMP, "ledger.json")
        led = CL.Ledger(p)
        self.assertIsNone(led.start("A"))
        led.stop("A")
        self.assertTrue(CL.Ledger(p).start("B")["clean_stop"])       # A ended cleanly
        self.assertFalse(CL.Ledger(p).start("C")["clean_stop"])      # B never stopped: unclean
        led = CL.Ledger(p)
        led.mark("x")
        self.assertTrue(CL.Ledger(p).handled("x"))


class Api:
    """The broker's phone API on loopback."""

    def __init__(self, port):
        self.port = port

    def call(self, method, path, body=None, token=None, raw=False):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Authorization": f"Bearer {token}"} if token else {}
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        ctype = r.getheader("Content-Type")
        c.close()
        if raw:
            return r.status, ctype, data
        return json.loads(data)


def pair(name):
    tok = secrets.token_urlsafe(32)
    conf = sb.load_conf()
    conf["phones"].append({"name": name, "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                           "added": time.time()})
    sb.save_conf(conf)
    return tok


def setUpModule():
    global OWNER, API, SERVER
    import getpass
    OWNER = getpass.getuser()
    sb.BROKER = sb.Broker()
    SERVER = sb.ThreadingHTTPServer(("127.0.0.1", 0), sb.PhoneHandler)
    SERVER.daemon_threads = True
    threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    API = Api(SERVER.server_address[1])


def tearDownModule():
    SERVER.shutdown()
    SERVER.server_close()
    shutil.rmtree(TMP, ignore_errors=True)


def reset_broker(prev_clean=True, features=None):
    """A fresh broker (fresh ledger, no requests) with the crash log-in on unless told otherwise."""
    for f in ("boots.json",):
        p = os.path.join(HOME, f)
        if os.path.exists(p):
            os.unlink(p)
    conf = sb.load_conf()
    conf["features"] = features if features is not None else {"crash_login": True, "camera_peek": False}
    conf.pop("crash_keys", None)
    sb.save_conf(conf)
    with sb._pair_lock:
        sb._pair_fails.clear()
        sb._pair_locked_until = 0
    led = CL.Ledger(os.path.join(HOME, "boots.json"))
    led.start("bootA-9999")
    if prev_clean:
        led.stop("bootA-9999")
    b = sb.Broker()
    b.crash_start()
    sb.BROKER = b
    if os.path.exists(HELPER_LOG):
        os.unlink(HELPER_LOG)
    return b


class Watch(unittest.TestCase):
    def test_feature_off_never_asks(self):
        set_world()
        b = reset_broker(features={})
        self.assertIsNone(b.crash_tick())
        self.assertEqual(b.pending, {})

    def test_session_crash_asks_once(self):
        set_world()
        b = reset_broker()
        rid = b.crash_tick()
        self.assertIsNotNone(rid)
        r = b.pending[rid]
        self.assertEqual((r["action"], r["crash"]["kind"]), ("crash-login", "session"))
        self.assertEqual(len(r["nonce"]), 64)
        self.assertIsNone(b.crash_tick())                  # no second request for the same incident
        self.assertEqual(len(b.pending), 1)

    def test_logged_in_withdraws_and_never_asks_again(self):
        set_world()
        b = reset_broker()
        b.crash_tick()
        me = {"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active", "Seat": "seat0"}
        set_world(sessions=GREETER + [me])
        b.crash_tick()
        self.assertEqual(b.pending, {})
        self.assertEqual(sb.read_log(1)[-1]["how"], "withdrawn")
        set_world()                                        # logged out again, same crash in the journal
        self.assertIsNone(b.crash_tick())

    def test_plain_logout_does_not_ask(self):
        set_world(journal=LOGOUT_LINES)
        b = reset_broker()
        self.assertIsNone(b.crash_tick())

    def test_unclean_boot_asks(self):
        set_world(journal=[])
        b = reset_broker(prev_clean=False)
        rid = b.crash_tick()
        self.assertIsNotNone(rid)
        self.assertEqual(b.pending[rid]["crash"]["kind"], "boot")

    def test_clean_boot_does_not_ask(self):
        set_world(journal=[])
        b = reset_broker(prev_clean=True)
        self.assertIsNone(b.crash_tick())

    def test_journal_shows_clean_shutdown(self):
        set_world(journal=[])
        os.environ["MCPGW_SUDO_TEST_PREV_CLEAN"] = "1"
        try:
            b = reset_broker(prev_clean=False)
            self.assertIsNone(b.crash_tick())
        finally:
            os.environ.pop("MCPGW_SUDO_TEST_PREV_CLEAN")

    def test_unknown_sessions_never_ask(self):
        set_world()
        b = reset_broker()
        b._sessions = lambda: None
        self.assertIsNone(b.crash_tick())

    def test_expires_and_asks_at_most_three_times(self):
        set_world()
        b = reset_broker()
        old = sb.CRASH_TTL
        sb.CRASH_TTL = 0.01
        try:
            ids = []
            for _ in range(10):
                rid = b.crash_tick()                       # drops an expired one, then may ask again
                if rid:
                    ids.append(rid)
                time.sleep(0.05)
            self.assertEqual(len(ids), 3)
            self.assertTrue(b._ledger.handled(b._incident()["id"]))
        finally:
            sb.CRASH_TTL = old


class Protocol(unittest.TestCase):
    def setUp(self):
        set_world()
        self.b = reset_broker()
        self.tok = pair(f"phone-{secrets.token_hex(3)}")
        self.key = PhoneKey()
        self.rid = self.b.crash_tick()
        self.req = dict(self.b.pending[self.rid])

    def set_key(self, key=None, pw="testpw", tok=None):
        return API.call("POST", "/v1/crash-login/key", {"public_key": (key or self.key).spki_b64, "password": pw},
                        tok or self.tok)

    def answer(self, decision="approve", pw="testpw", key=None, kid=None, tok=None, rid=None, text_decision=None):
        req = self.req
        key = key or self.key
        msg = CL.signed_text(sb.device_name(), rid or self.rid, req["nonce"], text_decision or decision,
                             req["expires_at"])
        body = {"id": rid or self.rid, "decision": decision, "password": pw,
                "signature": base64.b64encode(key.sign(msg)).decode(), "key_id": kid or CL.key_id(key.spki)}
        return API.call("POST", "/v1/crash-login/answer", body, tok or self.tok)

    def helper_runs(self):
        return CL_read(HELPER_LOG).decode().splitlines() if os.path.exists(HELPER_LOG) else []

    def test_pending_shows_the_request(self):
        reqs = API.call("GET", "/v1/pending", token=self.tok)["requests"]
        r = next(x for x in reqs if x["id"] == self.rid)
        self.assertEqual((r["action"], r["cmd"], r["needs_password"], r["grant_hours"]),
                         ("crash-login", "[log back in after a crash]", True, 0))
        self.assertEqual(r["nonce"], self.req["nonce"])
        self.assertIn("GNOME crashed", r["crash"]["text"])

    def test_plain_answer_endpoint_refuses(self):
        for action in ("approve", "deny"):
            r = API.call("POST", "/v1/answer", {"id": self.rid, "action": action, "password": "testpw"}, self.tok)
            self.assertEqual(r.get("error"), "needs_signed_answer")
        self.assertIn(self.rid, self.b.pending)

    def test_no_token(self):
        st, _, _ = API.call("POST", "/v1/crash-login/answer", {"id": self.rid}, raw=True)
        self.assertEqual(st, 401)

    def test_key_needs_the_password(self):
        self.assertEqual(self.set_key(pw="")["error"], "password_needed")
        self.assertEqual(self.set_key(pw="nope")["error"], "wrong_password")
        r = API.call("POST", "/v1/crash-login/key", {"public_key": "AAAA", "password": "testpw"}, self.tok)
        self.assertEqual(r["error"], "bad_key")
        r = self.set_key()
        self.assertEqual(r["key_id"], CL.key_id(self.key.spki))
        self.assertTrue(API.call("GET", "/v1/info", token=self.tok)["crash_login"]["key"])

    def test_no_key(self):
        self.assertEqual(self.answer()["error"], "no_key")

    def test_approve_runs_the_relogin_helper(self):
        self.set_key()
        r = self.answer()
        self.assertTrue(r["ok"], r)
        self.assertEqual((r["mode"], r["exit_code"]), ("relogin", 0))
        self.assertEqual(self.helper_runs(), ["relogin argv=0 pwlen=6"])    # no arguments, password on stdin
        self.assertNotIn(self.rid, self.b.pending)
        self.assertEqual(sb.read_log(1)[-1]["how"], "phone-signed")

    def test_replay_is_refused(self):
        self.set_key()
        self.assertTrue(self.answer()["ok"])
        self.assertIn(self.answer()["error"], ("not_found", "already_answered"))
        self.assertEqual(len(self.helper_runs()), 1)

    def test_bad_signature(self):
        self.set_key()
        self.assertEqual(self.answer(key=PhoneKey(), kid=CL.key_id(self.key.spki))["error"], "bad_signature")
        self.assertEqual(self.answer(text_decision="deny")["error"], "bad_signature")   # signed deny, sent approve
        self.assertEqual(self.answer(kid="0" * 16)["error"], "bad_signature")
        self.assertEqual(self.helper_runs(), [])
        self.assertIn(self.rid, self.b.pending)                 # a forgery burns nothing

    def test_forgeries_count_toward_the_lockout(self):
        self.set_key()
        for _ in range(sb.PAIR_MAX_FAILS):
            self.answer(key=PhoneKey(), kid=CL.key_id(self.key.spki))
        self.assertEqual(self.answer()["error"], "locked")

    def test_other_phones_key_does_not_work(self):
        self.set_key()
        tok2, key2 = pair("phone-two"), PhoneKey()
        self.assertEqual(self.answer(tok=tok2, key=key2)["error"], "no_key")
        self.set_key(key=key2, tok=tok2)
        self.assertEqual(self.answer(tok=tok2, key=self.key)["error"], "bad_signature")
        self.assertTrue(self.answer(tok=tok2, key=key2)["ok"])      # its own key works

    def test_rotation_replaces_the_key(self):
        self.set_key()
        new = PhoneKey()
        self.set_key(key=new)
        self.assertEqual(self.answer()["error"], "bad_signature")
        self.assertTrue(self.answer(key=new)["ok"])

    def test_wrong_password_burns_nothing(self):
        self.set_key()
        self.assertEqual(self.answer(pw="")["error"], "password_needed")
        self.assertEqual(self.answer(pw="nope")["error"], "wrong_password")
        self.assertTrue(self.answer()["ok"])

    def test_bypass_and_held_password_do_not_count(self):
        self.set_key()
        self.b.remember("testpw")
        self.b.bypass = True
        self.assertEqual(self.answer(pw="")["error"], "password_needed")
        self.assertEqual(self.helper_runs(), [])

    def test_deny(self):
        self.set_key()
        self.assertTrue(self.answer("deny", pw="")["ok"])
        self.assertNotIn(self.rid, self.b.pending)
        self.assertEqual(self.helper_runs(), [])
        self.assertIsNone(self.b.crash_tick())                  # not asked again for this crash

    def test_expired(self):
        self.set_key()
        self.b.pending[self.rid]["expires_at"] = time.time() - 1
        self.assertEqual(self.answer()["error"], "expired")

    def test_already_logged_in(self):
        self.set_key()
        orig = self.b._sessions
        calls = []

        def sessions():
            calls.append(1)
            return GREETER + [{"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active",
                               "Seat": "seat0"}]
        self.b._sessions = sessions
        try:
            self.assertEqual(self.answer()["error"], "already_logged_in")
        finally:
            self.b._sessions = orig
        self.assertEqual(self.helper_runs(), [])

    def test_feature_off(self):
        self.set_key()
        self.b.set_feature("crash_login", False, "test")
        self.assertEqual(self.answer()["error"], "feature_off")
        self.assertEqual(self.b.pending, {})                     # off also withdraws the request

    def test_reboot_mode(self):
        self.set_key()
        conf = sb.load_conf()
        conf["crash_login_mode"] = "reboot"
        sb.save_conf(conf)
        old = sb.REBOOT_HELPER
        sb.REBOOT_HELPER = HELPER
        try:
            r = self.answer()
            self.assertEqual(r["mode"], "reboot")
        finally:
            sb.REBOOT_HELPER = old
            conf.pop("crash_login_mode")
            sb.save_conf(conf)


class Features(unittest.TestCase):
    def setUp(self):
        set_world()
        self.b = reset_broker(features={})
        self.tok = pair(f"phone-{secrets.token_hex(3)}")

    def test_defaults(self):
        r = API.call("GET", "/v1/features", token=self.tok)
        self.assertEqual(r["features"], {"remote_restart": True, "crash_login": False, "camera_peek": False})
        self.assertIn("level_text", r["reboot"])

    def test_on_needs_password_off_does_not(self):
        p = "/v1/features"
        self.assertEqual(API.call("POST", p, {"name": "crash_login", "on": True}, self.tok)["error"], "password_needed")
        self.assertEqual(API.call("POST", p, {"name": "crash_login", "on": True, "password": "nope"}, self.tok)["error"],
                         "wrong_password")
        self.assertTrue(API.call("POST", p, {"name": "crash_login", "on": True, "password": "testpw"}, self.tok)["ok"])
        self.assertTrue(self.b.features()["crash_login"])
        self.assertTrue(API.call("POST", p, {"name": "crash_login", "on": False}, self.tok)["ok"])
        self.assertFalse(self.b.features()["crash_login"])
        self.assertEqual(API.call("POST", p, {"name": "nope", "on": False}, self.tok)["error"], "bad_request")

    def test_local_cli(self):
        env = dict(os.environ)
        out = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "sudo_broker.py"), "features",
                              "camera_peek", "on"], env=env, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertTrue(self.b.features()["camera_peek"])
        out = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "sudo_broker.py"), "features"],
                             env=env, capture_output=True, text=True)
        self.assertIn("camera_peek     on", out.stdout)

    def test_remote_restart_off_refuses_the_reboot_action(self):
        sock = os.path.join(TMP, f"s{secrets.token_hex(2)}.sock")
        srv = sb.LocalServer(sock, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        old = sb.REBOOT_HELPER
        sb.REBOOT_HELPER = HELPER
        try:
            self.b.set_feature("remote_restart", False, "test")
            s = socket.socket(socket.AF_UNIX)
            s.connect(sock)
            s.sendall(json.dumps({"action": "reboot-once"}).encode() + b"\n")
            with s, s.makefile() as f:
                r = json.loads(f.readline())
            self.assertIn("remote restart is turned off", r["error"])
        finally:
            sb.REBOOT_HELPER = old
            srv.shutdown()
            srv.server_close()


class Camera(unittest.TestCase):
    def setUp(self):
        set_world()
        self.b = reset_broker(features={"crash_login": True, "camera_peek": True})
        self.tok = pair(f"phone-{secrets.token_hex(3)}")
        self.rid = self.b.crash_tick()
        grab = os.path.join(BIN, "fakegrab")
        write(grab, "#!/bin/sh\nprintf '\\377\\330fakejpeg\\377\\331'\n", 0o755)
        os.environ["MCPGW_SUDO_TEST_CAMERA_CMD"] = grab

    def tearDown(self):
        os.environ.pop("MCPGW_SUDO_TEST_CAMERA_CMD", None)

    def get(self, rid):
        return API.call("GET", f"/v1/crash-login/camera?id={rid}", token=self.tok, raw=True)

    def test_picture_only_for_a_pending_request(self):
        before = sorted(os.listdir(HOME))
        st, ctype, data = self.get(self.rid)
        self.assertEqual((st, ctype), (200, "image/jpeg"))
        self.assertTrue(data.startswith(b"\xff\xd8"))
        self.assertEqual(sorted(os.listdir(HOME)), before)        # nothing written (the log existed already)
        _, _, data = self.get("nope")
        self.assertEqual(json.loads(data)["error"], "not_found")

    def test_off_by_default(self):
        self.b.set_feature("camera_peek", False, "test")
        _, _, data = self.get(self.rid)
        self.assertEqual(json.loads(data)["error"], "camera_off")

    def test_grabber_failure(self):
        os.environ["MCPGW_SUDO_TEST_CAMERA_CMD"] = "false"
        _, _, data = self.get(self.rid)
        self.assertEqual(json.loads(data)["error"], "camera_failed")


if __name__ == "__main__":
    unittest.main(verbosity=1)
