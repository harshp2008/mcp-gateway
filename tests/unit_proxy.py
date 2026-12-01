#!/usr/bin/env python3
"""The optional web-chat proxy, tested ONLY against local fake HTTPS servers with throwaway test CAs (never
claude.ai or Google). Checks: the CA's name constraints (a cert for another host does NOT validate), key modes,
automatic reissue, the PAC (only AI hosts, DIRECT fallback), decrypting only the AI hosts, an opaque tunnel for
every other host (the client still talks TLS to the real server), detection, notes without chat text, the
dedicated-profile Chrome command, and teardown.

  python3 -I tests/unit_proxy.py
"""
import asyncio, datetime, importlib.util, json, os, shutil, socket, ssl, subprocess, sys, tempfile, threading, time, unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("devwatch_proxy", os.path.join(REPO, "gateway", "devwatch_proxy.py"))
dp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dp)

CHAT = b"SECRET-CHAT-TEXT the user typed"


def sh(*a, **kw):
    return subprocess.run(list(a), capture_output=True, text=True, **kw)


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


class TestCA:
    """A throwaway CA for the fake upstream servers (stands in for the public web PKI)."""
    def __init__(self, d):
        self.d = d
        self.key, self.pem = os.path.join(d, "up-ca.key"), os.path.join(d, "up-ca.pem")
        sh("openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
           "-keyout", self.key, "-out", self.pem, "-days", "2", "-subj", "/CN=test upstream CA",
           "-addext", "basicConstraints=critical,CA:TRUE", "-addext", "keyUsage=critical,keyCertSign")

    def leaf(self, host):
        k, csr, crt, ext = (os.path.join(self.d, f"{host}.{x}") for x in ("key", "csr", "crt", "ext"))
        open(ext, "w").write(f"subjectAltName=DNS:{host}\nextendedKeyUsage=serverAuth\n")
        sh("openssl", "req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
           "-keyout", k, "-out", csr, "-subj", f"/CN={host}")
        sh("openssl", "x509", "-req", "-in", csr, "-CA", self.pem, "-CAkey", self.key, "-CAcreateserial",
           "-out", crt, "-days", "1", "-extfile", ext)
        return crt, k


