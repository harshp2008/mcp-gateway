#!/usr/bin/env python3
"""Multi-device end to end: a real hub (:18785) and two real node gateways (:18786 laptop-1, :18787 laptop-2),
each in its own throwaway home, paired with the real `pair` / `join` flow over loopback. Every computer runs a
tiny stdio MCP server whose `where` tool answers with the computer's name, so each check proves where a call ran.
Fake approvers stand in for the popups (they answer the "Use THIS computer?" questions like a person would).
Never touches the live gateway, its files, or Tailscale.

  python3 -I tests/live_multidevice.py [path/to/mcpproxyd]
"""
import atexit, json, os, re, shutil, signal, subprocess, sys, threading, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
LIVE = os.path.expanduser("~/.mcp-gateway")
ROOT = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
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
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:500]}]"), flush=True)


WHERE = os.path.join(ROOT, "where_server.py")
open(WHERE, "w").write(r'''
import json, os, sys, time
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
        r = {"tools": [{"name": "where", "description": "Says which computer this is.", "inputSchema": {"type": "object", "properties": {}}},
                       {"name": "slow", "description": "Waits ms milliseconds.", "inputSchema": {"type": "object", "properties": {"ms": {"type": "number"}}}}]}
    elif m["method"] == "tools/call":
        a = m["params"].get("arguments") or {}
        if m["params"]["name"] == "slow":
            time.sleep(float(a.get("ms", 0)) / 1000)
        r = {"content": [{"type": "text", "text": "I am " + WHO + " args=" + json.dumps(a, sort_keys=True)}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r} if r is not None else
                     {"jsonrpc": "2.0", "id": m["id"], "error": {"code": -32601, "message": "no"}}), flush=True)
''')


class Instance:
    def __init__(self, name, port, role="standalone"):
        self.name = name
        self.home = os.path.join(ROOT, name)
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        os.makedirs(os.path.join(self.home, "bin"))
        shutil.copy(BIN, os.path.join(self.home, "bin", "mcpproxyd"))
        shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(self.home, "bin", "mcp-gateway"))
        shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(self.home, "mcpgw_commands"))
        for f in ("devwatch.py", "approver.py"):
            shutil.copy(os.path.join(REPO, "gateway", f), os.path.join(self.home, f))
        if os.path.exists(os.path.join(LIVE, "bin", "dcg")):
            os.symlink(os.path.join(LIVE, "bin", "dcg"), os.path.join(self.home, "bin", "dcg"))
        be = {"command": [sys.executable, "-I", WHERE], "env": {"WHO": name}}
        backends = {"probe": be, "probe2": dict(be)}   # two backends: tool names like probe_where everywhere
        json.dump({"name": name, "public_url": "", "role": role, "backends": backends, "clients": [],
                   # strict mode, popups at once: this file covers the popup flow (relaxed: live_relaxed checks)
                   "multidevice": {"picker_seconds": 6, "sticky_hours": 4, "mode": "strict", "popup_delay_seconds": 0}},
                  open(os.path.join(self.home, "settings.json"), "w"))
        self.env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_PORT=str(port), MCPGW_NO_NOTIFY="1",
                        MCPGW_TAILNET_URL=self.url,
                        MCPGW_RESTART_CMD=f"kill $(cat {self.home}/gw.pid) 2>/dev/null; sleep 0.2")
        self.sup = None
        self.items, self.policy = [], (lambda item: None)

    def cli(self, *a, timeout=120, stdin=None):
        return subprocess.run([sys.executable, "-I", os.path.join(self.home, "bin", "mcp-gateway"), *a],
                              env=self.env, capture_output=True, text=True, timeout=timeout, input=stdin)

    def start(self):
        loop = (f"while true; do {self.home}/bin/mcpproxyd -config {self.home}/config.yaml -env-file {self.home}/gateway.env "
                f">> {self.home}/gw.log 2>&1 & echo $! > {self.home}/gw.pid; wait $!; sleep 0.3; done")
        self.sup = subprocess.Popen(["bash", "-c", loop], env=self.env, start_new_session=True)
        sups.append(self.sup)
        return self.wait_up()

    def kill_gateway(self):
        try:
            os.kill(int(open(f"{self.home}/gw.pid").read()), signal.SIGKILL)
        except (OSError, ValueError):
            pass

    def stop(self):
        os.killpg(self.sup.pid, signal.SIGKILL)
        self.sup.wait()
        self.kill_gateway()
        time.sleep(0.3)

    def wait_up(self, t=20):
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

    def approver(self):
        """A person at this computer: answers popups by self.policy(item) -> 'approve' | 'reject' | None."""
        def loop():
            done = set()
            while not stop.is_set():
                try:
                    tok = self.env_value("MCPPROXY_APPROVAL_TOKEN")
                    req = urllib.request.Request(self.url + "/approvals/", headers={"Authorization": "Bearer " + tok})
                    for it in json.loads(urllib.request.urlopen(req, timeout=3).read() or b"[]"):
                        if it["id"] in done:
                            continue
                        v = self.policy(it)
                        if v is None:
                            continue
                        done.add(it["id"])
                        self.items.append(it)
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


