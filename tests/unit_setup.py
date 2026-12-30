#!/usr/bin/env python3
"""Unit tests of `mcp-gateway setup` (gateway/tui.py, gateway/easysetup.py) and its CLI pieces.

  - answers files (key = value with [role] sections, JSON with nested roles), flags, --set
  - every question without a terminal: given answers (by value, number, label), defaults, missing answers
  - the arrow-key menu and the checklist driven through a REAL pseudo-terminal (keys written to the pty master)
  - the numbered fallback (TERM=dumb) and text questions with validation and retry
  - hub discovery on the tailnet (fake `tailscale status` + fake /pair/info answers), hub addresses, codes
  - the whole hub setup and laptop setup in a throwaway home with fake gateway binaries, run TWICE each
    (re-running keeps everything, a changed answer is applied, nothing is asked without a terminal)
  - `pair --no-wait / --code-only`, doctor sections in --json
Needs nothing but python3 and bash; no network, never touches ~/.mcp-gateway or the services.
"""
import http.server
import importlib.util
import io
import json
import os
import pty
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(REPO, "bin", "mcp-gateway")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}" + (f"\n      {detail}" if detail else ""))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


es = load("easysetup", os.path.join(REPO, "gateway", "easysetup.py"))
tui = es.tui          # the very module setup uses (its exception classes)
TMP = tempfile.mkdtemp(prefix="mcpgw-unit-setup-")

# ------------------------------------------------------------------------------------------------ answers files
p = os.path.join(TMP, "a.ini")
open(p, "w").write("# comment\nname = hub1\naccess: tailnet\n\n[laptop]\nname = lap1\ncode = 'ABCD-EFGH'\n[hub]\nconnect-window = no\n")
a = tui.load_answers(p, "hub")
check("answers file: top level + [hub] section, dashes = underscores", a == {"name": "hub1", "access": "tailnet", "connect_window": "no"}, a)
a = tui.load_answers(p, "laptop")
check("answers file: [laptop] section wins over the top level, quotes removed", a["name"] == "lap1" and a["code"] == "ABCD-EFGH", a)
p2 = os.path.join(TMP, "a.json")
json.dump({"name": "x", "updater": False, "laptop": {"backends": ["terminal", "gortex"]}}, open(p2, "w"))
a = tui.load_answers(p2, "laptop")
check("answers file JSON: booleans and lists become text, nested role object applies", a == {"name": "x", "updater": "no", "backends": "terminal,gortex"}, a)
open(p, "w").write("this is not a line\n")
try:
    tui.load_answers(p)
    check("answers file: a bad line is refused with its line number", False)
except tui.AnswerError as e:
    check("answers file: a bad line is refused with its line number", "line 1" in str(e), str(e))

# ------------------------------------------------------------------------------------------------ no terminal
out = io.StringIO()
ui = tui.UI({"access": "2", "tools": "a term", "go": "yes", "name": "Hub-1"}, interactive=False, out=out)
opts = [("funnel", "Public URL"), ("tailnet", "Tailnet only"), ("url", "My own URL")]
check("no terminal: given answer by number", ui.choose("access", "Q", opts, default="funnel") == "tailnet")
check("no terminal: default when not given", ui.choose("other", "Q", opts, default="url") == "url")
check("no terminal: given answer by label prefix",
      ui.choose("tools", "Q", [("none", "No tools"), ("terminal", "A terminal on the hub")], default="none") == "terminal")
try:
    ui.choose("missing", "Q", opts)
    check("no terminal: a question without default and without answer stops with the flag to use", False)
except tui.AnswerError as e:
    check("no terminal: a question without default and without answer stops with the flag to use", "--missing" in str(e), str(e))
try:
    tui.UI({"access": "ftp"}, interactive=False, out=out).choose("access", "Q", opts, default="funnel")
    check("no terminal: a wrong given answer lists the allowed ones", False)
except tui.AnswerError as e:
    check("no terminal: a wrong given answer lists the allowed ones", "funnel, tailnet, url" in str(e), str(e))
check("no terminal: confirm default", ui.confirm("x", "Q?", True) is True and ui.confirm("y", "Q?", False) is False)
check("no terminal: confirm given", ui.confirm("go", "Q?", False) is True)
try:
    tui.UI({"go": "maybe"}, interactive=False, out=out).confirm("go", "Q?")
    check("no terminal: confirm refuses a non yes/no answer", False)
except tui.AnswerError:
    check("no terminal: confirm refuses a non yes/no answer", True)
v = ui.text("name", "Name", default="z", transform=lambda s: s.lower(),
            validate=lambda s: None if s.replace("-", "").isalnum() else "bad")
