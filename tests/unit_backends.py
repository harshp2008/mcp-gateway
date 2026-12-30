#!/usr/bin/env python3
"""Unit tests (stdlib only) for the backend settings added after 0.1.2: `cwd`, `probe`, the gortex preset,
`backend restart` (against a stand-in gateway) and the installer's gortex question. Also: settings without the new
fields render exactly as 0.1.2 rendered them. Every CLI call runs with HOME and MCPGW_HOME in a throwaway folder.
Never touches the live gateway.

  python3 -I tests/unit_backends.py
"""
import atexit, http.server, json, os, pty, re, select, shutil, subprocess, sys, threading, time, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")
V012 = "458996c"                     # the commit 0.1.2 was released from
SANDBOX = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()


def cleanup():
    if subprocess.run(["findmnt", SANDBOX], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(SANDBOX, ignore_errors=True)


atexit.register(cleanup)


def read(path):
    with open(path) as f:
        return f.read()


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)
    return path


class Home:
    """A throwaway HOME with a gateway home in it, and a fake `gortex` on PATH."""
    n = 0

    def __init__(self, settings=None, port=18899):
        Home.n += 1
        self.root = os.path.join(SANDBOX, f"home{Home.n}")
        self.gw = os.path.join(self.root, ".mcp-gateway")
        self.bin = os.path.join(self.root, "fakebin")
        os.makedirs(self.gw)
        os.makedirs(self.bin)
        self.gortex = write(os.path.join(self.bin, "gortex"), "#!/bin/sh\nexit 0\n", 0o755)
        self.env = {"HOME": self.root, "MCPGW_HOME": self.gw, "MCPGW_PORT": str(port),
                    "PATH": self.bin + ":/usr/bin:/bin", "LANG": "C.UTF-8", "MCPGW_NO_NOTIFY": "1"}
        if settings is not None:
            self.settings(settings)

    def settings(self, new=None):
        p = os.path.join(self.gw, "settings.json")
        if new is not None:
            write(p, json.dumps(new))
        return json.loads(read(p))

    def cli(self, *args, cli=CLI, env=None):
        return subprocess.run([sys.executable, "-I", cli, *args], env=dict(self.env, **(env or {})),
                              capture_output=True, text=True, timeout=60)

    def rendered(self):
        return read(os.path.join(self.gw, "config.yaml"))


def backend_block(config, name):
    m = re.search(rf"^  {name}:\n((?:    .*\n)+)", config, re.M)
    return m.group(1) if m else ""


def settings(backends):
    return {"name": "t", "public_url": "", "role": "standalone", "backends": backends, "clients": [], "devices": {}}


class Render(unittest.TestCase):
    def test_cwd_and_probe(self):
        h = Home()
        os.makedirs(os.path.join(h.root, "My Projects é"))
        h.settings(settings({"g": {"command": ["gortex", "mcp"], "cwd": "~/My Projects é",
                                   "probe": {"tool": "graph_stats", "arguments": {"repo": "a b"}, "interval": "30s"}}}))
        r = h.cli("render")
        self.assertEqual(r.returncode, 0, r.stderr)
        block = backend_block(h.rendered(), "g")
        self.assertIn(f'cwd: "{h.root}/My Projects é"', block)
        probe = json.loads(re.search(r"probe: (.*)", block).group(1))
        self.assertEqual(probe, {"tool": "graph_stats", "arguments": {"repo": "a b"}, "interval": "30s"})

    def test_missing_cwd_is_kept_and_said(self):
        h = Home(settings({"g": {"command": ["x"], "cwd": "/no/such/folder"}}))
        r = h.cli("render")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('cwd: "/no/such/folder"', backend_block(h.rendered(), "g"))
        self.assertIn('backend g: cwd "/no/such/folder" does not exist', r.stderr)

    def test_bad_values_never_stop_render(self):
        for bad in ("graph_stats", {}, {"tool": ""}, {"tool": 3}, {"tool": "t", "arguments": []},
                    {"tool": "t", "interval": 5}):
            h = Home(settings({"g": {"command": ["x"], "probe": bad, "cwd": 7}}))
            r = h.cli("render")
            self.assertEqual(r.returncode, 0, f"{bad}: {r.stderr}")
            self.assertNotIn("probe", backend_block(h.rendered(), "g"), bad)
            self.assertNotIn("cwd", backend_block(h.rendered(), "g"), bad)
            self.assertIn('ignoring "probe"', r.stderr, bad)
            self.assertIn('ignoring "cwd"', r.stderr, bad)


