#!/usr/bin/env python3
"""Sudo broker 0.1.5 (app fix, 25 Dec 2026): any length in minutes, bypass "until a time", server-side validation of
every value, the bypass counter for the app's summary notification, and undo/redo by who did what (rule 15).
In-process broker on loopback, fake sudo, a test clock. No root, nothing real is touched.

    python3 -I tests/unit_lengths_undo.py
"""
import hashlib
import http.client
import importlib.util
import json
import os
import secrets
import shutil
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="mcpgw-lengths-")
HOME = os.path.join(TMP, "home")
BIN = os.path.join(TMP, "bin")
os.makedirs(HOME)
os.makedirs(BIN)
with open(os.path.join(BIN, "sudo"), "w") as f:
    f.write('#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; --) shift; break;; '
            '*) break;; esac; done\nIFS= read -r pw\n[ "$pw" = testpw ] || { echo "sudo: incorrect" >&2; exit 1; }\n'
            'exec "$@"\n')
os.chmod(os.path.join(BIN, "sudo"), 0o755)
os.environ.update(MCPGW_HOME=HOME, MCPGW_SUDO_TEST_OWNER_OK="1", PATH=BIN + ":" + os.environ["PATH"],
                  MCPGW_SUDO_ARM_DELAY="0", MCPGW_SUDO_TEST_LOGIN_BACKEND=os.path.join(TMP, "no-backend"))
for k in ("MCPGW_SUDO_TEST_BYPASS_SECONDS", "MCPGW_SUDO_TEST_GRANT_SECONDS", "MCPGW_SUDO_TEST_UNDO_TTL"):
    os.environ.pop(k, None)

spec = importlib.util.spec_from_file_location("sudo_broker", os.path.join(REPO, "gateway", "sudo_broker.py"))
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)

CLOCK = [time.time()]
sb.now = lambda: CLOCK[0]          # the broker reads the time only through now()


def tick(seconds):
    CLOCK[0] += seconds


TAG_A, TAG_B, TAG_C = "a" * 32, "b" * 32, "c" * 32


class Api:
    def __init__(self, port):
        self.port = port

    def call(self, method, path, body=None, token=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=30)
        h = {"Authorization": f"Bearer {token}"} if token else {}
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=h)
        r = c.getresponse()
        data = r.read()
        c.close()
        return json.loads(data)


def pair(name):
    tok = secrets.token_urlsafe(32)
    conf = sb.load_conf()
    conf["phones"].append({"name": name, "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
                           "added": time.time()})
    sb.save_conf(conf)
    return tok


