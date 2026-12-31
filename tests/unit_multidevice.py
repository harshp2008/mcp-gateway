#!/usr/bin/env python3
"""Unit tests (stdlib only) for the Python side of multi-device: watchdog scoring and its privacy schema,
approver popup texts (the computer's name in every popup), popups that close when their question is gone,
late clicks, the CLI's settings/render rules, connect's scoped URLs, devices rename/forget, trace summary.
Every CLI call runs in a throwaway home. Never touches the live gateway.

  python3 -I tests/unit_multidevice.py
"""
import importlib.util, io, json, os, re, shutil, subprocess, sys, tempfile, time, unicodedata, unittest, urllib.error
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI_PATH = os.path.join(REPO, "bin", "mcp-gateway")
BIN = os.path.join(REPO, ".work", "mcpproxyd")


def load(path, name, env=None):
    with mock.patch.dict(os.environ, env or {}):
        spec = importlib.util.spec_from_file_location(name, path)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
    return m


dw = load(os.path.join(REPO, "gateway", "devwatch.py"), "devwatch")


class Sandbox:
    def __enter__(self):
        self.home = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
        return self

    def __exit__(self, *a):
        if subprocess.run(["findmnt", self.home], capture_output=True).returncode != 0:
            shutil.rmtree(self.home, ignore_errors=True)

    def settings(self, s):
        json.dump(s, open(os.path.join(self.home, "settings.json"), "w"))

    def cli(self, *a, **kw):
        env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_RESTART_CMD="true", MCPGW_NO_NOTIFY="1")
        return subprocess.run([sys.executable, "-I", CLI_PATH, *a], env=env, capture_output=True, text=True, timeout=60, **kw)


HUB2 = {"name": "home", "public_url": "https://home.example.ts.net", "role": "hub", "clients": [],
        "backends": {"terminal": {"command": ["true"]}},
        "devices": {"laptop-1": {"url": "http://127.0.0.1:1/mcp", "label": "Laptop 1", "token_var": "DEVICE_TOKEN_LAPTOP_1"},
                    "laptop-2": {"url": "http://127.0.0.1:2/mcp", "token_var": "DEVICE_TOKEN_LAPTOP_2"}}}


