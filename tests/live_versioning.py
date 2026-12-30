#!/usr/bin/env python3
"""Versioning and automatic update, end to end: a real hub (:18821) and two real devices (:18822 laptop-a,
:18823 laptop-b), each in its own throwaway home, paired with the real pair/join flow over loopback, each with its
real updater service (`updater.py run`) and a local fake "GitHub Releases" server (:18820). The release files are
built by scripts/release.sh from the patched source (real binaries). Never touches the live gateway, its files,
its services or Tailscale; nothing listens on 8765/8766.

Covered: all computers report their versions (hub /version, website Home, `status`); a device that was off and
behind updates when it boots, also when it boots offline (network down->up); a release-server outage is retried
until it works; a hub that runs another version only TRIGGERS a check on a device (it installs only what the
release source has); no automatic downgrade; a bad checksum is refused; a version that does not come up healthy is
rolled back; a hub pin takes every computer back to an older release; a device the hub cannot serve (wire protocol)
is refused with "update needed" and updates itself at once; at the end every computer runs the same version.

  python3 -I tests/live_versioning.py [--src PATCHED_UPSTREAM_SOURCE]
"""
import atexit, hashlib, http.server, json, os, re, shutil, signal, subprocess, sys, tarfile, threading, time
import urllib.error, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

ROOT = os.environ.get("MCPGW_TEST_ROOT") or subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
os.makedirs(ROOT, exist_ok=True)
SRC = sys.argv[sys.argv.index("--src") + 1] if "--src" in sys.argv else ""
GH_PORT = 18820
GH = f"http://127.0.0.1:{GH_PORT}"
procs, results = [], []
T0 = time.time()


def cleanup():
    for p in procs:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if not os.environ.get("MCPGW_TEST_ROOT") and subprocess.run(["findmnt", ROOT], capture_output=True).returncode != 0:
        shutil.rmtree(ROOT, ignore_errors=True)


atexit.register(cleanup)


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'} [{time.time() - T0:5.0f}s] {name}" + ("" if ok else f"   [{str(detail)[-700:]}]"), flush=True)


def wait_for(cond, timeout=60, step=0.5):
    end = time.time() + timeout
    while time.time() < end:
        try:
            v = cond()
            if v:
                return v
        except Exception:
            pass
        time.sleep(step)
    return None


# ---------------------------------------------------------------- release files (real builds)
def patched_source():
    if SRC:
        return SRC
    src = os.path.join(ROOT, "src")
    upstream = os.environ.get("MCPGW_UPSTREAM") or os.path.join(REPO, ".work", "src")
    commit = re.search(r"^UPSTREAM_COMMIT=(\S+)", open(os.path.join(REPO, "install.sh")).read(), re.M).group(1)
    subprocess.run(["git", "clone", "-q", upstream, src], check=True)
    subprocess.run(["git", "-C", src, "checkout", "-q", "-f", commit], check=True)
    subprocess.run(["git", "-C", src, "apply", "--whitespace=nowarn", os.path.join(REPO, "patches", "mcpproxy.patch")], check=True)
    return src


def build(version, extra=""):
    out = os.path.join(ROOT, "rel", version)
    args = [os.path.join(REPO, "scripts", "release.sh"), "--version", version, "--arch", "amd64", "--out", out, "--src", src]
    if extra:
        args += ["--ldflags-extra", extra]
    r = subprocess.run(args, capture_output=True, text=True, timeout=600)
    check(f"release.sh builds {version}" + (" (protocol 2)" if extra else ""), r.returncode == 0, r.stdout + r.stderr)
    return out


def sums(d):
    names = sorted(n for n in os.listdir(d) if n.endswith(".tar.gz"))
    with open(os.path.join(d, "SHA256SUMS"), "w") as f:
        for n in names:
            f.write(hashlib.sha256(open(os.path.join(d, n), "rb").read()).hexdigest() + "  " + n + "\n")


