#!/usr/bin/env python3
"""The block, first layer: plain sudo_run never reaches the reboot/log-in helpers, bypass or not, by any spelling the
broker can see in the command text. (The second layer, the helpers' own guard on the process chain, is tested in
tests/unit_login_backend.py.) No root, no real sudo.

    python3 -I tests/unit_reboot_block.py
"""
import atexit
import shutil
import importlib.util
import os
import tempfile
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TMP = tempfile.mkdtemp(prefix="mcpgw-block-")
atexit.register(shutil.rmtree, TMP, ignore_errors=True)
os.environ.update(MCPGW_HOME=os.path.join(TMP, "home"), MCPGW_SUDO_TEST_OWNER_OK="1")
os.makedirs(os.environ["MCPGW_HOME"], exist_ok=True)
BIN = os.path.join(TMP, "bin")
os.makedirs(BIN)
with open(os.path.join(BIN, "sudo"), "w") as f:
    f.write('#!/usr/bin/env bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; --) shift; break;;'
            ' *) break;; esac; done\nIFS= read -r pw\n[ "$pw" = testpw ] || exit 1\necho RAN >> "$FAKE_RAN"\n'
            'exec "$@"\n')
os.chmod(os.path.join(BIN, "sudo"), 0o755)
os.environ["PATH"] = BIN + ":" + os.environ["PATH"]
os.environ["FAKE_RAN"] = os.path.join(TMP, "ran")

spec = importlib.util.spec_from_file_location("sudo_broker", os.path.join(REPO, "gateway", "sudo_broker.py"))
sb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(sb)

BLOCKED = [
    "/usr/local/sbin/mcpgw-reboot-once",
    "mcpgw-reboot-once",
    "cd /usr/local/sbin && ./mcpgw-reboot-once",
    "sh -c '/usr/local/sbin/mcpgw-reboot-once'",
    "env A=1 /usr/local/sbin/mcpgw-reboot-once",
    "sudo /usr/local/sbin/mcpgw-reboot-once",
    "sudo -i mcpgw-reboot-once",
    "exec /usr/local/sbin/mcpgw-reboot-once </dev/null",
    "/usr/local/sbin/mcpgw-\"reboot\"-once",
    "/usr/local/sbin/mcpgw-'reboot'-once",
    "/usr/local/sbin/mcpgw\\-reboot\\-once",
    "/usr/local/sbin/mcpgw-reb*",
    "/usr/local/sbin/mcpgw-reboot-o?ce",
    "/usr/local/sbin/mcpgw-[r]eboot-once",
    "/usr/local/sbin/*",
    "/usr/local/*/mcpgw-reboot-once",
    "/usr/local/sbin/mcpgw-{reboot,x}-once",
    "ln -s /usr/local/sbin/mcpgw-reboot-once /tmp/r && /tmp/r",
    "cp /usr/local/sbin/mcpgw-reboot-once /tmp/r; /tmp/r",
    "bash -c \"$(cat /usr/local/sbin/mcpgw-reboot-once)\"",
    "/usr/local/sbin/mcpgw-relogin-once",
    "python3 -I /usr/local/sbin/mcpgw-login-backend enable-once --mode relogin",
    "/usr/local/sbin/mcpgw-autologin-reset",
    "x=$'mcpgw-reboot-once'; $x",
    "nice -n 5 mcpgw-relogin-once",
]
# The text check cannot see these (a variable, an encoding, another program building the path). It is only the
# friendly first layer; the helpers' own guard stops each of them (tests/unit_login_backend.py Guard, same names).
NOT_SEEN_BY_TEXT = [
    "a=mcpgw-reb; b=oot-once; /usr/local/sbin/$a$b",
    "$(echo L3Vzci9sb2NhbC9zYmluL21jcGd3LXJlYm9vdC1vbmNl | base64 -d)",
    "python3 -c 'import os; p=\"/usr/local/sbin/mcpgw-\"+\"reboot-once\"; os.execv(p,[p])'",
]
ALLOWED = [
    "apt install libfuse2t64",
    "systemctl status gdm3",
    "ls /usr/local/sbin",
    "ls /var/lib/mcpgw",
    "cat /etc/mcpgw/autologin-user",
    "rm -f /tmp/*.log",
    "journalctl -t mcpgw-reboot",          # a different name: not a helper
    "echo reboot-once",
]