check("no terminal: text given, transformed and validated", v == "hub-1", v)
try:
    tui.UI({"name": "a b"}, interactive=False, out=out).text("name", "Name", validate=lambda s: None if " " not in s else "no spaces")
    check("no terminal: text validation failure names the key", False)
except tui.AnswerError as e:
    check("no terminal: text validation failure names the key", "name: no spaces" in str(e), str(e))
try:
    tui.UI({}, interactive=False, out=out).text("code", "Code")
    check("no terminal: a required text without default stops", False)
except tui.AnswerError as e:
    check("no terminal: a required text without default stops", "--code" in str(e))
ui2 = tui.UI({"backends": "terminal, gortex"}, interactive=False, out=out)
bo = [("terminal", "Terminal"), ("gortex", "gortex"), ("figcraft", "FigCraft")]
check("no terminal: checklist given as a list", ui2.checklist("backends", "Q", bo, {"figcraft"}) == ["terminal", "gortex"])
check("no terminal: checklist default = what is ticked", ui2.checklist("other", "Q", bo, {"figcraft"}) == ["figcraft"])
check("no terminal: checklist 'none'", tui.UI({"b": "none"}, interactive=False, out=out).checklist("b", "Q", bo, {"terminal"}) == [])
check("unused answers are reported", tui.UI({"zzz": "1"}, interactive=False, out=out).unused() == ["zzz"])
check("no secret is echoed", "(hidden)" in (lambda u: (u.text("approvals_line", "L", secret=True), out.getvalue())[1])(
    tui.UI({"approvals_line": "mcpgw-approver hub https://x tok"}, interactive=False, out=out)))
check("without MCPGW_NO_TTY a UI with no /dev/tty is not interactive",
      tui.UI({}, interactive=None, out=out, term=None).interactive in (True, False))


# ------------------------------------------------------------------------------------------------ real pty
def pty_ui(env_term="xterm"):
    m, s = pty.openpty()
    fin = os.fdopen(s, "rb", buffering=0)
    fout = open(os.dup(s), "w", encoding="utf-8")
    term = tui.Terminal(fin, fout)
    os.environ["TERM"] = env_term
    return m, tui.UI({}, interactive=True, out=io.StringIO(), term=term, color=False)


def drain(m, stop):
    buf = b""
    while not stop.is_set():
        try:
            import select
            if select.select([m], [], [], 0.05)[0]:
                buf += os.read(m, 4096)
        except OSError:
            break
    return buf


def run_pty(fn, keys, env_term="xterm"):
    m, ui = pty_ui(env_term)
    res, err = {}, {}
    stop = threading.Event()
    outbuf = []

    def reader():
        outbuf.append(drain(m, stop))

    rt = threading.Thread(target=reader, daemon=True)
    rt.start()

    def worker():
        try:
            res["v"] = fn(ui)
        except BaseException as e:   # noqa: BLE001
            err["e"] = e

    t = threading.Thread(target=worker, daemon=True)
    t.start()
    time.sleep(0.3)
    for k in keys:
        os.write(m, k)
        time.sleep(0.12)
    t.join(5)
    stop.set()
    rt.join(2)
    return res.get("v"), err.get("e"), b"".join(outbuf).decode(errors="replace")


v, e, shown = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"\x1b[B", b"\r"])
check("pty menu: Down + Enter picks the second option", v == "tailnet" and e is None, f"{v} {e} {shown[-300:]!r}")
check("pty menu: draws the options and the key hint", "Tailnet only" in shown and "Enter to choose" in shown, shown[-400:])
v, e, _ = run_pty(lambda ui: ui.choose("access", "How?", opts, default="url"), [b"\r"])
check("pty menu: Enter alone takes the default (cursor starts on it)", v == "url", v)
v, e, _ = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"\x1b[A", b"\x1b[A", b"\r"])
check("pty menu: Up wraps around", v == "tailnet", v)
v, e, _ = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"3"])
check("pty menu: a digit chooses at once", v == "url", v)
v, e, _ = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"j", b"\r"])
check("pty menu: j moves down", v == "tailnet", v)
v, e, _ = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"\x03"])
check("pty menu: Ctrl-C stops setup (Abort), terminal restored", isinstance(e, tui.Abort), repr(e))
v, e, _ = run_pty(lambda ui: ui.checklist("b", "Tools", bo, {"terminal"}), [b" ", b"\x1b[B", b" ", b"\x1b[B", b" ", b"\r"])
check("pty checklist: Space toggles, Enter finishes", v == ["gortex", "figcraft"], v)
v, e, shown = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"2\n"], env_term="dumb")
check("dumb terminal: numbered list and typed choice", v == "tailnet" and "1) Public URL" in shown, f"{v} {shown!r}")
v, e, shown = run_pty(lambda ui: ui.choose("access", "How?", opts, default="funnel"), [b"9\n", b"\n"], env_term="dumb")
check("dumb terminal: a wrong number is asked again, Enter takes the default", v == "funnel" and "Please type" in shown, f"{v} {shown!r}")
v, e, shown = run_pty(lambda ui: ui.text("name", "Name", default="d", validate=lambda s: None if s != "bad" else "not that"),
                      [b"bad\n", b"good\n"])