class WatchdogScore(unittest.TestCase):
    def test_no_ai_connection_is_low(self):
        sc, sig = dw.score({"ai_tcp": 0, "ai_udp": 0, "busy_bytes": 0, "idle_s": 5, "gateway_seen_s": 30})
        self.assertLessEqual(sc, 0.2)
        self.assertIn("input-recent", sig)

    def test_busy_chat_with_recent_input_is_high(self):
        sc, sig = dw.score({"ai_tcp": 2, "ai_udp": 0, "busy_bytes": 50000, "idle_s": 3, "gateway_seen_s": None})
        self.assertGreaterEqual(sc, 0.8)
        self.assertEqual(sig, ["ai-connection", "ai-busy", "input-recent"])

    def test_quic_only_counts(self):
        sc, sig = dw.score({"ai_tcp": 0, "ai_udp": 1, "busy_bytes": 0, "idle_s": None, "gateway_seen_s": None})
        self.assertEqual(sig, ["ai-quic"])
        self.assertGreater(sc, 0.3)

    def test_idle_user_is_unlikely_even_with_a_tab_open(self):
        sc, _ = dw.score({"ai_tcp": 1, "ai_udp": 0, "busy_bytes": 0, "idle_s": 3600, "gateway_seen_s": None})
        self.assertLess(sc, 0.3)

    def test_none_facts(self):
        self.assertEqual(dw.score(None), (0.0, []))

    def test_payload_schema_is_only_numbers_and_signal_names(self):
        p = dw.payload(0.9, ["ai-busy", "https://claude.ai/chat/123", "secret"], "linux")
        self.assertEqual(set(p), {"kind", "score", "signals", "os"})
        self.assertEqual(p["signals"], ["ai-busy"])
        for s in dw.SIGNALS:
            self.assertRegex(s, r"^[a-z-]+$")

    def test_parse_ss_tcp_with_bytes_and_ipv6(self):
        out = ('ESTAB 0 0 192.168.1.5:43210 160.79.104.10:443 users:(("chrome",pid=1234,fd=55))\n'
               '\t cubic wscale:7,7 bytes_sent:1200 bytes_acked:1200 bytes_received:5600 segs_out:9\n'
               'ESTAB 0 0 [2001:db8::5]:5000 [2607:6bc0::10]:443 users:(("firefox",pid=99,fd=3))\n'
               '\t cubic bytes_received:10\n')
        socks = dw.parse_ss(out, True)
        self.assertEqual([(s["proc"], s["peer_ip"], s["bytes"]) for s in socks],
                         [("chrome", "160.79.104.10", 6800), ("firefox", "2607:6bc0::10", 10)])

    def test_linux_watch_counts_only_browser_sockets_to_ai_hosts(self):
        calls = {"n": 0}

        def run(cmd):
            calls["n"] += 1
            r = mock.Mock(returncode=0, stdout="")
            if cmd[:2] == ["ss", "-tinpH"]:
                b = 1000 if calls["n"] < 4 else 9000
                r.stdout = ('ESTAB 0 0 10.0.0.2:1 1.2.3.4:443 users:(("chrome",pid=1,fd=5))\n'
                            f'\t bytes_sent:{b} bytes_received:0\n'
                            'ESTAB 0 0 10.0.0.2:2 1.2.3.4:443 users:(("curl",pid=2,fd=5))\n\t bytes_sent:1\n'
                            'ESTAB 0 0 10.0.0.2:3 9.9.9.9:443 users:(("chrome",pid=1,fd=6))\n\t bytes_sent:1\n')
            elif cmd[:2] == ["ss", "-uanpH"]:
                r.stdout = 'ESTAB 0 0 10.0.0.2:4 1.2.3.4:443 users:(("chrome",pid=1,fd=7))\n'
            elif cmd[0] == "gdbus":
                r.stdout = "(uint64 1500,)"
            return r
        w = dw.LinuxWatch(["example.test"], run=run)
        with mock.patch.object(dw, "_resolve", lambda hosts, cache, ttl=300: {"1.2.3.4"} if "example.test" in hosts else set()), \
             mock.patch.object(dw.shutil, "which", lambda x: "/usr/bin/" + x):
            f1 = w.sample()
            f2 = w.sample()
        self.assertEqual((f1["ai_tcp"], f1["ai_udp"]), (1, 1))     # curl and the other host are ignored
        self.assertEqual(f2["busy_bytes"], 8000)
        self.assertAlmostEqual(f2["idle_s"], 1.5)

    def test_unsupported_os_reports_nothing(self):
        w = dw.UnsupportedWatch("windows")
        self.assertIsNone(w.sample())
        self.assertIn("not supported", w.available()["all"])