def break_release(d, version):
    """0.3.0 whose gateway answers -version but dies at start (a release that is not healthy)."""
    name = f"mcp-gateway-{version}-linux-amd64"
    tmp = os.path.join(ROOT, "brk")
    with tarfile.open(os.path.join(d, name + ".tar.gz")) as tf:
        tf.extractall(tmp, filter="data")
    b = os.path.join(tmp, name, "bin")
    os.rename(os.path.join(b, "mcpproxyd"), os.path.join(b, "mcpproxyd.real"))
    with open(os.path.join(b, "mcpproxyd"), "w") as f:
        f.write('#!/bin/sh\nd=$(dirname "$(readlink -f "$0")")\ncase "$1" in -version|-check) exec "$d/mcpproxyd.real" "$@";; esac\n'
                'echo "test build: crashes at start" >&2\nexit 1\n')
    os.chmod(os.path.join(b, "mcpproxyd"), 0o755)
    with tarfile.open(os.path.join(d, name + ".tar.gz"), "w:gz") as tf:
        tf.add(os.path.join(tmp, name), arcname=name)
    sums(d)


# ---------------------------------------------------------------- fake GitHub Releases
class Fake:
    published = {}       # repo -> {version: dir}
    latest = {}          # repo -> version
    hits = []            # (path, user agent)
    sums_override = {}   # version -> text


class GHHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def rel(self, repo, v):
        d = Fake.published[repo][v]
        assets = [{"name": n, "browser_download_url": f"{GH}/dl/{repo}/{v}/{n}"} for n in sorted(os.listdir(d))
                  if n.endswith(".tar.gz") or n == "SHA256SUMS"]
        return {"tag_name": "v" + v, "draft": False, "prerelease": False, "assets": assets}

    def do_GET(self):
        Fake.hits.append((self.path, self.headers.get("User-Agent", "")))
        m = re.fullmatch(r"/repos/o/(\w+)/releases/(latest|tags/v([0-9.]+))", self.path)
        if m:
            repo, v = m.group(1), (m.group(3) or Fake.latest.get(m.group(1)))
            if v and v in Fake.published.get(repo, {}):
                return self._json(200, self.rel(repo, v))
            return self._json(404, {"message": "Not Found"})
        m = re.fullmatch(r"/dl/(\w+)/([0-9.]+)/([\w.-]+)", self.path)
        if m and m.group(2) in Fake.published.get(m.group(1), {}):
            if m.group(3) == "SHA256SUMS" and m.group(2) in Fake.sums_override:
                b = Fake.sums_override[m.group(2)].encode()
            else:
                p = os.path.join(Fake.published[m.group(1)][m.group(2)], m.group(3))
                if not os.path.isfile(p):
                    return self._json(404, {})
                b = open(p, "rb").read()
            self.send_response(200)
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)
            return
        self._json(404, {})


class GHServer:
    srv = None

    def start(self):
        http.server.ThreadingHTTPServer.allow_reuse_address = True
        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", GH_PORT), GHHandler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def publish(version, d, repo="public", latest=True):
    Fake.published.setdefault(repo, {})[version] = d
    if latest:
        Fake.latest[repo] = version


def downloads(version):
    return [h for h in Fake.hits if h[0].startswith(f"/dl/public/{version}/mcp-gateway-")]


# ---------------------------------------------------------------- computers
WHERE = os.path.join(ROOT, "where_server.py")
TUNING = {"MCPGW_UPD_SECOND_CHECK": "6", "MCPGW_UPD_PERIOD": "3600", "MCPGW_UPD_JITTER": "0",
          "MCPGW_UPD_BACKOFF_MIN": "3", "MCPGW_UPD_BACKOFF_MAX": "6", "MCPGW_UPD_HUB_POLL": "3",
          "MCPGW_UPD_PEER_POLL": "3", "MCPGW_UPD_PEER_GAP": "6", "MCPGW_UPD_NEEDED_GAP": "3",
          "MCPGW_UPD_HEALTH_TIMEOUT": "25", "MCPGW_UPD_HEALTH_STABLE": "3", "MCPGW_UPD_IDLE_MAX": "20",
          "MCPGW_UPD_IDLE_POLL": "0.5"}