def phone_of(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


def fresh(**conf_values):
    """A fresh broker with a clean state file (phones kept) and the given settings."""
    conf = sb.load_conf()
    phones = conf.get("phones", [])
    conf = {"phones": phones}
    conf.update(conf_values)
    sb.save_conf(conf)
    b = sb.Broker()
    sb.BROKER = b
    return b


def bypass_on(b, phone, end=None):
    assert "confirm_after" in b.bypass_action("arm", phone=phone)
    r = b.bypass_action("confirm", "testpw", phone=phone, end=end)
    assert r.get("ok"), r
    return r


def grant(b, tag, label):
    with b.lock:
        return b.add_grant(tag, label)


def setUpModule():
    global API, SERVER, TOK, TOK2, PHONE, PHONE2
    TOK, TOK2 = pair("phone-one"), pair("phone-two")
    PHONE, PHONE2 = phone_of(TOK), phone_of(TOK2)
    sb.BROKER = sb.Broker()
    SERVER = sb.ThreadingHTTPServer(("127.0.0.1", 0), sb.PhoneHandler)
    SERVER.daemon_threads = True
    threading.Thread(target=SERVER.serve_forever, daemon=True).start()
    API = Api(SERVER.server_address[1])


def tearDownModule():
    SERVER.shutdown()
    SERVER.server_close()
    shutil.rmtree(TMP, ignore_errors=True)


class Texts(unittest.TestCase):
    def test_length_text(self):
        for m, want in ((5, "5 min"), (60, "1 h"), (150, "2 h 30 min"), (1440, "24 h"), (1500, "1 d 1 h"),
                        (4320, "3 d"), (1710, "1 d 4 h 30 min"), (10080, "7 d"), (None, "no limit")):
            self.assertEqual(sb.length_text(m), want, m)

    def test_is_num(self):
        for v in (1, 1.5, 0, -2):
            self.assertTrue(sb.is_num(v), v)
        for v in (True, False, None, "1", float("nan"), float("inf"), float("-inf"), [1]):
            self.assertFalse(sb.is_num(v), v)


class Settings(unittest.TestCase):
    """Every value is checked on the broker (range, type, one key per setting); the app's check is only its text."""

    def setUp(self):
        self.b = fresh()

    def refused(self, body, text=None):
        r = API.call("POST", "/v1/settings", body, TOK)
        self.assertFalse(r["ok"], (body, r))
        if text:
            self.assertEqual(r["error"], text, body)
        return r

    def test_bypass_minutes_range_and_types(self):
        msg = 'bypass_minutes must be 5..10080 or "none"'
        for v in (4, 0, -5, 10081, 1.5, 30.0, "30", "None", True, False, [], {}):
            self.refused({"bypass_minutes": v}, msg)
        for v, wire_h in ((5, 5 / 60), (150, 2.5), (10080, 168.0)):
            r = API.call("POST", "/v1/settings", {"bypass_minutes": v}, TOK)
            self.assertTrue(r["ok"], r)
            self.assertEqual(r["bypass_minutes"], v)
            self.assertAlmostEqual(r["bypass_hours"], wire_h, places=4)
            info = API.call("GET", "/v1/info", token=TOK)
            self.assertEqual(info["bypass_minutes"], v)
        r = API.call("POST", "/v1/settings", {"bypass_minutes": "none"}, TOK)
        self.assertEqual((r["bypass_minutes"], r["bypass_hours"]), ("none", "none"))
        conf = sb.load_conf()
        self.assertEqual((conf["bypass_minutes"], conf["bypass_hours"]), ("none", "none"))   # an older broker reads it too

    def test_nan_and_infinity_are_refused(self):
        # Python's json reads NaN/Infinity; the broker must not take them as a length
        for raw in (b'{"bypass_hours": NaN}', b'{"bypass_hours": Infinity}', b'{"bypass_minutes": NaN}',
                    b'{"chat_grant_minutes": Infinity}', b'{"cache_minutes": -Infinity}'):
            r = self.b.set_settings(json.loads(raw))
            self.assertFalse(r["ok"], raw)

    def test_old_hour_key_widened(self):
        for v in (5 / 60, 0.5, 2.5, 24, 168):
            r = API.call("POST", "/v1/settings", {"bypass_hours": v}, TOK)
            self.assertTrue(r["ok"], (v, r))
            self.assertEqual(r["bypass_minutes"], int(round(v * 60)))
        for v in (0.08, 168.5, 0, -1, "2", True):
            self.refused({"bypass_hours": v})

    def test_both_keys_refused(self):
        self.refused({"bypass_minutes": 60, "bypass_hours": 1}, "send bypass_minutes or bypass_hours, not both")
        self.refused({"chat_grant_minutes": 60, "chat_grant_hours": 1},
                     "send chat_grant_minutes or chat_grant_hours, not both")

    def test_chat_grant_minutes(self):
        msg = "chat_grant_minutes must be 0..10080"
        for v in (-1, 10081, 1.5, "60", True, None if False else []):
            self.refused({"chat_grant_minutes": v}, msg)
        r = API.call("POST", "/v1/settings", {"chat_grant_minutes": 45}, TOK)
        self.assertEqual((r["chat_grant_minutes"], r["chat_grant_hours"]), (45, 1))   # old apps: rounded, never 0
        r = API.call("POST", "/v1/settings", {"chat_grant_minutes": 10080}, TOK)
        self.assertEqual((r["chat_grant_minutes"], r["chat_grant_hours"]), (10080, 168))
        r = API.call("POST", "/v1/settings", {"chat_grant_hours": 3}, TOK)          # old key still works
        self.assertEqual(r["chat_grant_minutes"], 180)
        info = API.call("GET", "/v1/info", token=TOK)
        self.assertEqual(info["chat_grants"]["minutes"], 180)

    def test_cache_minutes(self):
        for v in (-1, 1441, 1.5, "15", True):
            self.refused({"cache_minutes": v}, "cache_minutes must be 0..1440")
        self.assertTrue(API.call("POST", "/v1/settings", {"cache_minutes": 1440}, TOK)["ok"])

    def test_refusal_changes_nothing(self):
        before = sb.load_conf()
        self.refused({"cache_minutes": 30, "bypass_minutes": 3})       # one bad value: nothing at all is written
        after = sb.load_conf()
        self.assertEqual(before.get("cache_minutes"), after.get("cache_minutes"))

    def test_info_says_custom_lengths(self):
        info = API.call("GET", "/v1/info", token=TOK)
        self.assertTrue(info["custom_lengths"])
        self.assertTrue(info["undo"])
        self.assertEqual(info["limits"]["bypass_minutes"], [5, 10080])
        self.assertEqual(info["limits"]["chat_grant_minutes"], [0, 10080])

    def test_grant_minutes_used_for_new_trusts(self):
        self.b.set_settings({"chat_grant_minutes": 45})
        g = grant(self.b, TAG_A, "chat a")
        self.assertAlmostEqual(g["expires"] - g["created"], 45 * 60, delta=1)
        self.assertEqual(self.b.pending_view()[:0], [])

    def test_minutes_win_over_old_hours_in_the_file(self):
        b = fresh(bypass_minutes=90, bypass_hours=24, chat_grant_minutes=30, chat_grant_hours=12)
        self.assertEqual((b.bypass_minutes(), b.grant_minutes()), (90, 30))
        b = fresh(bypass_hours=24, chat_grant_hours=12)                        # a file from 0.1.4
        self.assertEqual((b.bypass_minutes(), b.grant_minutes()), (1440, 720))


class BypassEnd(unittest.TestCase):
    def setUp(self):
        self.b = fresh()

    def test_until_a_time(self):
        end = sb.now() + 3 * 3600
        r = bypass_on(self.b, PHONE, end=end)
        self.assertEqual(r["until"], end)
        info = self.b.info(PHONE)
        self.assertTrue(info["bypass"]["by_end"])
        self.assertEqual(info["bypass"]["until"], end)
        self.assertEqual(self.b.bypass_minutes(), 120)            # the length setting is not changed
        self.assertIn(f"until {sb.clock_text(end)}", sb.read_log(1)[0]["cmd"])

    def test_refused_ends(self):
        t = sb.now()
        for end in (t - 60, t + 4 * 60, t + 25 * 3600, "18:00", True, None if False else float("nan")):
            self.b.bypass_action("arm", phone=PHONE)
            r = self.b.bypass_action("confirm", "testpw", phone=PHONE, end=end)
            self.assertEqual(r, {"ok": False, "error": "bypass_end must be 5 min to 24 h from now"}, end)
            self.assertFalse(self.b.bypass)

    def test_edges(self):
        for end in (sb.now() + 5 * 60, sb.now() + 24 * 3600 + 60):
            bypass_on(self.b, PHONE, end=end)
            self.assertEqual(self.b.bypass_until, end)

    def test_over_http(self):
        API.call("POST", "/v1/bypass", {"action": "arm"}, TOK)
        r = API.call("POST", "/v1/bypass", {"action": "confirm", "password": "testpw", "bypass_end": sb.now() + 60},
                     TOK)
        self.assertEqual(r["error"], "bypass_end must be 5 min to 24 h from now")
        API.call("POST", "/v1/bypass", {"action": "arm"}, TOK)
        end = sb.now() + 600
        r = API.call("POST", "/v1/bypass", {"action": "confirm", "password": "testpw", "bypass_end": end}, TOK)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["until"], end)

    def test_shorter_length_shortens_an_until_period(self):
        bypass_on(self.b, PHONE, end=sb.now() + 5 * 3600)
        self.b.set_settings({"bypass_minutes": 60})
        self.assertAlmostEqual(self.b.bypass_until - self.b.bypass_since, 3600, delta=1)
        self.b.set_settings({"bypass_minutes": 600})                 # a longer one never extends it
        self.assertAlmostEqual(self.b.bypass_until - self.b.bypass_since, 3600, delta=1)

    def test_ends_by_itself(self):
        bypass_on(self.b, PHONE, end=sb.now() + 600)
        tick(601)
        with self.b.lock:
            self.b._bypass_check()
        self.assertFalse(self.b.bypass)


