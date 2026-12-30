#!/usr/bin/env python3
"""Hub website + seamless devices, end to end: a real hub (:18795, no tools of its own, like a headless box) and
real node gateways (:18796 laptop-1, :18797 laptop-2, :18798 laptop-3 joins later from a website code), each in its
own throwaway home, paired over loopback. Each laptop runs a `where` server (says which computer it is) and a fake
`terminal` file server that records every call, so the probe can be shown to never write or run anything.

The website is reached through a tiny local proxy that adds what `tailscale serve` adds (Tailscale-User-Login, the
tailnet Host and Origin), exactly as a phone on the tailnet would reach it.

Never touches the live gateway, its files, or Tailscale.

  python3 -I tests/live_hubweb.py [path/to/mcpproxyd] [--serve]
  --serve: after the checks, keep everything running and print the website URL (for a browser test); Ctrl-C ends it.
"""
import atexit, http.client, http.server, json, os, re, shutil, signal, subprocess, sys, threading, time, urllib.error
import urllib.parse, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

args = [a for a in sys.argv[1:] if not a.startswith("--")]
SERVE = "--serve" in sys.argv
BIN = args[0] if args else os.path.join(REPO, ".work", "mcpproxyd")
ROOT = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
ORIGIN_HOST = "pi-hub.example-tailnet.ts.net:8766"
ORIGIN = "https://" + ORIGIN_HOST
OWNER = "owner@example.com"
WEB_PORT = 18799
sups, stop = [], threading.Event()


def cleanup():
    stop.set()
    for p in sups:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    if subprocess.run(["findmnt", ROOT], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(cleanup)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:700]}]"), flush=True)


WHERE = os.path.join(ROOT, "where_server.py")
open(WHERE, "w").write(r'''
import json, os, sys
WHO = os.environ.get("WHO", "?")
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    r = None
    if m["method"] == "initialize":
        r = {"protocolVersion": m["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
             "serverInfo": {"name": "where", "version": "1"}}
    elif m["method"] == "tools/list":
        r = {"tools": [{"name": "where", "description": "Says which computer this is.", "inputSchema": {"type": "object", "properties": {}}}]}
    elif m["method"] == "tools/call":
        r = {"content": [{"type": "text", "text": "I am " + WHO}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r} if r is not None else
                     {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "no"}}), flush=True)
''')

# A fake open-terminal: same tool names and result shapes; every call is appended to $FSLOG.
FAKEFS = os.path.join(ROOT, "fakefs_server.py")
open(FAKEFS, "w").write(r'''
import json, os, sys
WHO, LOG = os.environ.get("WHO", "?"), os.environ["FSLOG"]
FILES = {"/etc/hostname": WHO + "\n", "notes/todo.txt": "buy milk\ncall " + WHO + "\nthird\n"}
DIRS = {".": [("notes", "directory", 4096)], "notes": [("todo.txt", "file", 26)], "/etc": [("hostname", "file", 9)]}
def err(t):
    return {"isError": True, "content": [{"type": "text", "text": "HTTP error 404: Not Found - " + json.dumps({"detail": t})}]}
def ok(d):
    return {"content": [{"type": "text", "text": json.dumps(d)}]}
TOOLS = ["read_file", "list_files", "run_command", "write_file", "replace_file_content"]
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    r = None
    if m["method"] == "initialize":
        r = {"protocolVersion": m["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
             "serverInfo": {"name": "fakefs", "version": "1"}}
    elif m["method"] == "tools/list":
        r = {"tools": [{"name": n, "description": n, "inputSchema": {"type": "object", "properties": {}}} for n in TOOLS]}
    elif m["method"] == "tools/call":
        n, a = m["params"]["name"], m["params"].get("arguments") or {}
        with open(LOG, "a") as f:
            f.write(json.dumps({"tool": n, "args": a}) + "\n")
        if n == "read_file":
            c = FILES.get(a.get("path"))
            if c is None:
                r = err("File not found")
            else:
                lines = c.splitlines(True)
                r = ok({"path": a["path"], "content": "".join(lines[a.get("start_line", 1) - 1:a.get("end_line", len(lines))]),
                        "total_lines": len(lines)})
        elif n == "list_files":
            d = DIRS.get(a.get("directory"))
            r = err("Directory not found") if d is None else ok({"dir": a["directory"], "entries": [
                {"name": x, "type": t, "size": s, "modified": 1764800000} for x, t, s in d]})
        else:
            r = ok({"done": n})
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r} if r is not None else
                     {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "no"}}), flush=True)
''')


