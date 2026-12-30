#!/usr/bin/env python3
"""Unit tests for bin/mcp-gateway CLI help, version, suggestions and trailing-flag handling.

Uses temporary HOME and MCPGW_HOME, a fake systemctl on PATH, and an unbound MCPGW_PORT.
No network, never touches the real home directory or real systemd.

    python3 -I tests/unit_cli_help.py
"""
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")
REPO_VERSION = open(os.path.join(REPO, "VERSION")).read().strip()

ALL_TOP = (
    "setup", "name", "url", "desktop", "extension", "win-setup", "uninstall", "remove",
    "connect", "info", "funnel", "doctor", "status", "restart", "logs", "render", "debug",
    "version", "update", "app", "backend", "client", "trust", "role", "pair", "join",
    "devices", "approver", "whoami-config", "whoami-server", "devwatch",
)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class CliHelpTests(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="mcpgw-cli-help-")
        self.user_home = os.path.join(self.root, "user")
        self.mcpgw_home = os.path.join(self.root, "mcpgw")
        self.fakebin = os.path.join(self.root, "fakebin")
        os.makedirs(self.user_home, exist_ok=True)
        os.makedirs(self.mcpgw_home, exist_ok=True)
        os.makedirs(self.fakebin, exist_ok=True)
        sc = os.path.join(self.fakebin, "systemctl")
        open(sc, "w").write("#!/bin/sh\necho inactive\nexit 3\n")
        os.chmod(sc, 0o755)
        self.env = {
            "HOME": self.user_home,
            "MCPGW_HOME": self.mcpgw_home,
            "MCPGW_PORT": str(free_port()),
            "MCPGW_NO_TTY": "1",
            "MCPGW_RESTART_CMD": "true",
            "PATH": self.fakebin + ":/usr/bin:/bin",
            "NO_COLOR": "1",
        }

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-I", CLI, *args],
            env=self.env,
            capture_output=True,
            text=True,
            timeout=30,
            stdin=subprocess.DEVNULL,
        )

    def test_overview_and_missing_commands(self):
        outputs = []
        for args in ((), ("-h",), ("--help",), ("help",)):
            r = self.run_cli(*args)
            self.assertEqual(r.returncode, 0, f"{args}: {r.stderr}")
            outputs.append(r.stdout)
        self.assertEqual(len(set(outputs)), 1, "bare, -h, --help, help should match")
        out = outputs[0]
        for want in (
            "Usage: mcp-gateway",
            "Set up",
            "Connect apps",
            "Health and debugging",
            "Versions and updates",
            "Phone app",
            "Backends and access",
            "Hub and devices",
            "Examples",
            "First-time setup:",
            "Check health:",
            "Connect an app:",
            "Update everything:",
            "setup [hub|laptop|app|reboot]",
            "update helper",
            "devices list|default|mode",
            "app watch",
            "-V, --version",
        ):
            self.assertIn(want, out)
        # Compatibility with tests/unit_setup.py.
        self.assertIn("mcp-gateway setup", out.split("Connect apps")[0])

    def test_version_flag(self):
        for flag in ("-V", "--version"):
            r = self.run_cli(flag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), f"mcp-gateway {REPO_VERSION}")
        open(os.path.join(self.mcpgw_home, "VERSION"), "w").write("9.8.7\n")
        for flag in ("-V", "--version"):
            r = self.run_cli(flag)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(r.stdout.strip(), "mcp-gateway 9.8.7")

    def test_every_top_level_command_has_help(self):
        for cmd in ALL_TOP:
            for args in ((cmd, "--help"), (cmd, "-h"), ("help", cmd)):
                r = self.run_cli(*args)
                self.assertEqual(r.returncode, 0, f"{args}: {r.stderr}")
                self.assertNotIn("no help for this command", r.stdout.lower(), str(args))
                if cmd == "app":
                    for want in ("list", "identify", "install", "update", "pair", "forget", "watch", "adb install -r"):
                        self.assertIn(want, r.stdout, f"{args}")
                elif cmd == "setup":
                    self.assertIn("--access", r.stdout)
                    self.assertIn("Examples:", r.stdout)
                else:
                    self.assertIn("Usage:", r.stdout, f"{args}: {r.stdout}")
                    self.assertIn("Example:", r.stdout, f"{args}: {r.stdout}")

    def test_nested_command_help(self):
        cases = (
            ("update", "pin"),
            ("update", "helper"),
            ("update", "status"),
            ("update", "now"),
            ("update", "rollback"),
            ("backend", "add"),
            ("backend", "remove"),
            ("backend", "restart"),
            ("client", "token"),
            ("trust", "add"),
            ("connect", "open"),
            ("connect", "devices"),
            ("devices", "default"),
            ("devices", "mode"),
            ("devices", "rename"),
            ("approver", "remote", "add"),
            ("approver", "export"),
            ("debug", "trace"),
            ("app", "install"),
            ("app", "watch"),
            ("devwatch", "proxy"),
        )
        for path in cases:
            for args in (path + ("--help",), ("help",) + path):
                r = self.run_cli(*args)
                self.assertEqual(r.returncode, 0, f"{args}: {r.stderr}")
                self.assertIn("Usage:", r.stdout, str(args))
                self.assertIn("Options:", r.stdout, str(args))
                self.assertIn("Example:", r.stdout, str(args))

    def test_help_never_executes_command(self):
        r = self.run_cli("pair", "--help")
        self.assertEqual(r.returncode, 0)
        self.assertIn("Usage: mcp-gateway pair", r.stdout)
        self.assertNotIn("mcp-gateway join https://", r.stdout)
        for args in (
            ("name", "should-not-write", "--help"),
            ("client", "add", "nope", "--help"),
            ("trust", "add", "client:nope", "--help"),
            ("update", "pin", "0.1.0", "--help"),
            ("debug", "trace", "on", "--help"),
            ("render", "--help"),
        ):
            r = self.run_cli(*args)
            self.assertEqual(r.returncode, 0, f"{args}: {r.stderr}")
        self.assertEqual(os.listdir(self.mcpgw_home), [])

    def test_unknown_commands_exit_2_with_suggestion(self):
        cases = (
            (("doctr",), "doctor"),
            (("updte",), "update"),
            (("update", "stauts"), "status"),
            (("update", "helpr"), "helper"),
            (("backend", "lst"), "list"),
            (("devices", "defalt"), "default"),
            (("devices", "mode", "strct"), "strict"),
            (("approver", "expot"), "export"),
            (("approver", "remote", "lst"), "list"),
            (("debug", "trce"), "trace"),
            (("debug", "trace", "shw"), "show"),
            (("app", "instal"), "install"),
            (("client", "tokn"), "token"),
            (("trust", "revke"), "revoke"),
            (("role", "hbu"), "hub"),
            (("connect", "cluade"), "claude"),
            (("devwatch", "statsu"), "status"),
            (("devwatch", "proxy", "statu"), "status"),
            (("help", "doctr"), "doctor"),
            (("help", "update", "stauts"), "status"),
        )
        for args, want in cases:
            r = self.run_cli(*args)
            self.assertEqual(r.returncode, 2, f"{args}: rc={r.returncode} stderr={r.stderr}")
            self.assertIn("Did you mean", r.stderr, str(args))
            self.assertIn(want, r.stderr, str(args))
        r = self.run_cli("zzzzzqqqqq")
        self.assertEqual(r.returncode, 2)
        self.assertNotIn("Traceback", r.stderr)

    def test_trailing_flag_without_value_no_traceback(self):
        cases = (
            ("approver", "remote", "add", "--label"),
            ("backend", "add", "mytool", "--cwd"),
            ("backend", "add", "mytool", "--hint"),
            ("backend", "add", "mytool", "--precheck"),
            ("join", "https://hub.example.ts.net:8766", "ABCD-EFGH", "--name"),
            ("join", "https://hub.example.ts.net:8766", "ABCD-EFGH", "--label"),
            ("connect", "open", "--minutes"),
            ("connect", "status", "--hub"),
            ("extension", "--only"),
            ("setup", "laptop", "--hub"),
        )
        for args in cases:
            r = self.run_cli(*args)
            self.assertEqual(r.returncode, 2, f"{args}: rc={r.returncode} out={r.stdout} err={r.stderr}")
            self.assertNotIn("Traceback", r.stdout + r.stderr, str(args))
            self.assertTrue(r.stderr.strip(), str(args))

    def test_help_after_double_dash_passed_through(self):
        import http.server
        import threading

        class _Ok(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Ok)
        env_orig = self.env["MCPGW_PORT"]
        self.env["MCPGW_PORT"] = str(srv.server_address[1])
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            r = self.run_cli("backend", "add", "echohelp", "--", "/bin/echo", "--help")
        finally:
            self.env["MCPGW_PORT"] = env_orig
            srv.shutdown()
            srv.server_close()
        self.assertEqual(r.returncode, 0, r.stderr)
        s = json.load(open(os.path.join(self.mcpgw_home, "settings.json")))
        self.assertEqual(s["backends"]["echohelp"]["command"], ["/bin/echo", "--help"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
