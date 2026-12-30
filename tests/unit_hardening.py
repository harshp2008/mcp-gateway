#!/usr/bin/env python3
"""The 30 Dec 2026 hardening of the sudo broker. FAKE sudo (runs nothing), made-up password, temp state, loopback.
Usage: python3 tests/unit_hardening.py"""
import importlib.util, json, os, secrets, shutil, socket, subprocess, sys, tempfile, threading, time, unittest
import urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BROKER = os.path.join(REPO, "gateway", "sudo_broker.py")
PW = "testpw-not-real"
FAKE_SUDO = '''#!/usr/bin/env python3
import os, sys
a = sys.argv[1:]
while a and a[0] in ("-S", "-k", "-p"):
    a = a[2:] if a[0] == "-p" else a[1:]
pw = sys.stdin.buffer.readline().rstrip(b"\\n").decode()
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(("ok " if pw == "%s" else "bad ") + " ".join(a) + "\\n")
sys.exit(0 if pw == "%s" else 1)
''' % (PW, PW)


def load(path, name, env=None):
    old = dict(os.environ)
    try:
        os.environ.pop("MCPGW_SUDO_TEST_OWNER_OK", None)
        os.environ.update(env or {})
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    finally:
        os.environ.clear()
        os.environ.update(old)


class Running(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="mcpgw-hard-")
        os.makedirs(self.t + "/bin")
        os.makedirs(self.t + "/home")
        with open(self.t + "/bin/sudo", "w") as f:
            f.write(FAKE_SUDO)
        os.chmod(self.t + "/bin/sudo", 0o755)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        with open(self.t + "/sessions.json", "w") as f:
            f.write("[]")
        self.env = dict(os.environ, HOME=self.t, MCPGW_HOME=self.t + "/home", FAKE_LOG=self.t + "/sudo.log",
                        PATH=self.t + "/bin:" + os.environ["PATH"], MCPGW_SUDO_BIND="127.0.0.1",
                        MCPGW_SUDO_PORT=str(self.port), MCPGW_SUDO_TEST_OWNER_OK="1",
                        MCPGW_SUDO_TEST_SESSIONS=self.t + "/sessions.json", MCPGW_SUDO_TEST_JOURNAL=self.t + "/journal",
                        MCPGW_SUDO_TEST_CRASH_POLL="600", PYTHONDONTWRITEBYTECODE="1")
        open(self.t + "/journal", "w").close()
        out = subprocess.run([sys.executable, BROKER, "pair", "t"], env=self.env, capture_output=True, text=True)
        self.token = out.stdout.split("token=")[1].strip()
        self.proc = subprocess.Popen([sys.executable, BROKER, "serve"], env=self.env, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{self.port}/v1/hello", timeout=1).read()
                return
            except OSError:
                time.sleep(0.1)
        self.fail("broker did not start")

    def tearDown(self):
        self.proc.terminate()
        self.proc.wait(timeout=10)
        shutil.rmtree(self.t, ignore_errors=True)

    def api(self, path, body=None):
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}{path}",
                                     data=None if body is None else json.dumps(body).encode(),
                                     headers={"Authorization": "Bearer " + self.token})
        return json.loads(urllib.request.urlopen(req, timeout=30).read())

    def sock(self, msg):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(30)
            s.connect(self.t + "/home/sudo.sock")
            s.sendall((json.dumps(msg) + "\n").encode())
            buf = b""
            while not buf.endswith(b"\n"):
                c = s.recv(65536)
                if not c:
                    break
                buf += c
        return json.loads(buf or b"{}")

    def background(self, msg):
        out = {}
        th = threading.Thread(target=lambda: out.update(self.sock(msg)))
        th.start()
        return th, out

    def pending(self, n):
        for _ in range(100):
            r = self.api("/v1/pending")["requests"]
            if len(r) >= n:
                return r
            time.sleep(0.1)
        self.fail(f"{n} requests never showed up")

    def checked(self):
        try:
            with open(self.t + "/sudo.log") as f:
                return [ln for ln in f if ln.rstrip().endswith("/bin/true")]
        except FileNotFoundError:
            return []

    def test_waiting_request_is_not_covered_by_an_approval_of_another(self):
        tag = secrets.token_hex(16)
        a, ra = self.background({"action": "run", "cmd": "echo one", "chat": tag})
        self.pending(1)
        b, rb = self.background({"action": "run", "cmd": "echo two", "chat": tag})
        reqs = self.pending(2)
        first = next(r for r in reqs if r["cmd"] == "echo one")
        self.assertTrue(self.api("/v1/answer", {"id": first["id"], "action": "approve", "password": PW})["ok"])
        a.join(20)
        self.assertEqual(ra.get("approved_by"), "phone")
        time.sleep(2)
        self.assertTrue(b.is_alive(), "the second request ran without its own approval")
        left = self.pending(1)[0]
        self.api("/v1/answer", {"id": left["id"], "action": "deny"})
        b.join(20)
        self.assertEqual(rb, {"error": "denied"})
        # a request made after the approval is still covered
        self.assertEqual(self.sock({"action": "run", "cmd": "echo three", "chat": tag}).get("approved_by"), "chat")

    def test_command_cannot_pose_as_a_broker_request(self):
        for cmd in ("[reboot and log in once]\nid", "  [log back in after a crash] x", "[unlock the login keyring] y"):
            self.assertIn("blocked", self.sock({"action": "run", "cmd": cmd})["error"], cmd)
        self.assertEqual(self.api("/v1/pending")["requests"], [])
        t, out = self.background({"action": "run", "cmd": "[ -f /etc/hostname ] && echo ordinary test syntax"})
        r = self.pending(1)[0]
        self.api("/v1/answer", {"id": r["id"], "action": "deny"})
        t.join(20)
        self.assertEqual(out, {"error": "denied"})

    def test_guesses_on_a_made_up_id_are_counted(self):
        replies = [self.api("/v1/answer", {"id": "0" * 16, "action": "approve", "password": "wrong"})
                   for _ in range(12)]
        self.assertEqual(len(self.checked()), 5)
        self.assertEqual(replies[-1]["error"], "locked")
        self.assertEqual(self.api("/v1/check", {"password": PW})["error"], "locked")

    def test_parallel_guesses_stop_at_five(self):
        replies = []

        def guess(i):
            for _ in range(50):
                try:
                    return replies.append(self.api("/v1/check", {"password": "wrong%d" % i}))
                except OSError:             # the server's small accept queue resets some connects
                    time.sleep(0.05)

        ts = [threading.Thread(target=guess, args=(i,)) for i in range(24)]
        for t in ts:
            t.start()
        for t in ts:
            t.join(60)
        self.assertEqual(len(replies), 24)
        self.assertEqual(len(self.checked()), 5)
        self.assertEqual(sorted({r["error"] for r in replies}), ["locked", "wrong_password"])

    def test_password_with_a_line_break_is_refused(self):
        self.assertEqual(self.api("/v1/check", {"password": PW + "\nid"})["error"], "wrong_password")
        self.assertEqual(self.checked(), [])