def scoped(token, path):
    c = Client(hub.url, token)
    c.url = hub.url + path
    return c


hub = Instance("pi-hub", 18785, role="hub")
n1 = Instance("laptop-1", 18786)
n2 = Instance("laptop-2", 18787)
for inst in (hub, n1, n2):
    inst.cli("client", "add", "tester")
    inst.cli("trust", "add", "client:tester")
    check(f"{inst.name}: render", inst.cli("render").returncode == 0)
    check(f"{inst.name}: starts", inst.start(), open(inst.home + "/gw.log").read()[-400:])
    inst.approver()

# ---- pair both laptops with the real pair/join flow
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
    check(f"{node.name} joins the hub", r.returncode == 0 and "SUCCESS" in r.stdout, r.stdout + r.stderr)
    try:
        pair.wait(30)
    except subprocess.TimeoutExpired:
        pair.kill()
    hub.wait_up()

hs = json.load(open(hub.home + "/settings.json"))
check("hub has two devices -> multi-device turns on by itself", len(hs.get("devices", {})) == 2 and
      "multidevice:" in open(hub.home + "/config.yaml").read(), hs.get("devices"))
time.sleep(2)   # device probes
HT = hub.env_value("CLIENT_TOKEN_TESTER")

# ---- one set of tool names
c = Client(hub.url, HT)
c.initialize()
code, tools = c.tools()
check("hub lists one name per tool + device tools", isinstance(tools, list) and "probe_where" in tools and "devices_list" in tools
      and "gateway_status" in tools and not any(t.startswith(("laptop-1_", "laptop-2_")) for t in tools), tools)
_, st = c.call("gateway_status")
check("gateway_status shows multi-device (counts only)", "Multi-device: on" in st["text"] and "LAPTOP-1 online" in st["text"], st["text"][-400:])

# ---- scoped URL: runs only there, refuses the other one
a = scoped(HT, "/mcp/d/laptop-1")
a.initialize()
_, r = a.call("probe_where")
check("/mcp/d/laptop-1 runs on laptop-1 with a footer", "I am laptop-1" in r["text"] and "Ran on LAPTOP-1" in r["text"], r)
check("device argument never reaches the tool", '"device"' not in r["text"], r["text"])
_, r = a.call("probe_where", {"device": "laptop-2"})
check("/mcp/d/laptop-1 refuses laptop-2 with a plain sentence", r["isError"] and "limited to LAPTOP-1" in r["text"] and "I am" not in r["text"], r)