class Counter(unittest.TestCase):
    """What ran without asking in this bypass period, for the one summary notification per laptop."""

    def test_count_and_last_five(self):
        b = fresh()
        bypass_on(b, PHONE)
        for i in range(7):
            r = b.submit(f"echo run-{i}", HOME, 30, "run", "test")
            self.assertEqual(r.get("approved_by"), "bypass", r)
        info = b.info(PHONE)["bypass"]
        self.assertEqual(info["ran"], 7)
        self.assertEqual(info["recent"], [f"echo run-{i}" for i in range(2, 7)])
        b.bypass_action("off", phone=PHONE)
        info = b.info(PHONE)["bypass"]
        self.assertEqual((info["ran"], info["last"]["ran"]), (0, 7))
        bypass_on(b, PHONE)                                          # each turn-on starts at 0
        self.assertEqual(b.info(PHONE)["bypass"]["ran"], 0)

    def test_count_survives_a_restart(self):
        b = fresh()
        tick(1)                                                      # after every earlier test's log lines
        bypass_on(b, PHONE)
        for i in range(3):
            b.submit(f"echo r{i}", HOME, 30, "run", "test")
        b2 = sb.Broker()                                             # recounted from the log since bypass_since
        self.assertEqual(b2.bypass_ran, 3)