class Instance:
    def __init__(self, name, port, role="standalone", backends=True):
        self.name = name
        self.home = os.path.join(ROOT, name)
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.fslog = os.path.join(self.home, "fs-calls.jsonl")
        os.makedirs(os.path.join(self.home, "bin"))
        shutil.copy(BIN, os.path.join(self.home, "bin", "mcpproxyd"))
        shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(self.home, "bin", "mcp-gateway"))
        shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(self.home, "mcpgw_commands"))
        for f in ("devwatch.py", "approver.py"):
            shutil.copy(os.path.join(REPO, "gateway", f), os.path.join(self.home, f))
        be = {}
        if backends:
            be = {"probe": {"command": [sys.executable, "-I", WHERE], "env": {"WHO": name}},
                  "terminal": {"command": [sys.executable, "-I", FAKEFS], "env": {"WHO": name, "FSLOG": self.fslog}}}
        json.dump({"name": name, "public_url": "", "role": role, "backends": be, "clients": [],
                   "multidevice": {"picker_seconds": 8}},
                  open(os.path.join(self.home, "settings.json"), "w"))
        self.env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_PORT=str(port), MCPGW_NO_NOTIFY="1",
                        MCPGW_TAILNET_URL=self.url,
                        MCPGW_RESTART_CMD=f"kill $(cat {self.home}/gw.pid) 2>/dev/null; sleep 0.2")
        self.items, self.policy = [], (lambda item: None)

    def cli(self, *a, timeout=120, stdin=None):
        return subprocess.run([sys.executable, "-I", os.path.join(self.home, "bin", "mcp-gateway"), *a],
                              env=self.env, capture_output=True, text=True, timeout=timeout, input=stdin)

    def settings(self, fn):
        p = os.path.join(self.home, "settings.json")
        s = json.load(open(p))
        fn(s)
        json.dump(s, open(p, "w"))

    def start(self):
        # Like systemd's Restart=always + ExecStartPre=render: the hub exits after a website join and comes back.
        loop = (f"while true; do {sys.executable} -I {self.home}/bin/mcp-gateway render --quiet >/dev/null 2>&1; "
                f"{self.home}/bin/mcpproxyd -config {self.home}/config.yaml -env-file {self.home}/gateway.env "
                f">> {self.home}/gw.log 2>&1 & echo $! > {self.home}/gw.pid; wait $!; sleep 0.3; done")
        p = subprocess.Popen(["bash", "-c", loop], env=self.env, start_new_session=True)
        sups.append(p)
        return self.wait_up()

    def pid(self):
        try:
            return int(open(f"{self.home}/gw.pid").read())
        except (OSError, ValueError):
            return 0

    def restart(self):
        old = self.pid()
        try:
            os.kill(old, signal.SIGTERM)
        except OSError:
            pass
        for _ in range(100):
            if self.pid() != old:
                break
            time.sleep(0.1)
        return self.wait_up()

    def wait_up(self, t=30):
        for _ in range(t * 10):
            try:
                if urllib.request.urlopen(self.url + "/healthz", timeout=1).status == 200:
                    return True
            except Exception:
                time.sleep(0.1)
        return False

    def env_value(self, k):
        for line in open(os.path.join(self.home, "gateway.env")):
            if line.startswith(k + "="):
                return line.split("=", 1)[1].strip().strip('"')

    def fs_calls(self):
        try:
            return [json.loads(l) for l in open(self.fslog)]
        except OSError:
            return []

    def approver(self):
        """A person at this computer: answers popups by self.policy(item) -> 'approve' | 'reject' | None; every
        popup it sees is recorded in self.items (answered or not)."""
        def loop():
            seen = set()
            while not stop.is_set():
                try:
                    tok = self.env_value("MCPPROXY_APPROVAL_TOKEN")
                    req = urllib.request.Request(self.url + "/approvals/", headers={"Authorization": "Bearer " + tok})
                    for it in json.loads(urllib.request.urlopen(req, timeout=3).read() or b"[]"):
                        if it["id"] not in seen:
                            seen.add(it["id"])
                            self.items.append(it)
                        v = self.policy(it)
                        if v is None:
                            continue
                        r = urllib.request.Request(f"{self.url}/approvals/{it['id']}/{v}", method="POST",
                                                   headers={"Authorization": "Bearer " + tok})
                        try:
                            urllib.request.urlopen(r, timeout=3)
                        except urllib.error.HTTPError:
                            pass
                except Exception:
                    pass
                time.sleep(0.2)
        threading.Thread(target=loop, daemon=True).start()


