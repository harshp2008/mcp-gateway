#!/usr/bin/env python3
"""Live-style resilience tests: a real mcpproxyd with real backends, on an alternate port, in a
throwaway home. Never touches the live gateway (port 8765), its files, or Tailscale.

  python3 -I tests/live_resilience.py [path/to/mcpproxyd]

Scenarios: one dead backend at start; kill -9 of a backend child mid-session; kill -9 of the gateway
and restart (stale session ids); every state file truncated; approver stopped then started;
systemd Restart=always after a crash (transient user unit).
"""
import atexit, json, os, shutil, signal, subprocess, sys, threading, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
PORT = 18765
URL = f"http://127.0.0.1:{PORT}"
LIVE = os.path.expanduser("~/.mcp-gateway")

S = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
procs = []
units = []


def cleanup():
    for p in procs:
        if p.poll() is None:
            p.kill()
            p.wait()
    for u in units:
        subprocess.run(["systemctl", "--user", "stop", u], capture_output=True)
    if subprocess.run(["findmnt", S], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{detail}]"), flush=True)


ENV = dict(os.environ, MCPGW_HOME=S, MCPGW_PORT=str(PORT), MCPGW_NO_NOTIFY="1")
CLI = [sys.executable, "-I", os.path.join(S, "bin", "mcp-gateway")]


def cli(*a, quiet=True):
    r = subprocess.run(CLI + list(a), env=ENV, capture_output=True, text=True)
    if r.returncode != 0 and not quiet:
        print(r.stdout, r.stderr)
    return r


def env_value(k):
    for line in open(os.path.join(S, "gateway.env")):
        if line.startswith(k + "="):
            return line.split("=", 1)[1].strip().strip('"')


def start_gateway():
    log = open(os.path.join(S, "gw.log"), "a")
    p = subprocess.Popen([os.path.join(S, "bin", "mcpproxyd"), "-config", os.path.join(S, "config.yaml"),
                          "-env-file", os.path.join(S, "gateway.env")], env=ENV, stdout=log, stderr=log,
                         start_new_session=True)
    procs.append(p)
    for _ in range(100):
        try:
            if urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200:
                return p
        except Exception:
            time.sleep(0.1)
    raise SystemExit("gateway did not start; log:\n" + open(os.path.join(S, "gw.log")).read()[-3000:])


def stop_gateway(p, sig=signal.SIGTERM):
    os.killpg(p.pid, sig)
    p.wait()


def children_of(pid):
    out = subprocess.run(["ps", "-eo", "pid,ppid,args", "--no-headers"], capture_output=True, text=True).stdout
    rows = [l.split(None, 2) for l in out.splitlines()]
    kids, frontier = [], [str(pid)]
    while frontier:
        nxt = [r for r in rows if r[1] in frontier]
        kids += nxt
        frontier = [r[0] for r in nxt]
    return kids


# ------------------------------------------------------------------ setup
os.makedirs(os.path.join(S, "bin"))
shutil.copy(BIN, os.path.join(S, "bin", "mcpproxyd"))
shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(S, "bin", "mcp-gateway"))
shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(S, "mcpgw_commands"))
if os.path.exists(os.path.join(LIVE, "bin", "dcg")):
    os.symlink(os.path.join(LIVE, "bin", "dcg"), os.path.join(S, "bin", "dcg"))
live = json.load(open(os.path.join(LIVE, "settings.json")))            # copy of the live backends
settings = {"name": "sandbox", "public_url": "", "backends": live.get("backends", {}), "clients": []}
json.dump(settings, open(os.path.join(S, "settings.json"), "w"))
cli("backend", "add", "figcraft", "--hint", "start the FigCraft app", "--",
    "sh", "-c", "echo 'headless mcp requires both --automation-read-root and --automation-write-root' >&2; exit 2")
cli("client", "add", "test")
cli("client", "add", "stranger")
cli("trust", "add", "client:test")
r = cli("render")
check("render works in a fresh home", r.returncode == 0, r.stderr)
TOK = env_value("CLIENT_TOKEN_TEST")
STRANGER = env_value("CLIENT_TOKEN_STRANGER")
APPROVAL = env_value("MCPPROXY_APPROVAL_TOKEN")
has_terminal = "terminal" in settings["backends"]