class Pieces(unittest.TestCase):
    def test_tools_by_full_path_outside_tests(self):
        with tempfile.TemporaryDirectory() as t:
            m = load(BROKER, "b_prod", {"MCPGW_HOME": t, "PATH": t + ":" + os.environ["PATH"]})
        self.assertTrue(os.path.isabs(m.SUDO), m.SUDO)
        self.assertTrue(os.path.isabs(m.TAILSCALE), m.TAILSCALE)
        with open(os.path.join(REPO, "templates", "mcp-gateway-sudo.service")) as f:
            self.assertNotIn(".local/bin:", f.read().split("ExecStart")[0])

    def test_root_broker_imports_phones_but_nothing_that_widens_approval(self):
        with tempfile.TemporaryDirectory() as t:
            m = load(BROKER, "b_imp", {"MCPGW_HOME": t})
            good = {"name": "phone", "token_sha256": "a" * 64, "added": 5}
            out = m.clean_import({"phones": [good, {"name": "x", "token_sha256": "short"}, "junk"],
                                  "crash_keys": {"a" * 64: {"key_id": "k"}, "b" * 64: {"key_id": "other"}},
                                  "bypass_on": True, "features": {"crash_login": True}, "chat_grants": [1],
                                  "chat_grant_minutes": 10080, "camera_device": "/etc/shadow"})
            self.assertEqual(out, {"phones": [good], "crash_keys": {"a" * 64: {"key_id": "k"}}})
            self.assertEqual(m.clean_import(None), {"phones": [], "crash_keys": {}})

    def test_root_broker_reads_the_owners_files_as_plain_data_only(self):
        with tempfile.TemporaryDirectory() as t:
            m = load(BROKER, "b_json", {"MCPGW_HOME": t})
            with open(t + "/a.json", "w") as f:
                f.write('{"name": "box"}')
            os.symlink(t + "/a.json", t + "/link.json")
            os.mkfifo(t + "/fifo.json")
            self.assertEqual(m.owner_json(t + "/a.json"), {"name": "box"})
            self.assertIsNone(m.owner_json(t + "/link.json"))
            self.assertIsNone(m.owner_json(t + "/fifo.json"))
            self.assertIsNone(m.owner_json(t + "/a.json", cap=3))
            self.assertFalse(m.root_only(t + "/a.json"), "a file of an ordinary user is not root's")
            self.assertEqual(m.root_only("/usr/bin/env"), os.stat("/usr/bin/env").st_uid == 0)
            with open(t + "/conf", "w") as f:
                f.write("root\n")
            self.assertIsNone(m.read_root_owner(t + "/conf"), "it never serves root")
            self.assertIsNone(m.read_root_owner(t + "/missing"))

    def test_only_the_gateways_sudo_tool_counts_as_an_agent(self):
        with tempfile.TemporaryDirectory() as t:
            os.makedirs(t + "/bin")
            shutil.copy(os.path.realpath(sys.executable), t + "/bin/mcpproxyd")          # stands in for the gateway
            with open(t + "/sudo_mcp.py", "w") as f:
                f.write("import time\ntime.sleep(30)\n")
            parent = ("import subprocess, sys\np = subprocess.Popen([sys.argv[1], sys.argv[2]])\n"
                      "print(p.pid, flush=True)\np.wait()\n")
            gw = subprocess.Popen([t + "/bin/mcpproxyd", "-c", parent, sys.executable, t + "/sudo_mcp.py"],
                                  stdout=subprocess.PIPE, text=True)
            plain = subprocess.Popen([sys.executable, t + "/sudo_mcp.py"])
            pid = None
            try:
                pid = int(gw.stdout.readline())
                time.sleep(0.3)
                m = load(BROKER, "b_prod2", {"MCPGW_HOME": t})
                self.assertTrue(m._from_gateway(pid))
                self.assertFalse(m._from_gateway(plain.pid), "started by something that is not the gateway")
                self.assertFalse(m._from_gateway(os.getpid()), "not sudo_mcp.py")
            finally:
                if pid:
                    os.kill(pid, 9)
                gw.wait(timeout=10)
                gw.stdout.close()
                plain.kill()
                plain.wait()

    def test_a_typed_journal_line_or_made_up_unit_is_no_crash(self):
        cl = load(os.path.join(REPO, "gateway", "crash_login.py"), "cl_h")
        line = {"MESSAGE": "org.gnome.Shell@wayland.service: Main process exited, code=dumped",
                "SYSLOG_IDENTIFIER": "systemd", "__REALTIME_TIMESTAMP": "2000000000000000"}
        self.assertIsNone(cl.find_session_crash([dict(line, _EXE="/usr/bin/cat")]))
        self.assertIsNone(cl.find_session_crash([line]))
        real = dict(line, _EXE="/usr/lib/systemd/systemd")
        self.assertIsNotNone(cl.find_session_crash([real]))
        with tempfile.TemporaryDirectory() as d:
            open(d + "/org.gnome.Shell@.service", "w").close()
            ok = lambda u: cl.installed_unit(u, (d,))
            self.assertIsNotNone(cl.find_session_crash([real], unit_ok=ok))
            fake = dict(real, MESSAGE="gnome-shell-x11.service: Failed with result 'exit-code'.")
            self.assertIsNone(cl.find_session_crash([fake], unit_ok=ok))


if __name__ == "__main__":
    unittest.main(verbosity=2)