# ---- the phone's view: a proxy that adds what `tailscale serve` adds on the tailnet port
class TsServe(http.server.BaseHTTPRequestHandler):
    hub_port = 0
    login = OWNER

    def log_message(self, *a):
        pass

    def _go(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else None
        h = {k: v for k, v in self.headers.items() if k.lower() not in ("host", "origin", "content-length", "connection")}
        h["Host"] = ORIGIN_HOST
        h["X-Forwarded-Host"] = ORIGIN_HOST
        h["X-Forwarded-Proto"] = "https"
        if self.login:
            h["Tailscale-User-Login"] = self.login
        if self.headers.get("Origin"):
            # the browser is on http://127.0.0.1:WEB_PORT; on the tailnet it is the hub's own https origin
            h["Origin"] = ORIGIN if self.headers["Origin"] == f"http://127.0.0.1:{WEB_PORT}" else self.headers["Origin"]
        c = http.client.HTTPConnection("127.0.0.1", self.hub_port, timeout=30)
        c.request(self.command, self.path, body=body, headers=h)
        r = c.getresponse()
        data = r.read()
        self.send_response(r.status)
        for k, v in r.getheaders():
            if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = do_POST = _go


def web(path, form=None, origin=True, login=OWNER, raw_headers=None):
    """A request as the phone's browser makes it through tailscale serve. Returns (status, body, headers)."""
    h = {"Host": ORIGIN_HOST, "X-Forwarded-Host": ORIGIN_HOST}
    if login:
        h["Tailscale-User-Login"] = login
    data = None
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        h["Content-Type"] = "application/x-www-form-urlencoded"
        if origin:
            h["Origin"] = ORIGIN
    h.update(raw_headers or {})
    c = http.client.HTTPConnection("127.0.0.1", hub.port, timeout=30)
    c.request("POST" if form is not None else "GET", path, body=data, headers=h)
    r = c.getresponse()
    return r.status, r.read().decode(errors="replace"), dict(r.getheaders())


def csrf(page):
    m = re.search(r'name="csrf" value="([^"]+)"', page)
    return m.group(1) if m else ""


def pending_web_ids():
    st, body, _ = web("/hub/api/pending")
    return json.loads(body).get("ids", []) if st == 200 else []


def text_of_call(cl, name, a=None):
    _, r = cl.call(name, a)
    return r if isinstance(r, dict) else {"isError": True, "text": str(r)}


hub = Instance("pi-hub", 18795, role="hub", backends=False)
n1 = Instance("laptop-1", 18796)
n2 = Instance("laptop-2", 18797)
n3 = Instance("laptop-3", 18798)
for inst in (hub, n1, n2):
    inst.cli("client", "add", "tester")
    inst.cli("trust", "add", "client:tester")
    check(f"{inst.name}: render", inst.cli("render").returncode == 0)
    check(f"{inst.name}: starts", inst.start(), open(inst.home + "/gw.log").read()[-400:] if os.path.exists(inst.home + "/gw.log") else "")
    inst.approver()

for node in (n1, n2):
    pair = subprocess.Popen([sys.executable, "-I", os.path.join(hub.home, "bin", "mcp-gateway"), "pair", "--no-qr"],
                            env=hub.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    code_line = ""
    for _ in range(50):
        line = pair.stdout.readline()
        if "mcp-gateway join" in line:
            code_line = line
            break
    m = re.search(r"mcp-gateway join (\S+) ([A-Z0-9]{4}-[A-Z0-9]{4})", code_line)
    r = node.cli("join", hub.url, m.group(2) if m else "XXXX-XXXX", "--node-url", node.url)
    check(f"{node.name} joins the hub (CLI code)", r.returncode == 0 and "SUCCESS" in r.stdout, r.stdout + r.stderr)
    try:
        pair.wait(30)
    except subprocess.TimeoutExpired:
        pair.kill()
    hub.wait_up()

# The owner's choices: default computer laptop-1, mode relaxed (the CLI default); website on (an https tailnet URL).
hub.settings(lambda s: (s.update(tailnet_url=ORIGIN, repo_branch="hub-on-headless-arm-box"),
                        s.setdefault("multidevice", {}).update(default_device="laptop-1")))
check("hub: render with website + default", hub.cli("render").returncode == 0)
cfg = open(hub.home + "/config.yaml").read()
check("config: mode relaxed by default, default laptop-1, website on",
      "  mode: relaxed" in cfg and 'default_device: "laptop-1"' in cfg and "\nweb:\n" in cfg, cfg[-900:])
check("hub restarts with the website", hub.restart(), open(hub.home + "/gw.log").read()[-600:])
time.sleep(2)   # device probes
HT = hub.env_value("CLIENT_TOKEN_TESTER")
popups = lambda: [it for n in (n1, n2, hub) for it in n.items if it.get("tool", "").startswith("device-")]

# ---- B1: a chat that never reports its computer runs on the default, and says so first
c = Client(hub.url, HT)
_, init = c.initialize()
ins = ((init or {}).get("result") or {}).get("instructions", "")
check("instructions name the computers, mark the default, and give the session code up front",
      "LAPTOP-1 (default)" in ins and re.search(r"session code is [0-9]{6}", ins) and "Every result starts with" in ins, ins[-700:])
t0 = time.time()
r = text_of_call(c, "probe_where")
check("first call of a chat without device_whoami: refused at once, says it will run on the default",
      r["isError"] and "I am" not in r["text"] and "LAPTOP-1, the user's default computer" in r["text"] and time.time() - t0 < 3, r)
r = text_of_call(c, "probe_where")
check("the repeat runs on the default computer and STARTS with 'Ran on LAPTOP-1'",
      not r["isError"] and r["text"].startswith("Ran on LAPTOP-1") and "I am laptop-1" in r["text"], r)
check("relaxed mode: no popup anywhere for a new chat", not popups(), popups())

# ---- B1: device_whoami still wins over the default
c2 = Client(hub.url, HT)
_, init2 = c2.initialize()
m = re.search(r"session code is ([0-9]{6})", ((init2 or {}).get("result") or {}).get("instructions", ""))
msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "device_whoami", "arguments": {"code": m.group(1) if m else "000000"}}}]
out = n2.cli("whoami-server", stdin="\n".join(json.dumps(x) for x in msgs) + "\n", timeout=30)
r = text_of_call(c2, "probe_where")
check("device_whoami with the code from the instructions: the FIRST call runs on laptop-2 (no refusal)",
      not r["isError"] and r["text"].startswith("Ran on LAPTOP-2") and "I am laptop-2" in r["text"], (r, out.stdout[-300:]))