# ---- picker: a popup on every online computer, first Accept wins
n1.policy = lambda it: "reject" if it.get("tool") == "device-pick" else None
# a person takes a moment to click: laptop-2 accepts after ~1 s, so laptop-1 sees (and declines) its popup first
n2.policy = lambda it: "approve" if it.get("tool") == "device-pick" and it.get("age_seconds", 0) >= 1.0 else None
hub.policy = lambda it: None     # the person is not at the hub
p = Client(hub.url, HT)
p.initialize()
t0 = time.time()
_, r = p.call("probe_where")
check("a new chat is refused at once with a session code (never held, nothing ran)",
      r["isError"] and "Session code" in r["text"] and "I am" not in r["text"] and time.time() - t0 < 3, (r, time.time() - t0))
for _ in range(40):              # the popups run in the background; the person clicks on laptop-2
    _, r = p.call("probe_where")
    if "I am" in r.get("text", "") or "Not this one" in r.get("text", ""):
        break
    time.sleep(0.25)
check("picker: laptop-2's Accept wins, the retry runs there", "I am laptop-2" in r["text"] and "chosen on the popup there" in r["text"], r)
check("picker answered within seconds", time.time() - t0 < 8, time.time() - t0)
pick_items = [it for it in n2.items if it.get("tool") == "device-pick"]
check("the popup item names the computer (device field)", pick_items and pick_items[0].get("device", "").startswith("LAPTOP-2"), n2.items)
check("laptop-1 got the same question (and said Not this one)", any(it.get("tool") == "device-pick" for it in n1.items), n1.items)
time.sleep(0.5)
tok = hub.env_value("MCPPROXY_APPROVAL_TOKEN")
left = json.loads(urllib.request.urlopen(urllib.request.Request(hub.url + "/approvals/", headers={"Authorization": "Bearer " + tok})).read())
check("the hub's own popup closed once laptop-2 answered", not any(x.get("tool") == "device-pick" for x in left), left)
_, r = p.call("probe_where", {"device": "laptop-1"})
check("a computer not allowed in the chat is refused with devices_add hint", r["isError"] and "devices_add" in r["text"], r)

# ---- whoami: nobody answers popups, the local device_whoami tool tells the hub
for inst in (hub, n1, n2):
    inst.policy = lambda it: None
w = Client(hub.url, HT)
w.initialize()
t0 = time.time()
_, r = w.call("probe_where")
m = re.search(r"Session code ([0-9]{6})", r["text"])
check("no answer: nothing ran, session code + ask-the-user text", r["isError"] and m and "ask the user" in r["text"] and "I am" not in r["text"], r)
check("the session code comes at once (the call is not held for the popups)", time.time() - t0 < 3, time.time() - t0)
check("same sign-in used laptop-2 last: only a suggestion, never run there",
      "last used LAPTOP-2 (a suggestion only" in r["text"] and "I am laptop-2" not in r["text"], r["text"])
msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "x", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "device_whoami", "arguments": {"code": m.group(1) if m else "000000"}}}]
out = n1.cli("whoami-server", stdin="\n".join(json.dumps(x) for x in msgs) + "\n", timeout=30)
lines = [json.loads(l) for l in out.stdout.splitlines() if l.strip()]
wt = (lines[-1].get("result") or {}).get("content", [{}])[0].get("text", "") if lines else ""
check("laptop-1's device_whoami reports the code", len(lines) == 3 and "Done" in wt and "LAPTOP-1" in wt, out.stdout + out.stderr)
_, r = w.call("probe_where")
check("after device_whoami the chat runs on laptop-1", "I am laptop-1" in r["text"] and "reported by device_whoami" in r["text"], r)
out = n2.cli("whoami-server", stdin="\n".join(json.dumps(x) for x in msgs) + "\n", timeout=30)
lines = [json.loads(l) for l in out.stdout.splitlines() if l.strip()]
check("the same code again is refused (single use)", lines and not lines[-1]["result"]["isError"] and "no longer valid" in lines[-1]["result"]["content"][0]["text"]
      and "already used" in lines[-1]["result"]["content"][0]["text"] and "devices_use" in lines[-1]["result"]["content"][0]["text"], out.stdout)
check("the code is not in any log", m and not any(m.group(1) in open(i.home + "/gw.log").read() for i in (hub, n1, n2)))

