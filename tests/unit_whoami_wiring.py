#!/usr/bin/env python3
"""Unit tests (stdlib only): `mcp-gateway desktop` puts device_whoami into Claude Desktop and Claude Code.
Everything runs in a throwaway HOME with fake `ps`, `claude` and `claude-desktop`, so the real apps and
their configs are never seen or touched.

  python3 -I tests/unit_whoami_wiring.py
"""
import glob, json, os, shutil, subprocess, sys, tempfile, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")
NODE = {"name": "laptop-a", "role": "node", "backends": {}, "clients": ["claude-desktop"],
        "hub": {"url": "https://hub.example.ts.net:8766", "name": "hub", "device": "laptop-a"}}
OTHER = {"command": "/usr/bin/other", "args": ["mcp"]}
FAKE_CLAUDE = """#!/usr/bin/env python3
import json, os, sys
p = os.path.expanduser("~/.claude.json"); c = json.load(open(p)); a = sys.argv[1:]
s = c.setdefault("mcpServers", {})
if a[:2] == ["mcp", "add"]:
    if os.path.exists(os.path.expanduser("~/fail-add")):
        open(p, "w").write("torn"); sys.exit(1)
    cmd = a[a.index("--") + 1:]
    s[a[2]] = {"type": "stdio", "command": cmd[0], "args": cmd[1:], "env": {}}
elif a[:2] == ["mcp", "remove"]:
    s.pop(a[2], None)
json.dump(c, open(p, "w"))
"""


class Box:
    def __init__(self, settings, desktop=True, claude=True):
        self.args = (settings, desktop, claude)

    def __enter__(self):
        settings, desktop, claude = self.args
        self.root = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
        self.home = os.path.join(self.root, ".mcp-gateway")
        self.bin = os.path.join(self.root, "fakebin")
        os.makedirs(self.home); os.makedirs(self.bin)
        json.dump(settings, open(os.path.join(self.home, "settings.json"), "w"))
        self.script("ps", "#!/bin/sh\nexit 0\n")                       # no Claude Desktop is "running"
        self.desk = os.path.join(self.root, ".config", "Claude", "claude_desktop_config.json")
        if desktop:
            self.script("claude-desktop", "#!/bin/sh\nexit 0\n")
            os.makedirs(os.path.dirname(self.desk))
            json.dump({"mcpServers": {"other": OTHER}, "keep": 1}, open(self.desk, "w"))
        self.code = os.path.join(self.root, ".claude.json")
        if claude:
            self.script("claude", FAKE_CLAUDE)
            json.dump({"mine": 1}, open(self.code, "w"))
        return self

    def __exit__(self, *a):
        if subprocess.run(["findmnt", self.root], capture_output=True).returncode != 0:
            shutil.rmtree(self.root, ignore_errors=True)

    def script(self, name, text):
        p = os.path.join(self.bin, name)
        open(p, "w").write(text); os.chmod(p, 0o755)

    def cli(self, *a, home=None):
        py = os.path.dirname(shutil.which("python3"))
        env = {"HOME": self.root, "MCPGW_HOME": home or self.home, "PATH": f"{self.bin}:{py}:/usr/bin:/bin"}
        # /usr/bin may hold a real claude-desktop: only ever start the CLI with the fakes in front
        return subprocess.run([sys.executable, "-I", CLI, *a], env=env, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, start_new_session=True, timeout=60)

    def servers(self, path):
        return json.load(open(path)).get("mcpServers", {})


class Wiring(unittest.TestCase):
    def test_node_gets_whoami_in_both_apps_once(self):
        with Box(NODE) as b:
            r = b.cli("desktop", "--whoami-only")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            want = ["-I", os.path.join(b.home, "bin", "mcp-gateway"), "whoami-server"]
            self.assertEqual(b.servers(b.desk)["device-whoami"], {"command": "python3", "args": want})
            self.assertEqual(b.servers(b.desk)["other"], OTHER)          # nothing imported or moved
            self.assertEqual(json.load(open(b.desk))["keep"], 1)
            self.assertEqual(b.servers(b.code)["device-whoami"]["args"], want)
            self.assertEqual(len(glob.glob(b.desk + ".bak.*")), 1)
            before = open(b.desk).read()
            r = b.cli("desktop", "--whoami-only")
            self.assertEqual(r.stdout.count("already there"), 2, r.stdout)
            self.assertEqual(open(b.desk).read(), before)

    def test_old_pasted_snippet_with_device_env_is_replaced(self):
        with Box(NODE) as b:
            json.dump({"mcpServers": {"device-whoami": {"command": "python3", "args": ["x", "whoami-server"],
                                                        "env": {"MCPGW_WHOAMI_DEVICE": "wrong"}}}}, open(b.desk, "w"))
            b.cli("desktop", "--whoami-only")
            self.assertNotIn("env", b.servers(b.desk)["device-whoami"])

    def test_not_a_device_or_test_home_changes_nothing(self):
        for settings in ({"name": "solo", "role": "standalone", "backends": {}, "clients": []},
                         {"name": "box", "role": "hub", "approver": "remote", "backends": {}, "clients": []}):
            with Box(settings) as b:
                before = open(b.desk).read(), open(b.code).read()
                self.assertIn("Nothing changed", b.cli("desktop", "--whoami-only").stdout)
                self.assertEqual((open(b.desk).read(), open(b.code).read()), before)
        with Box(NODE) as b:
            other = os.path.join(b.root, "elsewhere")
            os.makedirs(other); shutil.copy(os.path.join(b.home, "settings.json"), other)
            before = open(b.desk).read()
            b.cli("desktop", "--whoami-only", home=other)
            self.assertEqual(open(b.desk).read(), before)

    def test_hub_with_a_screen(self):
        with Box({"name": "pc", "role": "hub", "backends": {}, "clients": []}) as b:
            b.cli("desktop", "--whoami-only")
            self.assertIn("device-whoami", b.servers(b.desk))

    def test_claude_code_skipped_or_restored(self):
        with Box(NODE, claude=False) as b:
            r = b.cli("desktop", "--whoami-only")
            if not shutil.which("claude", path="/usr/bin:/bin"):
                self.assertIn("Claude Code: skipped", r.stdout)
        with Box(NODE) as b:
            open(os.path.join(b.root, "fail-add"), "w").close()
            r = b.cli("desktop", "--whoami-only")
            self.assertIn("restored", r.stdout)
            self.assertEqual(json.load(open(b.code)), {"mine": 1})
            self.assertIn("device-whoami", b.servers(b.desk))

    def test_running_desktop_is_not_touched_without_a_yes(self):
        with Box(NODE) as b:
            b.script("ps", "#!/bin/sh\necho '999999999 claude-desktop'\n")
            before = open(b.desk).read()
            r = b.cli("desktop", "--whoami-only")          # no terminal to answer on: the answer is no
            self.assertIn("Not touching Desktop", r.stdout)
            self.assertEqual(open(b.desk).read(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