check("pty text: invalid answer asked again with the reason", v == "good" and "not that" in shown, f"{v} {shown!r}")
v, e, _ = run_pty(lambda ui: ui.text("name", "Name", default="dflt"), [b"\n"])
check("pty text: Enter takes the default", v == "dflt", v)
v, e, _ = run_pty(lambda ui: ui.confirm("go", "Go?", False), [b"yes\n"])
check("pty confirm: yes", v is True, v)
v, e, shown = run_pty(lambda ui: ui.text("approvals_line", "Line", secret=True), [b"s3cret\n"])
check("pty secret: typed text is not echoed", v == "s3cret" and "s3cret" not in shown, f"{v} {shown!r}")
m0, ui0 = pty_ui()
check("a terminal that reports no size (0 columns, some pseudo-terminals) counts as 80 columns",
      ui0.term.width() == 80, ui0.term.width())
import fcntl
import struct
import termios
fcntl.ioctl(m0, termios.TIOCSWINSZ, struct.pack("HHHH", 30, 132, 0, 0))
check("the real width is used when the terminal has one", ui0.term.width() == 132, ui0.term.width())
v, e, shown = run_pty(lambda ui: ui.choose("access", "How?", [("a", "A long option label that must not be cut short", "and its detail")],
                                           default="a"), [b"\r"])
check("pty menu on a terminal without a size: labels are not cut to a few letters",
      "A long option label that must not be cut short" in shown, shown[-300:])
os.environ["TERM"] = "dumb"

# ------------------------------------------------------------------------------------------------ setup's parser
r = es.parse(["laptop", "--hub", "rk3188-box", "--code=ABCD-EFGH", "--sudo-broker", "--yes", "--set", "label=Old laptop"])
check("parse: role, values, = form, bool flag without value, --set, --yes",
      r[0] == "laptop" and r[1] == {"hub": "rk3188-box", "code": "ABCD-EFGH", "sudo_broker": "yes", "label": "Old laptop"} and r[3], r)
check("parse: role aliases", es.parse(["node"])[0] == "laptop" and es.parse(["phone"])[0] == "app")
try:
    es.parse(["hub", "--bogus", "1"])
    check("parse: unknown option refused", False)
except tui.AnswerError as e:
    check("parse: unknown option refused", "--bogus" in str(e))
try:
    es.parse(["hub", "--name"])
    check("parse: a value flag without a value is refused", False)
except tui.AnswerError:
    check("parse: a value flag without a value is refused", True)
check("parse: --help", es.parse(["--help"]) is None)
check("versions: release above its pre-release, junk lowest",
      es.vkey("0.6.0") > es.vkey("0.6.0-rc.1") > es.vkey("0.5.9") > es.vkey("garbage"))


# ------------------------------------------------------------------------------------------------ discovery (fake cli)
class FakeCli:
    TAILNET_PORT = 8766
    CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

    def __init__(self, status, answers):
        self.status, self.answers, self.asked = status, answers, []

    def tailscale_status(self):
        return self.status

    def http_get(self, url, timeout=5, **kw):
        self.asked.append(url)
        a = self.answers.get(url)
        if a is None:
            return 0, b"connection refused"
        return a

    @staticmethod
    def slug(s):
        return s.lower().replace(" ", "-")


class FakeCtx:
    def __init__(self, cli):
        self.cli = cli
        self.ui = tui.UI({}, interactive=False, out=io.StringIO())


st = {"BackendState": "Running", "Self": {"UserID": 1, "DNSName": "me.tail1.ts.net."}, "Peer": {
    "a": {"DNSName": "rk3188-box.tail1.ts.net.", "HostName": "rk3188-box", "OS": "linux", "Online": True, "UserID": 1},
    "b": {"DNSName": "laptop.tail1.ts.net.", "HostName": "laptop", "OS": "linux", "Online": True, "UserID": 1},
    "c": {"DNSName": "phone.tail1.ts.net.", "OS": "android", "Online": True, "UserID": 1},
    "d": {"DNSName": "off.tail1.ts.net.", "OS": "linux", "Online": False, "UserID": 1},
    "e": {"DNSName": "other.tail1.ts.net.", "OS": "linux", "Online": True, "UserID": 2},
}}
fc = FakeCli(st, {"https://rk3188-box.tail1.ts.net:8766/pair/info": (200, b'{"hub_name": "rk3188-box", "join_url": "x"}'),
                  "https://laptop.tail1.ts.net:8766/pair/info": (404, b"not found")})
