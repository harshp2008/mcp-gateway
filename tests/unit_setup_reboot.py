#!/usr/bin/env python3
"""`mcp-gateway setup reboot` without a terminal, in a temporary MCPGW_HOME (so it is not "real": it runs no sudo and
changes no broker setting, it only says what it would do). Detection is read-only, on this computer.

    python3 -I tests/unit_setup_reboot.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")


class SetupReboot(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="mcpgw-setup-reboot-")

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)

    def run_setup(self, *args):
        r = subprocess.run([sys.executable, "-I", CLI, "setup", "reboot", "--yes"] + list(args),
                           env=dict(os.environ, MCPGW_HOME=self.home), capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def test_status_shows_support_or_why_not(self):
        rc, out = self.run_setup("--reboot-action", "status")
        self.assertIn(rc, (0, 3), out)
        self.assertTrue("Not supported here:" in out or "Restart and log in once:" in out, out)
        if "Restart and log in once:" in out:
            self.assertRegex(out, r"(Tested|Experimental / not tested)")

    def test_experimental_needs_an_explicit_yes(self):
        rc, out = self.run_setup("--reboot-action", "install")
        if "Not supported here:" in out:
            self.assertIn("docs/REBOOT.md", out)
        elif "Experimental / not tested" in out:
            self.assertIn("--experimental-ok yes", out)            # stopped, says how to go on
            self.assertNotIn("crash_login on", out)

    def test_features_are_offered_after_yes(self):
        rc, out = self.run_setup("--reboot-action", "install", "--experimental-ok", "yes", "--crash-login", "yes")
        if "Not supported here:" not in out:
            self.assertIn("features crash_login on", out)
            self.assertNotIn("camera_peek on", out)                 # off unless asked for

    def test_help_lists_the_answers(self):
        r = subprocess.run([sys.executable, "-I", CLI, "setup", "--help"], capture_output=True, text=True,
                           env=dict(os.environ, MCPGW_HOME=self.home))
        for k in ("--reboot-action", "--experimental-ok", "--crash-login", "--camera-peek"):
            self.assertIn(k, r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
