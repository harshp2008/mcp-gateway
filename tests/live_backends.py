#!/usr/bin/env python3
"""Live-style tests of backend `cwd`, `backend restart` and `probe`: a real mcpproxyd and the real CLI, three fake
backends, an alternate port, a throwaway home. Never touches the live gateway (port 8765), its files or Tailscale.
Linux only (reads /proc).

  python3 -I tests/live_backends.py [path/to/mcpproxyd]
"""
import atexit, json, os, shutil, signal, subprocess, sys, threading, time, urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
PORT = 18811
URL = f"http://127.0.0.1:{PORT}"

# The fake MCP server (stdio). argv: NAME STATE_DIR. `check` fails while STATE_DIR/NAME.broken exists.
FAKE = r'''
import json, os, sys, time
name, state = sys.argv[1], sys.argv[2]
def tool(n):
    return {"name": n, "description": "fake", "inputSchema": {"type": "object"}, "annotations": {"readOnlyHint": True}}
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    meth, p = m.get("method"), m.get("params") or {}
    res = {}
    if meth == "initialize":
        res = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
               "serverInfo": {"name": name, "version": "1"}}
    elif meth == "tools/list":
        res = {"tools": [tool("whoami"), tool("check"), tool("sleep")]}
    elif meth == "tools/call":
        t, err, out = p.get("name"), False, "ok"
        if t == "whoami":
            up = os.getppid()
            out = json.dumps({"cwd": os.getcwd(), "parent_cwd": os.readlink(f"/proc/{up}/cwd"), "pid": os.getpid(),
                              "parent_pid": up, "pwd": os.environ.get("PWD", ""),
                              "parent": open(f"/proc/{up}/cmdline", "rb").read().split(b"\0")[0].decode()})
        elif t == "check":
            f = os.path.join(state, name + ".broken")
            if os.path.exists(f):
                err, out = True, open(f).read()
        elif t == "sleep":
            time.sleep((p.get("arguments") or {}).get("seconds", 1))
            out = "slept"
        res = {"content": [{"type": "text", "text": out}], "isError": err}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)
'''

S = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
procs = []


def cleanup():
    for p in procs:
        if p.poll() is None:
            p.kill()
            p.wait()
    if subprocess.run(["findmnt", S], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{detail}]"), flush=True)


ENV = {"HOME": os.path.join(S, "home"), "MCPGW_HOME": S, "MCPGW_PORT": str(PORT), "MCPGW_NO_NOTIFY": "1",
       "PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"}
CLI = [sys.executable, "-I", os.path.join(S, "bin", "mcp-gateway")]
PROXYD = os.path.join(S, "bin", "mcpproxyd")


def cli(*a):
    return subprocess.run(CLI + list(a), env=ENV, capture_output=True, text=True, timeout=200)


def env_value(k):
    for line in open(os.path.join(S, "gateway.env")):
        if line.startswith(k + "="):
            return line.split("=", 1)[1].strip().strip('"')


def read_settings():
    with open(os.path.join(S, "settings.json")) as f:
        return json.load(f)


def write_settings(s):
    with open(os.path.join(S, "settings.json"), "w") as f:
        json.dump(s, f)


def who(client, backend):
    code, r = client.call(backend + "_whoami")
    if not isinstance(r, dict) or r.get("isError") or "text" not in r:
        return {"error": r, "code": code}
    return json.loads(r["text"])


def status(client):
    return client.call("gateway_status")[1].get("text", "")


def status_line(client, name):
    return next((l for l in status(client).splitlines() if f"{name}:" in l), "")


def alive(pid):
    try:
        with open(f"/proc/{pid}/stat") as f:
            return f.read().rsplit(")", 1)[1].split()[0] != "Z"
    except FileNotFoundError:
        return False


def sandbox_processes():
    """pids of processes running the fake server of this sandbox."""
    out = []
    for p in os.listdir("/proc"):
        if p.isdigit():
            try:
                with open(f"/proc/{p}/cmdline", "rb") as f:
                    if (S + "/fake_backend.py").encode() in f.read():
                        out.append(int(p))
            except OSError:
                pass
    return out