class Computer:
    def __init__(self, name, port, role, tree):
        self.name, self.port, self.url = name, port, f"http://127.0.0.1:{port}"
        self.home = os.path.join(ROOT, name)
        os.makedirs(os.path.join(self.home, "bin"))
        # what install.sh leaves: plain files of one version
        for home_rel, tree_rel in (("bin/mcpproxyd", "bin/mcpproxyd"), ("bin/mcp-gateway", "bin/mcp-gateway"),
                                   ("approver.py", "gateway/approver.py"), ("devwatch.py", "gateway/devwatch.py"),
                                   ("devwatch_proxy.py", "gateway/devwatch_proxy.py"), ("updater.py", "gateway/updater.py"),
                                   ("platform_adapter.py", "gateway/platform_adapter.py"), ("VERSION", "VERSION")):
            shutil.copy2(os.path.join(tree, tree_rel), os.path.join(self.home, home_rel))
        shutil.copytree(os.path.join(tree, "gateway", "mcpgw_commands"), os.path.join(self.home, "mcpgw_commands"))
        be = {"command": [sys.executable, "-I", WHERE], "env": {"WHO": name}}
        json.dump({"name": name, "public_url": "", "role": role, "backends": {"probe": be}, "clients": [],
                   "multidevice": {"mode": "relaxed", "popup_delay_seconds": 0}},
                  open(os.path.join(self.home, "settings.json"), "w"))
        open(os.path.join(self.home, "net"), "w").write("up")
        self.env = dict(os.environ, MCPGW_HOME=self.home, MCPGW_PORT=str(port), MCPGW_NO_NOTIFY="1",
                        MCPGW_TAILNET_URL=self.url, MCPGW_UPDATE_SOURCE=f"{GH}/repos/o/public",
                        MCPGW_NET_STATE_FILE=os.path.join(self.home, "net"),
                        MCPGW_RESTART_CMD=f"kill $(cat {self.home}/gw.pid) 2>/dev/null; sleep 0.2", **TUNING)
        self.gw = self.upd = None

    def cli(self, *a, timeout=180, env=None):
        return subprocess.run([sys.executable, "-I", os.path.join(self.home, "bin", "mcp-gateway"), *a],
                              env=dict(self.env, **(env or {})), capture_output=True, text=True, timeout=timeout)

    def start_gateway(self):
        loop = (f"while true; do {self.home}/bin/mcpproxyd -config {self.home}/config.yaml -env-file {self.home}/gateway.env "
                f">> {self.home}/gw.log 2>&1 & echo $! > {self.home}/gw.pid; wait $!; sleep 0.3; done")
        self.gw = subprocess.Popen(["bash", "-c", loop], env=self.env, start_new_session=True)
        procs.append(self.gw)
        return wait_for(lambda: urllib.request.urlopen(self.url + "/healthz", timeout=1).status == 200, 20)

    def stop_gateway(self):
        os.killpg(self.gw.pid, signal.SIGKILL)
        self.gw.wait()
        try:
            os.kill(int(open(f"{self.home}/gw.pid").read()), signal.SIGKILL)
        except (OSError, ValueError):
            pass

    def start_updater(self, **extra):
        log = open(os.path.join(self.home, "updater.out"), "a")
        self.upd = subprocess.Popen([sys.executable, "-I", os.path.join(self.home, "updater.py"), "run"],
                                    env=dict(self.env, **extra), stdout=log, stderr=log, start_new_session=True)
        procs.append(self.upd)

    def stop_updater(self):
        if self.upd:
            os.killpg(self.upd.pid, signal.SIGKILL)
            self.upd.wait()
            self.upd = None

    def info(self):
        return json.loads(urllib.request.urlopen(self.url + "/version", timeout=2).read())

    def version(self):
        try:
            return self.info()["version"]
        except Exception:
            return None

    def log(self):
        try:
            return open(os.path.join(self.home, "logs", "updater.log")).read()
        except OSError:
            return ""

    def env_value(self, k):
        for line in open(os.path.join(self.home, "gateway.env")):
            if line.startswith(k + "="):
                return line.split("=", 1)[1].strip().strip('"')

    def set_net(self, state):
        open(os.path.join(self.home, "net"), "w").write(state)


def lines(c, pattern, since=0):
    return [ln for ln in c.log()[since:].splitlines() if re.search(pattern, ln)]


