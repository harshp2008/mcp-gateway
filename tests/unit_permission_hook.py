#!/usr/bin/env python3
"""Claude Code permission prompts on the phone (docs/PERMISSIONS.md): the real broker (`serve`, loopback, own folder,
fake sudo), a fake phone over its HTTP API, and gateway/permission_hook.py run exactly as Claude Code runs it (JSON on
stdin, decision on stdout). Nothing real is touched: no live broker, no gateway, no phone.

    python3 -I tests/unit_permission_hook.py
"""
import http.client
import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from helpers import remove_sandbox  # noqa: E402

BROKER = os.path.join(REPO, "gateway", "sudo_broker.py")
HOOK = os.path.join(REPO, "gateway", "permission_hook.py")
TMP = tempfile.mkdtemp(prefix="mcpgw-perm-")
HOME = os.path.join(TMP, "home")
BIN = os.path.join(TMP, "bin")
os.makedirs(HOME)
os.makedirs(BIN)
with open(os.path.join(BIN, "sudo"), "w") as f:
    f.write('#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; --) shift; break;; '
            '*) break;; esac; done\nIFS= read -r pw\n[ "$pw" = testpw ] || { echo "sudo: incorrect" >&2; exit 1; }\n'
            'exec "$@"\n')
os.chmod(os.path.join(BIN, "sudo"), 0o755)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = free_port()
ENV = dict(os.environ, MCPGW_HOME=HOME, MCPGW_SUDO_TEST_OWNER_OK="1", MCPGW_SUDO_BIND="127.0.0.1",
           MCPGW_SUDO_PORT=str(PORT), MCPGW_SUDO_ARM_DELAY="1", PATH=BIN + ":" + os.environ["PATH"])
for k in ("TMUX", "TMUX_PANE"):
    ENV.pop(k, None)


def B(*args):
    return subprocess.run([sys.executable, "-I", BROKER, *args], env=ENV, capture_output=True, text=True, timeout=30)


def event(tool="Bash", inp=None, **kw):
    e = {"session_id": "0f3c9a1e-test-session", "transcript_path": "/x/t.jsonl", "cwd": "/tmp/scratch-folder",
         "permission_mode": "default", "hook_event_name": "PermissionRequest", "tool_name": tool,
         "tool_input": inp if inp is not None else {"command": "rm -rf build", "description": "Remove build"}}
    e.update(kw)
    return e


def start_hook(ev, wait=None, env_extra=None):
    env = dict(ENV)
    if wait is not None:
        env["MCPGW_PERMISSION_WAIT"] = str(wait)
    env.update(env_extra or {})
    p = subprocess.Popen([sys.executable, "-I", HOOK], env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, text=True)
    p.stdin.write(json.dumps(ev))
    p.stdin.flush()
    p.stdin.close()
    p.stdin = None
    return p


def finish(p, timeout=60):
    out, err = p.communicate(timeout=timeout)
    return p.returncode, out.strip(), err


class Phone:
    def __init__(self, token):
        self.h = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}

    def call(self, method, path, body=None, timeout=40):
        c = http.client.HTTPConnection("127.0.0.1", PORT, timeout=timeout)
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=self.h)
        r = c.getresponse()
        data = json.loads(r.read() or b"{}")
        c.close()
        return data

    def pending(self, wait=0, kinds="claude-permission"):
        q = f"/v1/pending?wait={wait}" + (f"&kinds={kinds}" if kinds else "")
        return self.call("GET", q)["requests"]

    def wait_for(self, n=1, timeout=10, kinds="claude-permission"):
        end = time.time() + timeout
        while time.time() < end:
            r = [x for x in self.pending(0, kinds) if x["action"] == "claude-permission"]
            if len(r) >= n:
                return r
            time.sleep(0.1)
        return []

    def answer(self, rid, action, **kw):
        return self.call("POST", "/v1/answer", dict(id=rid, action=action, **kw))


def decision(out):
    return json.loads(out)["hookSpecificOutput"]["decision"] if out else None


def log_entries():
    path = os.path.join(HOME, "logs", "sudo.jsonl")
    if not os.path.exists(path):
        return []
    with open(path) as f:
        return [json.loads(line) for line in f if line.strip()]