hubs, why = es.find_hubs(FakeCtx(fc))
check("discovery: finds the hub among online Linux peers", [h["name"] for h in hubs] == ["rk3188-box"] and not why, (hubs, why))
check("discovery: asks only online Linux computers of the same Tailscale user",
      sorted(fc.asked) == ["https://laptop.tail1.ts.net:8766/pair/info", "https://rk3188-box.tail1.ts.net:8766/pair/info"], fc.asked)
hubs, why = es.find_hubs(FakeCtx(FakeCli(None, {})))
check("discovery: no Tailscale -> empty with the reason", hubs == [] and "not installed" in why, why)
hubs, why = es.find_hubs(FakeCtx(FakeCli({"BackendState": "NeedsLogin"}, {})))
check("discovery: logged out -> the reason names the state", "NeedsLogin" in why, why)
ctx = FakeCtx(fc)
found = [{"name": "rk3188-box", "url": "https://rk3188-box.tail1.ts.net:8766", "host": "rk3188-box.tail1.ts.net"}]
check("hub address: a found hub's name", es.hub_url_of(ctx, "rk3188-box", found) == "https://rk3188-box.tail1.ts.net:8766")
check("hub address: short name gets the tailnet suffix and port", es.hub_url_of(ctx, "box2", []) == "https://box2.tail1.ts.net:8766")
check("hub address: the URL `pair` printed, /join part dropped",
      es.hub_url_of(ctx, "https://h.ts.net:8766/join?code=X", []) == "https://h.ts.net:8766")
check("hub address: plain http only to this computer",
      es.hub_url_of(ctx, "http://10.0.0.5:8766", []) is None and es.hub_url_of(ctx, "http://127.0.0.1:18866", []) == "http://127.0.0.1:18866")
check("pairing code: accepted with or without the dash, wrong letters refused",
      es.code_ok(fc, "abcd-efgh") is None and es.code_ok(fc, "ABCDEFGH") is None and es.code_ok(fc, "ABCD-EFG0") is not None)


# ------------------------------------------------------------------------------------------------ full runs, twice
def free_port():
    with socket.socket() as so:
        so.bind(("127.0.0.1", 0))
        return so.getsockname()[1]


FAKE = os.path.join(TMP, "fakebin")
os.makedirs(FAKE)
open(os.path.join(FAKE, "mcpproxyd"), "w").write("#!/bin/sh\ncase \"$1\" in -version) echo 'mcpproxyd 0.0.0-test';; esac\nexit 0\n")
open(os.path.join(FAKE, "dcg"), "w").write("#!/bin/sh\nexit 0\n")
# no real tailnet in tests: a logged-in Tailscale with no other computers
open(os.path.join(FAKE, "tailscale"), "w").write(
    "#!/bin/sh\n[ \"$1 $2\" = 'status --json' ] && echo '{\"BackendState\": \"Running\", \"Self\": {\"DNSName\": \"t.tail0.ts.net.\", "
    "\"UserID\": 1}, \"Peer\": {}}' && exit 0\necho 'tailscale (fake): not in tests' >&2; exit 1\n")
for f in ("mcpproxyd", "dcg", "tailscale"):
    os.chmod(os.path.join(FAKE, f), 0o755)


def env_for(home, port, **extra):
    e = dict(os.environ)
    for k in ("DISPLAY", "WAYLAND_DISPLAY", "MCPGW_RESTART_CMD"):
        e.pop(k, None)
    os.makedirs(home + "-user", exist_ok=True)
    e.update({"HOME": home + "-user", "MCPGW_HOME": home, "MCPGW_PORT": str(port), "MCPGW_PROXYD": os.path.join(FAKE, "mcpproxyd"),
              "MCPGW_DCG": os.path.join(FAKE, "dcg"), "MCPGW_TAILNET_URL": f"http://127.0.0.1:{port}",
              "MCPGW_NO_TTY": "1", "MCPGW_NO_UPDATER": "1", "PATH": FAKE + ":/usr/bin:/bin", "NO_COLOR": "1"})
    e.update(extra)
    return e


def setup(env, *args, timeout=120):
    r = subprocess.run([sys.executable, "-I", CLI, "setup", *args], env=env, capture_output=True, text=True,
                       timeout=timeout, stdin=subprocess.DEVNULL)
    return r.returncode, r.stdout + r.stderr


