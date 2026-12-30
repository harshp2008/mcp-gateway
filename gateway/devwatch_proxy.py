#!/usr/bin/env python3
"""OPTIONAL narrow proxy for web chats (`mcp-gateway devwatch proxy ...`). OFF by default, never installed or
started by the installer. It gives the hub one more SIGNAL ("this computer's browser just saw a chat make a tool
call to the gateway"), never an authority: the hub treats it like a strong watchdog hint.

How it stays narrow (all of this is required, and tested against a local fake HTTPS server only):
- A local CA limited by X.509 name constraints to the AI hosts (claude.ai, anthropic.com, gemini.google.com +
  settings), valid 90 days, reissued automatically before it expires. Its key is mode 600 in
  ~/.mcp-gateway/devwatch/ (never in the repo).
- The proxy listens on 127.0.0.1 only. It decrypts ONLY the AI hosts; any other CONNECT is an opaque tunnel it
  never looks into.
- A PAC sends only the AI hosts to the proxy, everything else DIRECT, and falls back to DIRECT when the proxy is
  down (chats keep working; only the hint is lost).
- Only a DEDICATED Chrome profile uses it (`mcp-gateway devwatch chrome`: its own --user-data-dir, the PAC,
  --disable-quic for that profile only). The CA is trusted only there: in that profile's own NSS database when
  certutil exists (Chrome on Linux reads ~/.pki/nssdb, so the launcher gives Chrome a separate HOME), else by
  the per-launch --ignore-certificate-errors-spki-list flag. Never the system store, never your normal profile.
- No chat text is written anywhere: only {time, device, "tool call seen to hub"} notes.
- Detection is a tolerant substring/regex match on the gateway's tool names in the decrypted bytes. The chat
  traffic format is undocumented and may change at any time: then it simply stops matching (and stays silent).
- Claude Desktop (Electron) is NOT proxied.
UNTESTED against the real claude.ai / Gemini sites.
"""
import asyncio, base64, datetime, json, os, re, shutil, signal, ssl, subprocess, sys, threading, time

DEFAULT_PORT = 18799
AI_HOSTS = ["claude.ai", "anthropic.com", "gemini.google.com"]
CA_DAYS = 90
REISSUE_DAYS = 10
LEAF_DAYS = 30
FIXED_TOOL_NAMES = ["devices_list", "devices_use", "devices_add", "devices_remove", "device_gateway_status",
                    "gateway_status", "device_whoami"]
NOTE = "tool call seen to hub"


# ---------------------------------------------------------------- files
# Where the proxy keeps its certificate authority, profile and logs.
def state_dir(home):
    return os.path.join(home, "devwatch")


# All those files by name.
def paths(home):
    d = state_dir(home)
    return {"dir": d, "ca_key": os.path.join(d, "ca.key"), "ca": os.path.join(d, "ca.pem"),
            "leaf_key": os.path.join(d, "leaf.key"), "certs": os.path.join(d, "certs"),
            "pac": os.path.join(d, "proxy.pac"), "profile": os.path.join(d, "chrome-profile"),
            "profile_home": os.path.join(d, "chrome-home"), "state": os.path.join(d, "state.json"),
            "notes": os.path.join(d, "notes.jsonl"), "log": os.path.join(d, "proxy.log"),
            "pid": os.path.join(d, "proxy.pid")}


# What setup recorded.
def read_state(home):
    try:
        return json.load(open(paths(home)["state"]))
    except (OSError, ValueError):
        return {}


# Store it, readable by the owner only.
def write_state(home, st):
    p = paths(home)["state"]
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(st, f)
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


