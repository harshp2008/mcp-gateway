#!/usr/bin/env python3
"""Live check of the gortex template with the REAL gortex (closes L32): a sandbox mcpproxyd on port 18831,
a throwaway home, one backend added with `mcp-gateway backend add gortex --cwd DIR`. Never touches the live
gateway (port 8765) or its files. Needs `gortex` on PATH with its daemon running.

  python3 -I tests/live_gortex_real.py path/to/mcpproxyd "/home/you/Documents/GITHUB PROJECTS"
"""
import atexit, json, os, shutil, subprocess, sys, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN, FOLDER = sys.argv[1], sys.argv[2]
PORT = 18831
URL = f"http://127.0.0.1:{PORT}"
S = subprocess.check_output(["mktemp", "-d", "/tmp/mcpgw-gortex-live.XXXXXX"], text=True).strip()
procs, results = [], []


def cleanup():
    for p in procs:
        if p.poll() is None:
            p.kill(); p.wait()
    shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:600]}]"), flush=True)


gortex = shutil.which("gortex") or os.path.expanduser("~/.local/bin/gortex")
ENV = {"HOME": os.path.expanduser("~"), "MCPGW_HOME": S, "MCPGW_PORT": str(PORT), "MCPGW_NO_NOTIFY": "1",
       "PATH": os.path.dirname(gortex) + ":/usr/bin:/bin", "LANG": "C.UTF-8",
       "XDG_RUNTIME_DIR": os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")}
os.makedirs(os.path.join(S, "bin"))
PROXYD = os.path.join(S, "bin", "mcpproxyd")
shutil.copy(BIN, PROXYD)
CLI = [sys.executable, "-I", os.path.join(REPO, "bin", "mcp-gateway")]


def cli(*a):
    return subprocess.run(CLI + list(a), env=ENV, capture_output=True, text=True, timeout=120)


def env_value(k):
    for line in open(os.path.join(S, "gateway.env")):
        if line.startswith(k + "="):
            return line.split("=", 1)[1].strip().strip('"')


with open(os.path.join(S, "settings.json"), "w") as f:
    json.dump({"name": "sandbox", "public_url": "", "clients": [], "backends": {}}, f)
ECHO = os.path.join(S, "echo.py")
open(ECHO, "w").write("""import json,sys
for l in sys.stdin:
    m=json.loads(l)
    if "id" not in m: continue
    meth=m.get("method"); r={}
    if meth=="initialize": r={"protocolVersion":(m.get("params") or {}).get("protocolVersion","2025-06-18"),"capabilities":{"tools":{}},"serverInfo":{"name":"echo","version":"1"}}
    elif meth=="tools/list": r={"tools":[{"name":"ping","description":"x","inputSchema":{"type":"object"}}]}
    elif meth=="tools/call": r={"content":[{"type":"text","text":"pong"}]}
    print(json.dumps({"jsonrpc":"2.0","id":m["id"],"result":r}),flush=True)
""")
cli("backend", "add", "echo", "--", sys.executable, "-I", ECHO)
r = cli("backend", "add", "gortex", "--cwd", FOLDER)
check("backend add gortex --cwd works", r.returncode == 0, r.stdout + r.stderr)
spec = json.load(open(os.path.join(S, "settings.json")))["backends"].get("gortex", {})
print("  settings:", json.dumps(spec))
check("template has cwd, a probe and optional, no shell", spec.get("cwd") == os.path.abspath(FOLDER) and spec.get("probe")
      and spec["command"][0] != "/bin/sh" and spec.get("optional") is True, spec)
cli("client", "add", "test"); cli("trust", "add", "client:test")
r = cli("render")
check("render", r.returncode == 0, r.stderr)
TOK = env_value("CLIENT_TOKEN_TEST")
r = subprocess.run([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env"),
                    "-check"], env=ENV, capture_output=True, text=True, timeout=60)
check("mcpproxyd -check", r.returncode == 0, r.stdout + r.stderr)
log = open(os.path.join(S, "gw.log"), "a")
gw = subprocess.Popen([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env")],
                      env=ENV, cwd=S, stdout=log, stderr=log, start_new_session=True)
procs.append(gw)
for _ in range(150):
    try:
        if urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200:
            break
    except Exception:
        time.sleep(0.2)
c = Client(URL, TOK)
ini = c.initialize()
print("  initialize:", str(ini)[:300])
if not c.sid:
    print(open(os.path.join(S, "gw.log")).read()[-2500:])
code, tools = c.tools()
gt = sorted(t for t in tools if t.startswith("gortex_"))
print(f"  {len(gt)} gortex tools, e.g.", gt[:6])
check("gortex tools listed through the gateway", code == 200 and len(gt) >= 5, tools)
banned = [t for t in gt if any(b in t for b in ("write_file", "edit_file", "edit_symbol", "batch_edit", "store_memory", "save_note"))]
check("no file-writing or memory-writing gortex tools", not banned, banned)
st = ""
for _ in range(20):
    r_ = c.call("gateway_status")[1]; st = r_.get("text", "") if isinstance(r_, dict) else str(r_)
    if "gortex" in st and "UP" in st.split("gortex", 1)[1][:60]:
        break
    time.sleep(1)
print("  status:", next((l for l in st.splitlines() if "gortex" in l), st[:200]))
check("gortex backend UP (probe passes)", "UP" in next((l for l in st.splitlines() if "gortex" in l), ""), st)
name = "gortex_graph_stats" if "gortex_graph_stats" in gt else next((t for t in gt if "stats" in t or "repos" in t), "")
code, res = c.call(name) if name else (0, {})
text = res.get("text", "") if isinstance(res, dict) else str(res)
print(f"  {name}:", text[:300].replace("\n", " "))
check(f"{name} answers with repositories", code == 200 and not res.get("isError") and len(text) > 20, res)
sname = next((t for t in gt if "search" in t), "")
if sname:
    code, res = c.call(sname, {"query": "render"})
    text = res.get("text", "") if isinstance(res, dict) else str(res)
    print(f"  {sname}:", text[:300].replace("\n", " "))
    check(f"{sname} finds something", code == 200 and not res.get("isError") and len(text) > 20, res)

# ---- gortex daemon unreachable: the session must still work, gortex DOWN with the hint
gw.kill(); gw.wait()
bad = dict(ENV, XDG_RUNTIME_DIR=os.path.join(S, "no-runtime"))
gw2 = subprocess.Popen([PROXYD, "-config", os.path.join(S, "config.yaml"), "-env-file", os.path.join(S, "gateway.env")],
                       env=bad, cwd=S, stdout=log, stderr=log, start_new_session=True)
procs.append(gw2)
for _ in range(150):
    try:
        if urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200:
            break
    except Exception:
        time.sleep(0.2)
c2 = Client(URL, TOK); c2.initialize()
code, tools = c2.tools()
check("gortex down: session still starts and the other backend works", bool(c2.sid) and "echo_ping" in tools, tools)
r_ = c2.call("gateway_status")[1]; st2 = r_.get("text", "") if isinstance(r_, dict) else str(r_)
line = next((l for l in st2.splitlines() if "gortex" in l), st2[:200])
print("  status:", line)
check("gortex shown DOWN, not a frozen gateway", "DOWN" in line or "down" in line, st2)
print(f"{sum(results)}/{len(results)} passed (with outage)")
sys.exit(0 if all(results) else 1)
