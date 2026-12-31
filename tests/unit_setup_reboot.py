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
# the installer line for user "tester"; the path is quoted when the checkout's path has a space
INSTALL_AS_TESTER = r"install\.sh'? tester"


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


UBUNTU = 'PRETTY_NAME="Ubuntu 24.04.5 LTS"\nID=ubuntu\nVERSION_ID="24.04"\n'


def make_root(dm, files):
    """A temporary root for the login backend (read-only detection): os-release, the login screen link, files."""
    root = tempfile.mkdtemp(prefix="mcpgw-setup-root-")
    for path, text in dict({"/etc/os-release": UBUNTU}, **files).items():
        full = os.path.join(root, path.lstrip("/"))
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w") as f:
            f.write(text)
    if dm:
        os.makedirs(os.path.join(root, "etc/systemd/system"), exist_ok=True)
        os.symlink(f"/usr/lib/systemd/system/{dm}.service", os.path.join(root, "etc/systemd/system/display-manager.service"))
    return root


SDDM = {"/usr/share/wayland-sessions/plasma.desktop": "x", "/etc/pam.d/sddm": "-auth optional pam_kwallet5.so\n",
        "/etc/pam.d/sddm-autologin": "auth required pam_permit.so\n"}
GDM = {"/etc/gdm3/custom.conf": "[daemon]\n", "/etc/pam.d/gdm-autologin": "auth optional pam_gnome_keyring.so\n"}
GREETD = {"/etc/greetd/config.toml": '[default_session]\ncommand = "tuigreet --cmd sway"\nuser = "_greetd"\n',
          "/etc/pam.d/greetd": "-auth optional pam_gnome_keyring.so\n"}


class SetupRebootOnOtherSystems(unittest.TestCase):
    """The same setup against temporary roots (MCPGW_TEST_LOGIN_ROOT): what each kind of computer is told."""

    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="mcpgw-setup-reboot-")
        self.roots = []

    def tearDown(self):
        shutil.rmtree(self.home, ignore_errors=True)
        for r in self.roots:
            shutil.rmtree(r, ignore_errors=True)

    def run_on(self, dm, files, *args, platform=None):
        root = make_root(dm, files)
        self.roots.append(root)
        env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_TEST_LOGIN_ROOT=root, USER="tester")
        if platform:
            env["MCPGW_TEST_LOGIN_PLATFORM"] = platform
        r = subprocess.run([sys.executable, "-I", CLI, "setup", "reboot", "--yes"] + list(args), env=env,
                           capture_output=True, text=True, timeout=120)
        return r.returncode, r.stdout + r.stderr

    def test_gdm_on_ubuntu_2404_is_tested_and_needs_no_extra_yes(self):
        rc, out = self.run_on("gdm3", GDM, "--reboot-action", "install")
        self.assertIn("Restart and log in once:       Tested", out)
        self.assertIn("Log back in after a crash:     Tested", out)
        self.assertNotIn("Experimental", out)
        self.assertRegex(out, r"sudo bash .+install\.sh'? tester\n")              # no --experimental-ok
        self.assertIn("Keyring step: GNOME keyring: not unlocked at the auto-login yet", out)

    def test_sddm_is_experimental_shows_kwallet_and_stops_without_yes(self):
        rc, out = self.run_on("sddm", SDDM, "--reboot-action", "install")
        self.assertIn("Restart and log in once:       Experimental / not tested", out)
        self.assertIn("KWallet", out)
        self.assertIn("Session after the auto-login:  plasma", out)
        self.assertIn("--experimental-ok yes", out)
        self.assertNotRegex(out, INSTALL_AS_TESTER)                                # nothing offered to run

    def test_sddm_with_yes_passes_it_on_to_the_installer(self):
        rc, out = self.run_on("sddm", SDDM, "--reboot-action", "install", "--experimental-ok", "yes")
        self.assertRegex(out, INSTALL_AS_TESTER + " --experimental-ok")

    def test_session_asked_when_the_login_screen_cannot_tell(self):
        files = {"/usr/share/xsessions/a.desktop": "x", "/usr/share/xsessions/b.desktop": "x",
                 "/etc/pam.d/sddm-autologin": "auth required pam_permit.so\n"}
        rc, out = self.run_on("sddm", files, "--reboot-action", "install", "--experimental-ok", "yes")
        self.assertIn("Not supported here: no desktop session found", out)
        self.assertNotRegex(out, INSTALL_AS_TESTER)
        rc, out = self.run_on("sddm", files, "--reboot-action", "install", "--experimental-ok", "yes",
                              "--reboot-session", "b")
        self.assertRegex(out, INSTALL_AS_TESTER + " --session b --experimental-ok")

    def test_greetd_keyring_waits_for_the_phone(self):
        rc, out = self.run_on("greetd", GREETD, "--reboot-action", "status")
        self.assertIn("greetd's auto-login has no PAM password step", out)
        self.assertIn("Session after the auto-login:  sway", out)

    def test_unknown_login_screen_is_not_offered(self):
        rc, out = self.run_on("xdm", {}, "--reboot-action", "install")
        self.assertIn("Not supported here: no supported login screen found (xdm)", out)
        self.assertIn("Why not every Linux system?", out)
        self.assertNotRegex(out, INSTALL_AS_TESTER)

    def test_windows_and_macos_say_design_only(self):
        for plat, word in (("win32", "AutoAdminLogon"), ("darwin", "FileVault")):
            rc, out = self.run_on(None, {}, "--reboot-action", "install", platform=plat)
            self.assertIn("Not supported here:", out)
            self.assertIn("design only", out)
            self.assertIn(word, out)


if __name__ == "__main__":
    unittest.main(verbosity=1)
