#!/usr/bin/env python3
"""Unit tests of the one-line installer (`curl ... install.sh | bash`): install.sh's bootstrap mode against a local
fake "GitHub" (API, releases/latest redirect, release downloads) that can be slow, drop connections, stall, refuse
byte ranges, rate-limit the API, serve a wrong file or 404.

Checked: latest release found (API, or the redirect when the API is rate-limited), SHA-256 checked against
SHA256SUMS, resume after a cut (Range requests), a stall detected and resumed, a server without ranges restarted
from zero, the "GitHub is slow" message, a wrong file refused twice and nothing run, plain messages for 404 and a
non-https address, `--version` pinned, `| sh` refused with the right command, `mcp-gateway setup` run from the
release with the remaining arguments, an old release without setup falling back to its install.sh, the download
cache kept after a failure and removed after success. No network; nothing outside a temp folder is touched.
"""
import hashlib
import http.server
import io
import json
import os
import socket
import subprocess
import sys
import tarfile
import tempfile
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INSTALL = os.path.join(REPO, "install.sh")
PASS = FAIL = 0


def check(name, cond, detail=""):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"PASS  {name}")
    else:
        FAIL += 1
        print(f"FAIL  {name}" + (f"\n      {detail}" if detail else ""))


TMP = tempfile.mkdtemp(prefix="mcpgw-unit-boot-")


def make_archive(version, with_setup=True):
    """A small release archive: bin/mcp-gateway records how it was called; install.sh records its args."""
    top = f"mcp-gateway-{version}-linux-amd64"
    rec = os.path.join(TMP, "ran.txt")
    cli = ("#!/usr/bin/env python3\nimport sys\n"
           + ("def cmd_setup(): pass\n" if with_setup else "")
           + f"open({rec!r}, 'a').write('cli ' + ' '.join(sys.argv[1:]) + '\\n')\n")
    inst = f"#!/bin/bash\necho \"install.sh $*\" >> {rec}\n"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data, mode in ((f"{top}/bin/mcp-gateway", cli.encode(), 0o755), (f"{top}/install.sh", inst.encode(), 0o755),
                                 (f"{top}/VERSION", f"{version}\n".encode(), 0o644),
                                 (f"{top}/pad.bin", os.urandom(400_000), 0o644)):      # big enough to throttle and cut
            ti = tarfile.TarInfo(name)
            ti.size, ti.mode = len(data), mode
            tf.addfile(ti, io.BytesIO(data))
    return buf.getvalue()


class State:
    version = "9.9.9"
    archive = b""
    sums = b""
    api = "ok"               # ok | ratelimit
    mode = "ok"              # ok | cut | stall | slow | norange | wrongsum | 404
    cut_times = 0            # how many requests are cut / stalled before serving normally
    log = []


def reset(mode="ok", api="ok", cut_times=0, version="9.9.9", with_setup=True):
    State.version, State.mode, State.api, State.cut_times = version, mode, api, cut_times
    State.archive = make_archive(version, with_setup)
    name = f"mcp-gateway-{version}-linux-amd64.tar.gz"
    h = hashlib.sha256(State.archive).hexdigest() if mode != "wrongsum" else "0" * 64
    State.sums = f"{h}  {name}\n{'1' * 64}  mcp-gateway-{version}-linux-armv7.tar.gz\n".encode()
    State.log = []
    rec = os.path.join(TMP, "ran.txt")
    if os.path.exists(rec):
        os.remove(rec)


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if body:
            self.wfile.write(body)

    def do_GET(self):
        State.log.append((self.path, self.headers.get("Range")))
        v = State.version
        if self.path == "/api/repos/o/r/releases/latest":
            if State.api == "ratelimit":
                return self.send(403, b'{"message": "API rate limit exceeded for 1.2.3.4."}')
            return self.send(200, json.dumps({"tag_name": f"v{v}"}).encode())
        if self.path == "/web/o/r/releases/latest":
            return self.send(302, headers={"Location": f"/web/o/r/releases/tag/v{v}"})
        if self.path == f"/web/o/r/releases/tag/v{v}":
            return self.send(200, b"<html>release</html>")
        if self.path == f"/dl/v{v}/SHA256SUMS":
            return self.send(200, State.sums)
        if self.path == f"/dl/v{v}/mcp-gateway-{v}-linux-amd64.tar.gz":
            if State.mode == "404":
                return self.send(404, b"Not Found")
            data = State.archive
            start = 0
            rng = self.headers.get("Range")
            partial = False
            if rng and rng.startswith("bytes=") and State.mode != "norange":
                start = int(rng[6:].split("-")[0])
                if start >= len(data):
                    return self.send(416, headers={"Content-Range": f"bytes */{len(data)}"})
                partial = True
            body = data[start:]
            self.send_response(206 if partial else 200)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Accept-Ranges", "bytes" if State.mode != "norange" else "none")
            if partial:
                self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
            self.end_headers()
            bad = State.cut_times > 0 and State.mode in ("cut", "stall", "norange")
            if bad:
                State.cut_times -= 1
            chunk = 16384
            sent = 0
            for i in range(0, len(body), chunk):
                if bad and start + sent >= 100_000:       # cut at the same place of the file every time
                    if State.mode == "stall":
                        time.sleep(15)               # curl's low-speed check (3 s, over its ~5 s window) fires first
                    self.wfile.flush()
                    self.close_connection = True
                    try:
                        self.connection.shutdown(socket.SHUT_RDWR)
                    except OSError:
                        pass
                    return
                try:
                    self.wfile.write(body[i:i + chunk])
                except OSError:
                    return
                sent += chunk
                if State.mode == "slow":
                    time.sleep(0.25)                 # ~64 KB/s
            return
        self.send(404, b"no such path")


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
srv.daemon_threads = True
srv.handle_error = lambda *a: None          # cut connections are the point of these tests
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{srv.server_address[1]}"


