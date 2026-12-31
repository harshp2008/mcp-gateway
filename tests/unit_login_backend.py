#!/usr/bin/env python3
"""Unit tests for scripts/linux/reboot-once/mcpgw-login-backend: detection and support levels per login screen, the
GDM backend in temporary roots with fake systemctl/loginctl/systemd-creds, parity with mcpgw-reboot-once, and the
block (the guard) on real process chains with a fake sudo and a fake broker. No root, no real system touched.

    python3 -I tests/unit_login_backend.py
"""
import importlib.machinery
import importlib.util
import json
import os
import re
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D = os.path.join(REPO, "scripts", "linux", "reboot-once")
BACKEND = os.path.join(D, "mcpgw-login-backend")


def load_backend():
    loader = importlib.machinery.SourceFileLoader("mcpgw_login_backend", BACKEND)
    spec = importlib.util.spec_from_loader("mcpgw_login_backend", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


B = load_backend()

UBUNTU = 'PRETTY_NAME="Ubuntu 24.04.5 LTS"\nID=ubuntu\nVERSION_ID="24.04"\n'
FEDORA = 'PRETTY_NAME="Fedora Linux 43"\nID=fedora\nVERSION_ID=43\n'
CUSTOM = "# GDM configuration storage\n\n[daemon]\n# AutomaticLoginEnable = true\n\n[security]\n\n[xdmcp]\n"
GREETD_TOML = ('[terminal]\nvt = 1\n\n[default_session]\ncommand = "tuigreet --cmd sway"\nuser = "_greetd"\n')
SDDM_FILES = {"/usr/share/wayland-sessions/plasma.desktop": "[Desktop Entry]\n",
              "/usr/share/xsessions/plasmax11.desktop": "[Desktop Entry]\n",
              "/etc/pam.d/sddm-autologin": "auth required pam_permit.so\n-session optional pam_kwallet5.so auto_start\n"}
LIGHTDM_FILES = {"/usr/share/xsessions/xfce.desktop": "[Desktop Entry]\n",
                 "/etc/pam.d/lightdm-autologin": "auth required pam_permit.so\n"}
GREETD_FILES = {"/etc/greetd/config.toml": GREETD_TOML}


def write(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)


class Root:
    """A temporary root with an os-release, a login screen and fake commands that log their arguments."""

    def __init__(self, dm="gdm3", osr=UBUNTU, conf="/etc/gdm3/custom.conf", sessions="greeter", tpm=True,
                 systemctl_rc=0, files=None):
        self.dir = tempfile.mkdtemp(prefix="mcpgw-lb-")
        self.calls = os.path.join(self.dir, "calls.log")
        write(self.p("/etc/os-release"), osr)
        if dm:
            os.makedirs(self.p("/etc/systemd/system"), exist_ok=True)
            os.symlink(f"/usr/lib/systemd/system/{dm}.service", self.p("/etc/systemd/system/display-manager.service"))
        if conf:
            write(self.p(conf), CUSTOM)
        write(self.p("/etc/mcpgw/autologin-user"), "root\n")
        write(self.p("/etc/pam.d/gdm-autologin"), "auth optional pam_gnome_keyring.so\n")
        fb = self.p("/fakebin")
        os.makedirs(fb)
        log = f'echo "$(basename "$0") $*" >> {self.calls}\n'
        write(os.path.join(fb, "systemctl"), f"#!/bin/sh\n{log}exit {systemctl_rc}\n", 0o755)
        if sessions == "greeter":
            ls = 'echo "c1 120 gdm seat0 tty1 active no -"'
            show = 'echo Name=gdm; echo Type=wayland; echo Class=greeter; echo State=active'
        elif sessions == "user":
            ls = 'echo "2 1000 harsh seat0 tty2 active no -"'
            show = 'echo Name=harsh; echo Type=wayland; echo Class=user; echo State=active'
        else:
            ls, show = "true", "true"
        write(os.path.join(fb, "loginctl"), f'#!/bin/sh\nif [ "$1" = list-sessions ]; then {ls}; else {show}; fi\n',
              0o755)
        creds = (f'#!/bin/sh\n{log}if [ "$1" = has-tpm2 ]; then exit {0 if tpm else 1}; fi\n'
                 'if [ "$1" = encrypt ]; then out=""; for a; do out="$a"; done; cat > "$out"; exit 0; fi\nexit 1\n')
        write(os.path.join(fb, "systemd-creds"), creds, 0o755)
        for path, text in (files or {}).items():         # last: a test's own files win
            write(self.p(path), text)

    def p(self, path):
        return os.path.join(self.dir, path.lstrip("/"))

    def run(self, *args, stdin=b""):
        r = subprocess.run([sys.executable, "-I", BACKEND, "--root", self.dir] + list(args), input=stdin,
                           capture_output=True, timeout=60)
        return r.returncode, r.stdout.decode(), r.stderr.decode()

    def read(self, path):
        with open(self.p(path)) as f:
            return f.read()

    def called(self):
        return open(self.calls).read() if os.path.exists(self.calls) else ""

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


class Detect(unittest.TestCase):
    def detect(self, mode="relogin", **kw):
        r = Root(**kw)
        try:
            rc, out, err = r.run("detect", "--mode", mode)
            self.assertEqual(rc, 0, err)
            return json.loads(out)
        finally:
            r.close()

    def test_ubuntu_gdm_reboot_is_tested(self):
        d = self.detect(mode="reboot")
        self.assertEqual((d["backend"], d["supported"], d["level"]), ("gdm", True, "tested"))
        self.assertIn("Main laptop", d["tested_on"])

    def test_ubuntu_gdm_relogin_is_tested(self):
        # the crash log-in manual test passed on Main laptop on 26 Dec (docs/REBOOT.md); until 30 Dec the code said
        # Experimental while the docs said Tested
        d = self.detect(mode="relogin")
        self.assertEqual((d["backend"], d["supported"], d["level"]), ("gdm", True, "tested"))
        self.assertIn("2026-12-26", d["tested_on"])

    def test_other_ubuntu_versions_are_experimental(self):
        # the old laptop's Ubuntu 26.04 has the helper but no test yet
        d = self.detect(mode="relogin", osr='PRETTY_NAME="Ubuntu 26.04 LTS"\nID=ubuntu\nVERSION_ID="26.04"\n')
        self.assertEqual((d["supported"], d["level"]), (True, "experimental"))
        self.assertEqual(d["level_text"], "Experimental / not tested")

    def test_fedora_gdm_is_experimental(self):
        d = self.detect(mode="reboot", osr=FEDORA, conf="/etc/gdm/custom.conf")
        self.assertEqual((d["supported"], d["level"], d["conf"]), (True, "experimental", "/etc/gdm/custom.conf"))

    def test_gdm_without_custom_conf(self):
        d = self.detect(conf=None)
        self.assertFalse(d["supported"])
        self.assertIn("custom.conf", d["reason"])

    def test_other_login_screens_are_built_and_experimental(self):
        for dm, files in (("sddm", SDDM_FILES), ("lightdm", LIGHTDM_FILES), ("greetd", GREETD_FILES)):
            d = self.detect(dm=dm, conf=None, files=files)
            self.assertEqual((d["backend"], d["built"], d["supported"], d["level"]), (dm, True, True, "experimental"),
                             (dm, d["reason"]))
            self.assertEqual(d["level_text"], "Experimental / not tested")
            self.assertIsNone(d["tested_on"])

    def test_sddm_session_from_its_last_session_or_the_installed_one(self):
        d = self.detect(dm="sddm", conf=None, files={"/usr/share/wayland-sessions/plasma.desktop": "x"})
        self.assertEqual(d["session"], "plasma")
        d = self.detect(dm="sddm", conf=None, files={"/usr/share/xsessions/a.desktop": "x",
                                                     "/usr/share/xsessions/b.desktop": "x"})
        self.assertFalse(d["supported"])                       # two sessions, none preferred: ask, don't guess
        self.assertIn("--session", d["reason"])
        d = self.detect(dm="sddm", conf=None, files={"/usr/share/xsessions/a.desktop": "x",
                                                     "/usr/share/xsessions/b.desktop": "x",
                                                     "/etc/mcpgw/autologin-session": "b.desktop\n"})
        self.assertEqual((d["supported"], d["session"]), (True, "b"))

    def test_sddm_main_conf_autologin_would_override(self):
        files = dict(SDDM_FILES, **{"/etc/sddm.conf": "[Autologin]\nUser=\n"})
        d = self.detect(dm="sddm", conf=None, files=files)
        self.assertFalse(d["supported"])
        self.assertIn("/etc/sddm.conf", d["reason"])

    def test_lightdm_main_conf_autologin_would_override(self):
        files = dict(LIGHTDM_FILES, **{"/etc/lightdm/lightdm.conf": "[Seat:*]\nautologin-user=bob\n"})
        d = self.detect(dm="lightdm", conf=None, files=files)
        self.assertFalse(d["supported"])
        self.assertIn("lightdm.conf", d["reason"])

    def test_lightdm_autologin_group(self):
        pam = "auth required pam_succeed_if.so user ingroup autologin\n"
        files = dict(LIGHTDM_FILES, **{"/etc/pam.d/lightdm-autologin": pam, "/etc/group": "autologin:x:990:\n"})
        d = self.detect(dm="lightdm", conf=None, files=files)
        self.assertFalse(d["supported"])
        self.assertIn("gpasswd -a root autologin", d["reason"])
        files["/etc/group"] = "autologin:x:990:bob,root\n"
        self.assertTrue(self.detect(dm="lightdm", conf=None, files=files)["supported"])

    def test_greetd_session_command_from_the_greeter(self):
        d = self.detect(dm="greetd", conf=None, files=GREETD_FILES)
        self.assertEqual(d["session"], "sway")
        d = self.detect(dm="greetd", conf=None, files={"/etc/greetd/config.toml": GREETD_TOML.replace(
            "tuigreet --cmd sway", "agreety")})
        self.assertFalse(d["supported"])
        self.assertIn("--session", d["reason"])
        self.assertEqual(d["keyring_unlock"], "none")

    def test_keyrings(self):
        d = self.detect()
        self.assertEqual((d["keyring"], d["keyring_unlock"], d["keyring_level"]),
                         ("gnome-keyring", "phone", "tested"))                    # our PAM line not installed
        d = self.detect(files={"/etc/pam.d/gdm-autologin": "auth optional pam_mcpgw_autologin.so\n"
                                                           "auth optional pam_gnome_keyring.so\n"})
        self.assertEqual(d["keyring_unlock"], "at log-in")
        d = self.detect(dm="sddm", conf=None, files=dict(SDDM_FILES, **{
            "/etc/pam.d/sddm": "-session optional pam_kwallet5.so auto_start\n"}))
        self.assertEqual((d["keyring"], d["keyring_level"]), ("kwallet", "experimental"))
        d = self.detect(dm="greetd", conf=None, files=dict(GREETD_FILES, **{
            "/etc/pam.d/greetd": "auth optional pam_gnome_keyring.so\n"}))
        self.assertEqual((d["keyring"], d["keyring_unlock"]), ("gnome-keyring", "phone"))   # no auth step there

    def test_windows_and_macos_are_designs_only(self):
        for plat, backend, word in (("win32", "windows-autoadminlogon", "AutoAdminLogon"),
                                    ("darwin", "macos-kcpassword", "FileVault")):
            r = Root(dm=None, conf=None)
            try:
                rc, out, err = r.run("--platform", plat, "detect")
                d = json.loads(out)
                self.assertEqual((d["backend"], d["built"], d["supported"], d["level"]),
                                 (backend, False, False, "experimental"))
                self.assertIn(word, d["reason"])
                self.assertIn("design only", d["reason"])
                rc, out, err = r.run("--platform", plat, "enable-once", "--mode", "reboot")
                self.assertEqual(rc, 2)
                self.assertIn("design only", err)
            finally:
                r.close()

    def test_no_login_screen(self):
        d = self.detect(dm=None, conf=None)
        self.assertIsNone(d["backend"])
        self.assertFalse(d["supported"])


class Gdm(unittest.TestCase):
    def test_arm_text_matches_reboot_once(self):
        """The backend arms custom.conf exactly as the Tested mcpgw-reboot-once does."""
        src = open(os.path.join(D, "mcpgw-reboot-once")).read()
        py = src[src.index("<<'PY'\n") + 7:src.index("\nPY\n")]
        samples = [CUSTOM, "[daemon]\nAutomaticLoginEnable=False\nAutomaticLogin=bob\nWaylandEnable=true\n",
                   "", "[security]\n", "[daemon]\n"]
        for text in samples:
            with tempfile.NamedTemporaryFile("w", delete=False, suffix=".conf") as f:
                f.write(text)
            subprocess.run([sys.executable, "-I", "-", f.name, "harsh"], input=py.encode(), check=True)
            want = open(f.name).read()
            os.unlink(f.name)
            self.assertEqual(B.gdm_arm_text(text, "harsh"), want, repr(text))

    def test_relogin_arms_and_restarts_only_the_login_screen(self):
        r = Root()
        try:
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"s3cret\n")
            self.assertEqual(rc, 0, err)
            conf = r.read("/etc/gdm3/custom.conf")
            self.assertIn("AutomaticLoginEnable=True\nAutomaticLogin=root", conf)
            self.assertEqual(r.read("/var/lib/mcpgw/custom.conf.orig"), CUSTOM)
            self.assertTrue(os.path.exists(r.p("/var/lib/mcpgw/autologin-once")))
            calls = r.called()
            self.assertIn("systemctl restart gdm3", calls)
            self.assertIn("systemctl start --no-block mcpgw-autologin-reset.service", calls)
            self.assertNotIn("reboot", calls)
            self.assertNotIn("s3cret", calls)               # never on a command line
            cred = r.p("/var/lib/mcpgw/autologin-once.cred")
            self.assertEqual(open(cred).read(), "s3cret")   # the fake "seal" kept the bytes
            self.assertEqual(stat.S_IMODE(os.stat(cred).st_mode), 0o600)
        finally:
            r.close()

    def test_relogin_refused_when_someone_is_logged_in(self):
        r = Root(sessions="user")
        try:
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
            self.assertEqual(rc, 3)
            self.assertIn("harsh is logged in", err)
            self.assertEqual(r.read("/etc/gdm3/custom.conf"), CUSTOM)
            self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once")))
            self.assertNotIn("restart", r.called())
        finally:
            r.close()

    def test_reboot_mode_reboots(self):
        r = Root()
        try:
            rc, out, err = r.run("enable-once", "--mode", "reboot", stdin=b"")
            self.assertEqual(rc, 0, err)
            self.assertIn("systemctl reboot", r.called())
        finally:
            r.close()

    def test_failed_restart_puts_the_file_back(self):
        r = Root(systemctl_rc=1)
        try:
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
            self.assertEqual(rc, 1)
            self.assertEqual(r.read("/etc/gdm3/custom.conf"), CUSTOM)
            self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once")))
            self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once.cred")))
        finally:
            r.close()

    def test_no_tpm_seals_nothing(self):
        r = Root(tpm=False)
        try:
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
            self.assertEqual(rc, 0, err)
            self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once.cred")))
        finally:
            r.close()

    def test_second_arm_keeps_the_real_original(self):
        r = Root()
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            self.assertEqual(r.read("/var/lib/mcpgw/custom.conf.orig"), CUSTOM)
        finally:
            r.close()

    def test_saved_original_keeps_the_file_mode(self):
        # old laptop, 30 Dec 2026: under sudo's umask 077 the saved copy came out 0600, and the reset copied that
        # back over /etc/gdm3/custom.conf, which then only root could read
        r = Root()
        old = os.umask(0o077)
        try:
            os.chmod(r.p("/etc/gdm3/custom.conf"), 0o644)
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"")
            self.assertEqual(rc, 0, err)
            self.assertEqual(stat.S_IMODE(os.stat(r.p("/var/lib/mcpgw/custom.conf.orig")).st_mode), 0o644)
        finally:
            os.umask(old)
            r.close()

    def test_reset_restores(self):
        r = Root()
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
            rc, out, err = r.run("reset")
            self.assertEqual(rc, 0, err)
            self.assertEqual(r.read("/etc/gdm3/custom.conf"), CUSTOM)
            self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once.cred")))
        finally:
            r.close()

    def test_unsupported_login_screen_refuses(self):
        r = Root(dm="xdm", conf=None)
        try:
            rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"")
            self.assertEqual(rc, 2)
            self.assertIn("not supported here", err)
        finally:
            r.close()

    def test_reset_leaves_the_owners_later_edits(self):
        # mcpgw-reboot-once keeps custom.conf.orig after use; a reset when nothing is armed must not undo edits
        r = Root()
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            r.run("reset")
            write(r.p("/etc/gdm3/custom.conf"), CUSTOM + "# his own edit\n")
            r.run("reset")
            self.assertIn("his own edit", r.read("/etc/gdm3/custom.conf"))
            # stuck armed without the flag (flag lost): reset still turns it off
            write(r.p("/etc/gdm3/custom.conf"), B.gdm_arm_text(CUSTOM, "root"))
            r.run("reset")
            self.assertNotIn("AutomaticLoginEnable=True", r.read("/etc/gdm3/custom.conf"))
        finally:
            r.close()

    def test_status_shows_level(self):
        r = Root()
        try:
            rc, out, err = r.run("status", "--mode", "reboot")
            d = json.loads(out)
            self.assertEqual((d["level_text"], d["armed"], d["tpm2"]), ("Tested", False, True))
        finally:
            r.close()