# ------------------------------------------------------------------ 1: dead backend at start
gw = start_gateway()
c = Client(URL, TOK)
t0 = time.time()
code, _ = c.initialize()
check("initialize succeeds although figcraft exits 2", code == 200 and c.sid, code)
check("initialize not slowed by the dead backend (<12 s)", time.time() - t0 < 12, time.time() - t0)
code, tools = c.tools()
check("tools/list lists healthy backends + gateway_status, not figcraft",
      code == 200 and "gateway_status" in tools and not any(t.startswith("figcraft_") for t in tools), tools)
if has_terminal:
    code, r = c.call("terminal_run_command", {"command": "echo ok"})
    check("terminal: echo ok works", isinstance(r, dict) and not r.get("isError") and "ok" in r.get("text", ""), r)
code, r = c.call("figcraft_create_frame", {})
check("call to dead backend -> isError with reason + hint",
      r.get("isError") and "exit status 2" in r["text"] and "FigCraft app" in r["text"], r)
code, r = c.call("gateway_status")
check("gateway_status names figcraft DOWN", "figcraft: DOWN" in r.get("text", ""), r)
st = json.load(open(os.path.join(S, "backend-status.json")))
check("backend-status.json written", any(b["name"] == "figcraft" and b["state"] == "down" for b in st["backends"]), st)
check("status file mode 600", oct(os.stat(os.path.join(S, "backend-status.json")).st_mode & 0o777) == "0o600")

# ------------------------------------------------------------------ 2: kill -9 a backend child mid-session
if has_terminal:
    kids = [k for k in children_of(gw.pid) if "open-terminal" in k[2]]
    check("found the session's open-terminal child", bool(kids))
    for k in kids:
        os.kill(int(k[0]), signal.SIGKILL)
    time.sleep(0.5)
    others = [t for t in tools if not t.startswith(("terminal_", "figcraft_", "gateway_"))]
    if others:
        # a cheap read-only call on another backend; any non-transport answer proves the session lives
        code, r = c.call(others[0], {})
        check(f"other backend still answers after terminal was killed ({others[0]})", code == 200 and isinstance(r, dict), r)
    code, r = c.call("gateway_status")
    check("session survives the kill (gateway_status answers)", code == 200 and "terminal" in r.get("text", ""), r)
    ok = False
    for _ in range(60):
        code, r = c.call("terminal_run_command", {"command": "echo back"})
        if isinstance(r, dict) and not r.get("isError") and "back" in r.get("text", ""):
            ok = True
            break
        time.sleep(0.5)
    check("terminal restarts by itself in the same session", ok, r)

# ------------------------------------------------------------------ 3: kill -9 the gateway, restart
old = c.sid
stop_gateway(gw, signal.SIGKILL)
open(os.path.join(S, ".trusted.json.tmp-999"), "w").write("{stale")        # leftovers of a crash
gw = start_gateway()
c2 = Client(URL, TOK)
c2.sid = old
code, r = c2.request("tools/list")
check("stale session id after restart -> 404 (client re-initializes)", code == 404, code)
c2.sid = None
code, _ = c2.initialize()
check("re-initialize after restart works", code == 200)

# ------------------------------------------------------------------ 4: approver stopped
cs = Client(URL, STRANGER)
cs.initialize()
t0 = time.time()
code, r = cs.request("tools/list")
msg = json.dumps(r)
check("untrusted client, no approver -> refused fast with a clear message",
      time.time() - t0 < 3 and "approval service not running" in msg, (time.time() - t0, msg[:200]))
code, r = c2.call("gateway_status")
check("trusted client unaffected while approver is down", code == 200 and "backends up" in r.get("text", ""), r)
stop_poll = threading.Event()


def fake_approver(decision):
    while not stop_poll.is_set():
        req = urllib.request.Request(URL + "/approvals/", headers={"Authorization": "Bearer " + APPROVAL})
        try:
            items = json.loads(urllib.request.urlopen(req, timeout=5).read() or b"[]")
            for it in items:
                urllib.request.urlopen(urllib.request.Request(
                    f"{URL}/approvals/{it['id']}/{decision}", method="POST",
                    headers={"Authorization": "Bearer " + APPROVAL}), timeout=5)
        except Exception:
            pass
        time.sleep(0.5)


