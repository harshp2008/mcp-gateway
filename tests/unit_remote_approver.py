#!/usr/bin/env python3
"""Remote approver (a headless hub approved from the owner's PC): approver.py with MCPGW_REMOTE=1 must
record "Approve & trust" on the hub (POST /approvals/<id>/trust, before the approval), never write this
computer's own trust list, never read this computer's gateway.env for the token, and fall back to "approved
once" when the hub refuses to trust. The local mode must stay exactly as before. Also: the installer's
32-bit ARM / prebuilt-gateway path and the hub-only tailnet path list.

  python3 -I tests/unit_remote_approver.py
"""
import atexit, http.server, importlib.machinery, importlib.util, json, os, shutil, subprocess, sys, tempfile
import threading, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_dirs = []


def tmpdir():
    d = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
    _dirs.append(d)
    return d


@atexit.register
def _cleanup():
    for d in _dirs:
        if subprocess.run(["findmnt", d], capture_output=True).returncode != 0:   # never rm a mount point
            shutil.rmtree(d, ignore_errors=True)


class FakeHub(http.server.BaseHTTPRequestHandler):
    """Records POSTs; /trust answers with FakeHub.trust_code."""
    posts, auth, trust_code = [], [], 204

    def log_message(self, *a):
        pass

    def do_GET(self):
        FakeHub.auth.append(self.headers.get("Authorization"))
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b"[]")

    def do_POST(self):
        FakeHub.posts.append(self.path)
        FakeHub.auth.append(self.headers.get("Authorization"))
        code = FakeHub.trust_code if self.path.endswith("/trust") else 204
        self.send_response(code)
        self.end_headers()
        if code >= 400:
            self.wfile.write(b"a shared app identity is never trusted as a whole")


ENV_KEYS = ("MCPGW_REMOTE", "MCPGW_URL", "MCPGW_HOME", "MCPPROXY_APPROVAL_TOKEN", "MCP_LABEL")
_saved_env = {k: os.environ.get(k) for k in ENV_KEYS}


def restore_env():
    for k, v in _saved_env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def load_approver(env):
    """A fresh approver module with the given environment (REMOTE is read at import, the token and label
    at call time, so the environment stays set until restore_env())."""
    for k, v in env.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    loader = importlib.machinery.SourceFileLoader("approver_ut", os.path.join(REPO, "gateway", "approver.py"))
    spec = importlib.util.spec_from_loader("approver_ut", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    m.notify = lambda *a: None      # no desktop notes from tests
    return m


class RemoteApprover(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), FakeHub)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.url = f"http://127.0.0.1:{cls.srv.server_address[1]}"

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        FakeHub.posts.clear(); FakeHub.auth.clear(); FakeHub.trust_code = 204
        self.home = tmpdir()
        # a LOCAL gateway.env with a different token: remote mode must never use it
        with open(os.path.join(self.home, "gateway.env"), "w") as f:
            f.write("MCPPROXY_APPROVAL_TOKEN=local-token\nMCP_LABEL=LAPTOP\n")

    def tearDown(self):
        restore_env()

    def remote(self, token="hub-token"):
        return load_approver({"MCPGW_REMOTE": "1", "MCPGW_URL": self.url, "MCPGW_HOME": self.home,
                              "MCPPROXY_APPROVAL_TOKEN": token, "MCP_LABEL": "RK3188-BOX (hub)"})

    def test_trust_is_recorded_on_the_hub_before_the_approval(self):
        a = self.remote()
        a.answer({"id": "abc", "tool": "oauth-consent", "user": "oauth:xyz"}, "trust")
        self.assertEqual(FakeHub.posts, ["/approvals/abc/trust", "/approvals/abc/approve"])
        self.assertEqual(set(FakeHub.auth), {"Bearer hub-token"})
        self.assertFalse(os.path.exists(os.path.join(self.home, "trusted.json")), "must not write a local trust list")

    def test_refused_trust_still_approves_once(self):
        FakeHub.trust_code = 403
        a = self.remote()
        a.answer({"id": "def", "tool": "oauth-consent", "user": "oauth:https://claude.ai/x"}, "trust")
        self.assertEqual(FakeHub.posts, ["/approvals/def/trust", "/approvals/def/approve"])
        self.assertFalse(os.path.exists(os.path.join(self.home, "trusted.json")))

    def test_once_and_deny_send_no_trust(self):
        a = self.remote()
        a.answer({"id": "g1", "rule": "session-gate|x", "user": "client:x"}, "once")
        a.answer({"id": "g2", "rule": "session-gate|x", "user": "client:x"}, "deny")
        self.assertEqual(FakeHub.posts, ["/approvals/g1/approve", "/approvals/g2/reject"])

    def test_remote_token_never_from_local_files(self):
        a = self.remote(token=None)
        self.assertIsNone(a.token())
        self.assertEqual(a.this_computer(), "RK3188-BOX (hub)")
        b = load_approver({"MCPGW_REMOTE": "1", "MCPGW_URL": self.url, "MCPGW_HOME": self.home,
                           "MCPPROXY_APPROVAL_TOKEN": None, "MCP_LABEL": None})
        self.assertIsNone(b.token())
        self.assertEqual(b.this_computer(), "this computer", "remote mode must not read the local MCP_LABEL")

    def test_local_mode_unchanged(self):
        a = load_approver({"MCPGW_REMOTE": None, "MCPGW_URL": self.url, "MCPGW_HOME": self.home,
                           "MCPPROXY_APPROVAL_TOKEN": None, "MCP_LABEL": None})
        self.assertEqual(a.token(), "local-token")
        a.answer({"id": "h1", "tool": "oauth-consent", "user": "oauth:loc"}, "trust")
        self.assertEqual(FakeHub.posts, ["/approvals/h1/approve"])
        self.assertIn("oauth:loc", json.load(open(os.path.join(self.home, "trusted.json"))))


