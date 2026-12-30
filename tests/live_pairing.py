#!/usr/bin/env python3
"""Hub + node pairing, end to end, with two real gateways side by side (hub :18765, node :18766), each in
its own throwaway home. Uses loopback instead of Tailscale (the one step that cannot run here twice).
Never touches the live gateway.

  python3 -I tests/live_pairing.py [path/to/mcpproxyd]
"""
import atexit, hashlib, json, os, re, shutil, signal, subprocess, sys, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
LIVE = os.path.expanduser("~/.mcp-gateway")
ROOT = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
sups = []


def cleanup():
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
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:400]}]"), flush=True)


class Instance:
    def __init__(self, name, port, backends, role="standalone"):
        self.home = os.path.join(ROOT, name)
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        os.makedirs(os.path.join(self.home, "bin"))
        shutil.copy(BIN, os.path.join(self.home, "bin", "mcpproxyd"))
        shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(self.home, "bin", "mcp-gateway"))
        shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(self.home, "mcpgw_commands"))
        if os.path.exists(os.path.join(LIVE, "bin", "dcg")):
            os.symlink(os.path.join(LIVE, "bin", "dcg"), os.path.join(self.home, "bin", "dcg"))
        json.dump({"name": name, "public_url": "", "role": role, "backends": backends, "clients": []},
                  open(os.path.join(self.home, "settings.json"), "w"))
        self.env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_PORT=str(port), MCPGW_NO_NOTIFY="1",
                        MCPGW_TAILNET_URL=self.url,
                        MCPGW_RESTART_CMD=f"kill $(cat {self.home}/gw.pid) 2>/dev/null; sleep 0.2")
        self.sup = None

    def cli(self, *a, timeout=120):
        return subprocess.run([sys.executable, "-I", os.path.join(self.home, "bin", "mcp-gateway"), *a],
                              env=self.env, capture_output=True, text=True, timeout=timeout)

    def start(self):
        # a tiny supervisor: like systemd Restart=always, so `restart` (kill) brings it back
        loop = (f"while true; do {self.home}/bin/mcpproxyd -config {self.home}/config.yaml -env-file {self.home}/gateway.env "
                f">> {self.home}/gw.log 2>&1 & echo $! > {self.home}/gw.pid; wait $!; sleep 0.3; done")
        self.sup = subprocess.Popen(["bash", "-c", loop], env=self.env, start_new_session=True)
        sups.append(self.sup)
        return self.wait_up()

    def stop(self):
        os.killpg(self.sup.pid, signal.SIGKILL)
        self.sup.wait()
        try:
            os.kill(int(open(f"{self.home}/gw.pid").read()), signal.SIGKILL)
        except (OSError, ValueError):
            pass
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


live_backends = json.load(open(os.path.join(LIVE, "settings.json")))["backends"]
node_backends = {k: v for k, v in live_backends.items() if k == "terminal"} or live_backends

hub = Instance("pi-hub", 18765, {}, role="hub")
node = Instance("old-laptop", 18766, node_backends)
for inst in (hub, node):
    inst.cli("client", "add", "tester")
    inst.cli("trust", "add", "client:tester")
    r = inst.cli("render")
    check(f"{inst.home.rsplit('/', 1)[1]}: render", r.returncode == 0, r.stderr)
check("empty hub starts (no backends yet)", hub.start(), open(hub.home + "/gw.log").read()[-500:])
check("node starts", node.start())
HT = hub.env_value("CLIENT_TOKEN_TESTER")
c = Client(hub.url, HT)
c.initialize()
code, tools = c.tools()
check("empty hub lists only gateway_status", tools == ["gateway_status"], tools)

# ---- join page shows the command, never runs anything
page = urllib.request.urlopen(hub.url + "/join?code=ABCD-EFGH").read().decode()
check("/join page shows the exact command", f"mcp-gateway join {hub.url} ABCD-EFGH" in page and "Nothing runs" in page)

# ---- wrong code: clear failure, nothing left behind on the node
r = node.cli("join", hub.url, "WRNG-CODE", "--node-url", node.url)
check("wrong code -> clear failure", r.returncode != 0 and "wrong, used or expired code" in r.stderr + r.stdout, r.stdout + r.stderr)
s = json.load(open(node.home + "/settings.json"))
trust = json.load(open(node.home + "/trusted.json"))
check("failed join leaves no hub credential or trust on the node",
      "hub-pi-hub" not in s["clients"] and "client:hub-pi-hub" not in trust, (s["clients"], list(trust)))