class Compatibility(unittest.TestCase):
    """A 0.1.2 settings.json loads and behaves the same: the same config.yaml and env, byte for byte."""
    SETTINGS = {
        "name": "box", "public_url": "https://box.example.ts.net", "role": "hub", "tailnet_url": "https://box.ts.net:8766",
        "clients": ["claude-desktop"], "notify": False, "backend_timeout": "12s", "device_down_after": 4,
        "backends": {
            "terminal": {"command": ["open-terminal", "mcp", "--cwd", "/home/x"]},
            "gortex": {"command": ["/bin/sh", "-c", 'cd "GITHUB PROJECTS" && gortex mcp --proxy'], "hint": "h"},
            "figcraft": {"command": ["figcraft-cli", "mcp"], "optional": True, "precheck": ["pgrep", "-x", "figcraft"],
                         "env": {"KEY": "literal", "REF": "${KEY_FROM_ENV}"}},
        },
        "devices": {"laptop": {"url": "https://l.ts.net:8766/mcp", "health_url": "https://l.ts.net:8766/healthz",
                               "label": "LAPTOP", "token_var": "DEVICE_TOKEN_LAPTOP"}},
    }
    ENV = "".join(f"{k}=fixed-{i}\n" for i, k in enumerate(
        ["MCPPROXY_TOKEN", "MCPPROXY_APPROVAL_TOKEN", "OPEN_TERMINAL_API_KEY", "CLIENT_TOKEN_CLAUDE_DESKTOP",
         "DEVICE_TOKEN_LAPTOP"]))

    def test_same_output_as_0_1_2(self):
        old = subprocess.run(["git", "-C", REPO, "show", f"{V012}:bin/mcp-gateway"], capture_output=True, text=True)
        if old.returncode != 0:
            self.skipTest("needs the git history of this repository")
        old_cli = write(os.path.join(SANDBOX, "old", "mcp-gateway"), old.stdout)
        h = Home(self.SETTINGS)
        envf = write(os.path.join(h.gw, "gateway.env"), self.ENV)
        out = []
        for cli in (old_cli, CLI):
            write(envf, self.ENV)
            r = h.cli("render", cli=cli)
            self.assertEqual(r.returncode, 0, r.stderr)
            out.append((h.rendered(), read(envf), h.settings()))
        # The one intended difference: 0.1.4 changed the default multidevice.scope_idle_hours from 12 to 336.
        self.assertIn("  scope_idle: 720m\n", out[0][0])
        self.assertIn("  scope_idle: 20160m\n", out[1][0])
        out[0] = (out[0][0].replace("  scope_idle: 720m\n", "  scope_idle: 20160m\n"),) + out[0][1:]
        self.assertEqual(out[0], out[1])
        self.assertNotIn("cwd:", out[1][0])
        self.assertNotIn("probe", out[1][0])


class Gortex(unittest.TestCase):
    def test_needs_a_folder(self):
        h = Home(settings({}))
        r = h.cli("backend", "add", "gortex")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("--cwd", r.stderr)
        r = h.cli("backend", "add", "gortex", "--cwd", os.path.join(h.root, "nope"))
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("does not exist", r.stderr)
        self.assertEqual(h.settings()["backends"], {})

    def test_preset(self):
        h = Home(settings({}))
        work = os.path.join(h.root, "work")
        os.makedirs(work)
        r = h.cli("backend", "add", "gortex", "--cwd", "~/work")
        self.assertEqual(r.returncode, 0, r.stderr)
        g = h.settings()["backends"]["gortex"]
        self.assertEqual(g["cwd"], work)
        self.assertEqual(g["command"], [h.gortex, "mcp", "--proxy", "--tools",
                                        "core,-batch_edit,-edit_file,-edit_symbol,-write_file,-save_note,-store_memory"])
        self.assertEqual(g["probe"], {"tool": "graph_stats", "arguments": {}})
        self.assertNotIn("exec", " ".join(g["command"]))
        listed = h.cli("backend", "list").stdout
        self.assertIn(f"(in {work})", listed)
        self.assertIn("(probe: graph_stats)", listed)
        self.assertIn(f'cwd: "{work}"', backend_block(h.rendered(), "gortex"))

    def test_never_added_by_itself(self):
        h = Home()
        for args in (["render"], ["backend", "add", "terminal"], ["backend", "list"]):
            h.cli(*args)
        self.assertNotIn("gortex", h.settings()["backends"])
        src = read(os.path.join(REPO, "gateway", "mcpgw_commands", "desktop.py"))
        preset_of = src[src.index("def preset_of"):src.index("def is_gateway_entry")]
        self.assertNotIn("gortex", preset_of)     # `desktop` import never turns a Desktop entry into the preset