# ======================================================================== setup
open(WHERE, "w").write(r'''
import json, os, sys
WHO = os.environ.get("WHO", "?")
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m:
        continue
    if m["method"] == "initialize":
        r = {"protocolVersion": m["params"].get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
             "serverInfo": {"name": "where", "version": "1"}}
    elif m["method"] == "tools/list":
        r = {"tools": [{"name": "where", "description": "Says which computer this is.", "inputSchema": {"type": "object", "properties": {}}}]}
    else:
        r = {"content": [{"type": "text", "text": "I am " + WHO}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": r}), flush=True)
''')
src = patched_source()
R = {v: build(v) for v in ("0.1.0", "0.2.0", "0.3.0")}
R["0.4.0"] = build("0.4.0", "-X github.com/hoophq/mcpproxy/gateway.Protocol=2 -X github.com/hoophq/mcpproxy/gateway.MinProtocol=2")
break_release(R["0.3.0"], "0.3.0")
check("release files: archive + SHA256SUMS + notes listing windows/macOS/android as not built",
      all(os.path.exists(os.path.join(R["0.1.0"], f)) for f in ("mcp-gateway-0.1.0-linux-amd64.tar.gz", "SHA256SUMS", "RELEASE-NOTES.md"))
      and "Android | not built yet" in open(os.path.join(R["0.1.0"], "RELEASE-NOTES.md")).read())
tree010 = os.path.join(ROOT, "tree010")
with tarfile.open(os.path.join(R["0.1.0"], "mcp-gateway-0.1.0-linux-amd64.tar.gz")) as tf:
    tf.extractall(tree010, filter="data")
tree010 = os.path.join(tree010, "mcp-gateway-0.1.0-linux-amd64")

gh = GHServer()
gh.start()
publish("0.1.0", R["0.1.0"])

hub = Computer("pi-hub", 18821, "hub", tree010)
a = Computer("laptop-a", 18822, "standalone", tree010)
b = Computer("laptop-b", 18823, "standalone", tree010)
for c in (hub, a, b):
    c.cli("client", "add", "tester")
    c.cli("trust", "add", "client:tester")
    check(f"{c.name}: render", c.cli("render").returncode == 0)
    check(f"{c.name}: starts on 0.1.0", c.start_gateway() and c.version() == "0.1.0", open(c.home + "/gw.log").read()[-300:])