# ---- B2: relaxed: naming a computer moves the chat with no popup, and back
r = text_of_call(c, "probe_where", {"device": "laptop-2"})
check("relaxed: naming laptop-2 runs there with no popup", r["text"].startswith("Ran on LAPTOP-2") and "I am laptop-2" in r["text"] and not popups(), (r, popups()))
r = text_of_call(c, "devices_use", {"device": "LAPTOP-2"})
r = text_of_call(c, "probe_where")
check("relaxed: devices_use laptop-2 switches the chat (no popup)", "I am laptop-2" in r["text"] and not popups(), (r, popups()))
r = text_of_call(c, "devices_use", {"device": "laptop-1"})
r = text_of_call(c, "probe_where")
check("relaxed: and back to laptop-1 with no popup", "I am laptop-1" in r["text"] and not popups(), (r, popups()))
r = text_of_call(c, "probe_where", {"device": "laptop-9"})
check("a computer that is not enrolled can never be used by a chat", r["isError"] and "I am" not in r["text"], r)
r = text_of_call(c, "devices_add", {"device": "laptop-9"})
check("devices_add cannot enrol a computer", "I am" not in r["text"] and "laptop-9" not in json.load(open(hub.home + "/settings.json"))["devices"], r)

# ---- B3: one tool set with a device argument; descriptions name the computers and the default
cl = Client(hub.url, HT)
cl.initialize()
_, full = cl.request("tools/list")
tl = {t["name"]: t for t in full["result"]["tools"]}
pw = tl.get("probe_where", {})
check("one shared tool set (no per-computer prefixes), each with a device argument",
      "probe_where" in tl and not any(n.startswith(("laptop-1_", "laptop-2_")) for n in tl)
      and "device" in pw.get("inputSchema", {}).get("properties", {}), sorted(tl)[:20])