class Approver(unittest.TestCase):
    def setUp(self):
        self.sb = Sandbox().__enter__()
        self.ap = load(os.path.join(REPO, "gateway", "approver.py"), "approver_t", {"MCPGW_HOME": self.sb.home})
        self.shown = []
        test = self

        class Fake(self.ap.Popup):
            def ask(self, title, text, ok, cancel, extra=None, timeout=280, still_pending=None):
                test.shown.append((title, text, ok, cancel, extra, timeout))
                return "ok"
        self.ap.popup = lambda: Fake()

    def tearDown(self):
        self.sb.__exit__()

    def test_every_popup_names_the_computer_in_title_and_text(self):
        items = [
            {"id": "1", "tool": "device-pick", "device": "LAPTOP-2", "args": {"timeout_s": 45}},
            {"id": "2", "tool": "device-add", "device": "LAPTOP-2", "args": {"from": "LAPTOP-1"}},
            {"id": "3", "tool": "terminal_run_command", "device": "LAPTOP-2 (hostname x)", "args": {"command": "ls"}, "user": "client:a"},
            {"id": "4", "rule": "session-gate|claude", "device": "LAPTOP-2", "user": "client:a", "session": "abcdef123"},
            {"id": "5", "tool": "oauth-consent", "device": "LAPTOP-2", "args": {"client_name": "x", "redirect_host": "claude.ai"}},
        ]
        with mock.patch.object(self.ap, "api", lambda *a: []):
            for it in items:
                self.ap.ask(it)
        self.assertEqual(len(self.shown), 5)
        for title, text, *_ in self.shown:
            self.assertIn("LAPTOP-2", title)
            self.assertIn("LAPTOP-2", text)
            self.assertNotIn("hostname", title)
        self.assertTrue(self.shown[2][0].startswith("LAPTOP-2 wants to run: terminal_run_command"))
        self.assertIn("Use THIS computer (LAPTOP-2)", self.shown[0][1])
        self.assertEqual(self.shown[0][5], 45)
        self.assertIn("already uses LAPTOP-1", self.shown[1][1])

    def test_popup_without_device_uses_this_computers_label(self):
        open(os.path.join(self.sb.home, "gateway.env"), "w").write('MCP_LABEL="HOME (hostname h)"\n')
        # A shell opened through the gateway has MCP_LABEL set (e.g. MAIN-LAPTOP), which wins over gateway.env:
        # take it out so the test reads the file it wrote (fixed 2026-12-23, it failed when run from a chat).
        with mock.patch.dict(os.environ), mock.patch.object(self.ap, "api", lambda *a: []):
            os.environ.pop("MCP_LABEL", None)
            self.ap.ask({"id": "9", "tool": "x", "args": {}})
        self.assertIn("HOME wants to run", self.shown[0][0])

    def test_popup_closes_when_its_question_is_gone(self):
        class Sleepy(self.ap.Popup):
            def command(self, *a):
                return ["sleep", "30"]

            def result(self, *a):
                return "ok"
        t0 = time.time()
        r = Sleepy().ask("t", "x", "ok", "no", still_pending=lambda: False)
        self.assertEqual(r, "gone")
        self.assertLess(time.time() - t0, 5)

    def test_late_click_is_harmless_and_reported(self):
        notes = []

        def api(method, path):
            raise urllib.error.HTTPError(path, 404, "gone", {}, io.BytesIO(b""))
        with mock.patch.object(self.ap, "api", api), mock.patch.object(self.ap, "notify", lambda t, x: notes.append(t)), \
             mock.patch.object(self.ap, "trust_subject") as trust:
            self.ap.answer({"id": "1", "tool": "device-pick"}, True)
            self.ap.answer({"id": "2", "rule": "session-gate|x", "user": "client:a"}, "trust")
        self.assertEqual(notes, ["Too late"])
        trust.assert_not_called()      # a request that is gone is never trusted

    def test_zenity_result_mapping_unchanged(self):
        z = self.ap.ZenityPopup()
        self.assertEqual(z.result(0, "", None), "ok")
        self.assertEqual(z.result(1, "Allow 1 hour\n", "Allow 1 hour"), "extra")
        self.assertEqual(z.result(5, "", None), "timeout")
        self.assertEqual(z.result(1, "", None), "cancel")
        cmd = z.command("T", "X", "Yes", "No", None, 60)
        self.assertIn("--no-markup", cmd)
        self.assertIn("--timeout=60", cmd)

    # ---- long arguments (security audit D8)

    LONG = "echo start; " + "x" * 3000 + " ; echo END-OF-COMMAND"

    def tool_popup(self, args, answers=("ok",), show=(), can_show_all=True):
        """Run one tool question against a popup that gives the listed answers. -> (result, the full views)."""
        test, viewed, answers, show = self, [], list(answers), list(show)

        class Scripted(self.ap.Popup):
            def ask(self, title, text, ok, cancel, extra=None, timeout=280, still_pending=None):
                test.shown.append((title, text, ok, cancel, extra, timeout))
                return answers.pop(0)

            def show(self, title, text, ok, cancel, timeout, still_pending=None):
                viewed.append((title, text, ok, cancel))
                return show.pop(0)
        Scripted.can_show_all = can_show_all
        self.ap.popup = Scripted
        r = self.ap.ask_tool({"tool": "terminal_run_command", "args": args, "user": "client:a"}, "LAPTOP-2", None)
        self.assertEqual(answers, [], "not every popup was shown")
        return r, viewed

    def test_long_command_shows_its_start_and_end(self):
        r, _ = self.tool_popup({"command": self.LONG, "cwd": "/srv/x"})
        self.assertIs(r, True)
        title, text, _ok, _no, extra, _t = self.shown[0]
        self.assertIn("echo start;", text)
        self.assertIn("echo END-OF-COMMAND", text)
        self.assertIn("/srv/x", text)
        self.assertEqual(extra, "Show all")
        hidden = int(re.search(r"LONG: ([\d,]+) characters", text).group(1).replace(",", ""))
        self.assertGreater(hidden, 1800)
        self.assertIn(f"[... {hidden:,} characters NOT SHOWN ...]", text)
        self.assertLessEqual(len(self.ap.wrap(text).split("\n")), 27)          # fits a 720 px screen
        self.assertLessEqual(max(map(len, self.ap.wrap(text).split("\n"))), self.ap.WRAP_COLS)

    def test_short_arguments_are_shown_whole_without_a_note(self):
        self.tool_popup({"command": "ls -la", "cwd": "/tmp"})
        _title, text, _ok, _no, extra, _t = self.shown[0]
        self.assertIn('"command": "ls -la"', text)
        self.assertIsNone(extra)
        self.assertNotIn("LONG", text)
        self.assertNotIn("NOT SHOWN", text)

    def test_many_short_lines_keep_the_last_ones(self):
        self.tool_popup({"files": [f"f{i}" for i in range(400)] + ["LAST-FILE"]})
        text = self.shown[0][1]
        self.assertIn('"f0"', text)
        self.assertIn("LAST-FILE", text)
        self.assertNotIn('"f200"', text)

    def test_head_and_tail_accounts_for_every_character(self):
        src = "a b " * 100 + "漢" * 500 + "\n\n" + "z" * 900
        spans = self.ap.wrap_spans(src)
        self.assertEqual("".join(src[s:e] for s, e in spans), src.replace("\n", ""))
        width = lambda line: sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in line)
        self.assertLessEqual(max(width(src[s:e]) for s, e in spans), self.ap.WRAP_COLS)
        shown, hidden = self.ap.head_and_tail(src)
        head, tail = re.split(r"\n\n\[\.\.\. [\d,]+ characters NOT SHOWN \.\.\.\]\n\n", shown)
        head, tail = head.replace("\n", ""), tail.replace("\n", "")
        flat = src.replace("\n", "")
        self.assertTrue(flat.startswith(head))
        self.assertTrue(flat.endswith(tail))
        self.assertEqual(hidden, len(src) - spans[self.ap.ARGS_HEAD - 1][1] - (len(src) - spans[-self.ap.ARGS_TAIL][0]))
        self.assertGreater(hidden, 0)
        self.assertEqual(self.ap.head_and_tail("one\ntwo"), ("one\ntwo", 0))
        self.assertEqual(self.ap.head_and_tail(""), ("", 0))

    def test_show_all_holds_everything_and_back_returns_to_the_question(self):
        r, viewed = self.tool_popup({"command": self.LONG}, answers=("extra", "ok"), show=("ok",))
        self.assertIs(r, True)
        self.assertIn(self.LONG, viewed[0][1])
        self.assertEqual(viewed[0][2:], ("Back to the question", "Deny"))
        self.assertEqual(len(self.shown), 2)

    def test_show_all_never_approves(self):
        r, _ = self.tool_popup({"command": self.LONG}, answers=("extra", "cancel"), show=("ok",))
        self.assertIs(r, False)             # "Back" is not "Approve"
        for answer in ("cancel", "timeout"):
            r, _ = self.tool_popup({"command": self.LONG}, answers=("extra",), show=(answer,))
            self.assertIs(r, False, answer)
        r, _ = self.tool_popup({"command": self.LONG}, answers=("extra",), show=("gone",))
        self.assertEqual(r, "gone")

    def test_show_all_keeps_the_end_of_an_enormous_text(self):
        text = self.ap.capped("START" + "y" * 500_000 + "END")
        self.assertTrue(text.startswith("START"))
        self.assertTrue(text.endswith("END"))
        self.assertIn("too long to show", text)
        self.assertLess(len(text), 201_000)

    def test_popup_without_a_full_view_says_to_deny(self):
        r, viewed = self.tool_popup({"command": self.LONG}, answers=("cancel",), can_show_all=False)
        self.assertIs(r, False)
        self.assertIsNone(self.shown[0][4])
        self.assertIn("Deny if unsure", self.shown[0][1])
        self.assertEqual(viewed, [])

    def test_zenity_wraps_long_words_and_feeds_the_full_view(self):
        cmd = self.ap.ZenityPopup().command("T", "w" * 500, "Yes", "No", None, 60)
        text = [c for c in cmd if c.startswith("--text=")][0][len("--text="):]
        self.assertLessEqual(max(map(len, text.split("\n"))), self.ap.WRAP_COLS)
        out = os.path.join(self.sb.home, "viewed")

        class Cat(self.ap.ZenityPopup):
            def show_command(self, title, ok, cancel, timeout):
                return ["sh", "-c", 'cat >"$1"', "sh", out]
        self.assertEqual(Cat().show("T", "q" * 200_000 + "END", "Back", "Deny", 30), "ok")
        got = open(out).read()
        self.assertEqual(got.replace("\n", ""), "q" * 200_000 + "END")

    def test_windows_popup_script_passes_text_safely(self):
        w = self.ap.WindowsPopup()
        cmd = w.command("Title \"x\"; rm", "Text $(evil) `x`", "OK", "No", None, 30)
        self.assertEqual(cmd[0], "powershell")
        self.assertNotIn("$(evil)", " ".join(cmd))       # the text travels base64-encoded
        self.assertEqual(w.result(0, "ok\n", None), "ok")
        self.assertEqual(w.result(0, "garbage", None), "cancel")


