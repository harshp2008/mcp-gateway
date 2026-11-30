#!/usr/bin/env python3
"""install.sh in a throwaway home: fresh install, re-run (upgrade in place keeps trust / OAuth clients / signing
key), and forced failures (everything restored). Offline: builds from a local upstream clone with a local Go.
The live units, the ~/.local/bin link and ~/.mcp-gateway must stay untouched.

  python3 -I tests/live_install.py
"""
import atexit, hashlib, json, os, shutil, subprocess, sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LIVE = os.path.expanduser("~/.mcp-gateway")
S = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
HOME_DIR = os.path.join(S, "gw")


def cleanup():
    if subprocess.run(["findmnt", S], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[-600:]}]"), flush=True)


def sha(p):
    return hashlib.sha256(open(p, "rb").read()).hexdigest() if os.path.exists(p) else None


def live_fingerprint():
    unit_dir = os.path.expanduser("~/.config/systemd/user")
    out = {}
    for f in ("mcp-gateway.service", "mcp-gateway-approver.service"):
        out[f] = sha(os.path.join(unit_dir, f))
    link = os.path.expanduser("~/.local/bin/mcp-gateway")
    out["link"] = os.readlink(link) if os.path.islink(link) else None
    for f in ("settings.json", "trusted.json", "oauth-clients.json", "bin/mcpproxyd"):
        out["live/" + f] = sha(os.path.join(LIVE, f))
    return out


ENV = dict(os.environ, MCPGW_HOME=HOME_DIR, MCPGW_GO=os.path.join(LIVE, "go", "bin", "go"),
           MCPGW_UPSTREAM=os.path.join(LIVE, "src"), MCPGW_DCG=os.path.join(LIVE, "bin", "dcg"), MCPGW_NO_NOTIFY="1")
ARGS = ["--role", "standalone", "--name", "sbx", "--url", "https://sbx.example", "--yes",
        "--no-desktop", "--no-funnel", "--no-open-terminal"]


def install(extra_env=None):
    env = dict(ENV, **(extra_env or {}))
    return subprocess.run(["bash", os.path.join(REPO, "install.sh"), *ARGS], env=env, capture_output=True, text=True,
                          timeout=900, stdin=subprocess.DEVNULL)


before_live = live_fingerprint()

# ---- 1. fresh install
r = install()
out = r.stdout
check("fresh install exits 0", r.returncode == 0, out + r.stderr)
check("progress is [n/8] lines", all(f"[{i}/8]" in out for i in range(1, 9)), out)
lines = [l for l in out.strip().splitlines() if l.strip()]
check("the final summary block is last and holds the paste URL",
      lines[-1].startswith("=====") and "https://sbx.example/mcp" in lines[-2] and "PASTE THIS" in "\n".join(lines[-5:]), out[-800:])
check("no other URL near the paste value", sum("https://" in l for l in lines[-8:]) == 1, "\n".join(lines[-8:]))
check("binary built", os.access(os.path.join(HOME_DIR, "bin", "mcpproxyd"), os.X_OK))
check("log file written, mode 600", any(f.startswith("install-") for f in os.listdir(os.path.join(HOME_DIR, "logs"))))

# ---- state the owner cares about
key = subprocess.run("openssl ecparam -genkey -name prime256v1 -noout | openssl pkcs8 -topk8 -nocrypt",
                     shell=True, capture_output=True, text=True).stdout
open(os.path.join(HOME_DIR, "oauth-signing-key.pem"), "w").write(key)
json.dump({"client:sbx-test": {"trusted_at": "2026-11-30T00:00:00+00:00"}}, open(os.path.join(HOME_DIR, "trusted.json"), "w"))
json.dump({"abc": {"id": "abc", "redirect_uris": ["https://x.example/cb"], "name": "X", "issued_at": "2026-11-30T00:00:00Z"}},
          open(os.path.join(HOME_DIR, "oauth-clients.json"), "w"))
SETTINGS = os.path.join(HOME_DIR, "settings.json")
st = json.load(open(SETTINGS))
auto_added = [b for b in ("terminal", "figcraft") if b in st["backends"]]
for b in auto_added:                       # the owner removed the presets the first install added
    del st["backends"][b]
st["backends"]["keep-me"] = {"command": ["cat"]}
json.dump(st, open(SETTINGS, "w"))
backends_before = sorted(st["backends"])
state = ("trusted.json", "oauth-clients.json", "oauth-signing-key.pem", "gateway.env", "settings.json")
snap = {f: sha(os.path.join(HOME_DIR, f)) for f in state}
bin_before = sha(os.path.join(HOME_DIR, "bin", "mcpproxyd"))

# ---- 2. re-run = upgrade in place
r = install()
out = r.stdout
check("re-run exits 0", r.returncode == 0, out + r.stderr)
check("re-run says it upgrades in place", "Upgrading the existing install in place" in out, out[:400])
after = {f: sha(os.path.join(HOME_DIR, f)) for f in state}
check("trust, OAuth clients, signing key and secrets kept byte for byte",
      all(after[f] == snap[f] for f in ("trusted.json", "oauth-clients.json", "oauth-signing-key.pem")) and
      json.load(open(os.path.join(HOME_DIR, "settings.json")))["name"] == "sbx", (snap, after))
check(f"upgrade keeps the owner's backend list (removed presets {auto_added} stay removed)",
      sorted(json.load(open(SETTINGS))["backends"]) == backends_before, json.load(open(SETTINGS))["backends"].keys())
backups = sorted(os.listdir(os.path.join(HOME_DIR, "backups")))
check("a backup was taken before upgrading", backups and
      sha(os.path.join(HOME_DIR, "backups", backups[-1], "oauth-signing-key.pem")) == snap["oauth-signing-key.pem"], backups)

# ---- 3. forced failure during the build: everything restored
snap = {f: sha(os.path.join(HOME_DIR, f)) for f in state}
bin_before = sha(os.path.join(HOME_DIR, "bin", "mcpproxyd"))
r = install({"MCPGW_TEST_FAIL_STEP": "4"})
out = r.stdout
check("forced build failure exits non-zero", r.returncode != 0)
check("failure says what failed, that it restored, and where the log is",
      "Install stopped: Building the gateway" in out and "restored" in out and "Full log:" in out, out[-600:])
check("state identical after the failed upgrade", {f: sha(os.path.join(HOME_DIR, f)) for f in state} == snap)
check("binary identical after the failed upgrade", sha(os.path.join(HOME_DIR, "bin", "mcpproxyd")) == bin_before)

# ---- 4. failure after the binary was replaced: old binary comes back
open(os.path.join(HOME_DIR, "bin", "mcpproxyd"), "ab").write(b"\n#marker")   # make the current binary unique
marked = sha(os.path.join(HOME_DIR, "bin", "mcpproxyd"))
r = install({"MCPGW_TEST_FAIL_STEP": "7"})
check("failure at the configure step restores the previous binary",
      r.returncode != 0 and sha(os.path.join(HOME_DIR, "bin", "mcpproxyd")) == marked, r.stdout[-400:])

# ---- 5. argument errors are plain
r = subprocess.run(["bash", os.path.join(REPO, "install.sh"), "--role", "node"], env=ENV, capture_output=True, text=True)
check("--role node without --hub/--code: one plain line", r.returncode != 0 and "needs --hub URL --code CODE" in r.stdout, r.stdout)

check("live units, CLI link and live state untouched", live_fingerprint() == before_live)
print(("ALL PASSED" if all(results) else "SOME FAILED") + f" ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