check("descriptions name the computers and mark the default", "LAPTOP-1 (default)" in pw.get("description", "")
      and "LAPTOP-2" in pw.get("description", ""), pw.get("description", "")[:300])

# ---- B4: devices_probe asks every allowed computer, read-only
before = {n.name: len(n.fs_calls()) for n in (n1, n2)}
r = text_of_call(c, "devices_probe", {"op": "head", "path": "~/notes/todo.txt", "lines": 2})
check("devices_probe: one call, a table with both computers", "| Computer | Result |" in r["text"] and "LAPTOP-1" in r["text"]
      and "LAPTOP-2" in r["text"] and "call laptop-1" in r["text"] and "call laptop-2" in r["text"], r)
r = text_of_call(c, "devices_probe", {"op": "exists", "path": "~/notes"})
check("devices_probe exists", r["text"].count("yes, directory") == 2, r)
r = text_of_call(c, "devices_probe", {"op": "hostname"})
check("devices_probe hostname", "laptop-1" in r["text"] and "laptop-2" in r["text"], r)
for bad in ({"op": "run", "path": "id"}, {"op": "write", "path": "/tmp/x"}, {"op": "list", "path": ".", "command": "rm -rf /"}):
    r = text_of_call(c, "devices_probe", bad)
    check(f"devices_probe refuses {bad}", r["isError"], r)
calls = [x for n in (n1, n2) for x in n.fs_calls()[before[n.name]:]]
check("the probe only ever called read_file / list_files on the computers",
      calls and all(x["tool"] in ("read_file", "list_files") for x in calls), calls)

# ---- A: the website
st, page, hdr = web("/hub/")
check("website home: 200 for a tailnet user, names the hub and both computers, marks the default",
      st == 200 and "LAPTOP-1" in page and "LAPTOP-2" in page and "default" in page.lower(), (st, page[:600]))