def undo(tok, token, step):
    return API.call("POST", "/v1/undo", {"token": token, "step": step}, tok)


def redo(tok, token, step):
    return API.call("POST", "/v1/redo", {"token": token, "step": step}, tok)


class UndoTurnOff(unittest.TestCase):
    """Turn off = the user's action (bypass off) + the broker's follow-up (the held password drops back to its
    window): two steps. First Undo reverts the follow-up only, the second the user's own action. Redo in reverse."""

    def setUp(self):
        self.b = fresh(cache_minutes=15)

    def turn_off(self):
        API.call("POST", "/v1/bypass", {"action": "arm"}, TOK)
        self.assertTrue(API.call("POST", "/v1/bypass", {"action": "confirm", "password": "testpw"}, TOK)["ok"])
        self.since, self.until = self.b.bypass_since, self.b.bypass_until
        r = API.call("POST", "/v1/bypass", {"action": "off"}, TOK)
        self.assertTrue(r["ok"])
        return r["undo"]

    def test_two_steps_in_order(self):
        u = self.turn_off()
        self.assertEqual([s["by"] for s in u["steps"]], ["auto", "you"])
        self.assertFalse(self.b.bypass)
        self.assertNotEqual(self.b._pw_expires, float("inf"))
        # the user's own step cannot be undone first
        self.assertEqual(undo(TOK, u["token"], 2)["error"], "undo_wrong_step")
        r = undo(TOK, u["token"], 1)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["text"], "Password held again.")
        self.assertEqual((self.b.bypass, self.b._pw_expires), (False, float("inf")))   # only the follow-up
        r = undo(TOK, u["token"], 2)
        self.assertTrue(r["ok"], r)
        self.assertTrue(self.b.bypass)
        self.assertEqual((self.b.bypass_since, self.b.bypass_until), (self.since, self.until))   # original end
        self.assertIsNone(r["next_undo"])
        self.assertEqual(r["next_redo"], 2)
        # redo mirrors: the user's step first (off, password still held), then the follow-up
        self.assertEqual(redo(TOK, u["token"], 1)["error"], "undo_wrong_step")
        r = redo(TOK, u["token"], 2)
        self.assertTrue(r["ok"], r)
        self.assertEqual((self.b.bypass, self.b._pw_expires), (False, float("inf")))
        r = redo(TOK, u["token"], 1)
        self.assertTrue(r["ok"], r)
        self.assertNotEqual(self.b._pw_expires, float("inf"))
        self.assertIsNone(r["next_redo"])
        self.assertEqual(r["next_undo"], 1)
        cmds = [e["cmd"] for e in sb.read_log(10)]
        self.assertIn("[you undid: turned off not asking]", cmds)
        self.assertIn("[you redid: password back to its 15 min window]", cmds)

    def test_no_follow_up_is_one_step(self):
        self.b.set_settings({"cache_minutes": 0})                 # held until restart anyway: nothing drops back
        u = self.turn_off()
        self.assertEqual([s["by"] for s in u["steps"]], ["you"])
        self.assertTrue(undo(TOK, u["token"], 1)["ok"])
        self.assertTrue(self.b.bypass)

    def test_time_passed_is_not_put_back(self):
        self.b.set_settings({"bypass_minutes": 10})
        u = self.turn_off()
        self.assertTrue(undo(TOK, u["token"], 1)["ok"])
        tick(10 * 60 + 1)                                          # the end has passed while it was off
        with self.b.lock:
            self.b.undos[u["token"]]["expires"] = sb.now() + 30    # keep the token alive for this test
        r = undo(TOK, u["token"], 2)
        self.assertEqual(r["error"], "undo_past")
        self.assertIn("can't be undone", r["text"])
        self.assertFalse(self.b.bypass)

    def test_token_expires_after_30_s(self):
        u = self.turn_off()
        tick(31)
        self.assertEqual(undo(TOK, u["token"], 1)["error"], "undo_expired")

    def test_each_step_renews_the_30_s(self):
        u = self.turn_off()
        tick(25)
        self.assertTrue(undo(TOK, u["token"], 1)["ok"])
        tick(25)
        self.assertTrue(undo(TOK, u["token"], 2)["ok"])

    def test_only_the_phone_that_did_it(self):
        u = self.turn_off()
        self.assertEqual(undo(TOK2, u["token"], 1)["error"], "undo_unknown")
        self.assertEqual(undo(TOK, "f" * 32, 1)["error"], "undo_unknown")
        self.assertEqual(undo(TOK, None, 1)["error"], "undo_unknown")
        for bad in ("1", 1.0, True, 0, 3):
            self.assertEqual(undo(TOK, u["token"], bad)["error"], "undo_wrong_step", bad)

    def test_needs_the_password_still_held(self):
        u = self.turn_off()
        self.assertTrue(undo(TOK, u["token"], 1)["ok"])
        with self.b.lock:
            self.b.forget()
        r = undo(TOK, u["token"], 2)
        self.assertEqual(r["error"], "needs_password")
        self.assertFalse(self.b.bypass)

    def test_off_when_already_off_has_no_undo(self):
        r = API.call("POST", "/v1/bypass", {"action": "off"}, TOK)
        self.assertEqual(r, {"ok": True})

    def test_never_written_to_disk(self):
        u = self.turn_off()
        with open(sb.CONF) as f:
            self.assertNotIn(u["token"], f.read())
        with open(sb.LOG) as f:
            self.assertNotIn(u["token"], f.read())