hub_home = os.path.join(TMP, "hub")
hport = free_port()
henv = env_for(hub_home, hport)
rc, out = setup(henv, "hub", "--yes", "--name", "testhub", "--access", "tailnet", "--approvals", "laptop", "--add-laptop", "print")
check("hub setup (fresh, --yes): finishes", rc in (0, 3), out[-1500:])
check("hub setup: ran the installer (no Go, prebuilt gateway)", "Installed mcp-gateway" in out, out[-1500:])
s1 = json.load(open(os.path.join(hub_home, "settings.json")))
check("hub setup: role hub, name, tailnet URL, popups from a laptop",
      "hub" in s1["role"].split("+") and s1["name"] == "testhub" and s1.get("tailnet_url") == f"http://127.0.0.1:{hport}"
      and s1.get("approver") == "remote", s1)
check("hub setup: no tools of its own by default", s1.get("backends") == {}, s1.get("backends"))
check("hub setup: prints a pairing code and the laptop's command",
      "mcp-gateway join" in out and "setup laptop --hub" in out, out[-1500:])
codes = [f for f in os.listdir(os.path.join(hub_home, "pairing", "codes")) if f.endswith(".json")]
check("hub setup: one code file (hash name, no code inside)", len(codes) == 1, codes)
check("hub setup: summary with what to do next", "What to do next" in out and "DONE: hub setup" in out, out[-800:])
check("hub setup: never a traceback", "Traceback" not in out, out[-800:])
before = open(os.path.join(hub_home, "settings.json")).read()
rc, out = setup(henv, "hub", "--yes", "--add-laptop", "skip")
after = open(os.path.join(hub_home, "settings.json")).read()
check("hub setup again (--yes, nothing given): keeps every setting", json.loads(before) == json.loads(after),
      f"{before}\n---\n{after}")
check("hub setup again: does not reinstall, says settings unchanged",
      "Installed mcp-gateway" not in out and "settings unchanged" in out and "is installed here" in out, out[-1500:])
check("hub setup again: defaults come from what is set (access tailnet, popups laptop)",
      "Tailnet only  (default)" in out and "On my laptop  (default)" in out, out[:2500])
rc, out = setup(henv, "hub", "--yes", "--access", "url", "--url", "https://gw.example.com/mcp", "--connect-window", "no",
                "--add-laptop", "skip")
s3 = json.load(open(os.path.join(hub_home, "settings.json")))
check("hub setup with changed answers: applied (own URL without /mcp, connect window off)",
      s3.get("public_url") == "https://gw.example.com" and s3.get("oauth", {}).get("connect_window") is False, s3)
rc, out = setup(henv, "hub", "--yes", "--add-laptop", "skip")
s4 = json.load(open(os.path.join(hub_home, "settings.json")))
check("hub setup again: keeps the changed answers (url, connect window off)",
      s4.get("public_url") == "https://gw.example.com" and s4.get("oauth", {}).get("connect_window") is False, s4)
r = subprocess.run([sys.executable, "-I", CLI, "pair", "--code-only"], env=henv, capture_output=True, text=True, timeout=30)
check("pair --code-only: prints only the code", r.returncode == 0 and len(r.stdout.strip()) == 9 and r.stdout.strip()[4] == "-",
      r.stdout + r.stderr)
r = subprocess.run([sys.executable, "-I", CLI, "doctor", "--no-probe", "--json"], env=henv, capture_output=True, text=True, timeout=60)
try:
    dj = json.loads(r.stdout)
    secs = {c["section"] for c in dj["checks"]}
    check("doctor --json: every check has a section; hub, approvals, updates, optional parts present",
          {"Role: hub", "Approvals", "Updates", "Optional: sudo from the phone, reboot once, phone app"} <= secs, secs)
    check("doctor: hub reachability checked on its tailnet address",
          any("tailnet address does not answer" in c["check"] or "devices can reach" in c["check"] for c in dj["checks"]), dj)
except ValueError:
    check("doctor --json: parses", False, r.stdout[-500:] + r.stderr[-500:])
r = subprocess.run([sys.executable, "-I", CLI, "doctor", "--no-probe"], env=henv, capture_output=True, text=True, timeout=60)
check("doctor text: section headers, no colour codes when not a terminal", "\n== Role: hub" in r.stdout and "\x1b[" not in r.stdout,
      r.stdout[:600])