class PermissionHook(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tok = B("pair", "testphone").stdout.split("token=")[-1].strip()
        cls.phone = Phone(tok)
        cls.other = Phone(B("pair", "otherphone").stdout.split("token=")[-1].strip())
        cls.old = Phone(B("pair", "oldapp").stdout.split("token=")[-1].strip())     # an app without kinds
        cls.log = open(os.path.join(TMP, "serve.log"), "w")
        cls.serve = subprocess.Popen([sys.executable, "-I", BROKER, "serve"], env=ENV, stdout=subprocess.DEVNULL,
                                     stderr=cls.log)
        sock = os.path.join(HOME, "sudo.sock")
        end = time.time() + 10
        while not os.path.exists(sock) and time.time() < end:
            time.sleep(0.1)
        time.sleep(0.3)
        assert B("features", "claude_permissions", "on").returncode == 0

    @classmethod
    def tearDownClass(cls):
        cls.serve.terminate()
        cls.serve.wait(timeout=10)
        cls.log.close()

    def tearDown(self):
        for r in self.phone.pending(0):           # nothing a failed test left may leak into the next one
            if r["action"] == "claude-permission":
                self.phone.answer(r["id"], "deny")

    # ---- the four answers: allow, deny, timeout, broker down ---------------------------------------------------
    def test_allow_on_the_phone_allows(self):
        p = start_hook(event())
        reqs = self.phone.wait_for()
        self.assertEqual(len(reqs), 1)
        r = reqs[0]
        perm = r["permission"]
        self.assertEqual(perm["tool"], "Bash")
        self.assertIn({"label": "Command", "text": "rm -rf build"}, perm["fields"])
        self.assertEqual(r["cwd"], "/tmp/scratch-folder")
        self.assertEqual(perm["session_id"], "0f3c9a1e-test-session")
        self.assertFalse(r["needs_password"])
        self.assertEqual(r["grant_minutes"], 0)
        self.assertEqual(self.phone.answer(r["id"], "approve")["ok"], True)
        rc, out, _ = finish(p)
        self.assertEqual(rc, 0)
        self.assertEqual(decision(out), {"behavior": "allow"})       # no updatedInput, no saved rule
        self.assertEqual(log_entries()[-1]["how"], "allowed")

    def test_deny_on_the_phone_denies(self):
        p = start_hook(event(inp={"command": "git push --force"}))
        r = self.phone.wait_for()[0]
        self.assertTrue(self.phone.answer(r["id"], "deny")["ok"])
        rc, out, _ = finish(p)
        self.assertEqual(rc, 0)
        d = decision(out)
        self.assertEqual(d["behavior"], "deny")
        self.assertIn("Denied on the owner's phone", d["message"])
        self.assertNotIn("interrupt", d)
        self.assertEqual(log_entries()[-1]["how"], "denied")

    def test_no_answer_in_time_gives_no_decision(self):
        t = time.time()
        p = start_hook(event(), wait=10)
        self.assertEqual(len(self.phone.wait_for()), 1)
        rc, out, err = finish(p)
        self.assertEqual((rc, out), (0, ""))
        self.assertGreaterEqual(time.time() - t, 9.5)
        self.assertIn("expired", err)
        self.assertEqual(self.phone.wait_for(timeout=0.5), [])     # gone from the phone
        self.assertEqual(log_entries()[-1]["how"], "expired")

    def test_a_late_answer_is_refused(self):
        p = start_hook(event(), wait=10)
        rid = self.phone.wait_for()[0]["id"]
        finish(p)
        self.assertEqual(self.phone.answer(rid, "approve"), {"ok": False, "error": "expired"})

    def test_broker_down_gives_no_decision_at_once(self):
        t = time.time()
        p = start_hook(event(), env_extra={"MCPGW_HOME": os.path.join(TMP, "nobroker")})
        rc, out, err = finish(p)
        self.assertEqual((rc, out), (0, ""))
        self.assertLess(time.time() - t, 5)
        self.assertIn("no answer from the broker", err)

    def test_phone_never_polls_gives_no_decision(self):
        # the phone is off or off the tailnet: nobody asks /v1/pending; the hook still ends with no decision
        p = start_hook(event(), wait=10)
        rc, out, _ = finish(p)
        self.assertEqual((rc, out), (0, ""))

    # ---- two at once, two phones -------------------------------------------------------------------------------
    def test_two_prompts_at_once_get_their_own_answers(self):
        a = start_hook(event(inp={"command": "echo first"}))
        b = start_hook(event(inp={"command": "echo second"}, session_id="second-session"))
        reqs = self.phone.wait_for(2)
        self.assertEqual(len(reqs), 2)
        by = {x["permission"]["fields"][0]["text"]: x["id"] for x in reqs}
        self.phone.answer(by["echo second"], "deny")
        self.phone.answer(by["echo first"], "approve")
        self.assertEqual(decision(finish(a)[1])["behavior"], "allow")
        self.assertEqual(decision(finish(b)[1])["behavior"], "deny")

    def test_first_phone_wins(self):
        p = start_hook(event())
        rid = self.phone.wait_for()[0]["id"]
        self.assertTrue(self.other.answer(rid, "deny")["ok"])
        self.assertEqual(self.phone.answer(rid, "approve"), {"ok": False, "error": "expired"})
        self.assertEqual(decision(finish(p)[1])["behavior"], "deny")

    def test_too_many_at_once_are_refused_not_allowed(self):
        hooks = [start_hook(event(inp={"command": f"echo {i}"}), wait=30) for i in range(6)]
        self.assertEqual(len(self.phone.wait_for(6)), 6)
        rc, out, err = finish(start_hook(event(inp={"command": "echo seventh"})))
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("busy", err)
        for r in self.phone.pending(0):
            self.phone.answer(r["id"], "deny")
        for h in hooks:
            finish(h)

    # ---- the hook goes away: the owner answered on the laptop ----------------------------------------------------
    def test_hook_killed_takes_it_off_the_phone(self):
        p = start_hook(event())
        self.assertEqual(len(self.phone.wait_for()), 1)
        p.kill()
        p.communicate()
        end = time.time() + 3
        while self.phone.wait_for(timeout=0.1) and time.time() < end:
            time.sleep(0.1)
        self.assertEqual(self.phone.wait_for(timeout=0.1), [])
        time.sleep(0.5)
        self.assertEqual(log_entries()[-1]["how"], "withdrawn")

    def test_switch_off_at_the_laptop_withdraws_waiting_prompts(self):
        p = start_hook(event())
        self.assertEqual(len(self.phone.wait_for()), 1)
        B("features", "claude_permissions", "off")
        try:
            rc, out, err = finish(p)
            self.assertEqual((rc, out), (0, ""))
            self.assertIn("withdrawn", err)
            rc, out, err = finish(start_hook(event()))
            self.assertEqual(out, "")
            self.assertIn("off", err)
        finally:
            B("features", "claude_permissions", "on")

    # ---- answered on the laptop: the events after the prompt take it off the phone --------------------------------
    def settle_event(self, name, session, **kw):
        p = subprocess.Popen([sys.executable, "-I", HOOK], env=ENV, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True)
        out, _ = p.communicate(json.dumps(dict(hook_event_name=name, session_id=session, **kw)), timeout=10)
        self.assertEqual((p.returncode, out.strip()), (0, ""))

    def test_post_tool_use_settles_only_that_call(self):
        a = start_hook(event(inp={"command": "echo a"}))
        b = start_hook(event(inp={"command": "echo b"}))
        c = start_hook(event(inp={"command": "echo a"}, session_id="another-session"))
        self.assertEqual(len(self.phone.wait_for(3)), 3)
        self.settle_event("PostToolUse", "0f3c9a1e-test-session", tool_name="Bash", tool_input={"command": "echo a"},
                          tool_response={})
        rc, out, err = finish(a)
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("settled", err)
        left = sorted(r["permission"]["fields"][0]["text"] + "@" + r["permission"]["session_id"]
                      for r in self.phone.wait_for(2))
        self.assertEqual(left, ["echo a@another-session", "echo b@0f3c9a1e-test-session"])
        self.settle_event("Stop", "0f3c9a1e-test-session")
        self.assertEqual(finish(b)[1], "")
        self.assertEqual(len(self.phone.wait_for(1)), 1)            # the other session's prompt stays
        self.settle_event("SessionEnd", "another-session")
        self.assertEqual(finish(c)[1], "")
        self.assertEqual(self.phone.wait_for(timeout=0.5), [])
        self.assertEqual(log_entries()[-1]["how"], "settled")

    def test_interrupt_and_new_prompt_settle_the_session(self):
        for name in ("Interrupt", "UserPromptSubmit", "PostToolUseFailure", "StopFailure"):
            p = start_hook(event())
            self.assertEqual(len(self.phone.wait_for()), 1)
            extra = {"tool_name": "Bash", "tool_input": event()["tool_input"]} if name == "PostToolUseFailure" else {}
            self.settle_event(name, "0f3c9a1e-test-session", **extra)
            self.assertEqual(finish(p)[1], "", name)
            self.assertEqual(self.phone.wait_for(timeout=0.3), [], name)

    def test_settle_without_a_broker_is_quiet(self):
        p = subprocess.Popen([sys.executable, "-I", HOOK], env=dict(ENV, MCPGW_HOME=os.path.join(TMP, "nobroker")),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        out, err = p.communicate(json.dumps({"hook_event_name": "Stop", "session_id": "x"}), timeout=10)
        self.assertEqual((p.returncode, out, err), (0, "", ""))

    # ---- never auto-allowed ----------------------------------------------------------------------------------------
    def test_bypass_and_a_held_password_do_not_allow(self):
        arm = self.phone.call("POST", "/v1/bypass", {"action": "arm"})
        self.assertIn("confirm_after", arm)
        time.sleep(max(0, arm["confirm_after"] - time.time()) + 0.2)
        on = self.phone.call("POST", "/v1/bypass", {"action": "confirm", "password": "testpw"})
        self.assertTrue(on.get("ok"), on)
        try:
            info = self.phone.call("GET", "/v1/info")
            self.assertTrue(info["bypass"]["on"] and info["cache"]["cached"])
            p = start_hook(event(), wait=10)
            reqs = self.phone.wait_for()
            self.assertEqual(len(reqs), 1)                 # still asked
            self.assertFalse(reqs[0]["needs_password"])    # so no app answers it with its bypass copy
            rc, out, _ = finish(p)
            self.assertEqual(out, "")                      # nobody tapped: no decision
        finally:
            self.phone.call("POST", "/v1/bypass", {"action": "off"})

    def test_a_password_sent_with_allow_is_neither_checked_nor_kept(self):
        self.phone.call("POST", "/v1/forget", {})
        p = start_hook(event())
        rid = self.phone.wait_for()[0]["id"]
        self.assertTrue(self.phone.answer(rid, "approve", password="not-the-password")["ok"])
        self.assertEqual(decision(finish(p)[1])["behavior"], "allow")
        info = self.phone.call("GET", "/v1/info")
        self.assertFalse(info["cache"]["cached"])
        with open(os.path.join(TMP, "serve.log")) as f:
            self.assertNotIn("not-the-password", f.read())
        self.assertNotIn("not-the-password", json.dumps(log_entries()))

    # ---- what the phone sees -------------------------------------------------------------------------------------
    def test_an_older_app_never_sees_it(self):
        p = start_hook(event())
        self.assertEqual(len(self.phone.wait_for()), 1)
        t = time.time()
        self.assertEqual(self.old.pending(wait=2, kinds=None), [])
        self.assertGreaterEqual(time.time() - t, 1.5)      # its long poll still waits (no busy loop)
        self.phone.answer(self.phone.wait_for()[0]["id"], "deny")
        finish(p)

    def test_hidden_characters_are_shown(self):
        p = start_hook(event(inp={"command": "echo safe \u202e; rm -rf ~ #"}))
        r = self.phone.wait_for()[0]
        self.assertIn("\\u202e", r["permission"]["fields"][0]["text"])
        self.assertNotIn("\u202e", json.dumps(r, ensure_ascii=False))
        self.phone.answer(r["id"], "deny")
        finish(p)

    def test_every_input_field_is_shown(self):
        inp = {"file_path": "/tmp/scratch-folder/a.txt", "old_string": "x", "new_string": "y", "extra_flag": True}
        p = start_hook(event(tool="Edit", inp=inp))
        r = self.phone.wait_for()[0]
        f = {x["label"]: x["text"] for x in r["permission"]["fields"]}
        self.assertEqual(f, {"File": "/tmp/scratch-folder/a.txt", "Replace": "x", "With": "y", "extra_flag": "true"})
        self.assertEqual(r["permission"]["summary"], "Edit: /tmp/scratch-folder/a.txt")
        self.phone.answer(r["id"], "deny")
        finish(p)

    def test_mcp_tool_input_shown_as_json(self):
        p = start_hook(event(tool="mcp__github__create_issue", inp={"title": "t", "labels": ["a", "b"]}))
        r = self.phone.wait_for()[0]
        f = {x["label"]: x["text"] for x in r["permission"]["fields"]}
        self.assertEqual(json.loads(f["labels"]), ["a", "b"])
        self.phone.answer(r["id"], "deny")
        finish(p)

    def test_too_long_to_show_is_never_sent(self):
        rc, out, err = finish(start_hook(event(tool="Write", inp={"file_path": "/tmp/x", "content": "a" * 25000})))
        self.assertEqual((rc, out), (0, ""))
        self.assertIn("too_long", err)
        self.assertEqual(self.phone.wait_for(timeout=0.5), [])

    def test_a_sudo_command_cannot_dress_up_as_a_permission_prompt(self):
        r = B("run", "--", "[Claude Code] Bash: ls")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("blocked", r.stdout + r.stderr)

    # ---- the hook's input edge cases -------------------------------------------------------------------------------
    def test_other_events_and_junk_give_nothing(self):
        for raw in ("", "not json", "[]", json.dumps({"hook_event_name": "PreToolUse", "tool_name": "Bash",
                                                      "tool_input": {"command": "ls"}}),
                    json.dumps({"hook_event_name": "PermissionRequest", "tool_name": "Bash", "tool_input": "ls"})):
            p = subprocess.Popen([sys.executable, "-I", HOOK], env=ENV, stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            out, _ = p.communicate(raw, timeout=10)
            self.assertEqual((p.returncode, out.strip()), (0, ""), raw)
        self.assertEqual(self.phone.wait_for(timeout=0.5), [])


class HookAgainstOtherBrokers(unittest.TestCase):
    """The hook's side alone, against fake sockets: an older broker, a broker that hangs up, garbage."""

    def serve_once(self, reply):
        path = os.path.join(tempfile.mkdtemp(dir=TMP), "sudo.sock")
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(path)
        srv.listen(1)

        def run():
            c, _ = srv.accept()
            c.recv(1_000_000)
            if reply is not None:
                c.sendall(reply)
            c.close()
            srv.close()
        threading.Thread(target=run, daemon=True).start()
        return os.path.dirname(path)

    def run_hook(self, home):
        return finish(start_hook(event(), env_extra={"MCPGW_HOME": home}))

    def test_older_broker_bad_request(self):
        self.assertEqual(self.run_hook(self.serve_once(b'{"error": "bad_request"}\n'))[:2], (0, ""))

    def test_broker_hangs_up(self):
        self.assertEqual(self.run_hook(self.serve_once(None))[:2], (0, ""))

    def test_garbage_and_odd_decisions(self):
        for reply in (b"garbage\n", b'{"decision": "ALLOW"}\n', b'{"decision": true}\n', b'["allow"]\n',
                      b'{"decision": "ask"}\n'):
            self.assertEqual(self.run_hook(self.serve_once(reply))[:2], (0, ""), reply)

    def test_only_a_real_allow_allows(self):
        rc, out, _ = self.run_hook(self.serve_once(b'{"decision": "allow"}\n'))
        self.assertEqual(decision(out), {"behavior": "allow"})


class GatewayChatsCannotAsk(unittest.TestCase):
    """In-process: a request that comes from the gateway's sudo_mcp.py (a chat through the hub) is refused."""

    def test_refused_from_the_gateway_tool(self):
        os.environ.update(MCPGW_HOME=os.path.join(TMP, "inproc"), MCPGW_SUDO_TEST_OWNER_OK="1")
        os.makedirs(os.environ["MCPGW_HOME"], exist_ok=True)
        spec = importlib.util.spec_from_file_location("sb_perm", BROKER)
        sb = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sb)
        sb.BROKER = sb.Broker()
        sb.save_conf(dict(sb.load_conf(), features={"claude_permissions": True}))
        path = os.path.join(os.environ["MCPGW_HOME"], "t.sock")
        srv = sb.LocalServer(path, sb.LocalHandler)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            def ask():
                s = socket.socket(socket.AF_UNIX)
                s.connect(path)
                s.sendall((json.dumps({"action": "claude-permission",
                                       "permission": {"tool": "Bash", "input": {"command": "ls"}, "wait": 10}})
                           + "\n").encode())
                s.settimeout(2)
                try:
                    return json.loads(s.makefile().readline())
                except (socket.timeout, ValueError):
                    return "waiting"
                finally:
                    s.close()
            sb._gateway_tool = lambda pid: True
            self.assertEqual(ask()["decision"], None)
            self.assertFalse(sb.BROKER.pending)
            sb._gateway_tool = lambda pid: False
            self.assertEqual(ask(), "waiting")              # a local program's ask waits for the phone
        finally:
            srv.shutdown()
            srv.server_close()


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        remove_sandbox(TMP)