class TextCheck(unittest.TestCase):
    def test_blocked_spellings(self):
        for c in BLOCKED:
            self.assertIsNotNone(sb.blocked_helper(c), c)

    def test_normal_commands_pass(self):
        for c in ALLOWED:
            self.assertIsNone(sb.blocked_helper(c), c)

    def test_what_the_text_check_cannot_see(self):
        # an honest list of its limits: if one of these starts being caught, move it to BLOCKED
        for c in NOT_SEEN_BY_TEXT:
            self.assertIsNone(sb.blocked_helper(c), c)

    def test_installed_copy_and_new_spellings(self):
        for c in ("/usr/local/lib/mcpgw/reboot-once/mcpgw-reboot-once",
                  "bash /usr/local/lib/mcpgw/reboot-once/mcpgw-relogin-once",
                  "MCPGW_REBOOT_ONCE_DRY=1 mcpgw-reboot-once",
                  "systemd-run /usr/local/sbin/mcpgw-reboot-once",
                  "echo /usr/local/sbin/mcpgw-reboot-once | at now",
                  "setsid -f mcpgw-relogin-once",
                  "find /usr/local/sbin -name 'mcpgw-reb??t-once' -exec {} \\;",
                  "ls /usr/local/sbin/mcpgw-* | xargs nice"):
            self.assertIsNotNone(sb.blocked_helper(c), c)

    def test_every_installed_root_helper_is_on_the_list(self):
        # a future helper of this kind: install.sh puts it in /usr/local/sbin, and then it has to be on the list
        import re as _re
        inst = open(os.path.join(REPO, "scripts", "linux", "reboot-once", "install.sh")).read()
        names = set(_re.findall(r"/usr/local/sbin/(mcpgw-[a-z-]+)", inst))
        self.assertTrue(names)
        self.assertEqual(names - set(sb.BLOCKED_HELPERS), set())
        lb = open(os.path.join(REPO, "scripts", "linux", "reboot-once", "mcpgw-login-backend")).read()
        wrappers = set(_re.findall(r'"/usr/local/sbin/(mcpgw-[a-z-]+)"', lb.split("WRAPPERS = ", 1)[1].split("\n", 1)[0]))
        self.assertEqual(wrappers, {"mcpgw-reboot-once", "mcpgw-relogin-once"})
        self.assertEqual(wrappers - set(sb.BLOCKED_HELPERS), set())

    def test_brace_expand(self):
        self.assertEqual(sb._brace_expand("a{b,c}d"), ["abd", "acd"])


class Submit(unittest.TestCase):
    """submit() refuses before asking the phone, and even with bypass on and the password held."""

    def setUp(self):
        self.b = sb.Broker()
        if os.path.exists(os.environ["FAKE_RAN"]):
            os.unlink(os.environ["FAKE_RAN"])

    def test_refused_without_bypass(self):
        r = self.b.submit("/usr/local/sbin/mcpgw-reboot-once", TMP, 5, "run", "test")
        self.assertIn("blocked", r["error"])
        self.assertEqual(self.b.pending, {})          # nothing was put on the phone

    def test_refused_with_bypass_and_password_held(self):
        self.b.remember("testpw")
        self.b.bypass = True
        r = self.b.submit("sh -c 'mcpgw-relogin-once'", TMP, 5, "run", "test")
        self.assertIn("blocked", r["error"])
        self.assertFalse(os.path.exists(os.environ["FAKE_RAN"]))   # sudo never ran

    def test_normal_command_runs_with_bypass(self):
        self.b.remember("testpw")
        self.b.bypass = True
        r = self.b.submit("echo hi", TMP, 5, "run", "test")
        self.assertEqual((r.get("exit_code"), r.get("approved_by")), (0, "bypass"))

    def test_blocked_is_logged(self):
        self.b.submit("/usr/local/sbin/mcpgw-reboot-once", TMP, 5, "run", "test")
        last = sb.read_log(1)[-1]
        self.assertEqual(last["how"], "blocked")


if __name__ == "__main__":
    unittest.main(verbosity=1)