for node in (a, b):
    pair = subprocess.Popen([sys.executable, "-I", os.path.join(hub.home, "bin", "mcp-gateway"), "pair", "--no-qr"],
                            env=hub.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    code_line = ""
    for _ in range(50):
        line = pair.stdout.readline()
        if "mcp-gateway join" in line:
            code_line = line
            break
    m = re.search(r"mcp-gateway join (\S+) ([A-Z0-9]{4}-[A-Z0-9]{4})", code_line)
    r = node.cli("join", hub.url, m.group(2) if m else "XXXX-XXXX", "--node-url", node.url, env={"MCPGW_NO_WHOAMI": "1"})
    check(f"{node.name} joins the hub", r.returncode == 0 and "SUCCESS" in r.stdout, r.stdout + r.stderr)
    try:
        pair.wait(30)
    except subprocess.TimeoutExpired:
        pair.kill()
    hub.cli("render")
    wait_for(lambda: hub.version(), 20)
# the website: give the hub an https tailnet origin (a stand-in for tailscale serve adds the identity header)
s = json.load(open(hub.home + "/settings.json"))
s["tailnet_url"] = "https://pi-hub.example-tailnet.ts.net:18821"
json.dump(s, open(hub.home + "/settings.json", "w"), indent=2)
hub.cli("restart")
wait_for(lambda: hub.version(), 20)
HT = hub.env_value("CLIENT_TOKEN_TESTER")


def web_home():
    req = urllib.request.Request(hub.url + "/hub/", headers={"Host": "pi-hub.example-tailnet.ts.net:18821",
                                                             "Tailscale-User-Login": "owner@example.com"})
    return urllib.request.urlopen(req, timeout=5).read().decode()


def device_versions():
    return {d["name"]: (d.get("version"), d.get("update_needed", False)) for d in hub.info()["devices"]}


check("hub learns each device's version on connect (/healthz headers)",
      wait_for(lambda: device_versions() == {"laptop-a": ("0.1.0", False), "laptop-b": ("0.1.0", False)}, 40), device_versions())
h = web_home()
check("website Home shows each computer's version and 'All computers run the same version'",
      h.count("version 0.1.0") >= 2 and "This hub runs version <b>0.1.0</b>" in h and "All computers run the same version" in h, h[-1500:])
st = hub.cli("status").stdout
check("status: version line, no mismatch", "version: 0.1.0   protocol 1" in st and "version mismatch" not in st, st)

for c in (hub, a, b):
    c.start_updater()
check("every updater checks at start: up to date",
      wait_for(lambda: all(lines(c, r"check trigger=startup .*action=none") for c in (hub, a, b)), 30), a.log()[-600:])
check("second check about a minute later (6 s in this test)",
      wait_for(lambda: all(lines(c, r"check trigger=second .*action=none") for c in (hub, a, b)), 30), a.log()[-600:])

# ======================================================================== laptop-b is off from here on
b.stop_updater()
b.stop_gateway()

# ---- a hub on another version only triggers a check; the device installs only what the release source has
publish("0.2.0", R["0.2.0"], repo="private")          # 0.2.0 exists only in a private place, not in the release source
r = hub.cli("update", "now", env={"MCPGW_UPDATE_SOURCE": f"{GH}/repos/o/private"})
check("hub updated by hand to a build the release source does not have (0.2.0)", hub.version() == "0.2.0", r.stdout + r.stderr + hub.log()[-800:])
mark = len(a.log())
check("laptop-a sees the hub's other version and checks (trigger=peer)",
      wait_for(lambda: lines(a, r"peer-version peer=hub version=0\.2\.0", mark) and lines(a, r"check trigger=peer .*target=0\.1\.0", mark), 30), a.log()[mark:])
time.sleep(2)
check("... and installs nothing: the release source says 0.1.0 (never a file from a peer)",
      a.version() == "0.1.0" and not downloads("0.2.0") and not lines(a, "download", mark), (a.version(), a.log()[mark:]))

# ---- no automatic downgrade
hub.stop_updater()
mark = len(hub.log())
hub.start_updater()
check("hub (0.2.0) checks against the release source (0.1.0): never downgraded",
      wait_for(lambda: lines(hub, r"check trigger=startup .*action=none .*never downgraded automatically", mark), 30) and hub.version() == "0.2.0",
      hub.log()[mark:])

# ---- 0.2.0 released: laptop-a follows the hub
mark = len(a.log())
publish("0.2.0", R["0.2.0"])
check("laptop-a updates to 0.2.0 from the release source after its next peer-triggered check",
      wait_for(lambda: a.version() == "0.2.0", 60), a.log()[mark:])
check("laptop-a's update: download, SHA-256 verified, switched, healthy",
      wait_for(lambda: lines(a, r"updated frm=0\.1\.0 to=0\.2\.0", mark), 30) and all(lines(a, p, mark) for p in (r"download version=0\.2\.0", r"verified .*sha256=[0-9a-f]{64}", r"switched frm=0\.1\.0 to=0\.2\.0",
                                       r"healthy version=0\.2\.0", r"updated frm=0\.1\.0 to=0\.2\.0")), a.log()[mark:])
check("the download came from the release source, asked by laptop-a's updater (0.1.0)",
      any("mcp-gateway-updater/0.1.0" in ua for _, ua in downloads("0.2.0")), downloads("0.2.0"))
check("laptop-a keeps the previous version and uses links", os.path.islink(a.home + "/current") and
      open(os.path.join(os.path.realpath(a.home + "/previous"), "VERSION")).read().strip() == "0.1.0")
check("the hub hears laptop-a's new version", wait_for(lambda: device_versions()["laptop-a"] == ("0.2.0", False), 20), device_versions())
h = web_home()
check("website Home: laptop-b (off since before the hub restarted) keeps its version, said to be the last seen one",
      "version 0.1.0 (last seen <time" in h and ", offline)" in h and "differed from the hub when last seen" in h and
      "1 offline computer(s) had another version when last seen" in h and "computer(s) run another version" not in h and
      "unknown (" not in h, h[-1500:])
st = hub.cli("status").stdout
check("status on the hub: LAPTOP-B 0.1.0 (last seen <when>, offline), and the mismatch it implies is called stale",
      re.search(r"LAPTOP-B: 0\.1\.0 \(last seen [0-9-]+ [0-9:]+, offline\)", st) and
      re.search(r"possible version mismatch .*stale, may be out of date: LAPTOP-B last reported 0\.1\.0", st) and
      not re.search(r"^version mismatch", st, re.M), st)

# ---- laptop-b boots offline with the old version, then the network comes up
b.set_net("down")
check("laptop-b boots (0.1.0)", b.start_gateway() and b.version() == "0.1.0")
mark = len(b.log())
b.start_updater(MCPGW_UPD_BACKOFF_MIN="300", MCPGW_UPD_BACKOFF_MAX="300", MCPGW_UPD_SECOND_CHECK="300")
check("offline at boot: the check waits (no network)", wait_for(lambda: lines(b, r"offline trigger=startup", mark), 20), b.log()[mark:])
time.sleep(3)
b.set_net("up")
check("network down->up: checks at once (backoff was 300 s) and updates to 0.2.0",
      wait_for(lambda: lines(b, r"check trigger=network-up .*action=update", mark), 20) and wait_for(lambda: b.version() == "0.2.0", 60),
      b.log()[mark:])
b.stop_updater()
b.start_updater()

# ---- a release-server outage is retried until it works
gh.stop()
a.stop_updater()
mark = len(a.log())
a.start_updater(MCPGW_UPD_SECOND_CHECK="300")      # so the check that succeeds is the retry
check("release server down: the check fails and is retried with backoff",
      wait_for(lambda: len(lines(a, r"check-failed .*cannot reach", mark)) >= 2 and lines(a, r"retry-scheduled", mark), 30), a.log()[mark:])
gh.start()
check("server back: the next retry succeeds", wait_for(lambda: lines(a, r"check trigger=retry .*action=none .*up to date", mark), 30), a.log()[mark:])

# ---- a bad checksum is refused; the devices wait for the hub (hub first)
publish("0.3.0", R["0.3.0"])
Fake.sums_override["0.3.0"] = "0" * 64 + "  mcp-gateway-0.3.0-linux-amd64.tar.gz\n"
hub.stop_updater()
mark, marka = len(hub.log()), len(a.log())
hub.start_updater()
check("hub: checksum mismatch refused, nothing switched",
      wait_for(lambda: lines(hub, r"checksum-mismatch", mark) and lines(hub, r"install-failed version=0\.3\.0", mark), 40)
      and hub.version() == "0.2.0" and not lines(hub, r"switched .*to=0\.3\.0", mark), hub.log()[mark:])
a.stop_updater()                     # laptop-a checks again now (as at its next boot or periodic check)
marka = len(a.log())
a.start_updater()
check("devices: 0.3.0 waits for the hub (hub first)", wait_for(lambda: lines(a, r"action=defer .*hub first", marka), 40), a.log()[marka:])

# ---- the right checksum, but 0.3.0 is not healthy: rolled back by itself
del Fake.sums_override["0.3.0"]
check("hub: 0.3.0 installed, not healthy, rolled back to 0.2.0 by itself",
      wait_for(lambda: lines(hub, r"rolled-back version=0\.2\.0 healthy=True", mark), 120) and wait_for(lambda: hub.version() == "0.2.0", 20),
      hub.log()[mark:])
check("rollback log: switched, not healthy, back", all(lines(hub, p, mark) for p in (r"switched frm=0\.2\.0 to=0\.3\.0", r"rollback bad=0\.3\.0 back_to=0\.2\.0 reason=.*not healthy")), hub.log()[mark:])
time.sleep(8)
check("0.3.0 is not retried by itself; devices stay on 0.2.0",
      len(lines(hub, r"switched .*to=0\.3\.0", mark)) == 1 and a.version() == "0.2.0" and b.version() == "0.2.0", hub.log()[mark:])
r = hub.cli("update")
check("update status names the skipped version", "skipped here: 0.3.0" in r.stdout, r.stdout)

# ---- the hub pins 0.1.0: every computer goes back
marks = {c.name: len(c.log()) for c in (hub, a, b)}
r = hub.cli("update", "pin", "0.1.0")
check("hub: `update pin 0.1.0` installs 0.1.0 on the hub", "pinned to 0.1.0" in r.stdout and wait_for(lambda: hub.version() == "0.1.0", 60), r.stdout + r.stderr)
check("devices read the pin from the hub and go back to 0.1.0 (verified from the release source)",
      wait_for(lambda: a.version() == "0.1.0" and b.version() == "0.1.0", 120)
      and lines(a, r"check .*target=0\.1\.0 pin=0\.1\.0 .*action=update", marks["laptop-a"]), (a.log()[marks["laptop-a"]:], b.log()[marks["laptop-b"]:]))

# ---- 0.4.0 speaks wire protocol 2 only: a device on protocol 1 is refused with "update needed"
b.stop_updater()                     # laptop-b does not update by itself for a moment: we look at the refusal
a.stop_updater()                     # a fresh updater on laptop-a, its "second" check far away: only the hub's answer can move it
m0 = len(a.log())
a.start_updater(MCPGW_UPD_SECOND_CHECK="300")
wait_for(lambda: lines(a, r"check trigger=startup .*target=0\.1\.0 pin=0\.1\.0 .*action=none", m0), 30)
publish("0.4.0", R["0.4.0"])
mark_a = len(a.log())
r = hub.cli("update", "unpin")
check("hub unpinned: updates to 0.4.0 (protocol 2)", wait_for(lambda: hub.version() == "0.4.0" and hub.info()["protocol"] == 2, 90), r.stdout + r.stderr + hub.log()[-600:])
check("hub refuses laptop-b (protocol 1): update needed",
      wait_for(lambda: device_versions()["laptop-b"] == ("0.1.0", True), 60), device_versions())
c = Client(hub.url, HT)
c.initialize()
_, res = c.call("where", {"device": "laptop-b"})
check("a call to laptop-b says 'update needed', runs nothing", res.get("isError") and "update needed: LAPTOP-B runs 0.1.0 (protocol 1)" in res.get("text", "")
      and "I am" not in res.get("text", ""), res)
st = hub.cli("status").stdout
check("status on the hub: LAPTOP-B needs an update", re.search(r"version mismatch .*LAPTOP-B needs an update", st), st)
check("laptop-a: the hub answers 426 'update needed', it checks at once and updates to 0.4.0",
      wait_for(lambda: a.version() == "0.4.0", 90) and lines(a, r"hub-says message=.*update needed", mark_a)
      and lines(a, r"check trigger=update-needed", mark_a), a.log()[mark_a:])
mark_b = len(b.log())
b.start_updater(MCPGW_UPD_SECOND_CHECK="300")
check("laptop-b's updater starts, is told 'update needed', updates to 0.4.0", wait_for(lambda: b.version() == "0.4.0", 90), b.log()[mark_b:])
check("the hub takes laptop-b back at once", wait_for(lambda: device_versions()["laptop-b"] == ("0.4.0", False), 30), device_versions())
ok = wait_for(lambda: "I am laptop-b" in c.call("where", {"device": "laptop-b"})[1].get("text", ""), 30)
check("a call to laptop-b runs again", ok, c.call("where", {"device": "laptop-b"}))

# ======================================================================== the end
vers = {x.name: x.version() for x in (hub, a, b)}
check("every computer runs the same version (0.4.0)", set(vers.values()) == {"0.4.0"}, vers)
h = web_home()
check("website Home: all the same", "All computers run the same version" in h and "differs from the hub" not in h, h[-1200:])
st = hub.cli("status").stdout
check("status on the hub: no mismatch line", "version mismatch" not in st and "version: 0.4.0   protocol 2" in st, st)
live = os.path.expanduser("~/.mcp-gateway")
check("nothing outside the sandbox was written by the test homes",
      all(not os.path.realpath(os.path.join(x.home, "current")).startswith(live) for x in (hub, a, b)))
n_ok = sum(results)
print(f"\n{n_ok}/{len(results)} passed in {time.time() - T0:.0f}s")
sys.exit(0 if n_ok == len(results) else 1)
