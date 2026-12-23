#!/usr/bin/env python3
"""Unit tests (stdlib only) for the connect window's CLI side (security audit D5, 0.1.5):
`mcp-gateway connect open [--minutes N] | close | status [--json] [--hub NAME | --local]` against a stand-in
gateway, which gateway it picks (this computer, or the hub this computer answers popups for), and the setting
"oauth": {"connect_window": false} in the rendered config. Every CLI call runs with HOME and MCPGW_HOME in a
throwaway folder. Never touches the live gateway.

  python3 -I tests/unit_connect_window.py
"""
import atexit, http.server, importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, threading
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")
SANDBOX = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()


@atexit.register
def _cleanup():
    if subprocess.run(["findmnt", SANDBOX], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(SANDBOX, ignore_errors=True)


def write(path, text, mode=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    if mode:
        os.chmod(path, mode)
    return path


class FakeGateway(http.server.BaseHTTPRequestHandler):
    """Stands in for GET/POST /approvals/connect-window. Records what it got."""
    calls = []
    state = {"enabled": True, "open": False, "remaining_seconds": 0, "refused_while_closed": 0}
    code = 200

    def log_message(self, *a):
        pass

    def _answer(self, body):
        FakeGateway.calls.append((self.command, self.path, self.headers.get("Authorization"), body))
        self.send_response(FakeGateway.code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps(FakeGateway.state).encode())

    def do_GET(self):
        self._answer(None)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if body.get("action") == "open":
            FakeGateway.state = dict(FakeGateway.state, open=True, until="2026-12-23T12:10:00Z",
                                     remaining_seconds=60 * body.get("minutes", 10), opened_by="this computer (CLI)")
        elif body.get("action") == "close":
            FakeGateway.state = dict(FakeGateway.state, open=False, remaining_seconds=0, until=None)
        self._answer(body)


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeGateway)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
PORT = SERVER.server_address[1]


class Home:
    n = 0

    def __init__(self, settings):
        Home.n += 1
        self.root = os.path.join(SANDBOX, f"home{Home.n}")
        self.gw = os.path.join(self.root, ".mcp-gateway")
        os.makedirs(self.gw)
        write(os.path.join(self.gw, "settings.json"), json.dumps(settings))
        write(os.path.join(self.gw, "gateway.env"), "MCPPROXY_TOKEN=t1\nMCPPROXY_APPROVAL_TOKEN=approve-local\n", 0o600)
        self.env = {"HOME": self.root, "MCPGW_HOME": self.gw, "MCPGW_PORT": str(PORT), "PATH": "/usr/bin:/bin",
                    "LANG": "C.UTF-8", "MCPGW_NO_NOTIFY": "1", "TZ": "UTC"}

    def cli(self, *args):
        return subprocess.run([sys.executable, "-I", CLI, *args], env=self.env, capture_output=True, text=True,
                              timeout=60)

    def add_remote_hub(self, name, url, token):
        """What `approver remote add` leaves behind: the token file and the unit with MCPGW_URL."""
        rd = os.path.join(self.gw, "remote-approvers")
        write(os.path.join(rd, f"{name}.env"), f"MCPPROXY_APPROVAL_TOKEN={token}\n", 0o600)
        write(os.path.join(self.root, ".config", "systemd", "user", f"mcp-gateway-approver-{name}.service"),
              f"[Service]\nEnvironment=MCPGW_HOME={rd}\nEnvironment=MCPGW_REMOTE=1\nEnvironment=MCPGW_URL={url}\n")


def settings(**kw):
    s = {"name": "t", "public_url": "https://t.example.ts.net", "role": "standalone", "backends": {}, "clients": [],
         "devices": {}}
    s.update(kw)
    return s


def load_cli(test, home):
    """The CLI as a module, with HOME/MCPGW_HOME pointing at home until the test ends (some paths are read at
    import, some at call time: the environment must stay set while the test calls it)."""
    saved = {k: os.environ.get(k) for k in ("HOME", "MCPGW_HOME", "MCPGW_PORT")}

    def restore():
        for k, v in saved.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    test.addCleanup(restore)
    os.environ.update({"HOME": home.root, "MCPGW_HOME": home.gw, "MCPGW_PORT": str(PORT)})
    loader = importlib.machinery.SourceFileLoader(f"mcpgw_cli_{Home.n}", CLI)
    spec = importlib.util.spec_from_loader(loader.name, loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


class Commands(unittest.TestCase):
    def setUp(self):
        FakeGateway.calls.clear()
        FakeGateway.code = 200
        FakeGateway.state = {"enabled": True, "open": False, "remaining_seconds": 0, "refused_while_closed": 0}

    def test_open_status_close(self):
        h = Home(settings())
        r = h.cli("connect", "open", "--minutes", "5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Connect window OPEN", r.stdout)
        self.assertIn("5 min 0 s left", r.stdout)
        method, path, auth, body = FakeGateway.calls[-1]
        self.assertEqual((method, path, auth, body),
                         ("POST", "/approvals/connect-window", "Bearer approve-local", {"action": "open", "minutes": 5}))
        r = h.cli("connect", "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("OPEN", r.stdout)
        self.assertEqual(FakeGateway.calls[-1][0], "GET")
        r = h.cli("connect", "close")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("CLOSED", r.stdout)
        self.assertEqual(FakeGateway.calls[-1][3], {"action": "close"})

    def test_default_is_ten_minutes(self):
        h = Home(settings())
        self.assertEqual(h.cli("connect", "open").returncode, 0)
        self.assertEqual(FakeGateway.calls[-1][3], {"action": "open", "minutes": 10})

    def test_bad_minutes_send_nothing(self):
        h = Home(settings())
        for bad in (["0"], ["61"], ["x"], []):
            r = h.cli("connect", "open", "--minutes", *bad)
            self.assertNotEqual(r.returncode, 0, bad)
        self.assertEqual(FakeGateway.calls, [])

    def test_json_and_refused_count(self):
        FakeGateway.state = dict(FakeGateway.state, refused_while_closed=4, last_refused="2026-12-23T11:00:00Z")
        h = Home(settings())
        r = h.cli("connect", "status", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(json.loads(r.stdout)["refused_while_closed"], 4)
        r = h.cli("connect", "status")
        self.assertIn("refused while closed since that gateway started: 4", r.stdout)

    def test_off_and_old_gateway(self):
        h = Home(settings())
        FakeGateway.state = {"enabled": False, "reason": "off in settings"}
        r = h.cli("connect", "status")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("Connect window: off", r.stdout)
        FakeGateway.code = 409
        r = h.cli("connect", "open")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("off in settings", r.stderr)
        FakeGateway.code = 404
        r = h.cli("connect", "open")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("older than 0.1.5", r.stderr)

    def test_help_and_connect_steps(self):
        h = Home(settings())
        r = h.cli("connect", "--help")
        self.assertIn("connect open", r.stdout)
        r = h.cli("connect", "claude")
        self.assertIn("mcp-gateway connect open", r.stdout)
        h2 = Home(settings(oauth={"connect_window": False}))
        self.assertNotIn("connect open", h2.cli("connect", "claude").stdout)


class Target(unittest.TestCase):
    def test_hub_over_ssh_uses_this_computer(self):
        h = Home(settings(role="hub"))
        m = load_cli(self, h)
        label, base, tok = m._connect_window_target([])
        self.assertEqual((base, tok), (f"http://127.0.0.1:{PORT}", "approve-local"))
        self.assertIn("this computer", label)

    def test_laptop_uses_the_hub_it_answers_for(self):
        h = Home(settings(role="node", public_url=""))
        h.add_remote_hub("rk3188-box", "https://rk3188-box.example.ts.net", "approve-hub")
        m = load_cli(self, h)
        label, base, tok = m._connect_window_target([])
        self.assertEqual((label, base, tok), ("the hub rk3188-box", "https://rk3188-box.example.ts.net", "approve-hub"))
        # A node with an old public URL of its own still means the hub; --local overrides.
        h2 = Home(settings(role="node"))
        h2.add_remote_hub("box", "https://box.example.ts.net/", "approve-hub")
        m2 = load_cli(self, h2)
        self.assertEqual(m2._connect_window_target([])[1], "https://box.example.ts.net")
        self.assertEqual(m2._connect_window_target(["--local"])[2], "approve-local")

    def test_several_hubs_need_a_name(self):
        h = Home(settings(role="node", public_url=""))
        h.add_remote_hub("a", "https://a.example.ts.net", "ta")
        h.add_remote_hub("b", "https://b.example.ts.net", "tb")
        m = load_cli(self, h)
        with self.assertRaises(SystemExit):
            m._connect_window_target([])
        self.assertEqual(m._connect_window_target(["--hub", "b"])[2], "tb")
        with self.assertRaises(SystemExit):
            m._connect_window_target(["--hub", "c"])

    def test_remote_hub_without_https_or_unit_is_ignored(self):
        h = Home(settings(role="node", public_url=""))
        h.add_remote_hub("a", "http://a.example", "ta")      # not https: never used
        rd = os.path.join(h.gw, "remote-approvers")
        write(os.path.join(rd, "orphan.env"), "MCPPROXY_APPROVAL_TOKEN=x\n")   # no unit
        m = load_cli(self, h)
        self.assertEqual(m._remote_hubs(), {})
        self.assertEqual(m._connect_window_target([])[2], "approve-local")


class Render(unittest.TestCase):
    def test_setting_renders_only_when_off(self):
        on = Home(settings())
        self.assertEqual(on.cli("render").returncode, 0)
        cfg = open(os.path.join(on.gw, "config.yaml")).read()
        self.assertIn("auth_server:", cfg)
        self.assertNotIn("connect_window", cfg)          # default on: nothing written (same render as 0.1.4)
        off = Home(settings(oauth={"connect_window": False}))
        r = off.cli("render")
        self.assertEqual(r.returncode, 0, r.stderr)
        cfg = open(os.path.join(off.gw, "config.yaml")).read()
        block = cfg.split("auth_server:\n", 1)[1].split("\n\n", 1)[0]
        self.assertIn("  connect_window: false", block)
        for odd in ({"connect_window": "false"}, {"connect_window": 0}, "nope", {"connect_window": True}):
            h = Home(settings(oauth=odd))
            self.assertEqual(h.cli("render").returncode, 0)
            self.assertNotIn("connect_window", open(os.path.join(h.gw, "config.yaml")).read(), odd)


if __name__ == "__main__":
    unittest.main(verbosity=1)