class UndoRevoke(unittest.TestCase):
    """Revoke one or all: one step (the user's own action, nothing automatic follows)."""

    def setUp(self):
        self.b = fresh(chat_grant_minutes=60)
        self.ga = grant(self.b, TAG_A, "chat a")
        tick(1)
        self.gb = grant(self.b, TAG_B, "chat b")

    def test_revoke_one(self):
        r = API.call("POST", "/v1/grants/revoke", {"id": self.ga["id"]}, TOK)
        self.assertEqual([s["by"] for s in r["undo"]["steps"]], ["you"])
        self.assertIsNone(self.b.live_grant(TAG_A))
        u = undo(TOK, r["undo"]["token"], 1)
        self.assertTrue(u["ok"], u)
        g = self.b.live_grant(TAG_A)
        self.assertEqual(g["expires"], self.ga["expires"])          # its own end, not restarted from now
        self.assertTrue(redo(TOK, r["undo"]["token"], 1)["ok"])
        self.assertIsNone(self.b.live_grant(TAG_A))

    def test_revoke_all_with_one_past(self):
        r = API.call("POST", "/v1/grants/revoke", {"all": True}, TOK)
        self.assertEqual(r["revoked"], 2)
        tick(3600 - 0.5)                                            # chat a's hour is over, chat b's is not
        with self.b.lock:
            self.b.undos[r["undo"]["token"]]["expires"] = sb.now() + 30    # keep the token alive for this test
        u = undo(TOK, r["undo"]["token"], 1)
        self.assertTrue(u["ok"], u)
        self.assertEqual(u["text"], "1 chat trusted again. 1 had already ended and can't be undone.")
        self.assertIsNone(self.b.live_grant(TAG_A))
        self.assertIsNotNone(self.b.live_grant(TAG_B))

    def test_all_past(self):
        r = API.call("POST", "/v1/grants/revoke", {"all": True}, TOK)
        tick(3601)
        with self.b.lock:
            self.b.undos[r["undo"]["token"]]["expires"] = sb.now() + 30
        u = undo(TOK, r["undo"]["token"], 1)
        self.assertEqual(u["error"], "undo_past")
        self.assertEqual(u["text"], "2 chats had already ended and can't be undone.")

    def test_newer_trust_of_the_same_chat_is_kept(self):
        r = API.call("POST", "/v1/grants/revoke", {"id": self.ga["id"]}, TOK)
        tick(5)
        newer = grant(self.b, TAG_A, "chat a")
        self.assertTrue(undo(TOK, r["undo"]["token"], 1)["ok"])
        self.assertEqual(self.b.live_grant(TAG_A)["id"], newer["id"])

    def test_not_found(self):
        self.assertEqual(API.call("POST", "/v1/grants/revoke", {"id": "nope"}, TOK)["error"], "not_found")