class OtherScreens(unittest.TestCase):
    """SDDM, LightDM and greetd: arm for one log-in, restart the right unit, reset puts everything back."""

    CASES = (("sddm", SDDM_FILES, "/etc/sddm.conf.d/zz-mcpgw-autologin.conf",
              ["[Autologin]", "User=root", "Session=plasma", "Relogin=false"], "sddm"),
             ("lightdm", LIGHTDM_FILES, "/etc/lightdm/lightdm.conf.d/zz-mcpgw-autologin.conf",
              ["[Seat:*]", "autologin-user=root", "autologin-user-timeout=0", "autologin-session=xfce"], "lightdm"),
             ("greetd", GREETD_FILES, "/etc/greetd/config.toml",
              ["[initial_session]", 'command = "sway"', 'user = "root"'], "greetd"))

    def test_relogin_arms_and_restarts_only_the_login_screen(self):
        for dm, files, conf, lines, unit in self.CASES:
            r = Root(dm=dm, conf=None, files=files)
            try:
                before = r.read(conf) if os.path.exists(r.p(conf)) else None
                rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
                self.assertEqual(rc, 0, (dm, err))
                text = r.read(conf)
                for ln in lines:
                    self.assertIn(ln, text.splitlines(), (dm, text))
                self.assertTrue(os.path.exists(r.p("/var/lib/mcpgw/autologin-once")))
                self.assertEqual(r.read("/var/lib/mcpgw/autologin-once.cred"), "pw")
                calls = r.called()
                self.assertIn(f"systemctl restart {unit}", calls, dm)
                self.assertIn("systemctl start --no-block mcpgw-autologin-reset.service", calls)
                self.assertNotIn("reboot", calls)
                rc, out, err = r.run("reset")
                self.assertEqual(rc, 0, err)
                after = r.read(conf) if os.path.exists(r.p(conf)) else None
                self.assertEqual(after, before, dm)                 # file gone again, or back to the original
                self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once")))
                self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once.cred")))
            finally:
                r.close()

    def test_reboot_mode_reboots(self):
        for dm, files, conf, lines, unit in self.CASES:
            r = Root(dm=dm, conf=None, files=files)
            try:
                rc, out, err = r.run("enable-once", "--mode", "reboot", stdin=b"")
                self.assertEqual(rc, 0, (dm, err))
                self.assertIn("systemctl reboot", r.called())
                self.assertIn(lines[1], r.read(conf))
            finally:
                r.close()

    def test_relogin_refused_when_someone_is_logged_in(self):
        for dm, files, conf, lines, unit in self.CASES:
            r = Root(dm=dm, conf=None, files=files, sessions="user")
            try:
                before = r.read(conf) if os.path.exists(r.p(conf)) else None
                rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"")
                self.assertEqual(rc, 3, dm)
                self.assertEqual(r.read(conf) if os.path.exists(r.p(conf)) else None, before)
                self.assertNotIn("restart", r.called())
            finally:
                r.close()

    def test_failed_restart_puts_the_files_back(self):
        for dm, files, conf, lines, unit in self.CASES:
            r = Root(dm=dm, conf=None, files=files, systemctl_rc=1)
            try:
                before = r.read(conf) if os.path.exists(r.p(conf)) else None
                rc, out, err = r.run("enable-once", "--mode", "relogin", stdin=b"pw\n")
                self.assertEqual(rc, 1, dm)
                self.assertEqual(r.read(conf) if os.path.exists(r.p(conf)) else None, before, dm)
                self.assertFalse(os.path.exists(r.p("/var/lib/mcpgw/autologin-once.cred")))
            finally:
                r.close()

    def test_greetd_relogin_removes_the_runfile(self):
        # greetd runs initial_session only when its runfile is missing; after a crash it is still there
        files = dict(GREETD_FILES, **{"/run/greetd.run": ""})
        r = Root(dm="greetd", conf=None, files=files)
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            self.assertFalse(os.path.exists(r.p("/run/greetd.run")))
        finally:
            r.close()

    def test_greetd_replaces_an_existing_initial_session_and_restores_it(self):
        toml = GREETD_TOML + '\n[initial_session]\ncommand = "other"\nuser = "bob"\n'
        r = Root(dm="greetd", conf=None, files={"/etc/greetd/config.toml": toml})
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            text = r.read("/etc/greetd/config.toml")
            self.assertEqual(text.count("[initial_session]"), 1)
            self.assertNotIn('user = "bob"', text)
            self.assertIn("[default_session]", text)
            r.run("reset")
            self.assertEqual(r.read("/etc/greetd/config.toml"), toml)
        finally:
            r.close()

    def test_reset_after_the_login_screen_changed(self):
        # armed under SDDM, then the computer moved to GDM: reset still removes SDDM's one-time file
        r = Root(dm="sddm", conf="/etc/gdm3/custom.conf", files=SDDM_FILES)
        try:
            r.run("enable-once", "--mode", "relogin", stdin=b"")
            os.unlink(r.p("/etc/systemd/system/display-manager.service"))
            os.symlink("/usr/lib/systemd/system/gdm3.service", r.p("/etc/systemd/system/display-manager.service"))
            r.run("reset")
            self.assertFalse(os.path.exists(r.p("/etc/sddm.conf.d/zz-mcpgw-autologin.conf")))
            self.assertEqual(r.read("/etc/gdm3/custom.conf"), CUSTOM)
        finally:
            r.close()

    def test_dry_run_needs_root(self):
        r = Root(dm="sddm", conf=None, files=SDDM_FILES)
        try:
            env = dict(os.environ, MCPGW_REBOOT_ONCE_DRY="1")
            p = subprocess.run([sys.executable, "-I", BACKEND, "--root", r.dir, "enable-once", "--mode", "reboot"],
                               input=b"", capture_output=True, env=env, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertIn(b"dry run: restored", p.stdout)
            self.assertNotIn("reboot", r.called())
            self.assertFalse(os.path.exists(r.p("/etc/sddm.conf.d/zz-mcpgw-autologin.conf")))
        finally:
            r.close()


FAKE_SUDO = r"""#!/bin/sh
# fake sudo for the guard tests: skips options, then runs the command as its child (real sudo stays the parent of
# the command too). FAKE_SUDO_PTY=1 starts a second sudo with the same argv first (sudo's use_pty monitor).
if [ "${FAKE_SUDO_PTY:-}" = 1 ]; then FAKE_SUDO_PTY=2 "$0" "$@"; exit $?; fi
while [ $# -gt 0 ]; do
  case "$1" in --) shift; break ;; -p|-u) shift 2 ;; -*) shift ;; *) break ;; esac
done
"$@"
"""
FAKE_BROKER = r"""import subprocess, sys
# argv: sudo_broker.py serve CMD...
sys.exit(subprocess.run(sys.argv[2:]).returncode)
"""
HELPER = """#!/bin/bash
python3 -I {backend} guard
echo "guard=$?"
"""


class Guard(unittest.TestCase):
    """The block on real process chains. The helper is allowed by its exact path only (MCPGW_GUARD_TEST_ALLOWED)."""

    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="mcpgw-guard-")
        cls.bin = os.path.join(cls.dir, "bin")
        os.makedirs(cls.bin)
        write(os.path.join(cls.bin, "sudo"), FAKE_SUDO, 0o755)
        cls.sudo = os.path.join(cls.bin, "sudo")
        cls.broker = os.path.join(cls.dir, "lib", "sudo_broker.py")
        write(cls.broker, FAKE_BROKER)
        cls.helper = os.path.join(cls.dir, "sbin", "mcpgw-reboot-once")
        write(cls.helper, HELPER.format(backend=shlex.quote(BACKEND)), 0o755)
        cls.link = os.path.join(cls.dir, "link-to-helper")
        os.symlink(cls.helper, cls.link)
        cls.copy = os.path.join(cls.dir, "copy-of-helper")
        shutil.copy2(cls.helper, cls.copy)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def chain(self, *cmd, broker=True, pty=False):
        env = dict(os.environ, MCPGW_GUARD_TEST="1", MCPGW_GUARD_TEST_ALLOWED=self.helper,
                   MCPGW_GUARD_TEST_UID=str(os.getuid()), PATH=self.bin + ":/usr/bin:/bin")
        if pty:
            env["FAKE_SUDO_PTY"] = "1"
        argv = ([sys.executable, "-I", self.broker, "serve"] if broker else []) + list(cmd)
        r = subprocess.run(argv, env=env, capture_output=True, timeout=60, cwd=self.dir)
        out = r.stdout.decode() + r.stderr.decode()
        m = re.search(r"guard=(\d+)", out)
        return (int(m.group(1)) if m else None), out

    def allowed(self, *cmd, **kw):
        rc, out = self.chain(*cmd, **kw)
        self.assertEqual(rc, 0, out)

    def refused(self, *cmd, **kw):
        rc, out = self.chain(*cmd, **kw)
        self.assertEqual(rc, 77, out)
        self.assertIn("refused", out)

    def test_dedicated_action_passes(self):
        self.allowed(self.sudo, "-S", "-k", "-p", "", "--", self.helper)

    def test_dedicated_action_with_use_pty_passes(self):
        self.allowed(self.sudo, "-S", "-k", "-p", "", "--", self.helper, pty=True)

    def test_plain_sudo_run_full_path(self):
        self.refused(self.sudo, "-S", "-k", "-p", "", "--", "/bin/bash", "-c", self.helper)

    def test_plain_sudo_run_with_use_pty(self):
        self.refused(self.sudo, "-S", "-k", "-p", "", "--", "/bin/bash", "-c", self.helper, pty=True)

    def test_exec_in_bash(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", "exec " + self.helper)

    def test_sh_c(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", f"sh -c '{self.helper}'")

    def test_env(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", "env FOO=1 " + self.helper)

    def test_relative_path(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", "cd sbin && ./mcpgw-reboot-once")

    def test_relative_path_straight_to_sudo(self):
        self.refused(self.sudo, "--", "sbin/mcpgw-reboot-once")

    def test_symlink(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", self.link)

    def test_symlink_straight_to_sudo(self):
        self.refused(self.sudo, "--", self.link)

    def test_copy(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", self.copy)

    def test_sudo_in_sudo(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", f"{self.sudo} -S -k -p '' -- {self.helper}")

    def test_sudo_in_sudo_with_exec(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", f"exec {self.sudo} -- {self.helper}")

    def test_with_arguments(self):
        self.refused(self.sudo, "--", self.helper, "extra")

    def test_not_from_the_broker(self):
        self.refused(self.sudo, "-S", "-k", "-p", "", "--", self.helper, broker=False)

    def test_not_under_sudo(self):
        self.refused(self.helper, broker=True)

    def test_empty_argument(self):
        # an empty argument is still an argument (the command line used to be read without empty ones)
        self.refused(self.sudo, "--", self.helper, "")

    # Spellings the broker's text check cannot see (tests/unit_reboot_block.py, NOT_SEEN_BY_TEXT): this layer stops
    # them, because sudo was asked to run /bin/bash -c ..., never the helper itself.
    def test_variables(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", "a=mcpgw-reb; b=oot-once; sbin/$a$b")

    def test_base64(self):
        import base64
        enc = base64.b64encode(self.helper.encode()).decode()
        self.refused(self.sudo, "--", "/bin/bash", "-c", f"$(echo {enc} | base64 -d)")

    def test_python_execv(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c",
                     f"python3 -c 'import os; os.execv(\"{self.helper}\", [\"{self.helper}\"])'")

    def test_find_exec(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", "find sbin -name 'mcpgw-reb*' -exec {} \\;")

    def test_xargs(self):
        self.refused(self.sudo, "--", "/bin/bash", "-c", f"echo {self.helper} | xargs nice")

    def test_hard_link(self):
        hard = os.path.join(self.dir, "hard-link")
        if not os.path.exists(hard):
            os.link(self.helper, hard)
        self.refused(self.sudo, "--", hard)                     # same file, another path

    def test_detached_double_fork(self):
        # setsid -f: the helper is reparented away from sudo (to init or a subreaper), so it is not under sudo
        rc, out = self.chain(self.sudo, "--", "/bin/bash", "-c", f"setsid -f {self.helper}; sleep 1")
        self.assertEqual(rc, 77, out)

    def test_sudo_target_parsing(self):
        self.assertEqual(B._sudo_target(["sudo", "-S", "-k", "-p", "", "--", "/x"]), ["/x"])
        self.assertEqual(B._sudo_target(["sudo", "-u", "root", "/x", "a"]), ["/x", "a"])
        self.assertEqual(B._sudo_target(["sudo", "/bin/bash", "-c", "/x"]), ["/bin/bash", "-c", "/x"])


class Wrappers(unittest.TestCase):
    def test_wrappers_run_the_guard_first(self):
        for name in ("mcpgw-reboot-once", "mcpgw-relogin-once"):
            src = open(os.path.join(D, name)).read()
            g = src.index("mcpgw-login-backend guard")
            first_action = min(i for i in (src.find("install -d"), src.find("exec /usr/bin/python3 -I "
                                "/usr/local/sbin/mcpgw-login-backend enable-once")) if i > 0)
            self.assertLess(g, first_action, name)
            self.assertEqual(subprocess.run(["bash", "-n", os.path.join(D, name)]).returncode, 0)

    def test_root_refuses_test_root(self):
        if os.getuid() != 0:
            self.skipTest("needs root")


if __name__ == "__main__":
    unittest.main(verbosity=1)