def tls_server(cert, key, body):
    """A tiny HTTPS server on 127.0.0.1 that answers every request with body."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)

    def run():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            try:
                s = ctx.wrap_socket(c, server_side=True)
                req = b""
                while b"\r\n\r\n" not in req:
                    chunk = s.recv(4096)
                    if not chunk:
                        break
                    req += chunk
                s.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nContent-Length: %d\r\nConnection: close\r\n\r\n%s" % (len(body), body))
                s.close()
            except (ssl.SSLError, OSError):
                pass
    threading.Thread(target=run, daemon=True).start()
    return srv, srv.getsockname()[1]


def via_proxy(proxy_port, host, cafile, request=b"GET /api HTTP/1.1\r\nHost: x\r\n\r\n"):
    s = socket.create_connection(("127.0.0.1", proxy_port), timeout=10)
    s.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode())
    resp = b""
    while b"\r\n\r\n" not in resp:
        resp += s.recv(1024)
    assert b" 200 " in resp.split(b"\r\n")[0], resp
    ctx = ssl.create_default_context(cafile=cafile)
    t = ctx.wrap_socket(s, server_hostname=host)
    t.sendall(request)
    out = b""
    while True:
        try:
            chunk = t.recv(65536)
        except (ssl.SSLError, OSError):
            break
        if not chunk:
            break
        out += chunk
    t.close()
    return out


class ProxyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
        cls.addClassCleanup(lambda: sh("findmnt", cls.root).returncode != 0 and shutil.rmtree(cls.root, ignore_errors=True))
        cls.home = os.path.join(cls.root, "home")
        os.makedirs(cls.home)
        cls.hosts = ["ai.test"]
        dp.make_ca(cls.home, cls.hosts)
        cls.up = TestCA(cls.root)
        ai_crt, ai_key = cls.up.leaf("chat.ai.test")
        other_crt, other_key = cls.up.leaf("other.test")
        cls.ai_srv, ai_port = tls_server(ai_crt, ai_key, b'data: {"type":"tool_use","name":"terminal_run_command"} ' + CHAT)
        cls.other_srv, other_port = tls_server(other_crt, other_key, b"plain other site " + CHAT)
        cls.seen = []
        settings = {"name": "laptop-1", "backends": {"terminal": {}}, "hub": {"name": "home", "device": "laptop-1"}}
        cls.port = free_port()
        cls.proxy = dp.Proxy(cls.home, cls.hosts, dp.tool_patterns(settings), lambda: cls.seen.append(time.time()),
                             device="laptop-1", port=cls.port, upstream_ca=cls.up.pem,
                             resolve={"chat.ai.test": ("127.0.0.1", ai_port), "other.test": ("127.0.0.1", other_port)})
        ready = threading.Event()
        threading.Thread(target=lambda: asyncio.run(cls.proxy.serve(ready)), daemon=True).start()
        ready.wait(10)

    @classmethod
    def tearDownClass(cls):
        cls.ai_srv.close()
        cls.other_srv.close()
        if sh("findmnt", cls.root).returncode != 0:
            shutil.rmtree(cls.root, ignore_errors=True)

    def test_01_name_constraints_block_other_hosts(self):
        p = dp.paths(self.home)
        good = dp.leaf_cert(self.home, "chat.ai.test")
        r = sh("openssl", "verify", "-CAfile", p["ca"], good)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        # Force-sign a cert for another host with the same CA: it must NOT validate.
        bad = dp.leaf_cert(self.home, "example.com")
        r = sh("openssl", "verify", "-CAfile", p["ca"], bad)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("subtree violation", r.stdout + r.stderr)
        # The same through Python's TLS stack (what a client does).
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(bad, p["leaf_key"])
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)

        def accept():
            try:
                c, _ = srv.accept()
                ctx.wrap_socket(c, server_side=True).recv(1)
            except (ssl.SSLError, OSError):
                pass
        threading.Thread(target=accept, daemon=True).start()
        cctx = ssl.create_default_context(cafile=p["ca"])
        with self.assertRaises(ssl.SSLCertVerificationError):
            cctx.wrap_socket(socket.create_connection(srv.getsockname()), server_hostname="example.com")
        srv.close()

    def test_02_key_files_private_and_validity(self):
        p = dp.paths(self.home)
        for k in ("ca_key", "leaf_key"):
            self.assertEqual(os.stat(p[k]).st_mode & 0o777, 0o600, k)
        self.assertEqual(os.stat(p["dir"]).st_mode & 0o777, 0o700)
        days = (dp.ca_expiry(self.home) - datetime.datetime.now(datetime.timezone.utc)).days
        self.assertTrue(88 <= days <= 90, days)
        self.assertFalse(p["dir"].startswith(REPO))

    def test_03_reissue_before_expiry_and_on_host_change(self):
        home = os.path.join(self.root, "h2")
        os.makedirs(home)
        self.assertEqual(dp.ensure_ca(home, ["ai.test"]), "made")
        self.assertEqual(dp.ensure_ca(home, ["ai.test"]), "ok")
        later = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=85)
        self.assertEqual(dp.ensure_ca(home, ["ai.test"], now=later), "reissued")
        self.assertEqual(dp.ensure_ca(home, ["ai.test", "x.test"]), "reissued")

    def test_04_pac_only_ai_hosts_with_direct_fallback(self):
        pac = dp.pac_text(["claude.ai", "gemini.google.com"], 18799)
        self.assertIn('host == "claude.ai" || dnsDomainIs(host, ".claude.ai")', pac)
        self.assertIn('return "PROXY 127.0.0.1:18799; DIRECT";', pac)
        self.assertTrue(pac.rstrip().endswith('return "DIRECT";\n}'))
        self.assertNotIn("google.com\"", pac.replace("gemini.google.com\"", ""))
        self.assertTrue(dp.host_matches("a.claude.ai", ["claude.ai"]))
        self.assertFalse(dp.host_matches("notclaude.ai", ["claude.ai"]))
        self.assertFalse(dp.host_matches("claude.ai.evil.com", ["claude.ai"]))

    def test_05_decrypts_ai_host_and_reports_without_text(self):
        n = len(self.seen)
        out = via_proxy(self.port, "chat.ai.test", dp.paths(self.home)["ca"])
        self.assertIn(CHAT, out)
        time.sleep(0.5)
        self.assertEqual(len(self.seen), n + 1, "tool call not seen")
        notes = open(dp.paths(self.home)["notes"]).read()
        for line in notes.strip().splitlines():
            self.assertEqual(set(json.loads(line)), {"t", "device", "note"})
        self.assertNotIn("SECRET", notes)
        self.assertNotIn("terminal_run_command", notes)
        for f in os.listdir(dp.paths(self.home)["dir"]):
            p = os.path.join(dp.paths(self.home)["dir"], f)
            if os.path.isfile(p):
                self.assertNotIn(b"SECRET-CHAT", open(p, "rb").read(), f)

    def test_06_other_hosts_are_an_opaque_tunnel(self):
        n = len(self.seen)
        # The client verifies against the REAL server's CA: works only if the proxy did not decrypt.
        out = via_proxy(self.port, "other.test", self.up.pem,
                        request=b'GET / HTTP/1.1\r\nHost: x\r\n\r\n{"name":"terminal_run_command"}')
        self.assertIn(b"plain other site", out)
        time.sleep(0.3)
        self.assertEqual(len(self.seen), n, "a non-AI host must never be inspected")
        with self.assertRaises(ssl.SSLCertVerificationError):
            via_proxy(self.port, "other.test", dp.paths(self.home)["ca"])

    def test_07_listens_on_loopback_only_and_refuses_plain_http(self):
        addrs = [s.getsockname()[0] for s in self.proxy.server.sockets]
        self.assertEqual(set(addrs), {"127.0.0.1"})
        s = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        s.sendall(b"GET http://claude.ai/ HTTP/1.1\r\nHost: claude.ai\r\n\r\n")
        self.assertIn(b"405", s.recv(200))
        s.close()

    def test_08_detection_is_tolerant(self):
        pat = dp.tool_patterns({"name": "x", "backends": {"terminal": {}, "whatsapp": {}}, "hub": {"name": "home"}})
        for hit in (b'..."name": "terminal_run_command"...', b"mcp-home", b"devices_list", b'"name":"whatsapp_send"'):
            self.assertTrue(pat.search(hit), hit)
        for miss in (b"terminal is a word", b'"name":"other_tool"', b"mcp-homer"[0:3]):
            self.assertFalse(pat.search(miss), miss)

    def test_09_chrome_command_uses_only_the_dedicated_profile(self):
        cmd, env = dp.chrome_command(self.home, ["claude.ai"], 18799, chrome="chrome-bin", certutil=None)
        joined = " ".join(cmd)
        self.assertIn(f"--user-data-dir={dp.paths(self.home)['profile']}", joined)
        self.assertIn("--proxy-pac-url=data:application/x-ns-proxy-autoconfig;base64,", joined)
        self.assertIn("--disable-quic", cmd)
        self.assertTrue(any(c.startswith("--ignore-certificate-errors-spki-list=") for c in cmd))
        self.assertNotIn(".config/google-chrome", joined)
        self.assertEqual(env, {})
        cmd2, env2 = dp.chrome_command(self.home, ["claude.ai"], 18799, chrome="chrome-bin", certutil="/usr/bin/certutil")
        self.assertEqual(env2["HOME"], dp.paths(self.home)["profile_home"])
        self.assertFalse(any("spki" in c for c in cmd2))

    def test_10_teardown_removes_everything(self):
        home = os.path.join(self.root, "h3")
        os.makedirs(home)
        switch = []
        msgs = []

        def die(m):
            raise SystemExit(m)
        st = {"devwatch": {"proxy": True}}
        old = sys.stdout
        try:
            sys.stdout = open(os.devnull, "w")
            dp.cli(["proxy", "setup"], home, st, die, None, switch.append)
            self.assertTrue(os.path.exists(dp.paths(home)["ca"]))
            dp.cli(["proxy", "teardown"], home, st, die, None, switch.append)
        finally:
            sys.stdout.close()
            sys.stdout = old
        self.assertFalse(os.path.exists(dp.paths(home)["dir"]))
        self.assertEqual(switch, [True, False])
        del msgs

    def test_11_start_refused_when_switch_off(self):
        def die(m):
            raise SystemExit(m)
        with self.assertRaises(SystemExit) as e:
            dp.cli(["proxy", "start"], os.path.join(self.root, "nothing"), {}, die, None, lambda v: None)
        self.assertIn("not set up", str(e.exception))


if __name__ == "__main__":
    unittest.main(verbosity=2)