class CLI(unittest.TestCase):
    def test_auto_switch_and_render(self):
        with Sandbox() as sb:
            one = dict(HUB2, devices={"laptop-1": HUB2["devices"]["laptop-1"]})
            sb.settings(one)
            self.assertEqual(sb.cli("render").returncode, 0)
            env = open(os.path.join(sb.home, "gateway.env")).read()
            self.assertNotIn("Every tool has ONE name", env)        # one device: unchanged
            sb.settings(HUB2)
            sb.cli("render")
            env = open(os.path.join(sb.home, "gateway.env")).read()
            self.assertIn("Every tool has ONE name", env)
            cfg = open(os.path.join(sb.home, "config.yaml")).read()
            for want in ("multidevice:", "hub_device: \"home\"", "picker_timeout: 60s", "sticky_ttl: 240m", "trace:"):
                self.assertIn(want, cfg)
            if os.path.exists(BIN):
                r = subprocess.run([BIN, "-config", os.path.join(sb.home, "config.yaml"), "-env-file",
                                    os.path.join(sb.home, "gateway.env"), "-check"], capture_output=True, text=True)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn('"detail":"on"', r.stdout)

    def test_pair_help_shows_help_and_creates_no_code(self):
        # `mcp-gateway pair --help` used to ignore --help and create a real pairing code.
        with Sandbox() as sb:
            sb.settings(HUB2)
            for flag in ("--help", "-h"):
                r = sb.cli("pair", flag)
                self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                self.assertIn("Usage: mcp-gateway pair", r.stdout)
                self.assertNotIn("mcp-gateway join https://", r.stdout)
            codes = os.path.join(sb.home, "pairing", "codes")
            self.assertEqual(os.listdir(codes) if os.path.isdir(codes) else [], [])

    def test_hub_instructions_put_device_whoami_before_asking(self):
        with Sandbox() as sb:
            sb.settings(HUB2)
            sb.cli("render")
            env = open(os.path.join(sb.home, "gateway.env")).read()
            line = [l for l in env.splitlines() if l.startswith("MCP_INSTRUCTIONS=")][0]
            self.assertIn("call device_whoami with that code", line)
            self.assertLess(line.index("device_whoami"), line.index("ask the user"))
            self.assertIn("Every result starts with", line)

    def test_hub_website_default_and_mode_render(self):
        """Default computer + mode reach config.yaml; the website is on only for a hub with a tailnet URL."""
        with Sandbox() as sb:
            sb.settings(HUB2)
            sb.cli("render")
            cfg = open(os.path.join(sb.home, "config.yaml")).read()
            self.assertIn("  mode: relaxed", cfg)                 # the default mode
            self.assertNotIn("default_device:", cfg)              # no default unless chosen
            self.assertNotIn("\nweb:", cfg)                       # no tailnet URL yet: no website
            sb.settings(dict(HUB2, tailnet_url="https://home.example.ts.net:8766",
                             multidevice={"default_device": "Laptop 1", "mode": "bogus"},
                             web_allowed_logins=["me@example.com", 3], repo_branch="hub-x"))
            sb.cli("render")
            cfg = open(os.path.join(sb.home, "config.yaml")).read()
            self.assertIn('  default_device: "laptop-1"', cfg)    # display name resolved to the id
            self.assertIn("  mode: strict", cfg)                  # unknown mode = the safe one
            self.assertIn('\nweb:\n  origin: "https://home.example.ts.net:8766"', cfg)
            self.assertIn('  connector_url: "https://home.example.ts.net/mcp"', cfg)
            self.assertIn('    - "me@example.com"', cfg)
            self.assertNotIn("- 3", cfg)
            self.assertIn('  repo_branch: "hub-x"', cfg)
            sb.settings(dict(HUB2, tailnet_url="https://home.example.ts.net:8766", web=False))
            sb.cli("render")
            self.assertNotIn("\nweb:", open(os.path.join(sb.home, "config.yaml")).read())
            sb.settings(dict(HUB2, role="node", tailnet_url="https://home.example.ts.net:8766"))
            sb.cli("render")
            self.assertNotIn("\nweb:", open(os.path.join(sb.home, "config.yaml")).read())

    def test_hub_serves_the_website_on_the_tailnet_only(self):
        # read the constants: importing the CLI would touch its home folder
        src = open(os.path.join(REPO, "gateway", "mcpgw_commands", "tailnet.py")).read()
        ns = {}
        for name in ("FUNNEL_PATHS", "TAILNET_PATHS", "HUB_TAILNET_PATHS"):
            line = [l for l in src.splitlines() if l.startswith(name + " = ")][0]
            ns[name] = eval(line.split("=", 1)[1].split("#")[0].strip())
        self.assertIn("/hub", ns["HUB_TAILNET_PATHS"])
        for p in ("/hub", "/approvals", "/join", "/pair", "/device"):
            self.assertNotIn(p, ns["FUNNEL_PATHS"])

    def test_devices_default_and_mode(self):
        with Sandbox() as sb:
            sb.settings(dict(HUB2, tailnet_url="https://home.example.ts.net:8766"))
            r = sb.cli("devices", "default", "Laptop 1")
            self.assertEqual(r.returncode, 0, r.stderr)
            prefs = json.load(open(os.path.join(sb.home, "hub-prefs.json")))
            self.assertEqual((prefs["default_device"], prefs["mode"], prefs["updated_by"]), ("laptop-1", "relaxed", "cli"))
            self.assertEqual(oct(os.stat(os.path.join(sb.home, "hub-prefs.json")).st_mode & 0o777), "0o600")
            self.assertIn('default_device: "laptop-1"', open(os.path.join(sb.home, "config.yaml")).read())
            self.assertEqual(sb.cli("devices", "mode", "strict").returncode, 0)
            out = sb.cli("devices", "list").stdout
            self.assertIn("default computer: Laptop 1", out)
            self.assertIn("mode: strict", out)
            self.assertIn("website (tailnet only): https://home.example.ts.net:8766/hub/", out)
            self.assertNotEqual(sb.cli("devices", "default", "nope").returncode, 0)
            self.assertNotEqual(sb.cli("devices", "mode", "loose").returncode, 0)
            # The website's later choice wins over settings.json (same rule as the daemon).
            json.dump({"default_device": "laptop-2", "mode": "relaxed", "updated_by": "owner@example.com"},
                      open(os.path.join(sb.home, "hub-prefs.json"), "w"))
            out = sb.cli("devices", "list").stdout
            self.assertIn("default computer: LAPTOP-2", out)
            self.assertIn("mode: relaxed", out)
            self.assertEqual(sb.cli("devices", "default", "none").returncode, 0)
            self.assertEqual(json.load(open(os.path.join(sb.home, "hub-prefs.json")))["default_device"], "")
            self.assertIn("default computer: (none", sb.cli("devices", "list").stdout)

    def test_bad_settings_values_fall_back_to_defaults(self):
        with Sandbox() as sb:
            sb.settings(dict(HUB2, multidevice={"footer": "yes", "picker_seconds": "x", "enabled": "maybe", "sticky_hours": 0,
                                                "first_call": "code", "unknown": 1}))
            sb.cli("render")
            cfg = open(os.path.join(sb.home, "config.yaml")).read()
            self.assertIn("footer: true", cfg)
            self.assertIn("picker_timeout: 60s", cfg)
            self.assertIn("sticky_ttl: -1s", cfg)
            self.assertIn("first_call: code", cfg)
            self.assertNotIn("enabled:", cfg)

    def test_connect_devices_lists_scoped_urls(self):
        with Sandbox() as sb:
            sb.settings(HUB2)
            out = sb.cli("connect", "devices").stdout
            for want in ("https://home.example.ts.net/mcp/all", "https://home.example.ts.net/mcp/d/laptop-1",
                         "https://home.example.ts.net/mcp/d/home", "Laptop 1 only", "NOT verified"):
                self.assertIn(want, out)
            js = json.loads(sb.cli("connect", "--json").stdout)
            self.assertEqual(js["scoped_urls"]["laptop-2"]["url"], "https://home.example.ts.net/mcp/d/laptop-2")
            sb.settings(dict(HUB2, devices={}))
            self.assertIn("exist only when", sb.cli("connect", "devices").stdout)

    def test_devices_rename_forget_footer(self):
        with Sandbox() as sb:
            sb.settings(HUB2)
            r = sb.cli("devices", "rename", "laptop 2", "Work Laptop")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(json.load(open(os.path.join(sb.home, "settings.json")))["devices"]["laptop-2"]["label"], "Work Laptop")
            self.assertNotEqual(sb.cli("devices", "rename", "laptop-2", "bad;name$").returncode, 0)
            r = sb.cli("devices", "forget", "laptop-1")
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("--yes", r.stderr)
            self.assertIn("laptop-1", json.load(open(os.path.join(sb.home, "settings.json")))["devices"])
            r = sb.cli("devices", "forget", "Laptop 1", "--yes")
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertNotIn("laptop-1", json.load(open(os.path.join(sb.home, "settings.json")))["devices"])
            self.assertIn("Ran on Work Laptop. Allowed in this chat: Work Laptop.", sb.cli("devices", "footer", "laptop-2").stdout)

    def test_trace_on_off_show(self):
        with Sandbox() as sb:
            sb.settings(HUB2)
            r = sb.cli("debug", "trace", "on")
            self.assertIn("Trace ON until", r.stdout)
            flag = os.path.join(sb.home, "debug", "trace-on")
            self.assertEqual(oct(os.stat(os.path.join(sb.home, "debug")).st_mode & 0o777), "0o700")
            os.makedirs(os.path.join(sb.home, "debug"), exist_ok=True)
            lines = [
                {"t": "2026-12-01T10:00:00Z", "who": "aaaaaa", "method": "initialize", "client": "claude-ai/0.1", "new_session": "s1", "headers": ["Authorization", "User-Agent"], "values": {"User-Agent": "Claude-User"}, "path": "/mcp", "status": 200},
                {"t": "2026-12-01T10:00:05Z", "who": "aaaaaa", "session": "s1", "method": "tools/call", "headers": ["Authorization", "Mcp-Session-Id"], "path": "/mcp", "status": 200, "decision": "ran:laptop-1"},
                {"t": "2026-12-01T10:09:05Z", "who": "aaaaaa", "session": "s1", "method": "tools/call", "headers": [], "path": "/mcp", "status": 404},
            ]
            with open(os.path.join(sb.home, "debug", "session-trace.jsonl"), "w") as f:
                f.write("\n".join(json.dumps(x) for x in lines) + "\nnot json\n")
            out = sb.cli("debug", "trace", "show").stdout
            for want in ("Trace is ON", "Sign-in aaaaaa: claude-ai/0.1 (connected 1x)", "session s1: 2 requests, 2 tool calls",
                         "1x 'unknown session'", "User-Agent: Claude-User", "ran:laptop-1 x1"):
                self.assertIn(want, out)
            sb.cli("debug", "trace", "off")
            self.assertFalse(os.path.exists(flag))
            self.assertIn("Trace is OFF", sb.cli("debug", "trace", "show").stdout)

    def test_whoami_server_protocol_and_bad_code(self):
        with Sandbox() as sb:
            sb.settings({"name": "solo", "backends": {}, "clients": []})
            msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                    {"jsonrpc": "2.0", "method": "notifications/initialized"},
                    {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
                    {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "device_whoami", "arguments": {"code": "12ab"}}},
                    {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "device_whoami", "arguments": {"code": "123456"}}}]
            r = sb.cli("whoami-server", input="\n".join(json.dumps(m) for m in msgs) + "\n")
            out = [json.loads(l) for l in r.stdout.splitlines()]
            self.assertEqual([o["id"] for o in out], [1, 2, 3, 4])
            self.assertEqual(out[1]["result"]["tools"][0]["name"], "device_whoami")
            # a malformed code is not rejected locally any more: the hub names the next step (here: no hub)
            self.assertIn("not part of a hub", out[2]["result"]["content"][0]["text"])
            self.assertEqual(out[1]["result"]["tools"][0]["inputSchema"].get("required"), None)  # the code is optional
            self.assertIn("not part of a hub", out[3]["result"]["content"][0]["text"])

    def test_whoami_config_prints_snippets_only(self):
        with Sandbox() as sb:
            sb.settings(HUB2)
            out = sb.cli("whoami-config").stdout
            for want in ("Laptop 1  (device id laptop-1)", "MCPGW_WHOAMI_DEVICE=laptop-2", "claude mcp add device-whoami",
                         "\"mcpServers\"", "nothing was changed"):
                self.assertIn(want, out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