# ---- pair + join
pair = subprocess.Popen([sys.executable, "-I", os.path.join(hub.home, "bin", "mcp-gateway"), "pair", "--no-qr"],
                        env=hub.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
code_line = ""
for _ in range(50):
    line = pair.stdout.readline()
    if "mcp-gateway join" in line:
        code_line = line
        break
m = re.search(r"mcp-gateway join (\S+) ([A-Z0-9]{4}-[A-Z0-9]{4})", code_line)
check("pair prints the join command with an 8-char code", bool(m), code_line)
CODE = m.group(2) if m else "XXXX-XXXX"
codes_dir = os.path.join(hub.home, "pairing", "codes")
check("the code is stored only as a hash", not any(CODE.replace("-", "") in f for f in os.listdir(codes_dir)))
t0 = time.time()
r = node.cli("join", hub.url, CODE, "--node-url", node.url)
out = r.stdout + r.stderr
check("join succeeds", r.returncode == 0 and "SUCCESS" in out, out)
check("join output is [n/4] steps and ends with the next step", all(f"[{i}/4]" in out for i in range(1, 5)) and
      out.strip().splitlines()[-1].strip().startswith("connector in your apps (the website's Connect apps page, or `mcp-gateway connect`"), out)
rest, _ = pair.communicate(timeout=60)
check("pair on the hub finishes by itself with SUCCESS", pair.returncode == 0 and "SUCCESS: device 'old-laptop'" in rest, rest)
check("hub came back after applying the device", hub.wait_up())
hs = json.load(open(hub.home + "/settings.json"))
NODE_TOKEN = node.env_value("CLIENT_TOKEN_HUB_PI_HUB")
check("device stored in hub settings without its token",
      "old-laptop" in hs.get("devices", {}) and NODE_TOKEN and NODE_TOKEN not in json.dumps(hs), hs.get("devices"))
check("pairing result file removed after folding (token lives only in gateway.env)",
      not os.listdir(os.path.join(hub.home, "pairing", "results")))

c = Client(hub.url, HT)
c.initialize()
code, tools = c.tools()
# a node with several backends prefixes them (old-laptop_terminal_run_command); with one, it does not
RUN = next((t for t in tools if t.startswith("old-laptop_") and t.endswith("run_command")), "old-laptop_run_command")
check("hub lists the node's tools with the device prefix", RUN in tools and
      "old-laptop_gateway_status" in tools and "gateway_status" in tools, tools)
code, raw = c.request("tools/list")
desc = [t["description"] for t in raw["result"]["tools"] if t["name"] == RUN][0]
check("device tools keep the node's label [RUNS ON: OLD-LAPTOP]", desc.startswith("[RUNS ON: OLD-LAPTOP"), desc[:80])
code, r = c.call(RUN, {"command": "echo ok-from-node"})
check("hub -> node call runs on the node", isinstance(r, dict) and not r.get("isError") and "ok-from-node" in r.get("text", ""), r)

# ---- reused and expired codes
r = node.cli("join", hub.url, CODE, "--node-url", node.url, "--name", "again")
check("reused code refused", r.returncode != 0 and "wrong, used or expired" in r.stdout + r.stderr, r.stdout + r.stderr)
exp = "EXPDCODE"
open(os.path.join(codes_dir, hashlib.sha256(exp.encode()).hexdigest() + ".json"), "w").write(
    json.dumps({"expires": "2020-01-01T00:00:00Z"}))
r = node.cli("join", hub.url, exp, "--node-url", node.url, "--name", "late")
check("expired code refused with 'expired'", r.returncode != 0 and "expired" in r.stdout + r.stderr, r.stdout + r.stderr)

# ---- node killed while paired
node.stop()
for _ in range(45):   # only missed heartbeats make a computer offline (device_down_after): 10 to 19 s
    if "OFFLINE" in c.call("gateway_status")[1].get("text", ""):
        break
    time.sleep(1)
code, r = c.call(RUN, {"command": "echo hi"})
check("node off -> plain 'Device ... is offline' result", r.get("isError") and "Device OLD-LAPTOP is offline" in r.get("text", ""), r)
code, tools = c.tools()
check("node off -> its tools stay listed (cached catalog)", RUN in tools, tools)
code, st = c.call("gateway_status")
check("gateway_status shows the device OFFLINE", "OFFLINE" in st.get("text", ""), st)
# hub restart while the node is off: catalog persisted on the hub
hub.stop()
hub.start()
c = Client(hub.url, HT)
c.initialize()
code, tools = c.tools()
check("hub restarted with node off still lists the node's tools", RUN in tools, tools)
node.start()
ok = False
for _ in range(90):
    code, r = c.call(RUN, {"command": "echo back"})
    if isinstance(r, dict) and not r.get("isError") and "back" in r.get("text", ""):
        ok = True
        break
    time.sleep(1)
check("node back -> calls work again without touching the hub", ok, r)

# ---- rate limit: repeated wrong codes lock pairing
for i in range(5):
    node.cli("join", hub.url, f"BADC-OD{i}{i}", "--node-url", node.url, "--name", f"x{i}")
r = node.cli("join", hub.url, "ABCD-EFGH", "--node-url", node.url, "--name", "y")
check("after 5 wrong codes pairing is locked (rate limit)", r.returncode != 0 and "too many pairing attempts" in r.stdout + r.stderr,
      r.stdout + r.stderr)

print(("ALL PASSED" if all(results) else "SOME FAILED") + f" ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