class UndoTrustOff(unittest.TestCase):
    """Trust -> Off = the user's setting + the broker's follow-up (every trust revoked): two steps."""

    def setUp(self):
        self.b = fresh(chat_grant_minutes=120)
        self.ga = grant(self.b, TAG_A, "chat a")
        self.gb = grant(self.b, TAG_B, "chat b")

    def test_two_steps(self):
        r = API.call("POST", "/v1/settings", {"chat_grant_minutes": 0}, TOK)
        u = r["undo"]
        self.assertEqual([s["by"] for s in u["steps"]], ["auto", "you"])
        self.assertEqual(self.b.grants, [])
        s1 = undo(TOK, u["token"], 1)                                # the follow-up: trusts back, paused
        self.assertTrue(s1["ok"], s1)
        self.assertIn("paused while trust is off", s1["text"])
        self.assertIsNone(self.b.live_grant(TAG_A))                  # paused: not used while trust is off
        view = self.b.grants_view()
        self.assertEqual({g["chat"] for g in view}, {"chat a", "chat b"})
        self.assertTrue(all(g["paused"] for g in view))
        s2 = undo(TOK, u["token"], 2)                                # the user's own setting
        self.assertTrue(s2["ok"], s2)
        self.assertEqual(self.b.grant_minutes(), 120)
        self.assertEqual(self.b.live_grant(TAG_A)["expires"], self.ga["expires"])
        # redo in reverse: the setting first (trusts paused again), then the revoke
        self.assertTrue(redo(TOK, u["token"], 2)["ok"])
        self.assertEqual(self.b.grant_minutes(), 0)
        self.assertEqual(len(self.b.grants), 2)
        self.assertTrue(redo(TOK, u["token"], 1)["ok"])
        self.assertEqual(self.b.grants, [])

    def test_no_trusts_is_one_step(self):
        self.b.revoke_grants()
        r = API.call("POST", "/v1/settings", {"chat_grant_minutes": 0}, TOK)
        self.assertEqual([s["by"] for s in r["undo"]["steps"]], ["you"])

    def test_paused_trusts_survive_a_persist(self):
        r = API.call("POST", "/v1/settings", {"chat_grant_minutes": 0}, TOK)
        undo(TOK, r["undo"]["token"], 1)
        with self.b.lock:
            self.b._persist_grants()
        self.assertEqual(len(sb.load_conf()["chat_grants"]), 2)

    def test_old_key_off_too(self):
        r = API.call("POST", "/v1/settings", {"chat_grant_hours": 0}, TOK)
        self.assertEqual(len(r["undo"]["steps"]), 2)