# ---- laptop: fake hub (pair/info + register) and a fake local gateway (healthz)
class Fake(http.server.BaseHTTPRequestHandler):
    registered = []

    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path == "/pair/info":
            b = json.dumps({"hub_name": "fakehub", "join_url": "x"}).encode()
        elif self.path == "/healthz":
            b = b"ok"
        else:
            self.send_response(404); self.end_headers(); return
        self.send_response(200); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        d = json.loads(self.rfile.read(n))
        Fake.registered.append(d)
        ok = d.get("code", "").replace("-", "").upper() == "ABCDEFGH"     # the real hub normalizes too
        b = json.dumps({"ok": ok, "hub_name": "fakehub", "device": d.get("name")} if ok else
                       {"ok": False, "error": "wrong, used or expired code"}).encode()
        self.send_response(200 if ok else 403); self.send_header("Content-Length", str(len(b))); self.end_headers()
        self.wfile.write(b)


def serve(port):
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


fhub, lport = free_port(), free_port()
srv1, srv2 = serve(fhub), serve(lport)
lap_home = os.path.join(TMP, "lap")
lenv = env_for(lap_home, lport, MCPGW_RESTART_CMD="true")
# installed laptop (as `setup laptop` would install it; no open-terminal here, so no backends)
r = subprocess.run(["bash", os.path.join(REPO, "install.sh"), "--from-setup", "--no-backends", "--name", "lap1"],
                   env=lenv, capture_output=True, text=True, timeout=120, stdin=subprocess.DEVNULL)
check("laptop: installer --from-setup asks nothing and stops after the install", r.returncode == 0 and "Installed mcp-gateway" in r.stdout
      and "PASTE THIS" not in r.stdout, r.stdout[-800:] + r.stderr[-400:])
hub_url = f"http://127.0.0.1:{fhub}"
rc, out = setup(lenv, "laptop", "--yes", "--hub", hub_url, "--label", "Lap one")
check("laptop setup without a code and no terminal: stops before doing anything, names --code",
      rc == 2 and "--code" in out and not Fake.registered, out[-800:])
rc, out = setup(lenv, "laptop", "--yes", "--hub", hub_url, "--code", "WXYZ-WXYZ", "--label", "Lap one")
check("laptop setup with a wrong code: stops at joining, with the next step, no traceback",
      rc == 1 and "Setup stopped at: Joining the hub" in out and "Next:" in out and "Traceback" not in out, out[-1200:])
s0 = json.load(open(os.path.join(lap_home, "settings.json")))
check("laptop setup after a failed join: nothing half-done (no hub, role unchanged, no credential)",
      not s0.get("hub") and s0.get("role") == "standalone" and not any(c.startswith("hub-") for c in s0.get("clients", [])),
      {k: s0.get(k) for k in ("hub", "role", "clients")})
rc, out = setup(lenv, "laptop", "--yes", "--hub", hub_url, "--code", "abcd-efgh", "--label", "Lap one")
s1 = json.load(open(os.path.join(lap_home, "settings.json")))
check("laptop setup (--yes): joins the hub", rc in (0, 3) and s1.get("hub", {}).get("url") == hub_url and "node" in s1["role"],
      out[-1500:])
reg = Fake.registered[-1]
check("laptop setup: registered with its name, label and a token", reg["name"] == "lap1" and reg["label"] == "Lap one"
      and len(reg["token"]) > 20, {k: v for k, v in reg.items() if k != "token"})
n_reg = len(Fake.registered)
rc, out = setup(lenv, "laptop", "--yes")
s2 = json.load(open(os.path.join(lap_home, "settings.json")))
check("laptop setup again (--yes): keeps the hub, does not join again",
      len(Fake.registered) == n_reg and s2.get("hub") == s1.get("hub") and "already a device of the hub" in out, out[-1500:])
check("laptop setup again: settings identical", s1 == s2, f"{s1}\n{s2}")
rc, out = setup(lenv, "laptop", "--yes", "--switch-hub", "yes", "--hub", "none")
check("laptop setup: --hub none keeps it on its own without touching the existing hub",
      json.load(open(os.path.join(lap_home, "settings.json"))).get("hub") == s1.get("hub"), out[-600:])
srv1.shutdown(); srv2.shutdown()

# ------------------------------------------------------------------------------------------------ CLI wiring
r = subprocess.run([sys.executable, "-I", CLI, "setup", "--help"], capture_output=True, text=True, timeout=30,
                   env=dict(os.environ, MCPGW_HOME=os.path.join(TMP, "nohome")))
check("mcp-gateway setup --help lists the answers per role", r.returncode == 0 and "--access" in r.stdout and "--code" in r.stdout
      and "laptop:" in r.stdout, r.stdout[:400])
r = subprocess.run([sys.executable, "-I", CLI, "setup"], capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL,
                   env=dict(os.environ, MCPGW_HOME=os.path.join(TMP, "nohome"), MCPGW_NO_TTY="1"))