def wait_for(fn, seconds, step=0.5):
    end = time.time() + seconds
    while time.time() < end:
        v = fn()
        if v:
            return v
        time.sleep(step)
    return fn()


class Events:
    """The session's server-to-client stream (GET /mcp), collected in a thread."""

    def __init__(self, client):
        self.lines, self.ended = [], False
        req = urllib.request.Request(URL + "/mcp", headers={"Authorization": "Bearer " + client.token,
                                     "Mcp-Session-Id": client.sid, "Accept": "text/event-stream"})
        self.stream = urllib.request.urlopen(req, timeout=300)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.stream:
                self.lines.append(line.decode(errors="replace"))
        except Exception:
            pass
        self.ended = True

    def list_changed(self):
        return sum("notifications/tools/list_changed" in l for l in self.lines)


def admin(path, headers):
    req = urllib.request.Request(URL + path, method="POST", headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


# ------------------------------------------------------------------ setup
if not os.path.exists(BIN):
    sys.exit(f"no mcpproxyd at {BIN}")
for d in ("bin", "home", "state", "work/alpha one", "work/alpha two", "work/beta", "gwdir"):
    os.makedirs(os.path.join(S, d))
shutil.copy(BIN, PROXYD)
shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), CLI[2])
shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(S, "mcpgw_commands"))
fake = os.path.join(S, "fake_backend.py")
with open(fake, "w") as f:
    f.write(FAKE)
ALPHA, ALPHA2, BETA, GWDIR = (os.path.realpath(os.path.join(S, d))
                              for d in ("work/alpha one", "work/alpha two", "work/beta", "gwdir"))


def entry(name, **extra):
    return dict({"command": [sys.executable, "-I", fake, name, os.path.join(S, "state")]}, **extra)


write_settings({"name": "sandbox", "public_url": "", "clients": [], "backends": {
    "alpha": entry("alpha", cwd=ALPHA),
    "beta": entry("beta", cwd=BETA, probe={"tool": "check", "arguments": {}, "interval": "10s"}),
    "gamma": entry("gamma"),                      # no new fields: as in 0.1.2
}})
cli("client", "add", "test")
cli("trust", "add", "client:test")
r = cli("render")
check("render works in a fresh home", r.returncode == 0, r.stderr)
TOK, APPROVAL = env_value("CLIENT_TOKEN_TEST"), env_value("MCPPROXY_APPROVAL_TOKEN")
r = subprocess.run([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env"),
                    "-check"], env=ENV, capture_output=True, text=True, timeout=60)
check("mcpproxyd -check passes and checks each cwd and probe",
      r.returncode == 0 and "backend alpha cwd" in r.stdout and "backend beta probe" in r.stdout, r.stdout + r.stderr)