# ---- devices_remove then devices_use of another computer needs the popup there
n2.policy = lambda it: "reject" if it.get("tool") == "device-add" else None
_, r = w.call("devices_remove", {"device": "laptop-1"})
check("devices_remove laptop-1", "no longer allowed" in r["text"], r)
_, r = w.call("devices_use", {"device": "laptop-2"})
check("then devices_use laptop-2 asks on laptop-2 (declined: nothing changed)",
      r["isError"] and "Not this one" in r["text"] and any(it.get("tool") == "device-add" for it in n2.items), (r, n2.items[-3:]))
_, r = w.call("probe_where")
check("the chat did not move to laptop-2", "I am laptop-2" not in r.get("text", ""), r)
n2.policy = lambda it: None
_, r = w.call("devices_use", {"device": "laptop-1"})
check("going back to laptop-1 (its own computer) needs no popup", not r["isError"] and "LAPTOP-1" in r["text"], r)

# ---- devwatch: only score + signal names leave the computer, and the hub takes them
r = n2.cli("devwatch", "once")
first = (r.stdout.strip().splitlines() or ["{}"])[0]
try:
    pl = json.loads(first)
except ValueError:
    pl = {}
check("devwatch payload holds only kind/score/signals/os", set(pl) == {"kind", "score", "signals", "os"}, r.stdout + r.stderr)
check("the hub accepted laptop-2's hint", "hub: ok" in r.stdout, r.stdout + r.stderr)

# ---- hub restart: the chat keeps its computer (same session id, no popup)
sid = p.sid
n_items = len(n2.items) + len(n1.items)
hub.kill_gateway()
check("hub back after kill -9", hub.wait_up(), "")
time.sleep(1.5)
_, r = p.call("probe_where")
check("after a hub restart the chat still runs on laptop-2 without a popup",
      "I am laptop-2" in r.get("text", "") and p.sid == sid and len(n2.items) + len(n1.items) == n_items, r)

# ---- a computer dies mid-call: the hub does not freeze, other chats keep working
b = scoped(HT, "/mcp/d/laptop-2")
b.initialize()
res = {}
th = threading.Thread(target=lambda: res.update(r=a.call("probe_slow", {"ms": 8000})[1]))
th.start()
time.sleep(1)
n1.stop()
t0 = time.time()
_, r = b.call("probe_where")
check("laptop-2 chat answers at once while laptop-1 dies", "I am laptop-2" in r["text"] and time.time() - t0 < 3, (r, time.time() - t0))
th.join(30)
check("the interrupted laptop-1 call ends with a sentence (no hang)", "LAPTOP-1" in str(res.get("r")), res)
time.sleep(1)
_, r = a.call("probe_where")
check("offline computer: plain 'Device LAPTOP-1 is offline' answer", r["isError"] and "LAPTOP-1 is offline" in r["text"], r)

# ---- doctor + trace
r = hub.cli("doctor", "--no-probe", "--json", timeout=60)
try:
    d = json.loads(r.stdout)
    lines = " | ".join(x["check"] for x in d["checks"])
except ValueError:
    lines = r.stdout + r.stderr
check("doctor reports multi-device, computers and chat scopes (counts only)",
      "multi-device: ON" in lines and "laptop-2" in lines and "chats with a device scope" in lines and sid not in lines, lines[-800:])
hub.cli("debug", "trace", "on")
time.sleep(2.5)
tc = Client(hub.url, HT)
tc.initialize()
tc.call("probe_where", {"device": "laptop-2"})
r = hub.cli("debug", "trace", "show")
trace = open(os.path.join(hub.home, "debug", "session-trace.jsonl")).read()
check("trace show summarises sessions per sign-in", "Sign-in" in r.stdout and "Headers seen" in r.stdout, r.stdout[-600:])
check("trace never holds the token or a raw session id", HT not in trace and tc.sid not in trace and "Bearer" not in trace)
hub.cli("debug", "trace", "off")

print(f"\n{'ALL PASSED' if all(results) else 'SOME FAILED'} ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