# Run openssl and fail with its message.
def openssl(*args, input=None):
    r = subprocess.run(["openssl", *args], capture_output=True, text=True, input=input, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("openssl " + args[0] + ": " + (r.stderr.strip() or r.stdout.strip())[:300])
    return r.stdout


# A plain lower-case host name.
def valid_host(h):
    return bool(re.fullmatch(r"[a-z0-9]([a-z0-9-]*[a-z0-9])?(\.[a-z0-9]([a-z0-9-]*[a-z0-9])?)+", h or ""))


# Is the host one of the listed ones or below one of them?
def host_matches(host, hosts):
    host = (host or "").lower().rstrip(".")
    return any(host == h or host.endswith("." + h) for h in hosts)


# ---------------------------------------------------------------- the name-constrained CA
def make_ca(home, hosts, days=CA_DAYS):
    """A CA that can only vouch for the AI hosts (and their subdomains); IP addresses are excluded."""
    p = paths(home)
    os.makedirs(p["dir"], mode=0o700, exist_ok=True)
    os.chmod(p["dir"], 0o700)
    nc = ",".join([f"permitted;DNS:{h}" for h in hosts] + ["excluded;IP:0.0.0.0/0.0.0.0", "excluded;IP:::/::"])
    cnf = os.path.join(p["dir"], "ca.cnf")
    with open(cnf, "w") as f:
        f.write("[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n"
                "[dn]\nCN=mcp-gateway devwatch (local, limited to AI hosts)\n"
                "[v3]\nbasicConstraints=critical,CA:TRUE,pathlen:0\nkeyUsage=critical,keyCertSign,cRLSign\n"
                f"subjectKeyIdentifier=hash\nnameConstraints=critical,{nc}\n")
    old = os.umask(0o077)
    try:
        openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", p["ca_key"] + ".new")
        openssl("req", "-new", "-x509", "-key", p["ca_key"] + ".new", "-out", p["ca"] + ".new", "-days", str(days),
                "-config", cnf, "-sha256")
        openssl("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", p["leaf_key"] + ".new")
    finally:
        os.umask(old)
    for k in ("ca_key", "leaf_key"):
        os.chmod(p[k] + ".new", 0o600)
        os.replace(p[k] + ".new", p[k])
    os.replace(p["ca"] + ".new", p["ca"])
    os.remove(cnf)
    shutil.rmtree(p["certs"], ignore_errors=True)
    os.makedirs(p["certs"], mode=0o700, exist_ok=True)
    st = read_state(home)
    st.update(hosts=list(hosts), ca_made=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"))
    write_state(home, st)


# When the local certificate authority expires.
def ca_expiry(home):
    try:
        out = openssl("x509", "-in", paths(home)["ca"], "-noout", "-enddate")
    except (RuntimeError, OSError):
        return None
    when = out.strip().split("=", 1)[1]
    return datetime.datetime.strptime(when, "%b %d %H:%M:%S %Y %Z").replace(tzinfo=datetime.timezone.utc)


def ensure_ca(home, hosts, now=None):
    """Make the CA, or reissue it when it expires within REISSUE_DAYS or the host list changed. Returns
    'made' | 'reissued' | 'ok'."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    p = paths(home)
    if not (os.path.exists(p["ca"]) and os.path.exists(p["ca_key"])):
        make_ca(home, hosts)
        return "made"
    exp = ca_expiry(home)
    if exp is None or exp - now < datetime.timedelta(days=REISSUE_DAYS) or read_state(home).get("hosts") != list(hosts):
        make_ca(home, hosts)
        return "reissued"
    return "ok"


def leaf_cert(home, host):
    """certs/<host>.pem: leaf for host signed by the CA, followed by the CA (the chain the browser sees)."""
    p = paths(home)
    out = os.path.join(p["certs"], host + ".pem")
    if os.path.exists(out) and time.time() - os.path.getmtime(out) < (LEAF_DAYS - 2) * 86400:
        return out
    csr = os.path.join(p["certs"], host + ".csr")
    ext = os.path.join(p["certs"], host + ".ext")
    with open(ext, "w") as f:
        f.write(f"basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:{host}\n")
    openssl("req", "-new", "-key", p["leaf_key"], "-subj", f"/CN={host}", "-out", csr)
    pem = os.path.join(p["certs"], host + ".crt")
    openssl("x509", "-req", "-in", csr, "-CA", p["ca"], "-CAkey", p["ca_key"], "-CAcreateserial",
            "-out", pem, "-days", str(LEAF_DAYS), "-sha256", "-extfile", ext)
    with open(out + ".tmp", "w") as f:
        f.write(open(pem).read() + open(p["ca"]).read())
    os.replace(out + ".tmp", out)
    for x in (csr, ext, pem):
        os.remove(x)
    return out


def spki_b64(cert_path):
    """base64(sha256(SubjectPublicKeyInfo)), the form --ignore-certificate-errors-spki-list wants."""
    pub = openssl("x509", "-in", cert_path, "-noout", "-pubkey")
    der = subprocess.run(["openssl", "pkey", "-pubin", "-outform", "der"], input=pub.encode(), capture_output=True, check=True).stdout
    import hashlib
    return base64.b64encode(hashlib.sha256(der).digest()).decode()


# ---------------------------------------------------------------- PAC and Chrome
def pac_text(hosts, port):
    """Only the AI hosts go to the proxy; if it is down, DIRECT (chats keep working). Everything else DIRECT."""
    conds = " ||\n      ".join(f'host == "{h}" || dnsDomainIs(host, ".{h}")' for h in hosts)
    return ("// generated by mcp-gateway devwatch proxy: only the AI hosts go through the local proxy\n"
            "function FindProxyForURL(url, host) {\n"
            "  host = host.toLowerCase();\n"
            f"  if ({conds})\n"
            f'    return "PROXY 127.0.0.1:{int(port)}; DIRECT";\n'
            '  return "DIRECT";\n'
            "}\n")


# The Chrome or Chromium to start.
def chrome_binary():
    for b in ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser"):
        if shutil.which(b):
            return shutil.which(b)
    return None


def chrome_command(home, hosts, port, chrome="google-chrome", certutil=None):
    """The launch command for the DEDICATED profile, and the environment changes it needs."""
    p = paths(home)
    pac = "data:application/x-ns-proxy-autoconfig;base64," + base64.b64encode(pac_text(hosts, port).encode()).decode()
    cmd = [chrome, f"--user-data-dir={p['profile']}", f"--proxy-pac-url={pac}", "--disable-quic",
           "--no-first-run", "--no-default-browser-check"]
    env = {}
    if certutil:
        env["HOME"] = p["profile_home"]     # Chrome on Linux reads $HOME/.pki/nssdb: this one is the profile's own
    else:
        cmd.append("--ignore-certificate-errors-spki-list=" + spki_b64(p["ca"]))
    return cmd, env


def trust_in_profile_nssdb(home, certutil):
    """Add the CA to the dedicated profile's own NSS database (never ~/.pki/nssdb, never the system store)."""
    p = paths(home)
    db = os.path.join(p["profile_home"], ".pki", "nssdb")
    os.makedirs(db, mode=0o700, exist_ok=True)
    if not os.path.exists(os.path.join(db, "cert9.db")):
        subprocess.run([certutil, "-N", "-d", "sql:" + db, "--empty-password"], check=True, capture_output=True)
    subprocess.run([certutil, "-D", "-d", "sql:" + db, "-n", "mcp-gateway-devwatch"], capture_output=True)
    subprocess.run([certutil, "-A", "-d", "sql:" + db, "-n", "mcp-gateway-devwatch", "-t", "C,,", "-i", p["ca"]],
                   check=True, capture_output=True)
    return db


# ---------------------------------------------------------------- detection
def tool_patterns(settings, extra=()):
    """Tolerant patterns for 'a chat called a gateway tool': the hub's connector name, the gateway's own tool
    names, and `"name":"<backend>_..."` for this computer's backends. Never parses the chat format."""
    names = list(FIXED_TOOL_NAMES)
    hub = (settings.get("hub") or {}).get("name") or settings.get("name") or ""
    if hub:
        names.append("mcp-" + re.sub(r"[^a-z0-9-]", "", hub.lower()))
    names += [str(x) for x in extra if isinstance(x, str) and 2 < len(x) < 80]
    backends = [b for b in (settings.get("backends") or {}) if re.fullmatch(r"[a-z0-9-]{1,30}", b)]
    alts = [re.escape(n) for n in names]
    if backends:
        alts.append(r'"name"\s*:\s*"(?:' + "|".join(re.escape(b) for b in backends) + r')_[A-Za-z0-9_]+"')
    return re.compile(("|".join(alts)).encode())


# ---------------------------------------------------------------- the proxy
# A local proxy that looks inside the listed AI chat sites only, to see the gateway being used there.
class Proxy:
    def __init__(self, home, hosts, pattern, on_seen, device="", port=DEFAULT_PORT, upstream_ca=None, resolve=None, log=None):
        self.home, self.hosts, self.pattern, self.on_seen = home, list(hosts), pattern, on_seen
        self.device, self.port = device, port
        self.resolve = resolve or {}
        self.log = log or (lambda m: None)
        self.up_ctx = ssl.create_default_context(cafile=upstream_ca) if upstream_ca else ssl.create_default_context()
        self.up_ctx.set_alpn_protocols(["http/1.1"])
        self._srv_ctx = {}
        self._last_seen = 0.0
        self.server = None

    # The TLS context that presents our certificate for a host.
    def srv_ctx(self, host):
        if host not in self._srv_ctx:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(leaf_cert(self.home, host), paths(self.home)["leaf_key"])
            ctx.set_alpn_protocols(["http/1.1"])
            self._srv_ctx[host] = ctx
        return self._srv_ctx[host]

    # Note that the gateway was mentioned (at most every 5 seconds; no page content is kept).
    def seen(self):
        now = time.time()
        if now - self._last_seen < 5:
            return
        self._last_seen = now
        note = {"t": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"), "device": self.device, "note": NOTE}
        p = paths(self.home)["notes"]
        try:
            if os.path.exists(p) and os.path.getsize(p) > 256 * 1024:
                os.replace(p, p + ".1")
            fd = os.open(p, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
            with os.fdopen(fd, "a") as f:
                f.write(json.dumps(note) + "\n")
        except OSError:
            pass
        threading.Thread(target=self._report, daemon=True).start()

    def _report(self):
        try:
            self.on_seen()
        except Exception as e:  # noqa: BLE001 - a hint is optional
            self.log(f"report failed: {e}")

    async def pipe(self, r, w, scan):
        tail = b""
        try:
            while True:
                chunk = await r.read(65536)
                if not chunk:
                    break
                if scan:
                    buf = tail + chunk
                    if self.pattern.search(buf):
                        self.seen()
                    tail = buf[-256:]
                w.write(chunk)
                await w.drain()
        except (ConnectionError, ssl.SSLError, asyncio.IncompleteReadError, OSError):
            pass
        finally:
            try:
                w.close()
            except Exception:  # noqa: BLE001
                pass

    # Where to connect for a host (tests redirect it).
    def target(self, host, port):
        if host in self.resolve:
            return self.resolve[host]
        return host, port

    async def handle(self, reader, writer):
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, ConnectionError):
            writer.close()
            return
        line = head.split(b"\r\n", 1)[0].decode("latin-1")
        m = re.fullmatch(r"CONNECT ([A-Za-z0-9.-]+):(\d{1,5}) HTTP/1\.[01]", line)
        if not m:
            writer.write(b"HTTP/1.1 405 Method Not Allowed\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        host, port = m.group(1).lower(), int(m.group(2))
        th, tp = self.target(host, port)
        mitm = port == 443 and host_matches(host, self.hosts)
        try:
            if mitm:
                ur, uw = await asyncio.wait_for(asyncio.open_connection(th, tp, ssl=self.up_ctx, server_hostname=host), 15)
            else:
                ur, uw = await asyncio.wait_for(asyncio.open_connection(th, tp), 15)
        except (OSError, asyncio.TimeoutError, ssl.SSLError) as e:
            self.log(f"upstream {'(decrypted host)' if mitm else '(tunnel)'} failed: {type(e).__name__}")
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
            await writer.drain()
            writer.close()
            return
        writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        await writer.drain()
        if mitm:
            try:
                await writer.start_tls(self.srv_ctx(host))
            except (ssl.SSLError, ConnectionError, OSError):
                uw.close()
                return
        # Other hosts: an opaque tunnel. scan=False: the bytes are never looked at.
        await asyncio.gather(self.pipe(reader, uw, mitm), self.pipe(ur, writer, mitm))

    async def serve(self, ready=None):
        self.server = await asyncio.start_server(self.handle, "127.0.0.1", self.port)
        if ready:
            ready.set()
        async with self.server:
            await self.server.serve_forever()


# ---------------------------------------------------------------- CLI (called from `mcp-gateway devwatch ...`)
# The pid of the running proxy, or None.
def running_pid(home):
    try:
        pid = int(open(paths(home)["pid"]).read())
        os.kill(pid, 0)
        cmdline = open(f"/proc/{pid}/cmdline", "rb").read().decode(errors="replace")
        return pid if "devwatch_proxy" in cmdline else None
    except (OSError, ValueError):
        return None


# The built-in AI chat sites plus the ones from settings.
def hosts_for(settings):
    extra = [h.lower() for h in ((settings.get("devwatch") or {}).get("ai_hosts_extra") or []) if isinstance(h, str) and valid_host(h.lower())]
    return AI_HOSTS + [h for h in extra if h not in AI_HOSTS]


def test_hooks():
    """Test-only: MCPGW_DEVWATCH_TEST_CA (extra upstream CA) and MCPGW_DEVWATCH_TEST_RESOLVE=host=127.0.0.1:port."""
    res = {}
    for item in filter(None, (os.environ.get("MCPGW_DEVWATCH_TEST_RESOLVE") or "").split(",")):
        h, _, hp = item.partition("=")
        ip, _, port = hp.rpartition(":")
        res[h] = (ip, int(port))
    return os.environ.get("MCPGW_DEVWATCH_TEST_CA"), res


# The proxy's part of `mcp-gateway doctor`.
def doctor(home, rec):
    p = paths(home)
    if not os.path.isdir(p["dir"]) or not os.path.exists(p["ca"]):
        rec("ok", "optional web-chat proxy: not set up (off by default; see `mcp-gateway devwatch proxy setup`)")
        return
    pid = running_pid(home)
    exp = ca_expiry(home)
    left = (exp - datetime.datetime.now(datetime.timezone.utc)).days if exp else -1
    rec("ok", f"optional web-chat proxy: set up, {'running (pid ' + str(pid) + ')' if pid else 'not running'}, "
              f"CA valid {left} more days (renewed by itself before it expires). UNTESTED against the real sites.")
    for k in ("ca_key", "leaf_key"):
        if os.path.exists(p[k]) and os.stat(p[k]).st_mode & 0o077:
            rec("FAIL", f"{p[k]} can be read by other users", f"chmod 600 {p[k]}")
    inside = subprocess.run(["git", "-C", p["dir"], "rev-parse", "--is-inside-work-tree"], capture_output=True, text=True)
    if inside.returncode == 0 and inside.stdout.strip() == "true":
        rec("FAIL", f"secrets in a git checkout: {p['dir']} (proxy CA key) is inside a git repository",
            "mcp-gateway devwatch proxy teardown   (and keep MCPGW_HOME outside any repository)")
    else:
        rec("ok", "no proxy secrets inside a git repository")
    if left < 0:
        rec("warn", "the proxy's CA has expired", "mcp-gateway devwatch proxy setup   (renews it)")


# The `mcp-gateway devwatch proxy` commands.
def cli(a, home, settings, die, report, set_switch):
    sub = a[1] if a[0] == "proxy" and len(a) > 1 else a[0]
    p = paths(home)
    hosts = hosts_for(settings)
    port = int((settings.get("devwatch") or {}).get("proxy_port") or DEFAULT_PORT)
    enabled = bool((settings.get("devwatch") or {}).get("proxy"))
    if sub == "setup":
        if not shutil.which("openssl"):
            die("openssl is needed for the proxy's local CA (sudo apt install openssl)")
        print("Setting up the OPTIONAL web-chat proxy (a hint for the hub; UNTESTED against the real sites).")
        print("It decrypts ONLY: " + ", ".join(hosts) + ". Everything else is never looked at.")
        how = ensure_ca(home, hosts)
        with open(p["pac"], "w") as f:
            f.write(pac_text(hosts, port))
        os.makedirs(p["profile"], mode=0o700, exist_ok=True)
        open(os.path.join(p["profile"], ".mcp-gateway-devwatch"), "w").write("dedicated profile for mcp-gateway devwatch\n")
        set_switch(True)
        print(f"CA {how} (valid {CA_DAYS} days, limited to those hosts, key mode 600): {p['ca']}")
        print(f"PAC: {p['pac']}   (falls back to DIRECT when the proxy is down)")
        print("Next: mcp-gateway devwatch chrome   (opens a SEPARATE Chrome profile; your normal profile is not touched)")
    elif sub == "start":
        if not enabled or not os.path.exists(p["ca"]):
            die("the proxy is not set up (off by default). First: mcp-gateway devwatch proxy setup")
        if running_pid(home):
            print(f"already running (pid {running_pid(home)}) on 127.0.0.1:{port}")
            return
        ensure_ca(home, hosts)
        log = open(p["log"], "a")
        os.chmod(p["log"], 0o600)
        cli_path = os.path.join(home, "bin", "mcp-gateway")
        proc = subprocess.Popen([sys.executable, "-I", cli_path, "devwatch", "proxy", "serve"], stdout=log, stderr=log,
                                stdin=subprocess.DEVNULL, start_new_session=True, env=dict(os.environ, MCPGW_HOME=home))
        open(p["pid"], "w").write(str(proc.pid))
        time.sleep(0.5)
        print(f"proxy started on 127.0.0.1:{port} (pid {proc.pid}). Stop it: mcp-gateway devwatch proxy stop")
    elif sub == "serve":
        ca, res = test_hooks()
        if ca or res:
            print("WARNING: test hooks active (MCPGW_DEVWATCH_TEST_*); never use them for real", file=sys.stderr, flush=True)
        me = (settings.get("hub") or {}).get("device") or settings.get("name") or ""
        pat = tool_patterns(settings, (settings.get("devwatch") or {}).get("proxy_patterns") or [])
        px = Proxy(home, hosts, pat, lambda: report({"kind": "proxy"}), device=me, port=port, upstream_ca=ca, resolve=res,
                   log=lambda m: print(m, file=sys.stderr, flush=True))
        open(p["pid"], "w").write(str(os.getpid()))
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
        asyncio.run(px.serve())
    elif sub == "stop":
        pid = running_pid(home)
        if not pid:
            print("not running")
            return
        os.kill(pid, signal.SIGTERM)
        print(f"stopped (pid {pid}). Chats in the dedicated profile keep working (PAC falls back to DIRECT).")
    elif sub == "status":
        if not os.path.exists(p["ca"]):
            print("web-chat proxy: not set up (off by default). Optional: mcp-gateway devwatch proxy setup")
            return
        pid = running_pid(home)
        exp = ca_expiry(home)
        print(f"web-chat proxy: {'ON' if enabled else 'switch off'}, {'running pid ' + str(pid) if pid else 'not running'}, port {port}")
        print(f"  decrypts only: {', '.join(hosts)}")
        print(f"  CA expires: {exp.date() if exp else '?'} (renewed by itself {REISSUE_DAYS} days before)")
        try:
            last = open(p["notes"]).read().strip().splitlines()[-1]
            print("  last note: " + last)
        except (OSError, IndexError):
            print("  last note: none yet")
        print("  UNTESTED against the real claude.ai / Gemini sites; Claude Desktop is not covered.")
    elif sub == "teardown":
        pid = running_pid(home)
        if pid:
            os.kill(pid, signal.SIGTERM)
        if os.path.isdir(p["dir"]):
            if subprocess.run(["findmnt", p["dir"]], capture_output=True).returncode == 0:
                die(f"{p['dir']} is a mount point; not deleting it")
            shutil.rmtree(p["dir"])
        set_switch(False)
        print("Removed: the proxy's CA and keys, the PAC, the dedicated Chrome profile (and its logins), notes and state.")
        print("Nothing was ever added to the system certificate store or to your normal Chrome profile.")
    elif sub == "chrome":
        if not enabled or not os.path.exists(p["ca"]):
            die("the proxy is not set up (off by default). First: mcp-gateway devwatch proxy setup")
        chrome = chrome_binary()
        if not chrome:
            die("Chrome/Chromium not found")
        ensure_ca(home, hosts)
        if not running_pid(home):
            cli(["proxy", "start"], home, settings, die, report, set_switch)
        certutil = shutil.which("certutil")
        if certutil:
            trust_in_profile_nssdb(home, certutil)
        cmd, extra_env = chrome_command(home, hosts, port, chrome, certutil)
        subprocess.Popen(cmd, env=dict(os.environ, **extra_env), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        print("Opened Chrome with the dedicated profile (sign in to claude.ai / Gemini there once).")
        print("Only that window is watched; your normal Chrome profile is not touched.")
        if not certutil:
            print("(certutil is not installed, so the CA is accepted for this launch only via a Chrome flag; Chrome shows"
                  " a warning bar about it. Install libnss3-tools to use the profile's own certificate database.)")
    else:
        die("devwatch proxy setup | start | stop | status | teardown      devwatch chrome")
