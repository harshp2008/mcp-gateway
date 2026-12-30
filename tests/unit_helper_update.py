#!/usr/bin/env python3
"""Unit tests for gateway/helper_update.py and `mcp-gateway update status|helper`.

Uses temporary HOME, MCPGW_HOME, sudo helper, root helper dirs and a fake command runner.
No network, never touches the real home directory or real systemd.

    python3 -I tests/unit_helper_update.py
"""
import importlib.util
import os
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")


def load_hu():
    spec = importlib.util.spec_from_file_location("helper_update", os.path.join(REPO, "gateway", "helper_update.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


hu = load_hu()


def write(path, content, mode=0o755):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    mode_flag = "wb" if isinstance(content, (bytes, bytearray)) else "w"
    with open(path, mode_flag) as f:
        f.write(content)
    os.chmod(path, mode)
    return path


def read_bytes(path):
    with open(path, "rb") as f:
        return f.read()


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class FakeRunner:
    def __init__(self, active_seq=None, restart_rc=0, backend_rc=0):
        self.calls = []
        self.active_seq = list(active_seq if active_seq is not None else ["active"])
        self.restart_rc = restart_rc
        self.backend_rc = backend_rc

    def __call__(self, cmd):
        self.calls.append(list(cmd))
        if cmd[:3] == ["systemctl", "--user", "restart"]:
            return subprocess.CompletedProcess(cmd, self.restart_rc, "", "" if self.restart_rc == 0 else "boom")
        if cmd[:3] == ["systemctl", "--user", "is-active"]:
            state = self.active_seq.pop(0) if self.active_seq else "active"
            rc = 0 if state == "active" else 3
            return subprocess.CompletedProcess(cmd, rc, state + "\n", "")
        if "backend" in cmd and "restart" in cmd and "sudo" in cmd:
            return subprocess.CompletedProcess(cmd, self.backend_rc, "", "" if self.backend_rc == 0 else "gateway down")
        return subprocess.CompletedProcess(cmd, 1, "", f"unexpected command: {cmd}")


class Sandbox:
    def __init__(self):
        self.root = tempfile.mkdtemp(prefix="mcpgw-helper-upd-")
        self.user_home = os.path.join(self.root, "user")
        self.mcpgw_home = os.path.join(self.root, "mcpgw")
        self.current_dir = os.path.join(self.mcpgw_home, "current")
        self.sudo_src_dir = os.path.join(self.current_dir, "gateway")
        self.sudo_dir = os.path.join(self.user_home, ".local", "lib", "mcpgw-sudo")
        self.prev_dir = os.path.join(self.sudo_dir, "previous")
        self.root_src_dir = os.path.join(self.current_dir, "scripts", "linux", "reboot-once")
        self.root_sbin_dir = os.path.join(self.root, "sbin")
        self.root_lib_dir = os.path.join(self.root, "lib", "mcpgw")
        self.fakebin = os.path.join(self.root, "fakebin")
        self.root_conf = os.path.join(self.root, "etc", "mcpgw-sudo.conf")
        self.root_broker_dir = os.path.join(self.root, "lib", "mcpgw-sudo")
        os.makedirs(self.user_home, exist_ok=True)
        os.makedirs(self.mcpgw_home, exist_ok=True)
        write(os.path.join(self.fakebin, "systemctl"), "#!/bin/sh\necho inactive\nexit 3\n", 0o755)

    def cleanup(self):
        # Ensure unreadable test files can be removed.
        for dp, dns, fns in os.walk(self.root):
            for n in dns:
                p = os.path.join(dp, n)
                if not os.path.islink(p):
                    try:
                        os.chmod(p, 0o755)
                    except OSError:
                        pass
            for n in fns:
                p = os.path.join(dp, n)
                if not os.path.islink(p):
                    try:
                        os.chmod(p, 0o644)
                    except OSError:
                        pass
        shutil.rmtree(self.root, ignore_errors=True)

    def kw(self, **overrides):
        d = {
            "mcpgw_home": self.mcpgw_home,
            "current_dir": self.current_dir,
            "sudo_src_dir": self.sudo_src_dir,
            "sudo_dir": self.sudo_dir,
            "prev_dir": self.prev_dir,
            "root_src_dir": self.root_src_dir,
            "root_sbin_dir": self.root_sbin_dir,
            "root_lib_dir": self.root_lib_dir,
            "user_home": self.user_home,
            "expected_uid": os.getuid(),
            "cli_path": os.path.join(self.mcpgw_home, "bin", "mcp-gateway"),
            "root_conf": self.root_conf,
            "root_broker_dir": self.root_broker_dir,
        }
        d.update(overrides)
        return d

    def install_sudo_current(self, broker="VERSION = '2'\n", mcp="MCP = '1'\n", crash="CRASH = '1'\n", version="0.8.0"):
        if version is not None:
            write(os.path.join(self.current_dir, "VERSION"), version + "\n", 0o644)
        if broker is not None:
            write(os.path.join(self.sudo_src_dir, "sudo_broker.py"), broker, 0o644)
        if mcp is not None:
            write(os.path.join(self.sudo_src_dir, "sudo_mcp.py"), mcp, 0o644)
        if crash is not None:
            write(os.path.join(self.sudo_src_dir, "crash_login.py"), crash, 0o644)

    def install_sudo_local(self, broker="VERSION = '1'\n", mcp="MCP = '1'\n", crash="CRASH = '1'\n", marker=None):
        if broker is not None:
            write(os.path.join(self.sudo_dir, "sudo_broker.py"), broker, 0o755)
        if mcp is not None:
            write(os.path.join(self.sudo_dir, "sudo_mcp.py"), mcp, 0o755)
        if crash is not None:
            write(os.path.join(self.sudo_dir, "crash_login.py"), crash, 0o755)
        if marker is not None:
            write(os.path.join(self.sudo_dir, hu.MARKER_NAME), marker + "\n", 0o644)

    def install_root_pair(self, src_ver="v1", dst_ver="v1", skip_dst=()):
        for name in hu.ROOT_SBIN_FILES:
            write(os.path.join(self.root_src_dir, name), f"# {name} {src_ver}\n", 0o755)
            if name not in skip_dst:
                write(os.path.join(self.root_sbin_dir, name), f"# {name} {dst_ver}\n", 0o755)
        write(os.path.join(self.root_src_dir, "install.sh"), f"# install {src_ver}\n", 0o755)
        write(os.path.join(self.root_src_dir, "pam_mcpgw_autologin.c"), f"/* {src_ver} */\n", 0o644)
        for name in list(hu.ROOT_SBIN_FILES) + ["install.sh", "pam_mcpgw_autologin.c"]:
            if f"reboot-once/{name}" not in skip_dst:
                write(os.path.join(self.root_lib_dir, "reboot-once", name),
                      read_bytes(os.path.join(self.root_src_dir, name)).replace(src_ver.encode(), dst_ver.encode()),
                      0o644)

    def env(self):
        return {
            "HOME": self.user_home,
            "MCPGW_HOME": self.mcpgw_home,
            "MCPGW_PORT": str(free_port()),
            "PATH": self.fakebin + ":/usr/bin:/bin",
            "NO_COLOR": "1",
            "MCPGW_TEST_ROOT_BROKER_CONF": self.root_conf,
        }

    def make_root_owned(self, broker="VERSION = '1'\n", mcp="MCP = '1'\n", crash="CRASH = '1'\n"):
        """The root-owned broker as scripts/linux/root-broker/install.sh leaves it (in the sandbox)."""
        write(self.root_conf, "tester\n", 0o644)
        for name, data in (("sudo_broker.py", broker), ("sudo_mcp.py", mcp), ("crash_login.py", crash)):
            write(os.path.join(self.root_broker_dir, name), data, 0o644)


class HelperStatusTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_not_installed(self):
        self.sb.install_sudo_current()
        st = hu.status(**self.sb.kw())
        self.assertEqual(st["sudo"]["status"], "not-installed")
        self.assertEqual(st["root"]["status"], "not-installed")
        txt = "\n".join(hu.format_status(st))
        self.assertIn("sudo helper: not installed", txt)
        self.assertIn("root helpers: not installed", txt)

    def test_up_to_date(self):
        self.sb.install_sudo_current(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        self.sb.install_root_pair("v1", "v1")
        st = hu.status(**self.sb.kw())
        self.assertEqual(st["sudo"]["status"], "up-to-date")
        self.assertEqual(st["root"]["status"], "up-to-date")
        txt = "\n".join(hu.format_status(st))
        self.assertIn("sudo helper: up to date", txt)
        self.assertIn("root helpers: up to date", txt)

    def test_behind_shows_one_command(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 1\n", crash="C = 1\n")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash=None)
        self.sb.install_root_pair("v2", "v1")
        st = hu.status(**self.sb.kw())
        self.assertEqual(st["sudo"]["status"], "behind")
        self.assertEqual(st["sudo"]["command"], "mcp-gateway update helper")
        self.assertIn("sudo_broker.py", st["sudo"]["changed"])
        self.assertIn("crash_login.py", st["sudo"]["missing"])
        self.assertEqual(st["root"]["status"], "behind")
        self.assertIn("sudo bash ", st["root"]["command"])
        self.assertIn("install.sh", st["root"]["command"])
        txt = "\n".join(hu.format_status(st))
        self.assertIn("run: mcp-gateway update helper", txt)
        self.assertIn("run: sudo bash ", txt)

    def test_root_missing_new_file_is_behind(self):
        self.sb.install_root_pair("v1", "v1", skip_dst=("mcpgw-relogin-once",))
        st = hu.status(**self.sb.kw())
        self.assertEqual(st["root"]["status"], "behind")
        self.assertIn("mcpgw-relogin-once", st["root"]["missing"])

    def test_root_unreadable_is_cannot_check(self):
        self.sb.install_root_pair("v1", "v1")
        p = os.path.join(self.sb.root_sbin_dir, "mcpgw-reboot-once")
        if os.geteuid() != 0:
            os.chmod(p, 0o000)
            st = hu.status(**self.sb.kw())
            self.assertEqual(st["root"]["status"], "cannot-check")
            self.assertIn("cannot check", "\n".join(hu.format_status(st)))
        else:
            # Running as root ignores chmod 0o000: test symlink (non-regular file) instead.
            os.unlink(p)
            os.symlink("/nonexistent-target", p)
            st = hu.status(**self.sb.kw())
            self.assertEqual(st["root"]["status"], "cannot-check")

    def test_no_current_dir_is_cannot_check(self):
        self.sb.install_sudo_local()
        st = hu.status(**self.sb.kw())
        self.assertEqual(st["sudo"]["status"], "cannot-check")

    def test_root_owned_sudo_behind_has_no_update_helper_command(self):
        self.sb.install_sudo_current(broker="B = 2\n")
        self.sb.install_sudo_local(broker="B = 1\n")
        st = hu.status(**self.sb.kw(expected_uid=os.getuid() + 1))
        self.assertEqual(st["sudo"]["status"], "behind")
        self.assertEqual(st["sudo"]["command"], "")
        self.assertIn("re-run its installer", st["sudo"]["detail"])


class RootOwnedBrokerTests(unittest.TestCase):
    """0.7.6 on the old laptop (30 Dec): with the root-owned broker, update status said "behind" for the old user-level
    copy and offered update helper, which would have restarted the disabled user broker."""

    def setUp(self):
        self.sb = Sandbox()
        self.sb.install_sudo_current(broker="B = 2\n")
        self.sb.install_sudo_local(broker="B = 1\n")          # the old user-level copy, left behind by the installer

    def tearDown(self):
        self.sb.cleanup()

    def test_status_compares_the_root_copy_and_offers_no_command(self):
        self.sb.make_root_owned(broker="B = 1\n")
        st = hu.status(**self.sb.kw())["sudo"]
        self.assertEqual(st["status"], "behind")
        self.assertEqual(st["changed"], ["sudo_broker.py"])
        self.assertEqual(st["command"], "")
        self.assertTrue(st["root_owned"])
        self.assertIn("root-broker/install.sh", st["detail"])
        lines = "\n".join(hu.format_status(hu.status(**self.sb.kw())))
        self.assertNotIn("run: mcp-gateway update helper", lines)
        self.assertIn("root-broker/install.sh", lines)

    def test_status_up_to_date_when_the_root_copy_matches(self):
        self.sb.make_root_owned(broker="B = 2\n")
        st = hu.status(**self.sb.kw())["sudo"]
        self.assertEqual(st["status"], "up-to-date")
        self.assertIn("root-owned", st["detail"])

    def test_update_is_refused_and_nothing_is_touched(self):
        self.sb.make_root_owned()
        runner, errs = FakeRunner(), []
        before = read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py"))
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("root-owned", errs[0])
        self.assertEqual(runner.calls, [])                    # no systemctl restart of the user broker
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), before)
        self.assertFalse(os.path.exists(self.sb.prev_dir))

    def test_rollback_is_refused(self):
        self.sb.make_root_owned()
        runner, errs = FakeRunner(), []
        rc = hu.rollback_helper(run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("root-owned", errs[0])
        self.assertEqual(runner.calls, [])

    def test_root_helpers_not_offered_from_a_release_that_does_not_know_the_root_broker(self):
        self.sb.make_root_owned()
        self.sb.install_root_pair(src_ver="v1", dst_ver="v1")
        mark = hu.ROOT_BROKER_MARK.decode()
        write(os.path.join(self.sb.root_sbin_dir, "mcpgw-login-backend"), f"ROOT_BROKER = '{mark}'\n", 0o755)
        st = hu.status(**self.sb.kw())["root"]
        self.assertEqual(st["status"], "cannot-check")
        self.assertEqual(st["command"], "")
        self.assertIn("do not reinstall", st["detail"])
        # a release whose backend knows it is offered as usual
        write(os.path.join(self.sb.root_src_dir, "mcpgw-login-backend"), f"ROOT_BROKER = '{mark}'  # newer\n", 0o755)
        st = hu.status(**self.sb.kw())["root"]
        self.assertEqual(st["status"], "behind")
        self.assertIn("install.sh", st["command"])

    def test_without_the_marker_nothing_changes(self):
        st = hu.status(**self.sb.kw())["sudo"]
        self.assertEqual(st["status"], "behind")
        self.assertEqual(st["command"], "mcp-gateway update helper")

    def test_cli_update_status_on_a_root_owned_computer(self):
        self.sb.make_root_owned(broker="B = 1\n")
        r = subprocess.run([sys.executable, "-I", CLI, "update", "status"],
                           env=self.sb.env(), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("sudo helper: behind", r.stdout)
        self.assertNotIn("run: mcp-gateway update helper", r.stdout)
        self.assertIn("root-broker/install.sh", r.stdout)


class HelperUpdateTests(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox()

    def tearDown(self):
        self.sb.cleanup()

    def test_refuses_when_not_installed(self):
        self.sb.install_sudo_current()
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("not installed", errs[0])
        self.assertEqual(runner.calls, [])

    def test_refuses_when_broker_is_symlink(self):
        self.sb.install_sudo_current()
        os.makedirs(self.sb.sudo_dir, exist_ok=True)
        target = write(os.path.join(self.sb.root, "real_broker.py"), "X = 1\n")
        os.symlink(target, os.path.join(self.sb.sudo_dir, "sudo_broker.py"))
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("not a plain file", errs[0])
        self.assertEqual(runner.calls, [])

    def test_refuses_when_sudo_dir_is_symlink(self):
        self.sb.install_sudo_current()
        real_dir = os.path.join(self.sb.root, "outside")
        write(os.path.join(real_dir, "sudo_broker.py"), "X = 1\n")
        os.makedirs(os.path.dirname(self.sb.sudo_dir), exist_ok=True)
        os.symlink(real_dir, self.sb.sudo_dir)
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("not a plain directory", errs[0])
        self.assertEqual(runner.calls, [])

    def test_refuses_when_outside_user_home(self):
        self.sb.install_sudo_current()
        outside = os.path.join(self.sb.root, "other-place", "mcpgw-sudo")
        write(os.path.join(outside, "sudo_broker.py"), "X = 1\n")
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw(sudo_dir=outside))
        self.assertEqual(rc, 1)
        self.assertIn("outside your home directory", errs[0])
        self.assertEqual(runner.calls, [])

    def test_refuses_when_wrong_uid(self):
        self.sb.install_sudo_current()
        self.sb.install_sudo_local()
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw(expected_uid=os.getuid() + 1))
        self.assertEqual(rc, 1)
        self.assertIn("re-run its installer", errs[0])
        self.assertEqual(runner.calls, [])

    def test_refuses_broken_syntax_before_writing_any(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="def broken(:\n", crash="C = 2\n")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("does not compile", errs[0])
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_mcp.py")), b"M = 1\n")
        self.assertFalse(os.path.exists(self.sb.prev_dir))
        self.assertEqual(runner.calls, [])

    def test_refuses_silent_downgrade_even_with_yes(self):
        self.sb.install_sudo_current(broker="B = 2\n", version="0.7.4")
        self.sb.install_sudo_local(broker="B = 1\n", marker="0.7.5")
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("downgrade", errs[0])
        self.assertIn("0.7.4", errs[0])
        self.assertIn("0.7.5", errs[0])
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(runner.calls, [])

    def test_refuses_marker_when_current_version_missing(self):
        self.sb.install_sudo_current(broker="B = 2\n", version=None)
        self.sb.install_sudo_local(broker="B = 1\n", marker="0.7.5")
        runner = FakeRunner()
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("no valid VERSION", errs[0])
        self.assertEqual(runner.calls, [])

    def test_confirm_decline_and_accept(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 1\n", crash="C = 1\n")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner()
        outs = []
        rc = hu.update_helper(yes=False, input_fn=lambda _: "n", run=runner, out=outs.append, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(runner.calls, [])
        rc = hu.update_helper(yes=False, input_fn=lambda _: "y", run=runner, out=outs.append, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 2\n")

    def test_update_broker_only_skips_backend_restart(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 1\n", crash="C = 1\n", version="0.8.0")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner()
        outs = []
        rc = hu.update_helper(yes=True, run=runner, out=outs.append, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 2\n")
        self.assertEqual(read_bytes(os.path.join(self.sb.prev_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(open(os.path.join(self.sb.sudo_dir, hu.MARKER_NAME)).read().strip(), "0.8.0")
        self.assertEqual(runner.calls, [
            ["systemctl", "--user", "restart", hu.SUDO_UNIT],
            ["systemctl", "--user", "is-active", hu.SUDO_UNIT],
        ])
        mode = stat.S_IMODE(os.lstat(os.path.join(self.sb.sudo_dir, "sudo_broker.py")).st_mode)
        self.assertEqual(mode, 0o755)

    def test_update_with_mcp_change_restarts_backend(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 2\n", crash="C = 1\n", version="0.8.0")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner()
        rc = hu.update_helper(yes=True, run=runner, out=lambda _: None, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(len(runner.calls), 3)
        self.assertEqual(runner.calls[2][-3:], ["backend", "restart", "sudo"])

    def test_already_up_to_date_no_restart(self):
        self.sb.install_sudo_current(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner()
        outs = []
        rc = hu.update_helper(yes=True, run=runner, out=outs.append, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertIn("already up to date", outs[0])
        self.assertEqual(runner.calls, [])
        self.assertFalse(os.path.exists(self.sb.prev_dir))

    def test_auto_rollback_when_unit_not_active(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 2\n", crash="C = 2\n", version="0.8.0")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash=None)
        runner = FakeRunner(active_seq=["failed", "active"])
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, out=lambda _: None, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_mcp.py")), b"M = 1\n")
        self.assertFalse(os.path.exists(os.path.join(self.sb.sudo_dir, "crash_login.py")))
        self.assertFalse(os.path.exists(os.path.join(self.sb.sudo_dir, hu.MARKER_NAME)))
        # Must restart twice (update attempt + rollback), and must NOT run backend restart sudo.
        self.assertEqual(runner.calls, [
            ["systemctl", "--user", "restart", hu.SUDO_UNIT],
            ["systemctl", "--user", "is-active", hu.SUDO_UNIT],
            ["systemctl", "--user", "restart", hu.SUDO_UNIT],
            ["systemctl", "--user", "is-active", hu.SUDO_UNIT],
        ])

    def test_backend_restart_failure_warns_without_rollback(self):
        self.sb.install_sudo_current(broker="B = 1\n", mcp="M = 2\n", crash="C = 1\n", version="0.8.0")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash="C = 1\n")
        runner = FakeRunner(backend_rc=1)
        errs = []
        rc = hu.update_helper(yes=True, run=runner, err=errs.append, out=lambda _: None, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_mcp.py")), b"M = 2\n")
        self.assertTrue(any("warning:" in e and "backend restart sudo" in e for e in errs), errs)

    def test_manual_rollback_restores_previous_and_marker(self):
        self.sb.install_sudo_current(broker="B = 2\n", mcp="M = 2\n", crash="C = 2\n", version="0.8.0")
        self.sb.install_sudo_local(broker="B = 1\n", mcp="M = 1\n", crash=None, marker="0.7.5")
        runner = FakeRunner()
        rc = hu.update_helper(yes=True, run=runner, out=lambda _: None, **self.sb.kw())
        self.assertEqual(rc, 0)
        runner2 = FakeRunner()
        rc = hu.rollback_helper(run=runner2, out=lambda _: None, **self.sb.kw())
        self.assertEqual(rc, 0)
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_broker.py")), b"B = 1\n")
        self.assertEqual(read_bytes(os.path.join(self.sb.sudo_dir, "sudo_mcp.py")), b"M = 1\n")
        self.assertFalse(os.path.exists(os.path.join(self.sb.sudo_dir, "crash_login.py")))
        self.assertEqual(open(os.path.join(self.sb.sudo_dir, hu.MARKER_NAME)).read().strip(), "0.7.5")
        self.assertEqual(len(runner2.calls), 3)
        self.assertEqual(runner2.calls[2][-3:], ["backend", "restart", "sudo"])

    def test_manual_rollback_without_backup_fails(self):
        self.sb.install_sudo_local()
        runner = FakeRunner()
        errs = []
        rc = hu.rollback_helper(run=runner, err=errs.append, **self.sb.kw())
        self.assertEqual(rc, 1)
        self.assertIn("no backup", errs[0])
        self.assertEqual(runner.calls, [])

    def test_cli_rejects_unknown_flag_with_suggestion(self):
        r = subprocess.run([sys.executable, "-I", CLI, "update", "helper", "--rollbak"],
                           env=self.sb.env(), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 2)
        self.assertIn("Did you mean '--rollback'", r.stderr)

    def test_cli_update_status_shows_helpers_section(self):
        self.sb.install_sudo_current(broker="B = 2\n")
        self.sb.install_sudo_local(broker="B = 1\n")
        for sub in ((), ("status",)):
            r = subprocess.run([sys.executable, "-I", CLI, "update", *sub],
                               env=self.sb.env(), capture_output=True, text=True, timeout=30)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("helpers:", r.stdout)
            self.assertIn("sudo helper: behind", r.stdout)
            self.assertIn("run: mcp-gateway update helper", r.stdout)
            self.assertIn("root helpers:", r.stdout)

    def test_cli_update_helper_help(self):
        r = subprocess.run([sys.executable, "-I", CLI, "update", "helper", "--help"],
                           env=self.sb.env(), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        for want in ("Usage:", "--yes", "--rollback", "Example:"):
            self.assertIn(want, r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=1)