class InstallerAndCli(unittest.TestCase):
    def test_installer_armv7_and_prebuilt(self):
        sh = open(os.path.join(REPO, "install.sh")).read()
        self.assertIn('armv7l|armv6l) GOARCH=arm; DCG_TARGET="";;', sh)
        self.assertIn('if [ -n "${MCPGW_PROXYD:-}" ]; then echo "prebuilt gateway given', sh)
        # no dcg for 32-bit ARM: refused when a terminal backend would be installed unguarded
        self.assertIn("a terminal backend here would be unguarded", sh)
        # a hub with no own backends gets its role before the first render (config check)
        self.assertIn('if r == "hub" and "hub" not in s["role"].split("+"):', sh)
        r = subprocess.run(["bash", "-n", os.path.join(REPO, "install.sh")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_hub_only_tailnet_paths(self):
        self.addCleanup(restore_env)
        os.environ["MCPGW_HOME"] = tmpdir()
        loader = importlib.machinery.SourceFileLoader("mcpgw_cli_ut", os.path.join(REPO, "bin", "mcp-gateway"))
        spec = importlib.util.spec_from_loader("mcpgw_cli_ut", loader)
        cli = importlib.util.module_from_spec(spec)
        loader.exec_module(cli)
        self.assertNotIn("/approvals", cli.tailnet_paths({"role": "node"}))
        self.assertNotIn("/approvals", cli.tailnet_paths({"role": "standalone"}))
        self.assertIn("/approvals", cli.tailnet_paths({"role": "hub"}))
        self.assertNotIn("/approvals", cli.FUNNEL_PATHS, "the approvals API must never be public")


class PopupText(unittest.TestCase):
    """Security audit 2026-12-23: popup text cannot hide or reorder what runs."""

    def tearDown(self):
        restore_env()

    def test_invisible_and_bidi_characters_are_shown_escaped(self):
        a = load_approver({"MCPGW_REMOTE": None, "MCPGW_HOME": tmpdir()})
        self.assertEqual(a.visible("rm -rf /tmp/x \u202e#gnp.olleh"), "rm -rf /tmp/x \\u202e#gnp.olleh")
        self.assertEqual(a.visible("a\u200bb\x1b[2Kc\rd"), "a\\u200bb\\u001b[2Kc\\u000dd")
        self.assertEqual(a.visible("line1\nline2\tcaf\u00e9 \u0928\u092e\u0938\u094d\u0924\u0947"),
                         "line1\nline2\tcaf\u00e9 \u0928\u092e\u0938\u094d\u0924\u0947")   # normal text untouched

    def test_tool_popup_uses_the_escaped_text(self):
        a = load_approver({"MCPGW_REMOTE": None, "MCPGW_HOME": tmpdir()})
        seen = {}

        class P:
            def ask(self, title, text, *rest):
                seen["title"], seen["text"] = title, text
                return "cancel"
        a.popup = lambda: P()
        a.ask_tool({"tool": "run\u202ecommand", "user": "client:x", "args": {"command": "echo \u202eevil"}}, "LAPTOP", None)
        self.assertNotIn("\u202e", seen["text"] + seen["title"])
        self.assertIn("\\u202e", seen["text"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