def boot(*args, extra=None, stdin_script=False, timeout=120):
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.path.join(TMP, "home"), "LANG": "C.UTF-8",
           "XDG_CACHE_HOME": os.path.join(TMP, "cache"), "MCPGW_REPO": "o/r", "MCPGW_ARCH": "x86_64",
           "MCPGW_API_BASE": f"{BASE}/api", "MCPGW_WEB_BASE": f"{BASE}/web", "MCPGW_RELEASE_BASE": f"{BASE}/dl",
           "MCPGW_DL_STALL_SECONDS": "3", "MCPGW_DL_BACKOFF_MAX": "1", "MCPGW_DL_SLOW_AFTER": "2",
           "MCPGW_DL_SLOW_RATE": "1048576", "MCPGW_DL_ATTEMPTS": "4"}
    os.makedirs(env["HOME"], exist_ok=True)
    env.update(extra or {})
    t0 = time.time()
    if stdin_script:            # exactly like `curl ... | bash -s -- ARGS`
        r = subprocess.run(["bash", "-s", "--", *args], input=open(INSTALL, "rb").read(), env=env,
                           capture_output=True, timeout=timeout)
    else:
        r = subprocess.run(["bash", INSTALL, "--bootstrap", *args], env=env, capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL)
    return r.returncode, (r.stdout + r.stderr).decode(errors="replace"), time.time() - t0


def ran():
    p = os.path.join(TMP, "ran.txt")
    return open(p).read() if os.path.exists(p) else ""


def cache_dir(v="9.9.9"):
    return os.path.join(TMP, "cache", "mcp-gateway", "downloads", f"v{v}")


# 1. piped like curl | bash, latest from the API, setup gets the arguments
reset()
rc, out, el = boot("laptop", "--hub", "box", "--yes", stdin_script=True)
check("piped (curl | bash): finds the latest release, downloads, checks SHA-256, runs setup with the arguments",
      rc == 0 and "Release 9.9.9 for linux-amd64" in out and "SHA-256 matches" in out
      and ran().strip() == "cli setup laptop --hub box --yes", out[-1500:] + "\nran: " + ran())
check("piped: the download cache is removed after a successful setup", not os.path.exists(cache_dir()), os.listdir(os.path.join(TMP, "cache")))

# 2. API rate limited -> releases/latest redirect
reset(api="ratelimit")
rc, out, el = boot("hub")
check("API rate limit: falls back to the releases/latest redirect", rc == 0 and "rate limit" in out and ran().startswith("cli setup hub"),
      out[-1200:])

# 3. connection cut twice -> resumed with Range
reset(mode="cut", cut_times=2)
rc, out, el = boot("hub")
ranges = [r for p, r in State.log if p.endswith(".tar.gz")]
check("cut connection: resumes where it stopped (Range requests) and finishes", rc == 0 and ran().startswith("cli setup hub")
      and sum(1 for r in ranges if r) >= 1, f"{ranges}\n{out[-1500:]}")
check("cut connection: says what happened and that it resumes", "resuming where it stopped" in out, out[-1500:])