th = threading.Thread(target=fake_approver, args=("approve",), daemon=True)
th.start()
time.sleep(1.5)
cs = Client(URL, STRANGER)
cs.initialize()
code, r = cs.tools()
check("approver back -> popup flow works again (approved)", code == 200 and isinstance(r, list) and "gateway_status" in r, r)
stop_poll.set()

# ------------------------------------------------------------------ 5: every state file torn
stop_gateway(gw, signal.SIGKILL)
for f in ("settings.json", "gateway.env", "trusted.json", "oauth-clients.json", "oauth-signing-key.pem", "config.yaml"):
    p = os.path.join(S, f)
    open(p, "w").close()                       # truncated to 0 bytes, as after a hard power-off
shutil.rmtree(os.path.join(S, "sessions"), ignore_errors=True)
open(os.path.join(S, "sessions"), "w").write("not a dir")
# the sandbox has no public_url, so add an auth server to exercise its files too
r = subprocess.run(CLI + ["render", "--quiet"], env=ENV, capture_output=True, text=True)   # = ExecStartPre
check("render heals torn settings/env/config (from .bak)", r.returncode == 0 and TOK == env_value("CLIENT_TOKEN_TEST"),
      r.stderr[-300:])
with open(os.path.join(S, "config.yaml"), "a") as f:
    f.write(f"\nauth_server:\n  issuer: https://gw.example\n  signing_key_file: {S}/oauth-signing-key.pem\n"
            f"  clients_file: {S}/oauth-clients.json\n  refresh_file: {S}/oauth-refresh.json\n")
open(os.path.join(S, "oauth-refresh.json"), "w").write("{\"torn")
gw = start_gateway()
log = open(os.path.join(S, "gw.log")).read()
check("gateway starts with every state file torn", True)
for needle in ("oauth-clients.json", "oauth-signing-key.pem", "oauth-refresh.json", "sessions"):
    line = next((l for l in log.splitlines() if needle in l and ("corrupt" in l or "moved aside" in l)), "")
    check(f"log names the torn file {needle}", bool(line))
code, r = Client(URL, TOK).initialize()
check("clients can connect after the torn-file restart", code == 200)
c3 = Client(URL, TOK)
c3.initialize()
code, r = c3.request("tools/list")
check("torn trust list fails closed (trusted client now needs approval)",
      "approval service not running" in json.dumps(r), json.dumps(r)[:200])
cli("trust", "reset")
cli("trust", "add", "client:test")
c3 = Client(URL, TOK)
c3.initialize()
code, tools = c3.tools()
check("`trust reset` + re-trust restores access", code == 200 and "gateway_status" in tools, tools)
stop_gateway(gw)

# ------------------------------------------------------------------ 6: crash restart under systemd
unit = f"mcpgw-sandbox-{os.getpid()}"
units.append(unit)
r = subprocess.run(["systemd-run", "--user", f"--unit={unit}", "-p", "Restart=always", "-p", "RestartSec=1",
                    "--setenv=MCPGW_HOME=" + S, "--setenv=MCPGW_NO_NOTIFY=1",
                    os.path.join(S, "bin", "mcpproxyd"), "-config", os.path.join(S, "config.yaml"),
                    "-env-file", os.path.join(S, "gateway.env")], capture_output=True, text=True)
time.sleep(1.5)
pid1 = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", unit], capture_output=True, text=True).stdout.strip()
if pid1 and pid1 != "0":
    os.kill(int(pid1), signal.SIGKILL)
    time.sleep(3)
    pid2 = subprocess.run(["systemctl", "--user", "show", "-p", "MainPID", "--value", unit], capture_output=True, text=True).stdout.strip()
    try:
        up = urllib.request.urlopen(URL + "/healthz", timeout=2).status == 200
    except Exception:
        up = False
    check("systemd brings the gateway back after kill -9 (Restart=always)", up and pid2 not in ("", "0", pid1), (pid1, pid2))
else:
    check("transient systemd unit started", False, r.stderr)

print(("ALL PASSED" if all(results) else "SOME FAILED") + f" ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
