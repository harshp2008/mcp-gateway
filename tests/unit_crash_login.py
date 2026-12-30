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


# Made once with Java's SHA256withECDSA (what Android Keystore gives the app); the app's CrashLoginTest pins the
# same vector, so the phone's signature format and the broker's verifier cannot drift apart.
JAVA_SPKI = ("MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE5EcUctlMe/0tnlH53lPraMNCxX46sNsZe4PfAcKJzBluYBb4UCKUazsefUZcHVja"
             "8vH7hJMAPFwd7g9QDW8uxw==")
JAVA_SIG = "MEUCIALfxTlU1LnrRRKv+gaXyAfcsSwo4jDBv6cszF91aF3QAiEAlvIIcRtEzyrWnL/xtV55niMu68hY2xRXyGmIwuRQbcM="


class P256(unittest.TestCase):
    def test_java_signature(self):
        spki, sig = base64.b64decode(JAVA_SPKI), base64.b64decode(JAVA_SIG)
        text = CL.signed_text("Main laptop", "r42", "cd" * 32, "approve", 1766650000)
        self.assertTrue(CL.verify(spki, text, sig))
        self.assertFalse(CL.verify(spki, CL.signed_text("Main laptop", "r42", "cd" * 32, "deny", 1766650000), sig))
        self.assertEqual(CL.key_id(spki), "976f1c2f0e7d5c04")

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
        for m in ("org.gnome.Shell@ubuntu.service: Main process exited, code=dumped, status=6/ABRT",
                  "plasma-kwin_wayland.service: Main process exited, code=dumped, status=11/SEGV",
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
    for f in ("boots.json", "crash-events.json"):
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

    def test_dying_session_right_after_crash_is_not_him_back(self):
        # old laptop, 30 Dec 2026: for ~5 s after the crash loginctl still listed the dying session as active
        fresh = time.time() - 2
        me = {"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active", "Seat": "seat0"}
        crash = [jline("org.gnome.Shell@ubuntu.service: Main process exited, code=dumped, status=6/ABRT", at=fresh)]
        set_world(sessions=GREETER + [me], journal=crash)
        b = reset_broker()
        self.assertIsNone(b.crash_tick())
        inc = b._incident()
        self.assertIsNotNone(inc)
        self.assertFalse(b._ledger.closed(inc["id"]))      # not closed: the session is the dying one
        set_world(journal=crash)                           # at the login screen now
        self.assertIsNotNone(b.crash_tick())               # so it asks the phone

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

    def test_unsigned_answer_with_the_right_password_is_refused(self):
        # App 0.7.4 fills the saved password after a fingerprint (Harsh, 26 Dec): the right password alone,
        # with no signature or a missing key id, must still do nothing and burn nothing.
        self.set_key()
        base = {"id": self.rid, "decision": "approve", "password": "testpw"}
        for body in (base, dict(base, signature=""), dict(base, signature="", key_id=CL.key_id(self.key.spki)),
                     dict(base, signature=None, key_id=None), dict(base, signature=123, key_id=[])):
            self.assertEqual(API.call("POST", "/v1/crash-login/answer", body, self.tok)["error"], "bad_signature",
                             body)
        self.assertEqual(self.helper_runs(), [])
        self.assertIn(self.rid, self.b.pending)
        with sb._pair_lock:                                   # each counted like a wrong password: reset, then
            sb._pair_fails.clear()                            # the signed answer still works
            sb._pair_locked_until = 0
        self.assertTrue(self.answer()["ok"])

    def test_signed_deny_with_a_password_uses_no_password(self):
        # "Not now" never carries the password, even if a client sends one: the helper never runs
        self.set_key()
        self.assertTrue(self.answer("deny", pw="testpw")["ok"])
        self.assertEqual(self.helper_runs(), [])
        self.assertFalse(self.b.cached())                       # and the broker did not keep it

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


class AuthorizedOnly(unittest.TestCase):
    """Harsh, 25 Dec 13:41: remote log-in and remote commands only for authorized callers (his paired phone with his
    approval, the paired hub through the gateway), never an open or unauthenticated path. docs/plans/safe-login.md 6."""

    def setUp(self):
        set_world()
        self.b = reset_broker()
        self.tok = pair(f"phone-{secrets.token_hex(3)}")
        self.key = PhoneKey()
        self.assertTrue(API.call("POST", "/v1/crash-login/key",
                                 {"public_key": self.key.spki_b64, "password": "testpw"}, self.tok)["ok"])
        self.rid = self.b.crash_tick()
        self.req = dict(self.b.pending[self.rid])

    def body(self, decision="approve", rid=None, nonce=None, laptop=None, expires=None, key=None):
        key = key or self.key
        rid = rid or self.rid
        msg = CL.signed_text(laptop or sb.device_name(), rid, nonce or self.req["nonce"], decision,
                             expires or self.req["expires_at"])
        return {"id": rid, "decision": decision, "password": "testpw",
                "signature": base64.b64encode(key.sign(msg)).decode(), "key_id": CL.key_id(key.spki)}

    def helper_runs(self):
        return CL_read(HELPER_LOG).decode().splitlines() if os.path.exists(HELPER_LOG) else []

    def assert_nothing_happened(self):
        self.assertEqual(self.helper_runs(), [])
        self.assertIn(self.rid, self.b.pending)

    # ---- an unpaired caller
    def test_unpaired_caller_is_refused_everywhere(self):
        removed = pair("phone-removed")
        conf = sb.load_conf()
        conf["phones"] = [p for p in conf["phones"] if p["token_sha256"] != hashlib.sha256(removed.encode()).hexdigest()]
        sb.save_conf(conf)
        good = self.body()
        calls = [("GET", "/v1/pending", None), ("GET", "/v1/info", None), ("GET", "/v1/crash-login", None),
                 ("GET", "/v1/features", None), ("GET", "/v1/crash-login/camera?id=" + self.rid, None),
                 ("POST", "/v1/crash-login/answer", good),
                 ("POST", "/v1/crash-login/key", {"public_key": PhoneKey().spki_b64, "password": "testpw"}),
                 ("POST", "/v1/features", {"name": "camera_peek", "on": True, "password": "testpw"}),
                 ("POST", "/v1/answer", {"id": self.rid, "action": "approve", "password": "testpw"})]
        for tok in (None, "", secrets.token_urlsafe(32), removed, self.tok[:-1], self.tok + "x"):
            for method, path, body in calls:
                st, _, data = API.call(method, path, body, token=tok, raw=True)
                self.assertEqual(st, 401, (tok, path, data))
        self.assert_nothing_happened()
        self.assertFalse(sb.load_conf()["features"].get("camera_peek"))
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", good, self.tok)["ok"])   # the paired phone can

    def test_outside_the_tailnet_is_refused_even_with_a_good_token(self):
        class Outside(sb.PhoneHandler):
            def setup(self):
                super().setup()
                self.client_address = ("192.168.1.50", 40000)       # a LAN address, not 100.64.0.0/10
        srv = sb.ThreadingHTTPServer(("127.0.0.1", 0), Outside)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            api = Api(srv.server_address[1])
            for method, path, body in (("GET", "/v1/pending", None), ("GET", "/v1/hello", None),
                                       ("POST", "/v1/crash-login/answer", self.body()),
                                       ("POST", "/v1/pair", {"password": "testpw", "name": "x"})):
                st, _, data = api.call(method, path, body, token=self.tok, raw=True)
                self.assertEqual(st, 403, (path, data))
        finally:
            srv.shutdown()
            srv.server_close()
        self.assert_nothing_happened()
        h = sb.PhoneHandler.__new__(sb.PhoneHandler)
        for ip, ok in (("100.101.102.103", True), ("fd7a:115c:a1e0::1", True), ("127.0.0.1", True),
                       ("192.168.1.50", False), ("10.0.0.2", False), ("8.8.8.8", False), ("100.128.0.1", False)):
            h.client_address = (ip, 1)
            self.assertEqual(h._peer_ok(), ok, ip)

    def test_no_http_path_starts_a_log_in(self):
        """Only the laptop's own broker starts a crash log-in: no endpoint creates one, a token cannot."""
        before = set(self.b.pending)
        for path in ("/v1/crash-login", "/v1/crash-login/start", "/v1/crash-login/request", "/v1/submit", "/v1/run",
                     "/v1/reboot-once"):
            API.call("POST", path, {"action": "crash-login", "cmd": "x", "password": "testpw"}, self.tok, raw=True)
        self.assertEqual(set(self.b.pending), before)
        self.assertEqual(self.helper_runs(), [])

    def test_hub_path_cannot_start_or_answer_a_log_in(self):
        """The paired hub reaches the laptop only through the gateway's sudo backend, i.e. this socket (owner uid
        only). It can ask for a command (the phone decides) but never create, answer or skip a crash log-in."""
        path = os.path.join(TMP, f"sock-{secrets.token_hex(3)}")
        srv = sb.LocalServer(path, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        def ask(msg):
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                c.settimeout(10)
                c.connect(path)
                c.sendall((json.dumps(msg) + "\n").encode())
                return json.loads(c.makefile().readline())
        try:
            before = set(self.b.pending)
            # 0.1.6: an agent may ASK (log_back_in_after_crash); with "Log back in without asking" off that only
            # puts the request on his phone, which it already is: it never answers or skips it
            for msg in ({"action": "crash-login"}, {"action": "crash-login", "cmd": "x"},
                        {"action": "crash-login", "chat": "tag-1", "chat_label": "claude-code #c12c3e"}):
                self.assertTrue(str(ask(msg).get("error", "")).startswith("needs_tap"), msg)
            for msg in ({"action": "answer", "id": self.rid, "decision": "approve", "password": "testpw"},
                        {"op": "crash-answer", "id": self.rid}, {"action": "relogin"},
                        {"action": "crash-login-fill", "id": self.rid, "password": "testpw"}):
                self.assertEqual(ask(msg).get("error"), "bad_request", msg)
            r = ask({"action": "run", "cmd": "/usr/local/sbin/mcpgw-relogin-once", "timeout": 5})
            self.assertTrue(str(r.get("error", "")).startswith("blocked"), r)
            self.assertEqual(set(self.b.pending), before)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assert_nothing_happened()

    # ---- a replayed request
    def test_replayed_answer_is_refused(self):
        good = self.body()
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", good, self.tok)["ok"])
        for _ in range(3):
            self.assertIn(API.call("POST", "/v1/crash-login/answer", good, self.tok)["error"],
                          ("not_found", "already_answered"))
        self.assertEqual(len(self.helper_runs()), 1)

    def test_old_answer_does_not_fit_a_new_request(self):
        old = self.body()
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", self.body("deny"), self.tok)["ok"])
        # the next crash: a new request, a new nonce
        b = reset_broker()
        self.assertTrue(API.call("POST", "/v1/crash-login/key",
                                 {"public_key": self.key.spki_b64, "password": "testpw"}, self.tok)["ok"])
        rid2 = b.crash_tick()
        self.assertNotEqual(b.pending[rid2]["nonce"], self.req["nonce"])
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", old, self.tok)["error"], "not_found")
        moved = dict(old, id=rid2)                           # same signature, pointed at the new request
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", moved, self.tok)["error"], "bad_signature")
        self.assertEqual(self.helper_runs(), [])
        self.assertIn(rid2, b.pending)

    def test_answer_for_another_laptop_or_time_is_refused(self):
        for body in (self.body(laptop="OLD-LAPTOP"), self.body(nonce="00" * 32),
                     self.body(expires=self.req["expires_at"] + 3600)):
            self.assertEqual(API.call("POST", "/v1/crash-login/answer", body, self.tok)["error"], "bad_signature")
        self.assert_nothing_happened()

    def test_replay_after_expiry_is_refused(self):
        good = self.body()
        with self.b.lock:
            self.b.pending[self.rid]["expires_at"] = time.time() - 1
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", good, self.tok)["error"], "expired")
        self.assertEqual(self.helper_runs(), [])

    # ---- a wrong key
    def test_wrong_key_is_refused(self):
        stranger = PhoneKey()
        forged = self.body(key=stranger)
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", forged, self.tok)["error"], "bad_signature")
        forged["key_id"] = CL.key_id(self.key.spki)          # claims to be the registered key
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", forged, self.tok)["error"], "bad_signature")
        junk = dict(self.body(), signature=base64.b64encode(b"\x30\x06\x02\x01\x01\x02\x01\x01").decode())
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", junk, self.tok)["error"], "bad_signature")
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", dict(self.body(), signature="not base64!"),
                                  self.tok)["error"], "bad_signature")
        self.assert_nothing_happened()

    def test_a_token_alone_cannot_swap_in_its_own_key(self):
        """A stolen token without the laptop password cannot register a key it holds."""
        thief = PhoneKey()
        for pw in ("", "guess", "testpw2"):
            r = API.call("POST", "/v1/crash-login/key", {"public_key": thief.spki_b64, "password": pw}, self.tok)
            self.assertIn(r["error"], ("password_needed", "wrong_password", "locked"))
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", self.body(key=thief), self.tok)["error"],
                         "bad_signature")
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", self.body(), self.tok)["ok"])  # his key still works