# 4. stall -> curl's low-speed limit -> resumed
reset(mode="stall", cut_times=1)
rc, out, el = boot("hub")
check("stalled download: detected (low-speed limit) and resumed", rc == 0 and "stalled" in out and ran().startswith("cli setup hub"),
      out[-1500:])

# 5. server without byte ranges -> starts over
reset(mode="norange", cut_times=1)
rc, out, el = boot("hub")
check("server that cannot resume: starts over and finishes", rc == 0 and "cannot resume" in out and ran().startswith("cli setup hub"),
      out[-1500:])

# 6. slow -> the plain "GitHub is slow" note, then the time it took
reset(mode="slow")
rc, out, el = boot("hub")
check("slow download: says GitHub is slow right now, and keeps going", rc == 0 and "GitHub is slow from here right now" in out,
      out[-1500:])

# 7. wrong checksum -> downloaded again, refused, nothing run
reset(mode="wrongsum")
rc, out, el = boot("hub")
check("wrong file: refused after a second download, nothing installed or run",
      rc != 0 and "does not match the release's SHA-256" in out and "Nothing was installed" in out and ran() == "", out[-1200:])
check("wrong file: no bad file left in the cache", not os.path.exists(os.path.join(cache_dir(), "mcp-gateway-9.9.9-linux-amd64.tar.gz")))

# 8. 404 -> plain message, next step
reset(mode="404")
rc, out, el = boot("hub")
check("missing file (404): plain message and the next step", rc != 0 and "not found (HTTP 404)" in out and "Install stopped" in out
      and "Traceback" not in out, out[-1200:])

# 9. a cut that never recovers -> gives up, keeps the part, next run resumes it
reset(mode="cut", cut_times=99)
rc, out, el = boot("hub", extra={"MCPGW_DL_ATTEMPTS": "1"})
part = os.path.join(cache_dir(), "mcp-gateway-9.9.9-linux-amd64.tar.gz.part")
check("gives up after the attempts with the next step; the part is kept for the next run",
      rc != 0 and "Run the same command again: it resumes" in out and os.path.exists(part) and os.path.getsize(part) > 0, out[-1500:])
State.mode, State.cut_times, State.log = "ok", 0, []
rc, out, el = boot("hub")
first_range = next((r for p, r in State.log if p.endswith(".tar.gz")), None)
check("the next run resumes the kept part (first request is a Range request)", rc == 0 and first_range and first_range.startswith("bytes="),
      f"{first_range}\n{out[-800:]}")

# 10. pinned version, no API call
reset()
rc, out, el = boot("app", "--version", "9.9.9")
check("--version: that release, the API is not asked", rc == 0 and not any("/api/" in p for p, _ in State.log) and
      ran().strip() == "cli setup app", f"{State.log}\n{out[-800:]}")

# 11. release older than setup -> its install.sh with the arguments
reset(with_setup=False)
rc, out, el = boot("--role", "hub")
check("a release without `setup`: runs its install.sh with the arguments", rc == 0 and "older than 'mcp-gateway setup'" in out
      and ran().strip() == "install.sh --role hub", out[-800:] + ran())

# 12. https only
reset()
rc, out, el = boot("hub", extra={"MCPGW_RELEASE_BASE": "http://example.com/dl"})
check("plain http (not this computer) refused", rc != 0 and "not an https:// address" in out and ran() == "", out[-600:])

# 13. arm64 -> no prebuilt, clear source-install steps
rc, out, el = boot("hub", extra={"MCPGW_ARCH": "aarch64"})
check("64-bit ARM: says there is no prebuilt release and how to build from source", rc != 0 and "git clone" in out, out[-600:])

# 14. `| sh` -> told to use bash
r = subprocess.run(["sh", "-s"], input=open(INSTALL, "rb").read(), capture_output=True, timeout=30)
check("piped to sh: says to use bash (one line, no bash syntax errors)",
      r.returncode != 0 and b"Please run this with bash" in r.stderr and b"syntax error" not in r.stderr, r.stderr[-300:])

# 15. a clone still installs itself (repo mode, not bootstrap)
r = subprocess.run(["bash", INSTALL, "--help"], capture_output=True, text=True, timeout=30)
check("inside a clone: install.sh is the normal installer (its --help)", r.returncode == 0 and "--role hub" in r.stdout
      and "Downloading" not in r.stdout, r.stdout[:300])

srv.shutdown()
import shutil
shutil.rmtree(TMP, ignore_errors=True)
print(f"\n{PASS} passed, {FAIL} failed")
sys.exit(1 if FAIL else 0)