check("website home: no-store and a strict CSP", hdr.get("Cache-Control") == "no-store" and "default-src 'none'" in hdr.get("Content-Security-Policy", ""), hdr)
st, _, _ = web("/hub/", login="")
check("website: refused without a Tailscale identity (e.g. Funnel or a local process)", st == 403, st)
st, _, _ = web("/hub/", raw_headers={"Tailscale-Funnel-Request": "?1"})
check("website: refused for a Funnel request", st == 403, st)
st, _, _ = web("/hub/", raw_headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example"})
check("website: refused on another host name (DNS rebinding)", st == 403, st)
for p in ("/hub/add", "/hub/connect", "/hub/approvals", "/hub/chats", "/hub/settings"):
    st, pg, _ = web(p)
    check(f"website {p}: 200", st == 200 and "<nav" in pg, (st, pg[:300]))

# Settings: forged posts change nothing; a real one switches to strict
st, pg, _ = web("/hub/settings")
tok = csrf(pg)
st, _, _ = web("/hub/settings", {"csrf": tok, "default": "laptop-2", "mode": "strict"}, origin=False,
               raw_headers={"Origin": "https://evil.example"})
check("settings: a cross-site post is refused", st == 403, st)
st, _, _ = web("/hub/settings", {"csrf": "x", "default": "laptop-2", "mode": "strict"})
check("settings: a post without the right token is refused", st == 403, st)
st, _, _ = web("/hub/settings", {"csrf": tok, "default": "laptop-1", "mode": "strict"})
prefs = json.load(open(hub.home + "/hub-prefs.json")) if os.path.exists(hub.home + "/hub-prefs.json") else {}
check("settings: strict mode saved (and who changed it)", st == 303 and prefs.get("mode") == "strict" and prefs.get("updated_by") == OWNER, (st, prefs))
check("hub log names who changed the settings", "hub website: settings changed" in open(hub.home + "/gw.log").read())

# ---- A4: strict: adding a computer to a chat asks; the question shows on the website and the website's answer counts
n2.policy = lambda it: None          # nobody at laptop-2: the phone answers
c = Client(hub.url, HT)              # a new chat (strict now): runs on the default, then asks to add laptop-2
c.initialize()
text_of_call(c, "probe_where")
r = text_of_call(c, "probe_where")
check("strict: a new chat still runs on the default (no popup for the default)", "I am laptop-1" in r["text"] and not popups(), (r, popups()))
r = text_of_call(c, "probe_where", {"device": "laptop-2"})
check("strict: naming a computer new to the chat does not run there without asking", "I am" not in r["text"], r)
res = {}
th = threading.Thread(target=lambda: res.update(r=text_of_call(c, "devices_add", {"device": "laptop-2"})))
th.start()
ids = []
for _ in range(50):
    ids = pending_web_ids()
    if ids:
        break
    time.sleep(0.2)
st, pg, _ = web("/hub/approvals")
check("strict: moving the chat to laptop-2 shows a question on the website Approvals page",
      ids and "LAPTOP-2" in pg and 'value="accept"' in pg, (ids, pg[:800]))
# wait for the condition (the popup is visible to laptop-2's approver), not a fixed time: it is polled every 0.2 s
pc_popup = lambda: any(it.get("tool") == "device-add" or it.get("tool") == "device-pick" for it in n2.items)
for _ in range(100):
    if pc_popup():
        break
    time.sleep(0.1)
check("strict: the PC popup shows too (laptop-2's own popup)", pc_popup(), n2.items)
qid = next((i for i in ids if i.startswith("q")), ids[0] if ids else "")
st, _, hd = web(f"/hub/questions/{qid}", {"csrf": csrf(pg), "action": "accept"})
th.join(30)
r = text_of_call(c, "probe_where", {"device": "laptop-2"})
check("strict: Accept on the phone adds laptop-2; the call runs there", st == 303 and "I am laptop-2" in r.get("text", ""), (st, hd, res, r))
time.sleep(0.6)
check("the PC popup closed once the phone answered", not [x for x in json.loads(urllib.request.urlopen(urllib.request.Request(
    n2.url + "/approvals/", headers={"Authorization": "Bearer " + n2.env_value("MCPPROXY_APPROVAL_TOKEN")})).read() or b"[]")
    if x.get("tool", "").startswith("device-")])

# ---- A4: a new app (session approval on the hub) approved from the phone
hub.cli("client", "add", "newapp")
hub.restart()
time.sleep(1.5)
NT = hub.env_value("CLIENT_TOKEN_NEWAPP")
na = Client(hub.url, NT)
na.initialize()
web("/hub/api/pending")   # the Approvals page is open on the phone (the hub has no popup service of its own here)
res = {}
th = threading.Thread(target=lambda: res.update(r=text_of_call(na, "devices_list")))
th.start()
ids = []
for _ in range(50):
    web("/hub/api/pending")
    ids = [i for i in pending_web_ids() if not i.startswith("q")]
    if ids:
        break
    time.sleep(0.2)
st, pg, _ = web("/hub/approvals")
check("a NEW app's first call shows on the website Approvals page", ids and "newapp" in pg.lower(), (ids, pg[:900]))
if ids:
    st, _, _ = web(f"/hub/approvals/{ids[0]}", {"csrf": csrf(pg), "action": "approve"})
th.join(30)
check("Approve on the phone lets the new app's call through", "Computers on this hub" in res.get("r", {}).get("text", ""), res)

# ---- A5: chats: remove a computer from a chat; it sticks even in relaxed mode
st, _, _ = web("/hub/settings", {"csrf": tok, "default": "laptop-1", "mode": "relaxed"})   # tok: from before the restart
check("a page opened before a hub restart still works (relaxed saved)", st == 303 and
      json.load(open(hub.home + "/hub-prefs.json")).get("mode") == "relaxed", st)
st, pg, _ = web("/hub/chats")
keys = re.findall(r'action="/hub/chats/([0-9a-f]{16})"', pg)
check("chats page lists the chats with their computers", st == 200 and keys and "LAPTOP-1" in pg, pg[:600])
c3 = Client(hub.url, HT)
c3.initialize()
text_of_call(c3, "probe_where")
r = text_of_call(c3, "probe_where", {"device": "laptop-2"})
def _diag():
    try:
        cat = [t.get("name") for t in json.load(open(os.path.join(hub.home, "catalogs", "laptop-2.json")))]
    except OSError as e:
        cat = f"(no catalog file: {e})"
    try:
        cl = Client(n2.url, n2.env_value("CLIENT_TOKEN_TESTER"))
        cl.initialize()
        code, raw = cl.request("tools/list")
        st = cl.call("gateway_status")
        direct = {"code": code, "keys": list((raw.get("result") or {}).keys()) if isinstance(raw, dict) else raw,
                  "extra": {k: v for k, v in (raw.get("result") or {}).items() if k != "tools"} if isinstance(raw, dict) else None,
                  "names": [t["name"] for t in (raw.get("result") or {}).get("tools", [])] if isinstance(raw, dict) else None,
                  "status": str(st)[:700]}
    except Exception as e:
        direct = f"(direct list failed: {e})"
    return {"hub_catalog_file": cat, "laptop2_lists_now": direct}
check("relaxed: before the removal the chat can use laptop-2", "I am laptop-2" in r["text"],
      (r, None if "I am laptop-2" in r["text"] else _diag()))
st, pg, _ = web("/hub/chats")
keys_now = re.findall(r'action="/hub/chats/([0-9a-f]{16})"', pg)
removed = False
for k in keys_now:      # remove laptop-2 from every chat that has it allowed
    s2, _, _ = web(f"/hub/chats/{k}", {"csrf": csrf(pg), "action": "remove", "device": "laptop-2"})
    removed = removed or s2 == 303
r = text_of_call(c3, "probe_where", {"device": "laptop-2"})
check("a computer removed on the website stays out of that chat, even in relaxed mode", removed and r["isError"] and "I am" not in r["text"], r)

# ---- A2: add a device with a website code; the hub restarts by itself and the new computer is online
n3.cli("client", "add", "tester")
n3.cli("trust", "add", "client:tester")
n3.cli("render")
n3.start()
n3.approver()
st, pg, _ = web("/hub/add")
st, code_page, _ = web("/hub/add", {"csrf": csrf(pg)})
m = re.search(r'Code: <span class="code">([A-Z2-9]{4}-[A-Z2-9]{4})</span>', code_page)
check("Add a device: a one-time code with both command blocks and a QR", m and "mcp-gateway join" in code_page and "<svg" in code_page
      and "./install.sh --role node" in code_page and "git clone -b hub-on-headless-arm-box " in code_page, code_page[:600])
code = m.group(1) if m else "XXXX-XXXX"
check("the code itself is not in the hub log", code not in open(hub.home + "/gw.log").read() and
      "hub website: pairing code created" in open(hub.home + "/gw.log").read())
old_pid = hub.pid()
r = n3.cli("join", hub.url, code, "--node-url", n3.url)
check("laptop-3 joins with the website code", r.returncode == 0 and "SUCCESS" in r.stdout, r.stdout + r.stderr)
for _ in range(100):
    if hub.pid() != old_pid:
        break
    time.sleep(0.1)
check("the hub restarted by itself after the website join", hub.pid() != old_pid and hub.wait_up())
time.sleep(2)
st, pg, _ = web("/hub/")
check("laptop-3 shows on the website home page", "LAPTOP-3" in pg, pg[:800])
r = n3.cli("join", hub.url, code, "--node-url", n3.url)
check("the website code works once only", r.returncode != 0, r.stdout + r.stderr)

ok = all(results)
print(("ALL PASSED" if ok else "SOME FAILED") + f" ({sum(results)}/{len(results)})", flush=True)

if SERVE:
    TsServe.hub_port = hub.port
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", WEB_PORT), TsServe)
    print(f"\nWEBSITE (as on the tailnet): http://127.0.0.1:{WEB_PORT}/hub/   hub mcp: {hub.url}/mcp   token env CLIENT_TOKEN_TESTER\n"
          f"HOME {hub.home}", flush=True)
    open(os.path.join(ROOT, "serve.json"), "w").write(json.dumps({"hub": hub.url, "token": HT, "web": f"http://127.0.0.1:{WEB_PORT}"}))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
sys.exit(0 if ok else 1)
