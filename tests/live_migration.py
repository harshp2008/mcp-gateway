#!/usr/bin/env python3
"""Upgrade from the previous release (commit 19a671a) with multi-device code in place: a standalone computer and
a hub with ONE device must behave exactly as before. Renders the same previous-format settings with the old CLI
(taken from git) and the new one, compares the results, then runs the new binary on both and compares what a
client sees. Throwaway homes only (port 18795); never touches the live gateway.

  python3 -I tests/live_migration.py [path/to/mcpproxyd]
"""
import json, os, shutil, signal, subprocess, sys, time, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
PREV = "19a671a"
ROOT = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
results, procs = [], []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:600]}]"), flush=True)


def cleanup():
    for p in procs:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
    if subprocess.run(["findmnt", ROOT], capture_output=True).returncode != 0:
        shutil.rmtree(ROOT, ignore_errors=True)


old_cli = os.path.join(ROOT, "old-mcp-gateway")
open(old_cli, "w").write(subprocess.check_output(["git", "-C", REPO, "show", f"{PREV}:bin/mcp-gateway"], text=True))
WHERE = os.path.join(ROOT, "where.py")
open(WHERE, "w").write(
    "import json,sys\nfor l in sys.stdin:\n m=json.loads(l)\n if 'id' not in m: continue\n"
    " r={'protocolVersion':'2025-06-18','capabilities':{'tools':{}},'serverInfo':{'name':'w','version':'1'}} if m['method']=='initialize' else"
    " {'tools':[{'name':'where','description':'d','inputSchema':{'type':'object'}}]} if m['method']=='tools/list' else"
    " {'content':[{'type':'text','text':'here'}]}\n print(json.dumps({'jsonrpc':'2.0','id':m['id'],'result':r}),flush=True)\n")
be = {"command": [sys.executable, "-I", WHERE]}
CASES = {
    # the live install's shape before this run (role + empty devices were added by the previous upgrade)
    "standalone": {"name": "main-laptop", "public_url": "https://main.example.ts.net", "role": "standalone",
                   "backends": {"terminal": be, "maps": dict(be)}, "clients": ["claude-desktop"], "devices": {}},
    "hub-one-device": {"name": "home", "public_url": "", "role": "hub", "backends": {"terminal": be}, "clients": ["claude-desktop"],
                       "devices": {"laptop": {"url": "http://127.0.0.1:1/mcp", "health_url": "http://127.0.0.1:1/healthz",
                                              "label": "LAPTOP", "token_var": "DEVICE_TOKEN_LAPTOP"}}},
}


def home_for(case, which):
    h = os.path.join(ROOT, f"{case}-{which}")
    os.makedirs(h)
    json.dump(CASES[case], open(os.path.join(h, "settings.json"), "w"))
    # previous-release state files must survive untouched
    json.dump({"client:claude-desktop": {"trusted_at": "2026-11-30T10:00:00+00:00"}}, open(os.path.join(h, "trusted.json"), "w"))
    open(os.path.join(h, "gateway.env"), "w").write("MCPPROXY_TOKEN=tok-same\nMCPPROXY_APPROVAL_TOKEN=appr-same\n"
                                                     "OPEN_TERMINAL_API_KEY=k\nCLIENT_TOKEN_CLAUDE_DESKTOP=cd-same\nDEVICE_TOKEN_LAPTOP=dev-same\n")
    return h


def render(cli, home):
    return subprocess.run([sys.executable, "-I", cli, "render"], env=dict(os.environ, MCPGW_HOME=home, MCPGW_PORT="18795"),
                          capture_output=True, text=True)


def strip_new_blocks(cfg):
    out, skip = [], False
    for line in cfg.splitlines():
        if line in ("multidevice:", "trace:"):
            skip = True
            continue
        if skip and (line.startswith("  ") or line == ""):
            if line == "":
                skip = False
            continue
        skip = False
        if line.startswith("  device_state_file: "):   # new in 0.1.1 (last known versions); older binaries ignore it
            continue
        out.append(line)
    return "\n".join(out).replace("\n\n\n", "\n\n").strip()


def tools_and_status(home):
    log = open(os.path.join(home, "gw.log"), "a")
    p = subprocess.Popen([BIN, "-config", os.path.join(home, "config.yaml"), "-env-file", os.path.join(home, "gateway.env")],
                         stdout=log, stderr=log, start_new_session=True, env=dict(os.environ, MCPGW_NO_NOTIFY="1"))
    procs.append(p)
    for _ in range(100):
        try:
            if urllib.request.urlopen("http://127.0.0.1:18795/healthz", timeout=1).status == 200:
                break
        except Exception:
            time.sleep(0.1)
    c = Client("http://127.0.0.1:18795", "cd-same")   # client:claude-desktop, trusted
    c.initialize()
    _, tools = c.tools()
    _, st = c.call("gateway_status")
    _, r = c.call(tools[0] if tools else "x")
    os.killpg(p.pid, signal.SIGTERM)
    p.wait(10)
    time.sleep(0.3)
    return tools, st.get("text", ""), r


try:
    for case in CASES:
        old_h, new_h = home_for(case, "old"), home_for(case, "new")
        ro, rn = render(old_cli, old_h), render(os.path.join(REPO, "bin", "mcp-gateway"), new_h)
        check(f"{case}: old and new CLI render", ro.returncode == 0 and rn.returncode == 0, ro.stderr + rn.stderr)
        eo = open(os.path.join(old_h, "gateway.env")).read().replace(old_h, "H")
        en = open(os.path.join(new_h, "gateway.env")).read().replace(new_h, "H")
        check(f"{case}: gateway.env identical (secrets kept, same AI instructions)", eo == en, (eo, en))
        co = open(os.path.join(old_h, "config.yaml")).read().replace(old_h, "H")
        cn = open(os.path.join(new_h, "config.yaml")).read().replace(new_h, "H")
        check(f"{case}: config.yaml identical apart from the new multidevice/trace blocks and device_state_file",
              strip_new_blocks(co) == strip_new_blocks(cn), "\n---old\n" + co + "\n---new\n" + cn)
        r = subprocess.run([BIN, "-config", os.path.join(new_h, "config.yaml"), "-env-file", os.path.join(new_h, "gateway.env"), "-check"],
                           capture_output=True, text=True)
        check(f"{case}: new binary validates it, multi-device off", r.returncode == 0 and '"multi-device","ok":true,"detail":"off"' in r.stdout, r.stdout)
        r = subprocess.run([BIN, "-config", os.path.join(old_h, "config.yaml"), "-env-file", os.path.join(old_h, "gateway.env"), "-check"],
                           capture_output=True, text=True)
        check(f"{case}: new binary accepts the OLD config as is", r.returncode == 0, r.stdout + r.stderr)
        trust_same = json.load(open(os.path.join(new_h, "trusted.json"))) == json.load(open(os.path.join(old_h, "trusted.json")))
        check(f"{case}: trust list untouched", trust_same)
        t_old, s_old, r_old = tools_and_status(old_h)
        t_new, s_new, r_new = tools_and_status(new_h)
        check(f"{case}: a client sees the same tools", t_old == t_new and t_new, (t_old, t_new))
        check(f"{case}: no multi-device text, no footer, no extra tools", "Multi-device" not in s_new and "Ran on" not in json.dumps(r_new)
              and not any(t.startswith("devices_") for t in t_new), (s_new[-300:], r_new))
finally:
    cleanup()

print(f"\n{'ALL PASSED' if all(results) else 'SOME FAILED'} ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