class UndoApproveTrust(unittest.TestCase):
    """Approve + trust: the user asked for both, one step. The command is in the past and says so."""

    def test_one_step(self):
        b = fresh(chat_grant_minutes=720)
        out = {}
        th = threading.Thread(target=lambda: out.update(b.submit("echo hi", HOME, 30, "run", "t", TAG_C, "chat c")))
        th.start()
        for _ in range(50):
            if b.pending:
                break
            time.sleep(0.05)
        rid = next(iter(b.pending))
        r = API.call("POST", "/v1/answer", {"id": rid, "action": "approve", "password": "testpw"}, TOK)
        th.join(10)
        self.assertEqual(out.get("approved_by"), "phone", out)
        u = r["undo"]
        self.assertEqual(len(u["steps"]), 1)
        self.assertEqual(u["cannot_undo"], "The command already ran and can't be undone.")
        s = undo(TOK, u["token"], 1)
        self.assertEqual(s["text"], "The command already ran and can't be undone. Trust for this chat removed.")
        self.assertIsNone(b.live_grant(TAG_C))
        self.assertTrue(redo(TOK, u["token"], 1)["ok"])
        self.assertIsNotNone(b.live_grant(TAG_C))

    def test_grant_false_and_old_apps(self):
        """/v1/answer without `grant` keeps the old behaviour (trust made); grant:false makes none and no undo."""
        b = fresh(chat_grant_minutes=720)
        for body_extra, trusted in (({}, True), ({"grant": False}, False)):
            b.revoke_grants()
            th = threading.Thread(target=lambda: b.submit("echo x", HOME, 30, "run", "t", TAG_C, "chat c"))
            th.start()
            for _ in range(50):
                if b.pending:
                    break
                time.sleep(0.05)
            rid = next(iter(b.pending))
            r = API.call("POST", "/v1/answer", dict({"id": rid, "action": "approve", "password": "testpw"}, **body_extra), TOK)
            th.join(10)
            self.assertEqual(b.live_grant(TAG_C) is not None, trusted, body_extra)
            self.assertEqual("undo" in r, trusted)


if __name__ == "__main__":
    unittest.main(verbosity=1)