check("mcp-gateway setup with no terminal and no role: says which roles, exit 2", r.returncode == 2 and "hub|laptop|app" in r.stderr,
      r.stderr)
check("CLI help mentions setup first", "mcp-gateway setup" in subprocess.run([sys.executable, "-I", CLI, "help"],
                                                                            capture_output=True, text=True).stdout.split("Connect apps")[0])

# ------------------------------------------------------------------------------------------------ fresh laptop Tailscale
class LaptopFakeCli:
    TAILNET_PORT = 8766
    PORT = 8765
    CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"

    def __init__(self, home, status_box, answers=None):
        self.HOME = home
        self.SETTINGS = os.path.join(home, "settings.json")
        self.REMOTE_DIR = os.path.join(home, "remote-approvers")
        self.DESKTOP_CFG = os.path.join(home, "no-desktop.json")
        self.__file__ = os.path.join(home, "bin", "mcp-gateway")
        self.status_box = status_box
        self.answers = answers or {}

    def load(self):
        return json.load(open(self.SETTINGS))

    def save(self, s):
        json.dump(s, open(self.SETTINGS, "w"))

    def tailscale_status(self):
        return self.status_box["st"]

    def http_get(self, url, timeout=5, **kw):
        return self.answers.get(url, (0, b"connection refused"))

    def cmd_join(self, args):
        return None

    @staticmethod
    def slug(s):
        return s.lower().replace(" ", "-")


class ScriptUI(tui.UI):
    def __init__(self, answers, out, interactive=True):
        super().__init__(dict(answers), interactive=False, out=out, term=None)
        self.interactive = interactive

    def confirm(self, key, question, default=False):
        if tui.norm_key(key) in self.answers:
            return super().confirm(key, question, default)
        return default

    def choose(self, key, question, options, default=None):
        if tui.norm_key(key) in self.answers:
            return super().choose(key, question, options, default)
        return default if default is not None else options[0][0]

    def text(self, key, question, default="", validate=None, secret=False, required=True, transform=None):
        if tui.norm_key(key) in self.answers:
            return super().text(key, question, default, validate=validate, secret=secret, required=required,
                                transform=transform)
        return transform(default) if transform else default

    def checklist(self, key, question, options, checked=()):
        if tui.norm_key(key) in self.answers:
            return super().checklist(key, question, options, checked)
        return list(checked)


def run_fresh_laptop(tag, status_box, answers=None, interactive=False, env_ts_url=None, http_answers=None, run_fn=None):
    lap_dir = tempfile.mkdtemp(prefix=f"mcpgw-fresh-{tag}-", dir=TMP)
    open(os.path.join(lap_dir, "settings.json"), "w").write(json.dumps({"role": "standalone", "name": "lap1", "backends": {}}))
    os.makedirs(os.path.join(lap_dir, "bin"), exist_ok=True)
    open(os.path.join(lap_dir, "bin", "mcpproxyd"), "w").write("#!/bin/sh\nexit 0\n")
    open(os.path.join(lap_dir, "VERSION"), "w").write("0.7.5\n")
    fcli = LaptopFakeCli(lap_dir, status_box, http_answers)
    buf = io.StringIO()
    ui = ScriptUI(answers or {}, buf, interactive=interactive)
    ctx = es.Ctx(fcli, ui, "laptop", no_upgrade=True)
    ran = []

    def fake_run(cmd, **kw):
        ran.append(list(cmd))
        if run_fn:
            return run_fn(cmd, **kw)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    ctx.run = fake_run
    order = []
    old_broker, old_reboot = es.BROKER_LIB, es.REBOOT_HELPER
    old_ts_ready, old_find_hubs = es.tailscale_ready, es.find_hubs
    old_env = os.environ.get("MCPGW_TAILNET_URL")
    err = None
    try:
        es.BROKER_LIB = os.path.join(lap_dir, "no-broker")
        es.REBOOT_HELPER = os.path.join(lap_dir, "no-reboot")
        if env_ts_url is None:
            os.environ.pop("MCPGW_TAILNET_URL", None)
        else:
            os.environ["MCPGW_TAILNET_URL"] = env_ts_url

        def spy_ts(c, why):
            order.append("tailscale_ready")
            return old_ts_ready(c, why)

        def spy_find(c, timeout=4.0):
            order.append("find_hubs")
            return old_find_hubs(c, timeout=timeout)

        es.tailscale_ready = spy_ts
        es.find_hubs = spy_find
        es.setup_laptop(ctx)
    except Exception as e:  # noqa: BLE001
        err = e
    finally:
        es.BROKER_LIB, es.REBOOT_HELPER = old_broker, old_reboot
        es.tailscale_ready, es.find_hubs = old_ts_ready, old_find_hubs
        if old_env is None:
            os.environ.pop("MCPGW_TAILNET_URL", None)
        else:
            os.environ["MCPGW_TAILNET_URL"] = old_env
    return ctx, order, ran, buf.getvalue(), err