class Stand(http.server.BaseHTTPRequestHandler):
    reply = (200, b"{}")
    seen = []

    def do_POST(self):
        Stand.seen.append((self.path, self.headers.get("Authorization")))
        code, body = Stand.reply
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Restart(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stand)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.port = cls.server.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def run_restart(self, code, body, name="a"):
        Stand.seen.clear()
        Stand.reply = (code, body if isinstance(body, bytes) else json.dumps(body).encode())
        h = Home(settings({"a": {"command": ["cat"]}}), port=self.port)
        # A proxy in the environment must not get the request (or the token).
        r = h.cli("backend", "restart", name, env={"http_proxy": "http://127.0.0.1:9", "HTTP_PROXY": "http://127.0.0.1:9"})
        return h, r

    def test_up(self):
        h, r = self.run_restart(200, {"ok": True, "config_changed": True, "sessions_restarted": 2,
                                      "pending_full_restart": ["b", "c"]})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("restarted with its new settings: up  (2 open chat session(s)", r.stdout)
        self.assertIn("waiting for a full restart (mcp-gateway restart): b, c", r.stdout)
        token = re.search(r"MCPPROXY_APPROVAL_TOKEN=(\S+)", read(os.path.join(h.gw, "gateway.env"))).group(1)
        self.assertEqual(Stand.seen, [("/admin/backends/a/restart", "Bearer " + token)])

    def test_down(self):
        _, r = self.run_restart(200, {"ok": False, "reason": "health probe x failed: no repo", "stderr": ["last words"]})
        self.assertEqual(r.returncode, 1)
        self.assertIn("is DOWN: health probe x failed: no repo", r.stdout)
        self.assertIn("last words", r.stdout)

    def test_refused(self):
        _, r = self.run_restart(422, {"error": 'backend "a": cwd "/x" does not exist; nothing was restarted'})
        self.assertNotEqual(r.returncode, 0)
        self.assertIn('cwd "/x" does not exist', r.stderr)

    def test_older_gateway(self):
        _, r = self.run_restart(404, b"404 page not found\n")
        self.assertIn("older than this command", r.stderr)
        self.assertIn("mcp-gateway restart", r.stderr)

    def test_unknown_backend_and_no_gateway(self):
        _, r = self.run_restart(200, {}, name="zz")
        self.assertIn("no backend 'zz'", r.stderr)
        self.assertEqual(Stand.seen, [])
        h = Home(settings({"a": {"command": ["cat"]}}), port=1)
        r = h.cli("backend", "restart", "a")
        self.assertIn("does not answer", r.stderr)


class Installer(unittest.TestCase):
    """install.sh's offer_gortex, run as written, on a real terminal (a pty)."""

    def run_offer(self, typed, yes=0, backends=1, gortex=True, configured=False, tty=True):
        h = Home(settings({"gortex": {"command": ["g"]}} if configured else {}))
        if not gortex:
            os.remove(h.gortex)
        src = read(os.path.join(REPO, "install.sh"))
        funcs = "".join(re.search(rf"^{f}\(\) \{{.*?^\}}\n", src, re.M | re.S).group(0) for f in ("ask", "offer_gortex"))
        log = os.path.join(h.root, "cli.log")
        fake = write(os.path.join(h.bin, "fake-cli"), f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{log}"\n', 0o755)
        script = write(os.path.join(h.root, "offer.sh"),
                       f'set -uo pipefail\nsay() {{ printf "%s\\n" "$*"; }}\nYES={yes}; BACKENDS={backends}\n'
                       f'HOME_DIR="{h.gw}"; CLI="{fake}"\n{funcs}\noffer_gortex\necho END\n')
        if not tty:
            out = subprocess.run(["setsid", "-w", "bash", script], env=h.env, capture_output=True, text=True,
                                 stdin=subprocess.DEVNULL, timeout=30).stdout
        else:
            out = self.on_pty(["bash", script], h.env, typed)
        return out, read(log) if os.path.exists(log) else "", h

    def on_pty(self, argv, env, typed):
        pid, fd = pty.fork()
        if pid == 0:
            os.execvpe(argv[0], argv, env)
        out, answers, end = b"", list(typed), time.time() + 30
        asked = 0
        while time.time() < end:
            if not select.select([fd], [], [], 0.2)[0]:
                continue
            try:
                chunk = os.read(fd, 4096)
            except OSError:
                break
            if not chunk:
                break
            out += chunk
            prompts = len(re.findall(rb"\[y/N\] |do not add\): ", out))
            while answers and prompts > asked:
                os.write(fd, answers.pop(0).encode() + b"\n")
                asked += 1
        os.waitpid(pid, 0)
        os.close(fd)
        return out.decode(errors="replace")

    def test_default_is_no(self):
        for typed in ([""], ["n"], ["maybe"]):
            out, calls, _ = self.run_offer(typed)
            self.assertIn("Add gortex as a backend? [y/N]", out)
            self.assertIn("END", out)
            self.assertEqual(calls, "", typed)

    def test_yes_and_a_folder(self):
        out, calls, h = self.run_offer(["y", "~/My Work"])
        self.assertEqual(calls, f"backend add gortex --cwd {h.root}/My Work\n", out)

    def test_yes_and_no_folder(self):
        _, calls, _ = self.run_offer(["y", ""])
        self.assertEqual(calls, "")

    def test_not_asked(self):
        for kw in ({"yes": 1}, {"backends": 0}, {"gortex": False}, {"configured": True}, {"tty": False}):
            out, calls, _ = self.run_offer([], **kw)
            self.assertNotIn("gortex", out, kw)
            self.assertIn("END", out, kw)
            self.assertEqual(calls, "", kw)

    def test_is_called_after_the_services_started(self):
        src = read(os.path.join(REPO, "install.sh"))
        self.assertRegex(src, r'BACKUP=""\s+# past this point nothing is rolled back\noffer_gortex\n')


if __name__ == "__main__":
    unittest.main(verbosity=1)