TAG = "a" * 32                     # a well-formed chat tag, as the gateway puts in _meta
LABEL = "claude-code #c12c3e"


class WithoutAsking(unittest.TestCase):
    """0.1.6, "Log back in without asking" (Harsh, 26 Dec 13:49 IST; docs/plans/safe-login.md 3.8): a timer like
    bypass, used only when an AI agent asks through the gateway. Off, or no agent asking: his tap. On: an agent's ask
    logs in, with the broker's held password, else the phone's saved one with no fingerprint. Never by itself."""

    def setUp(self):
        set_world()
        self.b = reset_broker()
        for k in ("crash_bypass_on", "crash_bypass_since", "crash_bypass_until", "crash_bypass_minutes"):
            conf = sb.load_conf(); conf.pop(k, None); sb.save_conf(conf)
        self.b = reset_broker()
        self.tok = pair(f"phone-{secrets.token_hex(3)}")
        self.key = PhoneKey()
        self.assertTrue(API.call("POST", "/v1/crash-login/key",
                                 {"public_key": self.key.spki_b64, "password": "testpw"}, self.tok)["ok"])
        os.environ.pop("MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS", None)

    def tearDown(self):
        os.environ.pop("MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS", None)

    def helper_runs(self):
        return CL_read(HELPER_LOG).decode().splitlines() if os.path.exists(HELPER_LOG) else []

    def timer(self, action="on", minutes=60, pw="testpw", tok=None):
        body = {"action": action, "minutes": minutes}
        if pw is not None:
            body["password"] = pw
        return API.call("POST", "/v1/crash-login/bypass", body, tok or self.tok)

    def hold(self):
        with self.b.lock:
            self.b.remember("testpw")

    def ask(self, chat=TAG, wait=5.0):
        return self.b.crash_agent_ask("pid 1 (test)", chat=chat, chat_label=LABEL if chat else None, wait=wait)

    def crash_req(self):
        return next((r for r in API.call("GET", "/v1/pending", token=self.tok)["requests"]
                     if r["action"] == "crash-login"), None)

    def fill(self, req, pw="testpw", nonce=None, tok=None):
        return API.call("POST", "/v1/crash-login/fill", {"id": req["id"], "fill_nonce": nonce or req["fill_nonce"],
                                                          "password": pw}, tok or self.tok)

    def ask_in_background(self, wait=10.0):
        out = {}
        th = threading.Thread(target=lambda: out.update(r=self.ask(wait=wait)), daemon=True)
        th.start()
        for _ in range(100):
            r = self.crash_req()
            if r and r.get("fill_nonce"):
                return th, out, r
            time.sleep(0.05)
        self.fail("the ask never reached the phone")

    # ---- the five cases of the item
    def test_off_waits_for_a_tap(self):
        self.hold()                                    # even with the password in memory
        r = self.ask()
        self.assertTrue(r["error"].startswith("needs_tap"), r)
        self.assertEqual(self.helper_runs(), [])
        req = self.crash_req()
        self.assertEqual(req["asked_by"], LABEL)       # his phone shows who asked
        self.assertIsNone(req["fill_nonce"])           # nothing for the phone to fill
        msg = CL.signed_text(sb.device_name(), req["id"], req["nonce"], "approve", req["expires_at"])
        body = {"id": req["id"], "decision": "approve", "password": "testpw",
                "signature": base64.b64encode(self.key.sign(msg)).decode(), "key_id": CL.key_id(self.key.spki)}
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", body, self.tok)["ok"])    # his tap logs in
        self.assertEqual(len(self.helper_runs()), 1)

    def test_on_with_an_agent_ask_logs_in_with_the_held_password(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        r = self.ask()
        self.assertTrue(r["ok"], r)
        self.assertIn("held", r["approved_by"])
        self.assertEqual(self.helper_runs(), ["relogin argv=0 pwlen=6"])
        e = sb.read_log(1)[-1]
        self.assertEqual((e["how"], e["chat"]), ("agent-bypass", LABEL))
        self.assertIsNone(self.crash_req())            # the request on the phone is gone
        self.assertTrue(self.ask()["error"].startswith("no_crash"))      # never twice for the same crash
        self.assertEqual(len(self.helper_runs()), 1)

    def test_on_with_an_agent_ask_the_phone_fills_without_a_fingerprint(self):
        self.assertTrue(self.timer()["ok"])
        with self.b.lock:
            self.b.forget()                            # e.g. after an unclean boot: no password in memory
        th, out, req = self.ask_in_background()
        self.assertEqual(req["asked_by"], LABEL)
        self.assertIsNotNone(req["bypass_until"])
        f = self.fill(req)
        self.assertTrue(f["ok"], f)
        th.join(10)
        self.assertTrue(out["r"]["ok"], out)
        self.assertIn("phone filled", out["r"]["approved_by"])
        self.assertEqual(sb.read_log(1)[-1]["how"], "phone-fill")
        self.assertEqual(len(self.helper_runs()), 1)

    def test_on_refuses_an_unpaired_caller(self):
        self.assertTrue(self.timer()["ok"])
        th, out, req = self.ask_in_background(wait=3.0)
        removed = pair("phone-removed")
        conf = sb.load_conf()
        conf["phones"] = [p for p in conf["phones"] if p["token_sha256"] != hashlib.sha256(removed.encode()).hexdigest()]
        sb.save_conf(conf)
        for tok in (None, "", secrets.token_urlsafe(32), removed, self.tok[:-1]):
            for path, body in (("/v1/crash-login/fill", {"id": req["id"], "fill_nonce": req["fill_nonce"],
                                                          "password": "testpw"}),
                               ("/v1/crash-login/bypass", {"action": "on", "minutes": "none", "password": "testpw"}),
                               ("/v1/crash-login/bypass", {"action": "off"})):
                st, _, data = API.call("POST", path, body, token=tok, raw=True)
                self.assertEqual(st, 401, (tok, path, data))
        # a paired phone that was never set up for the crash log-in (no key) cannot fill either
        other = pair("tablet-not-set-up")
        self.assertEqual(self.fill(req, tok=other)["error"], "no_key")
        th.join(10)
        self.assertTrue(out["r"]["error"].startswith("phone_did_not_answer"), out)
        self.assertEqual(self.helper_runs(), [])
        self.assertTrue(self.b.crash_bypass_on)

    def test_on_refuses_a_replay(self):
        self.assertTrue(self.timer()["ok"])
        th, out, req = self.ask_in_background()
        self.assertTrue(self.fill(req)["ok"])
        th.join(10)
        for _ in range(3):
            self.assertIn(self.fill(req)["error"], ("not_found", "already_answered"))
        self.assertEqual(len(self.helper_runs()), 1)
        # the next crash: an old fill does not fit the new ask (a new fill nonce each time)
        b = reset_broker()
        self.assertTrue(API.call("POST", "/v1/crash-login/key",
                                 {"public_key": self.key.spki_b64, "password": "testpw"}, self.tok)["ok"])
        self.assertTrue(self.timer()["ok"])
        self.b = b
        th, out, req2 = self.ask_in_background(wait=3.0)
        self.assertEqual(self.fill(dict(req2, fill_nonce=req["fill_nonce"]))["error"], "bad_fill")
        self.assertEqual(self.fill(dict(req2, fill_nonce="00" * 32))["error"], "bad_fill")
        th.join(10)
        self.assertEqual(self.helper_runs(), [])      # the new broker's helper log was reset; nothing ran

    def test_on_refuses_a_wrong_key_or_password(self):
        self.assertTrue(self.timer()["ok"])
        th, out, req = self.ask_in_background(wait=4.0)
        stranger = PhoneKey()
        msg = CL.signed_text(sb.device_name(), req["id"], req["nonce"], "approve", req["expires_at"])
        forged = {"id": req["id"], "decision": "approve", "password": "testpw",
                  "signature": base64.b64encode(stranger.sign(msg)).decode(), "key_id": CL.key_id(self.key.spki)}
        self.assertEqual(API.call("POST", "/v1/crash-login/answer", forged, self.tok)["error"], "bad_signature")
        self.assertEqual(self.fill(req, pw="nope")["error"], "wrong_password")
        self.assertEqual(self.fill(req, pw="")["error"], "password_needed")
        th.join(10)
        self.assertEqual(self.helper_runs(), [])
        self.assertIsNotNone(self.crash_req())        # still waiting for him

    def test_the_timer_running_out_turns_it_off(self):
        os.environ["MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS"] = "0.3"
        self.assertTrue(self.timer()["ok"])
        self.assertTrue(API.call("GET", "/v1/info", token=self.tok)["crash_login"]["bypass"]["on"])
        time.sleep(0.5)
        bp = API.call("GET", "/v1/crash-login", token=self.tok)["bypass"]
        self.assertFalse(bp["on"])
        self.assertIn(sb.CRASH_BYPASS_TIMEOUT_CMD, [e["cmd"] for e in sb.read_log(5)])
        self.assertFalse(sb.load_conf()["crash_bypass_on"])
        self.hold()
        self.assertTrue(self.ask()["error"].startswith("needs_tap"))
        self.assertEqual(self.helper_runs(), [])

    def test_the_timer_running_out_stops_a_waiting_fill(self):
        os.environ["MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS"] = "1.0"
        self.assertTrue(self.timer()["ok"])
        th, out, req = self.ask_in_background(wait=2.0)
        time.sleep(1.1)
        self.assertEqual(self.fill(req)["error"], "timer_off")
        th.join(10)
        self.assertEqual(self.helper_runs(), [])

    def test_a_crash_with_no_request_never_logs_in(self):
        self.assertTrue(self.timer(minutes="none")["ok"])
        self.hold()
        for _ in range(5):
            self.b.crash_tick()
        req = self.crash_req()
        self.assertIsNotNone(req)                      # the phone is asked, as always
        self.assertIsNone(req["fill_nonce"])           # but nothing to fill: no agent asked
        self.assertIsNone(req["asked_by"])
        self.assertEqual(self.fill(dict(req, fill_nonce="00" * 32))["error"], "not_asked")
        time.sleep(0.3)
        self.assertEqual(self.helper_runs(), [])

    # ---- who may ask, and what counts as a crash
    def test_an_ask_not_through_the_gateway_needs_a_tap(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        r = self.ask(chat=None)                        # the plain CLI or a program without the gateway's chat tag
        self.assertTrue(r["error"].startswith("needs_tap"), r)
        self.assertEqual(self.crash_req()["asked_by"], "a program on this laptop (not through the gateway)")
        self.assertEqual(self.helper_runs(), [])

    def test_the_socket_ask_with_the_gateway_tag(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        path = os.path.join(TMP, f"sock-{secrets.token_hex(3)}")
        srv = sb.LocalServer(path, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as c:
                c.settimeout(20)
                c.connect(path)
                c.sendall((json.dumps({"action": "crash-login", "chat": TAG, "chat_label": LABEL}) + "\n").encode())
                r = json.loads(c.makefile().readline())
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertTrue(r["ok"], r)
        self.assertEqual(len(self.helper_runs()), 1)

    def test_the_gateway_tool(self):
        """gateway/sudo_mcp.py log_back_in_after_crash, over the real socket: off -> 'tap it'; on -> logged in."""
        path = os.path.join(TMP, f"sock-{secrets.token_hex(3)}")
        srv = sb.LocalServer(path, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        spec2 = importlib.util.spec_from_file_location("sudo_mcp", os.path.join(REPO, "gateway", "sudo_mcp.py"))
        mcp = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(mcp)
        mcp.SOCK = path
        meta = {"mcpgw/chat": TAG, "mcpgw/chat_label": LABEL}
        try:
            self.assertIn("log_back_in_after_crash", [t["name"] for t in mcp.TOOLS])
            self.hold()
            text, err = mcp.call("log_back_in_after_crash", {}, meta)
            self.assertTrue(err and "needs_tap" in text and "tap" in text, text)
            self.assertTrue(self.timer()["ok"])
            text, err = mcp.call("log_back_in_after_crash", {}, meta)
            self.assertFalse(err, text)
            self.assertIn("logged back in", text)
            text, err = mcp.call("log_back_in_after_crash", {}, meta)
            self.assertTrue(err and "no_crash" in text, text)
        finally:
            srv.shutdown()
            srv.server_close()
        self.assertEqual(len(self.helper_runs()), 1)

    def test_no_crash_or_logged_in_never_logs_in(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        set_world(journal=LOGOUT_LINES)                # a plain log-out
        self.assertTrue(self.ask()["error"].startswith("no_crash"))
        set_world(sessions=GREETER + [{"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active",
                                       "Seat": "seat0"}])
        self.assertTrue(self.ask()["error"].startswith("already_logged_in"))
        self.assertEqual(self.helper_runs(), [])

    def test_he_logged_in_meanwhile_closes_the_crash(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        set_world(sessions=GREETER + [{"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active",
                                       "Seat": "seat0"}])
        self.b.crash_tick()                            # he logged in at the laptop
        set_world()                                    # then a plain log-out back to the login screen
        self.assertTrue(self.ask()["error"].startswith("no_crash"))
        self.assertEqual(self.helper_runs(), [])

    def test_not_now_on_the_phone_needs_his_tap_again(self):
        self.assertTrue(self.timer()["ok"])
        self.hold()
        rid = self.b.crash_tick()
        req = dict(self.b.pending[rid])
        msg = CL.signed_text(sb.device_name(), rid, req["nonce"], "deny", req["expires_at"])
        body = {"id": rid, "decision": "deny", "signature": base64.b64encode(self.key.sign(msg)).decode(),
                "key_id": CL.key_id(self.key.spki)}
        self.assertTrue(API.call("POST", "/v1/crash-login/answer", body, self.tok)["ok"])
        r = self.ask()
        self.assertIn("Not now", r["error"])
        self.assertEqual(self.helper_runs(), [])
        self.assertIsNotNone(self.crash_req())        # asked again on the phone

    # ---- the timer itself
    def test_on_needs_the_password_less_time_and_off_do_not(self):
        self.assertEqual(self.timer(pw=None)["error"], "password_needed")
        self.assertEqual(self.timer(pw="nope")["error"], "wrong_password")
        self.assertEqual(self.timer(minutes=4)["error"][:7], "minutes")
        self.assertEqual(self.timer(minutes="forever")["error"][:7], "minutes")
        r = self.timer(minutes=240)
        self.assertTrue(r["ok"], r)
        until = r["until"]
        self.assertAlmostEqual(until - time.time(), 240 * 60, delta=5)
        r = self.timer(minutes=60, pw=None)            # less time: no password
        self.assertTrue(r["ok"], r)
        self.assertLess(r["until"], until)
        self.assertEqual(self.timer(minutes="none", pw=None)["error"], "password_needed")     # more: password
        self.assertTrue(self.timer(minutes="none")["ok"])
        bp = API.call("GET", "/v1/info", token=self.tok)["crash_login"]["bypass"]
        self.assertEqual((bp["on"], bp["until"], bp["minutes"]), (True, None, "none"))
        self.assertTrue(self.timer("off", pw=None)["ok"])
        self.assertFalse(self.b.crash_bypass_on)
        self.assertEqual(self.timer("off", pw=None), {"ok": True})        # already off: nothing to undo

    def test_it_survives_a_restart_and_the_crash_log_in_off_turns_it_off(self):
        self.assertTrue(self.timer(minutes=120)["ok"])
        until = self.b.crash_bypass_until
        b = sb.Broker()
        self.assertEqual((b.crash_bypass_on, b.crash_bypass_until), (True, until))
        sb.BROKER = self.b
        r = API.call("POST", "/v1/features", {"name": "crash_login", "on": False}, self.tok)
        self.assertTrue(r["ok"])
        self.assertFalse(self.b.crash_bypass_on)
        self.assertFalse(sb.load_conf()["crash_bypass_on"])
        self.assertEqual(self.timer()["error"], "feature_off")

    def test_the_laptop_cli_turns_it_off(self):
        self.assertTrue(self.timer(minutes="none")["ok"])
        old = sys.argv
        sys.argv = ["mcp-gateway-sudo", "crash-login", "without-asking", "off"]
        try:
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()) as out:
                sb.cmd_crash_login(sys.argv[2:])
        finally:
            sys.argv = old
        self.assertIn("off", out.getvalue())
        self.hold()
        self.assertTrue(self.ask()["error"].startswith("needs_tap"))
        self.assertFalse(API.call("GET", "/v1/crash-login", token=self.tok)["bypass"]["on"])
        self.assertEqual(self.helper_runs(), [])

    def test_undo_and_redo(self):
        r = self.timer(minutes=60)
        self.assertEqual([s["by"] for s in r["undo"]["steps"]], ["you"])     # one step: his own action
        until = r["until"]
        off = self.timer("off", pw=None)
        u = API.call("POST", "/v1/undo", {"token": off["undo"]["token"], "step": 1}, self.tok)
        self.assertTrue(u["ok"], u)
        self.assertEqual((self.b.crash_bypass_on, self.b.crash_bypass_until), (True, until))   # the same end
        rd = API.call("POST", "/v1/redo", {"token": off["undo"]["token"], "step": 1}, self.tok)
        self.assertTrue(rd["ok"], rd)
        self.assertFalse(self.b.crash_bypass_on)
        # undo of the turn-on: off again
        u = API.call("POST", "/v1/undo", {"token": r["undo"]["token"], "step": 1}, self.tok)
        self.assertTrue(u["ok"], u)
        self.assertFalse(self.b.crash_bypass_on)
        # time that has passed is never put back
        os.environ["MCPGW_SUDO_TEST_CRASH_BYPASS_SECONDS"] = "0.3"
        self.assertTrue(self.timer()["ok"])
        off = self.timer("off", pw=None)
        time.sleep(0.4)
        u = API.call("POST", "/v1/undo", {"token": off["undo"]["token"], "step": 1}, self.tok)
        self.assertEqual(u["error"], "undo_past")
        self.assertIn("can't be undone", u["text"])
        self.assertFalse(self.b.crash_bypass_on)
        # another phone cannot use this phone's undo
        other = pair("phone-other")
        off = None
        self.assertTrue(self.timer(minutes=60)["ok"])
        off = self.timer("off", pw=None)
        self.assertEqual(API.call("POST", "/v1/undo", {"token": off["undo"]["token"], "step": 1}, other)["error"],
                         "undo_unknown")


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
        self.assertEqual(st, 200)
        self.assertTrue(base64.b64decode(json.loads(data)["jpeg"]).startswith(b"\xff\xd8"))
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


class Events(unittest.TestCase):
    """0.1.7, crash events for monitoring agents (docs/AGENT-EVENTS.md; Harsh, 26 Dec 13:53 IST): a watcher hears
    about a crash as it happens (blocking wait, no polling), then asks for the log-in, which follows the usual rules."""

    ME = None

    def setUp(self):
        Events.ME = {"Name": OWNER, "Type": "wayland", "Class": "user", "State": "active", "Seat": "seat0"}
        for k in ("crash_bypass_on", "crash_bypass_since", "crash_bypass_until", "crash_bypass_minutes"):
            conf = sb.load_conf(); conf.pop(k, None); sb.save_conf(conf)

    def logged_in(self):
        set_world(sessions=GREETER + [self.ME], journal=[])

    def names(self, b):
        return [e["name"] for e in b.events.events()]

    # ---- the log itself
    def test_log_cursor_gap_and_trim(self):
        path = os.path.join(TMP, f"ev-{secrets.token_hex(3)}.json")
        log = CL.EventLog(path)
        c0 = log.cursor()
        e1 = log.emit("crash.at_login_screen", {"incident": "x"})
        self.assertEqual(log.wait(c0, 0)[0], [e1])
        self.assertEqual(log.wait(None, 0)[0], [])                       # no cursor = from now
        again = CL.EventLog(path)                                        # survives a restart, same journal
        self.assertEqual(again.cursor(), log.cursor())
        evs, _, trunc = again.wait("deadbeef.1", 0)                      # a cursor of another (lost) log
        self.assertTrue(trunc)
        self.assertEqual(len(evs), 1)
        small = CL.EventLog(os.path.join(TMP, f"ev-{secrets.token_hex(3)}.json"))
        small.KEEP = 3
        c = small.cursor()
        for i in range(5):
            small.emit("crash.recovered", {"i": i})
        evs, _, trunc = small.wait(c, 0)
        self.assertTrue(trunc)                                           # 2 events were dropped
        self.assertEqual([e["data"]["i"] for e in evs], [2, 3, 4])
        with open(path, "w") as f:
            f.write("{torn")
        self.assertEqual(CL.EventLog(path).events(), [])                 # damaged file: a fresh log
        for e in log.events():
            self.assertEqual(set(e) - {"seq", "time"}, {"eventId", "name", "timestamp", "data", "cursor"})
            self.assertRegex(e["timestamp"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z$")

    def test_wait_blocks_without_polling_and_skips_other_events(self):
        log = CL.EventLog(os.path.join(TMP, f"ev-{secrets.token_hex(3)}.json"))
        c = log.cursor()
        out = {}
        th = threading.Thread(target=lambda: out.update(r=log.wait(c, 10, lambda e: e["name"] == "crash.x")))
        t0 = time.time()
        th.start()
        time.sleep(0.2)
        log.emit("laptop.started", {})                                    # skipped
        time.sleep(0.2)
        self.assertTrue(th.is_alive())
        log.emit("crash.x", {})
        th.join(5)
        self.assertLess(time.time() - t0, 2)
        self.assertEqual([e["name"] for e in out["r"][0]], ["crash.x"])
        t0 = time.time()
        self.assertEqual(log.wait(log.cursor(), 0.3)[0], [])              # times out with nothing
        self.assertGreaterEqual(time.time() - t0, 0.29)

    # ---- the broker
    def test_simulated_crash_is_delivered_to_a_waiting_watcher(self):
        self.logged_in()
        b = reset_broker()
        b.crash_tick()
        self.assertEqual(self.names(b), ["laptop.started"])
        cur = b.events.cursor()
        out = {}
        th = threading.Thread(target=lambda: out.update(r=b.events_wait(cur, 10)))
        th.start()
        time.sleep(0.2)
        set_world()                                                       # GNOME crashed: login screen + journal
        t0 = time.time()
        b.crash_tick()
        th.join(5)
        latency = time.time() - t0
        r = out["r"]
        self.assertEqual([e["name"] for e in r["events"]], ["crash.at_login_screen"])
        d = r["events"][0]["data"]
        self.assertEqual((d["kind"], d["laptop"]), ("session", sb.device_name()))
        self.assertIn("GNOME crashed", d["text"])
        self.assertFalse(r["state"]["logged_in"])
        self.assertLess(latency, 1.0)                                     # from the watch's look to the watcher
        print(f"\n    crash watch look -> watcher woken: {latency * 1000:.1f} ms", file=sys.stderr)

    def test_open_crash_answers_at_once_without_a_cursor_not_with_one(self):
        set_world()
        b = reset_broker()
        b.crash_tick()
        t0 = time.time()
        r = b.events_wait(None, 10)
        self.assertLess(time.time() - t0, 0.5)
        self.assertTrue(r["already_open"])
        self.assertEqual(r["events"][0]["name"], "crash.at_login_screen")
        t0 = time.time()
        r2 = b.events_wait(r["cursor"], 0.5)                              # re-armed: the same crash does not wake it
        self.assertEqual(r2["events"], [])
        self.assertGreaterEqual(time.time() - t0, 0.45)
        b.crash_tick()
        self.assertEqual(self.names(b).count("crash.at_login_screen"), 1)   # announced once

    def test_feature_off_or_plain_logout_or_unknown_sessions_send_nothing(self):
        set_world()
        b = reset_broker(features={})
        b.crash_tick()
        self.assertEqual(self.names(b), ["laptop.started"])
        set_world(journal=LOGOUT_LINES)
        b = reset_broker()
        b.crash_tick()
        self.assertEqual(self.names(b), ["laptop.started"])
        set_world()
        b = reset_broker()
        b._sessions = lambda: None                                        # loginctl failed: never on a guess
        b.crash_tick()
        self.assertEqual(self.names(b), ["laptop.started"])

    def test_unclean_boot_is_a_crash_and_the_start_says_so(self):
        set_world(journal=[])
        b = reset_broker(prev_clean=False)
        started = b.events.events()[-1]
        self.assertEqual(started["name"], "laptop.started")
        self.assertTrue(started["data"]["previous_boot_unclean"])
        b.crash_tick()
        self.assertEqual(b.events.events()[-1]["data"]["kind"], "boot")

    def test_dying_session_is_not_recovered_and_by_hand_is(self):
        fresh = time.time() - 2
        set_world(journal=[jline("org.gnome.Shell@ubuntu.service: Main process exited, code=dumped, "
                                 "status=6/ABRT", at=fresh)])
        b = reset_broker()
        b.crash_tick()
        self.assertEqual(self.names(b)[-1], "crash.at_login_screen")
        set_world(sessions=GREETER + [self.ME], journal=[jline("org.gnome.Shell@ubuntu.service: Main process "
                                                               "exited, code=dumped, status=6/ABRT", at=fresh)])
        b.crash_tick()                                                    # 2 s after the crash: the dying session
        self.assertNotIn("crash.recovered", self.names(b))
        b._open_crash["data"]["crash_at"] = time.time() - 60              # later: he is really back
        b.crash_tick()
        back = b.events.events()[-1]
        self.assertEqual((back["name"], back["data"]["how"]), ("crash.recovered", "by hand"))

    def test_broker_restart_during_a_crash_does_not_announce_it_twice(self):
        set_world()
        b = reset_broker()
        b.crash_tick()
        b2 = sb.Broker()
        b2.crash_start()                                                  # same ledger and event log
        sb.BROKER = b2
        self.assertIsNotNone(b2._open_crash)
        b2.crash_tick()
        self.assertEqual(self.names(b2).count("crash.at_login_screen"), 1)
        self.assertEqual(self.names(b2).count("laptop.started"), 2)

    # ---- the item's cases end to end, through the real socket and the gateway tool
    def _socket_tools(self):
        path = os.path.join(TMP, f"sock-{secrets.token_hex(3)}")
        srv = sb.LocalServer(path, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        spec2 = importlib.util.spec_from_file_location("sudo_mcp", os.path.join(REPO, "gateway", "sudo_mcp.py"))
        mcp = importlib.util.module_from_spec(spec2)
        spec2.loader.exec_module(mcp)
        mcp.SOCK = path
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        return mcp

    def _json(self, text):
        return json.loads(text.rsplit("\n", 1)[1])

    def test_crash_event_then_the_agent_asks_and_is_refused_when_the_timer_is_off_then_logs_in(self):
        self.logged_in()
        b = reset_broker()
        tok = pair(f"phone-{secrets.token_hex(3)}")
        key = PhoneKey()
        self.assertTrue(API.call("POST", "/v1/crash-login/key", {"public_key": key.spki_b64, "password": "testpw"},
                                 tok)["ok"])
        b.crash_tick()
        mcp = self._socket_tools()
        meta = {"mcpgw/chat": TAG, "mcpgw/chat_label": LABEL}
        self.assertIn("wait_for_crash", [t["name"] for t in mcp.TOOLS])
        text, err = mcp.call("wait_for_crash", {"timeout": 0}, meta)       # armed: nothing yet
        self.assertFalse(err, text)
        self.assertTrue(text.startswith("no crash"), text)
        cur = self._json(text)["cursor"]
        out = {}
        th = threading.Thread(target=lambda: out.update(r=mcp.call("wait_for_crash", {"timeout": 20,
                                                                                      "cursor": cur}, meta)))
        th.start()
        time.sleep(0.3)
        set_world()                                                       # simulated crash
        b.crash_tick()
        th.join(10)
        text, err = out["r"]
        self.assertFalse(err, text)
        self.assertTrue(text.startswith("CRASH:"), text)
        j = self._json(text)
        self.assertTrue(j["crashed"])
        self.assertIn("which is off", text)
        # the agent asks: refused without his tap while "Log back in without asking" is off, even with the password held
        with b.lock:
            b.remember("testpw")
        text, err = mcp.call("log_back_in_after_crash", {}, meta)
        self.assertTrue(err and "needs_tap" in text, text)
        self.assertFalse(os.path.exists(HELPER_LOG))
        self.assertNotIn("crash.log_in_started", self.names(b))
        # he turns the timer on: the same ask logs in
        self.assertTrue(API.call("POST", "/v1/crash-login/bypass", {"action": "on", "minutes": 60,
                                                                     "password": "testpw"}, tok)["ok"])
        text, err = mcp.call("log_back_in_after_crash", {}, meta)
        self.assertFalse(err, text)
        self.assertIn("logged back in", text)
        self.assertEqual(len(CL_read(HELPER_LOG).decode().splitlines()), 1)
        started = b.events.events()[-1]
        self.assertEqual((started["name"], started["data"]["by"]), ("crash.log_in_started", "an agent"))
        # the watcher checks the laptop is back, then re-arms
        text, err = mcp.call("wait_for_crash", {"timeout": 0, "cursor": j["cursor"], "all_events": True}, meta)
        self.assertEqual([e["name"] for e in self._json(text)["events"]], ["crash.log_in_started"])
        self.logged_in()
        b.crash_tick()
        back = b.events.events()[-1]
        self.assertEqual((back["name"], back["data"]["how"]), ("crash.recovered", "crash log-in"))
        self.assertTrue(b.crash_state()["logged_in"])
        text, err = mcp.call("wait_for_crash", {"timeout": 1, "cursor": self._json(text)["cursor"]}, meta)
        self.assertTrue(text.startswith("no crash") and "logged in" in text, text)
        # no secrets anywhere a watcher can read
        blob = CL_read(os.path.join(HOME, "crash-events.json")).decode() + text
        for secret in ("testpw", TAG, tok):
            self.assertNotIn(secret, blob)

    def test_unpaired_or_untagged_asks_stay_refused_with_the_timer_on(self):
        set_world()
        b = reset_broker()
        tok = pair(f"phone-{secrets.token_hex(3)}")
        self.assertTrue(API.call("POST", "/v1/crash-login/bypass", {"action": "on", "minutes": 60,
                                                                     "password": "testpw"}, tok)["ok"])
        with b.lock:
            b.remember("testpw")
        b.crash_tick()
        mcp = self._socket_tools()
        text, _ = mcp.call("wait_for_crash", {"timeout": 0}, None)        # a watcher with no chat tag hears it
        self.assertTrue(text.startswith("CRASH:"))
        text, err = mcp.call("log_back_in_after_crash", {}, None)         # but its ask needs his tap
        self.assertTrue(err and "needs_tap" in text, text)
        self.assertFalse(os.path.exists(HELPER_LOG))
        st, _, _ = API.call("GET", "/v1/pending", token="not-a-token", raw=True)
        self.assertEqual(st, 401)

    def test_bad_arguments(self):
        set_world(journal=[])
        reset_broker()
        mcp = self._socket_tools()
        text, err = mcp.call("wait_for_crash", {"timeout": "soon"}, None)
        self.assertTrue(err)
        r = sb.BROKER.events_wait(123, 0)
        self.assertIn("error", r)
        t0 = time.time()
        text, err = mcp.call("wait_for_crash", {"timeout": -5}, None)     # clamped to 0: answers at once
        self.assertFalse(err)
        self.assertLess(time.time() - t0, 2)


if __name__ == "__main__":
    unittest.main(verbosity=1)