log = open(os.path.join(S, "gw.log"), "a")
gw = subprocess.Popen([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env")],
                      env=ENV, cwd=GWDIR, stdout=log, stderr=log, start_new_session=True)
procs.append(gw)


def healthy():
    try:
        return urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200
    except Exception:
        return False


if not wait_for(healthy, 15, 0.1):
    sys.exit("gateway did not start; log:\n" + open(os.path.join(S, "gw.log")).read()[-3000:])

# ------------------------------------------------------------------ 1: cwd and the parent's cwd
a, b = Client(URL, TOK), Client(URL, TOK)
a.initialize()
b.initialize()
code, tools = a.tools()
check("tools of all three backends listed",
      code == 200 and {"alpha_whoami", "beta_whoami", "gamma_whoami", "gateway_status"} <= set(tools), tools)
wa, wb, wg = who(a, "alpha"), who(a, "beta"), who(a, "gamma")
print("  alpha:", json.dumps(wa), "\n  beta: ", json.dumps(wb), "\n  gamma:", json.dumps(wg))
check("alpha: own cwd and parent's cwd are the configured cwd", wa.get("cwd") == ALPHA == wa.get("parent_cwd"), wa)
check("beta: own cwd and parent's cwd are the configured cwd", wb.get("cwd") == BETA == wb.get("parent_cwd"), wb)
check("parent is the gateway's launcher, not the gateway itself",
      wa.get("parent") == "mcp-gateway-launch" and wa.get("parent_pid") != gw.pid, wa)
check("PWD matches cwd", wa.get("pwd") == ALPHA, wa)
check("gamma (no cwd) unchanged: the gateway's folder, the gateway as parent",
      wg.get("cwd") == GWDIR == wg.get("parent_cwd") and wg.get("parent_pid") == gw.pid, wg)

# ------------------------------------------------------------------ 2: restart one backend under open sessions
ev_a, ev_b = Events(a), Events(b)
time.sleep(0.5)
b_beta, b_gamma, a_beta = who(b, "beta"), who(b, "gamma"), who(a, "beta")
sids = (a.sid, b.sid)
stop = threading.Event()
traffic = {"ok": 0, "bad": []}


def hammer():
    c = Client(URL, TOK)
    c.sid, c.n = b.sid, 1000
    while not stop.is_set():
        for name, pid in (("beta", b_beta["pid"]), ("gamma", b_gamma["pid"])):
            w = who(c, name)
            if w.get("pid") == pid:
                traffic["ok"] += 1
            else:
                traffic["bad"].append(w)
        time.sleep(0.02)


def slow_call(client, backend, seconds, box, n):
    c = Client(URL, TOK)
    c.sid, c.n = client.sid, n
    box.append(c.call(backend + "_sleep", {"seconds": seconds}))


beta_slow, alpha_slow = [], []
threads = [threading.Thread(target=hammer),
           threading.Thread(target=slow_call, args=(b, "beta", 4, beta_slow, 5000)),
           threading.Thread(target=slow_call, args=(a, "alpha", 8, alpha_slow, 6000))]
for t in threads:
    t.start()
time.sleep(1.0)

s = read_settings()
s["backends"]["alpha"]["cwd"] = ALPHA2
s["backends"]["gamma"]["hint"] = "changed but not restarted"
write_settings(s)
r = cli("backend", "restart", "alpha")
print("  " + "\n  ".join((r.stdout + r.stderr).strip().splitlines()))
check("`backend restart alpha` succeeds", r.returncode == 0 and "up" in r.stdout, r.stdout + r.stderr)
check("it says which other change waits for a full restart", "gamma" in r.stdout, r.stdout)
for t in threads[1:]:
    t.join(30)
time.sleep(1.0)
stop.set()
threads[0].join(30)

check("a call running on beta during the restart finished normally",
      beta_slow and beta_slow[0][1].get("text") == "slept" and not beta_slow[0][1].get("isError"), beta_slow)
check("a call running on alpha during the restart says it was restarted",
      alpha_slow and alpha_slow[0][1].get("isError") and "was restarted while running it" in alpha_slow[0][1]["text"],
      alpha_slow)
check(f"the other session never dropped beta or gamma ({traffic['ok']} calls, {len(traffic['bad'])} failed)",
      traffic["ok"] > 20 and not traffic["bad"], traffic["bad"][:3])
w2a, w2b = who(a, "alpha"), who(b, "alpha")
check("both sessions reach the new alpha: new cwd and parent cwd",
      all(w.get("cwd") == ALPHA2 == w.get("parent_cwd") for w in (w2a, w2b)), (w2a, w2b))
check("alpha's process is new", w2a.get("pid") not in (None, wa["pid"]), (wa, w2a))
check("the old alpha and its launcher are gone", not alive(wa["pid"]) and not alive(wa["parent_pid"]), wa)
check("beta and gamma keep the same processes in both sessions",
      who(b, "beta").get("pid") == b_beta["pid"] and who(b, "gamma").get("pid") == b_gamma["pid"]
      and who(a, "beta").get("pid") == a_beta["pid"], (b_beta, b_gamma, a_beta))
check("session ids unchanged and both sessions answer", (a.sid, b.sid) == sids and a.tools()[0] == 200
      and b.tools()[0] == 200, sids)
check("both event streams stayed open and got tools/list_changed",
      not ev_a.ended and not ev_b.ended and ev_a.list_changed() >= 1 and ev_b.list_changed() >= 1,
      (ev_a.ended, ev_b.ended, ev_a.list_changed(), ev_b.list_changed()))
line = status_line(a, "alpha")
check("gateway_status shows alpha up and when it was restarted", "DOWN" not in line and "Restarted " in line, line)

# ------------------------------------------------------------------ 3: a broken new setting changes nothing
s = read_settings()
s["backends"]["alpha"]["cwd"] = os.path.join(S, "work", "nope")
write_settings(s)
r = cli("backend", "restart", "alpha")
print("  " + "\n  ".join((r.stdout + r.stderr).strip().splitlines()))
check("restart with a missing folder is refused, naming backend and path",
      r.returncode != 0 and 'backend "alpha"' in r.stderr and os.path.join(S, "work", "nope") in r.stderr, r.stderr)
check("the old alpha keeps serving", who(a, "alpha").get("pid") == w2a["pid"], who(a, "alpha"))
r = subprocess.run([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env"),
                    "-check"], env=ENV, capture_output=True, text=True, timeout=60)
check("mcpproxyd -check fails on it", r.returncode != 0 and "does not exist" in r.stdout, r.stdout)
s["backends"]["alpha"]["cwd"] = ALPHA2
write_settings(s)
cli("render")

auth = {"Authorization": "Bearer " + APPROVAL}
check("restart without the token -> 401", admin("/admin/backends/alpha/restart", {})[0] == 401)
check("restart with a client token -> 401",
      admin("/admin/backends/alpha/restart", {"Authorization": "Bearer " + TOK})[0] == 401)
check("restart arriving through a proxy -> 403",
      admin("/admin/backends/alpha/restart", dict(auth, **{"X-Forwarded-For": "100.64.0.1"}))[0] == 403)
check("restart of an unknown backend -> 404", admin("/admin/backends/zzz/restart", auth)[0] == 404)

# ------------------------------------------------------------------ 4: the probe
check("beta up while its probe passes", "DOWN" not in status_line(a, "beta"), status_line(a, "beta"))
broken = os.path.join(S, "state", "beta.broken")
with open(broken, "w") as f:
    f.write("repository not tracked: /some/repo")
t0 = time.time()
line = wait_for(lambda: "DOWN" in status_line(a, "beta") and status_line(a, "beta"), 30)
print(f"  after {time.time() - t0:.0f} s: {line}")
check("the periodic probe turns beta DOWN with the real error",
      line and "health probe check failed" in line and "repository not tracked: /some/repo" in line, line)
check("although beta's process is running", alive(who(a, "beta").get("parent_pid", 0)), who(a, "beta"))
check("alpha and gamma stay up", all("DOWN" not in status_line(a, n) for n in ("alpha", "gamma")), status(a))
r = cli("backend", "restart", "beta")
print("  " + "\n  ".join((r.stdout + r.stderr).strip().splitlines()))
check("`backend restart beta` reports DOWN with the error and exits 1",
      r.returncode == 1 and "is DOWN" in r.stdout and "repository not tracked" in r.stdout, r.stdout + r.stderr)
os.remove(broken)
t0 = time.time()
line = wait_for(lambda: "DOWN" not in status_line(a, "beta") and status_line(a, "beta"), 60)
print(f"  after {time.time() - t0:.0f} s: {line}")
check("fixed: beta comes back by itself", line and "DOWN" not in line, status(a))
w = wait_for(lambda: who(a, "beta").get("cwd") == BETA and who(a, "beta"), 30)
check("and its tools answer again in the same session", w and w.get("parent_cwd") == BETA, who(a, "beta"))

# ------------------------------------------------------------------ 5: stop
pids = sandbox_processes()
os.killpg(gw.pid, signal.SIGTERM)
gw.wait(30)
left = wait_for(lambda: not [p for p in sandbox_processes() if alive(p)], 10)
check(f"stopping the gateway leaves no backend process behind ({len(pids)} were running)",
      pids and left, sandbox_processes())

if not all(results):
    print("---- gateway log (tail)\n" + open(os.path.join(S, "gw.log")).read()[-4000:])
print(("ALL PASSED" if all(results) else "SOME FAILED") + f" ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