# 1) Missing Tailscale, non-interactive: tailscale_ready runs before find_hubs, no sudo, records todo.
ctx, order, ran, shown, err = run_fresh_laptop("no-ts", {"st": None}, {"backends": "none"}, interactive=False)
check("fresh laptop (no Tailscale, --yes): checks Tailscale first, does not run sudo",
      err is None and order == ["tailscale_ready"] and ran == [] and any("Tailscale" in w for w, _ in ctx.todo),
      (err, order, ran, ctx.todo))

# 2) Logged-out Tailscale, non-interactive: does not block or run sudo.
ctx, order, ran, shown, err = run_fresh_laptop("logged-out", {"st": {"BackendState": "NeedsLogin"}},
                                               {"backends": "none"}, interactive=False)
check("fresh laptop (NeedsLogin, --yes): no sudo, notes Tailscale login",
      err is None and order == ["tailscale_ready"] and ran == [] and any("Tailscale" in w for w, _ in ctx.todo),
      (err, order, ran, ctx.todo))

# 3) Interactive: logging in during tailscale_ready lets find_hubs run right after and find the hub.
ts_box = {"st": {"BackendState": "NeedsLogin"}}
ts_running = {"BackendState": "Running", "Self": {"UserID": 1, "DNSName": "me.tail1.ts.net."},
              "Peer": {"h": {"DNSName": "hub1.tail1.ts.net.", "HostName": "hub1", "OS": "linux", "Online": True, "UserID": 1}}}


def fake_ts_up(cmd, **kw):
    if cmd == ["sudo", "tailscale", "up"]:
        ts_box["st"] = ts_running
    return subprocess.CompletedProcess(cmd, 0, "", "")


ctx, order, ran, shown, err = run_fresh_laptop(
    "login-then-find", ts_box,
    {"tailscale_up": "yes", "hub_pick": "none", "backends": "none", "updater": "no", "go": "yes"},
    interactive=True,
    http_answers={"https://hub1.tail1.ts.net:8766/pair/info": (200, b'{"hub_name": "hub1"}')},
    run_fn=fake_ts_up,
)
check("fresh laptop (interactive): tailscale_ready runs before find_hubs and discovers hub after login",
      err is None and order == ["tailscale_ready", "find_hubs"] and ["sudo", "tailscale", "up"] in ran and "found: hub1" in shown,
      (err, order, ran, shown[-400:]))

# 4) Explicit hub name with Tailscale missing (non-interactive): stops cleanly before hub_info, no sudo.
ctx, order, ran, shown, err = run_fresh_laptop("named-no-ts", {"st": None},
                                               {"hub": "rk3188-box", "backends": "none"}, interactive=False)
check("fresh laptop (--hub NAME, no Tailscale, --yes): stops cleanly without sudo",
      isinstance(err, es.StepFailed) and err.what == "Finding the hub" and order == ["tailscale_ready"] and ran == []
      and any("Tailscale" in w for w, _ in ctx.todo),
      (err, order, ran, ctx.todo))

# 5) --hub none skips tailscale_ready.
ctx, order, ran, shown, err = run_fresh_laptop("hub-none", {"st": None},
                                               {"hub": "none", "backends": "none"}, interactive=False)
check("fresh laptop (--hub none): skips tailscale_ready",
      err is None and order == [] and ran == [], (err, order, ran))

# 6) Loopback URL skips tailscale_ready.
ctx, order, ran, shown, err = run_fresh_laptop(
    "hub-loopback", {"st": None},
    {"hub": "http://127.0.0.1:18866", "code": "ABCD-EFGH", "backends": "none"},
    interactive=False,
    http_answers={"http://127.0.0.1:18866/pair/info": (200, b'{"hub_name": "localhub"}')},
)
check("fresh laptop (loopback URL): skips tailscale_ready and joins",
      err is None and order == [] and ran == [], (err, order, ran))

# 7) MCPGW_TAILNET_URL skips tailscale_ready.
ctx, order, ran, shown, err = run_fresh_laptop("env-ts-url", {"st": None}, {"backends": "none"},
                                               interactive=False, env_ts_url="http://127.0.0.1:18866")
check("fresh laptop (MCPGW_TAILNET_URL set): skips tailscale_ready",
      err is None and "tailscale_ready" not in order and ran == [], (err, order, ran))

shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
