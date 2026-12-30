"""CIMD (OAuth Client ID Metadata Documents) and DCR, end to end, against the REAL mcpproxyd binary.

The gateway runs on an alternate port in a throwaway home. A local HTTPS server on 127.0.0.1 stands in for
claude.ai as the host of the client identity document; the test allowlists "localhost" and trusts the stand-in's
certificate ONLY through settings/env in the throwaway home (MCPGW_CIMD_TEST_ALLOW_LOOPBACK, MCPGW_CIMD_TEST_CA).
Shipped defaults are untouched. Never touches the live gateway (8765), its files, or Tailscale.

  python3 -I tests/live_cimd.py [path/to/mcpproxyd]
"""
import atexit, base64, hashlib, http.server, json, os, secrets, shutil, signal, ssl, subprocess, sys, threading
import time, urllib.error, urllib.parse, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, "tests"))
from mcpclient import Client  # noqa: E402

BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
PORT, TLS_PORT = 18775, 18443
URL = f"http://127.0.0.1:{PORT}"
ISSUER = "https://gw.example"
DOC_HOST = f"https://localhost:{TLS_PORT}"
CIMD_ID = DOC_HOST + "/oauth/claude-standin.json"
REDIRECT = "https://claude.ai/api/mcp/auth_callback"
S = subprocess.check_output(["mktemp", "-d", "/tmp/w11c-sandbox.XXXXXX"], text=True).strip()
procs = []


def cleanup():
    for p in procs:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    if subprocess.run(["findmnt", S], capture_output=True).returncode != 0:   # never rm a mount point
        shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)
results = []


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:300]}]"), flush=True)


# ------------------------------------------------------------------ CIMD host stand-in (HTTPS on loopback)
subprocess.run(["openssl", "req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                "-keyout", f"{S}/tls.key", "-out", f"{S}/tls.pem", "-days", "1", "-subj", "/CN=localhost",
                "-addext", "subjectAltName=DNS:localhost"], check=True, capture_output=True)


def doc(client_id, **extra):
    d = {"client_id": client_id, "client_name": "Claude (local stand-in)", "redirect_uris": [REDIRECT],
         "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
         "token_endpoint_auth_method": "none"}
    d.update(extra)
    return json.dumps(d).encode()


DOCS = {
    "/oauth/claude-standin.json": doc(CIMD_ID),
    "/oauth/big.json": doc(DOC_HOST + "/oauth/big.json", padding="x" * (70 * 1024)),
    "/oauth/mismatch.json": doc(DOC_HOST + "/oauth/someone-else.json"),
}
fetches = []


class DocHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        fetches.append(self.path)
        if self.path == "/oauth/redirect.json":
            self.send_response(302)
            self.send_header("Location", CIMD_ID)
            self.end_headers()
            return
        body = DOCS.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", TLS_PORT), DocHandler)
ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
ctx.load_cert_chain(f"{S}/tls.pem", f"{S}/tls.key")
srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()

# ------------------------------------------------------------------ gateway in a throwaway home
os.makedirs(f"{S}/bin")
shutil.copy(BIN, f"{S}/bin/mcpproxyd")
shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), f"{S}/bin/mcp-gateway")
shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), f"{S}/mcpgw_commands")
LIVE = os.path.expanduser("~/.mcp-gateway")
live = json.load(open(os.path.join(LIVE, "settings.json")))["backends"]          # read only: reuse its terminal backend
json.dump({"name": "cimd-sandbox", "public_url": ISSUER, "clients": [],
           "backends": {k: v for k, v in live.items() if k == "terminal"} or live,
           "cimd_hosts": ["localhost", "10.255.255.1"]}, open(f"{S}/settings.json", "w"))
ENV = dict(os.environ, MCPGW_HOME=S, MCPGW_PORT=str(PORT), MCPGW_NO_NOTIFY="1",
           MCPGW_CIMD_TEST_ALLOW_LOOPBACK="1", MCPGW_CIMD_TEST_CA=f"{S}/tls.pem")
CLI = [sys.executable, "-I", f"{S}/bin/mcp-gateway"]
r = subprocess.run(CLI + ["render"], env=ENV, capture_output=True, text=True)
cfg = open(f"{S}/config.yaml").read()
check("render writes cimd_hosts from settings.json", r.returncode == 0 and "cimd_hosts:" in cfg and "- localhost" in cfg,
      r.stderr)
APPROVAL = next(l.split("=", 1)[1].strip().strip('"') for l in open(f"{S}/gateway.env")
                if l.startswith("MCPPROXY_APPROVAL_TOKEN="))
log = open(f"{S}/gw.log", "a")
gw = subprocess.Popen([f"{S}/bin/mcpproxyd", "-config", f"{S}/config.yaml", "-env-file", f"{S}/gateway.env"],
                      env=ENV, stdout=log, stderr=log, start_new_session=True)
procs.append(gw)
for _ in range(100):
    try:
        if urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200:
            break
    except Exception:
        time.sleep(0.1)
else:
    raise SystemExit("gateway did not start; log tail:\n" + open(f"{S}/gw.log").read()[-2000:])

# ------------------------------------------------------------------ fake owner: answers popups like the approver does
seen = []          # every held item (consent + session gate), as the approver would see it
policy = {"consent": "approve", "session": "approve"}


def trust_subject(subject):   # what the real approver does on "Approve & trust"
    p = f"{S}/trusted.json"
    d = json.load(open(p)) if os.path.exists(p) else {}
    d[subject] = {"trusted_at": "2026-11-30T00:00:00+00:00"}
    json.dump(d, open(p, "w"))


def owner():
    done = set()
    while True:
        try:
            req = urllib.request.Request(URL + "/approvals/", headers={"Authorization": "Bearer " + APPROVAL})
            for it in json.loads(urllib.request.urlopen(req, timeout=5).read() or b"[]"):
                if it["id"] in done:
                    continue
                done.add(it["id"])
                seen.append(it)
                kind = "consent" if it.get("tool") == "oauth-consent" else "session"
                dec = policy[kind]
                if dec == "trust":
                    trust_subject(str(it.get("user")))
                urllib.request.urlopen(urllib.request.Request(
                    f"{URL}/approvals/{it['id']}/{'reject' if dec == 'reject' else 'approve'}", method="POST",
                    headers={"Authorization": "Bearer " + APPROVAL}), timeout=5)
        except Exception:
            pass
        time.sleep(0.3)


threading.Thread(target=owner, daemon=True).start()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


def get(path, **q):
    try:
        r = opener.open(URL + path + ("?" + urllib.parse.urlencode(q) if q else ""), timeout=30)
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode(errors="replace")


def post(path, form=None, js=None):
    data = json.dumps(js).encode() if js is not None else urllib.parse.urlencode(form).encode()
    ct = "application/json" if js is not None else "application/x-www-form-urlencoded"
    try:
        r = urllib.request.urlopen(urllib.request.Request(URL + path, data=data, headers={"Content-Type": ct}),
                                   timeout=30)
        return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, body


def pkce():
    v = secrets.token_urlsafe(48)
    return v, base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()


def authorize(client_id, redirect=REDIRECT):
    v, ch = pkce()
    st = secrets.token_hex(8)
    code, h, body = get("/authorize", response_type="code", client_id=client_id, redirect_uri=redirect, state=st,
                        code_challenge=ch, code_challenge_method="S256", resource=ISSUER + "/mcp")
    loc = urllib.parse.urlparse(h.get("Location") or "") if h else None
    qs = urllib.parse.parse_qs(loc.query) if loc else {}
    return {"status": code, "body": body, "loc": loc, "q": qs, "verifier": v, "state": st}


def exchange(client_id, a, redirect=REDIRECT):
    return post("/token", {"grant_type": "authorization_code", "code": a["q"]["code"][0], "redirect_uri": redirect,
                           "client_id": client_id, "code_verifier": a["verifier"]})


def sub_of(tok):
    p = tok.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))["sub"]


def mcp_ok(tok):
    c = Client(URL, tok, timeout=20)
    code, _ = c.initialize("claude-standin")
    if code != 200:
        return False, code
    code, tools = c.tools()
    if code != 200 or "gateway_status" not in (tools or []):
        return False, (code, tools)
    code, r = c.call("gateway_status")
    return code == 200 and isinstance(r, dict) and not r.get("isError"), (code, r if not isinstance(r, dict) else r.get("text", "")[:120])


# ------------------------------------------------------------------ 1: discovery
code, _, body = get("/.well-known/oauth-authorization-server")
meta = json.loads(body) if code == 200 else {}
check("metadata advertises client_id_metadata_document_supported", meta.get("client_id_metadata_document_supported") is True, meta)
check("metadata still advertises the DCR registration_endpoint", meta.get("registration_endpoint") == ISSUER + "/register", meta)

# ------------------------------------------------------------------ 1b: the connect window (0.1.5, audit D5)
# Closed (the default after start): /authorize answers the closed page, no popup is held, no document fetched.
n_fetch, n_seen = len(fetches), len(seen)
a = authorize(CIMD_ID)
time.sleep(1)      # the fake owner polls every 0.3 s: give a stray popup time to show up
check("closed connect window: /authorize -> 403 page, no redirect",
      a["status"] == 403 and "Waiting for you to allow new apps" in a["body"] and not (a["loc"] and a["loc"].netloc),
      (a["status"], a["body"][:200]))
check("closed connect window: no popup, no identity document fetched",
      len(seen) == n_seen and len(fetches) == n_fetch, (seen[n_seen:], fetches[n_fetch:]))
r = subprocess.run(CLI + ["connect", "status", "--local", "--json"], env=ENV, capture_output=True, text=True)
st = json.loads(r.stdout or "{}")
check("connect status: enabled, closed, 1 refused",
      st.get("enabled") is True and st.get("open") is False and st.get("refused_while_closed") == 1, (r.stdout, r.stderr))
r = subprocess.run(CLI + ["connect", "open", "--local", "--minutes", "30"], env=ENV, capture_output=True, text=True)
check("connect open --minutes 30 (the CLI, through the approvals API)", r.returncode == 0 and "OPEN" in r.stdout,
      (r.stdout, r.stderr))

# ------------------------------------------------------------------ 2: CIMD happy path
n_seen = len(seen)
a = authorize(CIMD_ID)
check("CIMD /authorize -> 302 to the document's redirect_uri with a code",
      a["status"] == 302 and a["loc"] and f"{a['loc'].scheme}://{a['loc'].netloc}{a['loc'].path}" == REDIRECT
      and "code" in a["q"], (a["status"], a["body"][:200]))
check("authorization response carries state and iss (RFC 9207)",
      a["q"].get("state") == [a["state"]] and a["q"].get("iss") == [ISSUER], a["q"].keys())
consent = [i for i in seen[n_seen:] if i.get("tool") == "oauth-consent"]
check("the owner consent popup was asked once, naming the publishing host",
      len(consent) == 1 and (consent[0].get("args") or {}).get("client_id_host") == "localhost", consent)
check("the stand-in host was fetched for the document", "/oauth/claude-standin.json" in fetches, fetches)
code, tok = exchange(CIMD_ID, a)
check("token exchange (PKCE, no secret) -> access + refresh token",
      code == 200 and tok.get("access_token") and tok.get("refresh_token"), (code, str(tok)[:200]))
AT, RT = tok.get("access_token", ""), tok.get("refresh_token", "")
SUB1 = sub_of(AT) if AT else ""
ok, d = mcp_ok(AT)
check("MCP with the CIMD token: initialize, tools/list, gateway_status call", ok, d)
code, tok2 = post("/token", {"grant_type": "refresh_token", "refresh_token": RT, "client_id": CIMD_ID})
check("refresh_token grant -> new access token (rotated refresh)",
      code == 200 and tok2.get("access_token") and tok2.get("refresh_token") not in (None, RT), (code, str(tok2)[:200]))
AT2 = tok2.get("access_token", "")
ok, d = mcp_ok(AT2)
check("MCP with the refreshed token works", ok, d)
check("refresh keeps the same identity (subject)", AT2 and sub_of(AT2) == SUB1, (SUB1, AT2 and sub_of(AT2)))
code, _ = post("/token", {"grant_type": "refresh_token", "refresh_token": tok2.get("refresh_token", ""),
                          "client_id": CIMD_ID})
code2, _ = post("/token", {"grant_type": "refresh_token", "refresh_token": RT, "client_id": CIMD_ID})
check("old refresh token refused once its successor was used", code == 200 and code2 == 400, (code, code2))

# ------------------------------------------------------------------ 3: CIMD refusals (no consent popup for any)
n_seen = len(seen)
a = authorize(CIMD_ID, redirect="https://evil.example/cb")
check("wrong redirect_uri -> 400 at the gateway, never redirected",
      a["status"] == 400 and not (a["loc"] and a["loc"].netloc), (a["status"], a["body"][:200]))
a = authorize("https://not-allowlisted.example/oauth/client.json")
check("non-allowlisted host -> 400 naming the allowlist", a["status"] == 400 and "allowlist" in a["body"],
      (a["status"], a["body"][:200]))
a = authorize("https://10.255.255.1/oauth/client.json")
check("allowlisted host on a private address -> refused at dial time",
      a["status"] == 400 and "non-public address" in a["body"], (a["status"], a["body"][:200]))
a = authorize(DOC_HOST + "/oauth/big.json")
check("oversized document (>64 KiB) -> refused", a["status"] == 400 and ("large" in a["body"] or "64" in a["body"]),
      (a["status"], a["body"][:200]))
a = authorize(DOC_HOST + "/oauth/mismatch.json")
check("document whose client_id differs from its URL -> refused", a["status"] == 400, (a["status"], a["body"][:200]))
a = authorize(DOC_HOST + "/oauth/redirect.json")
check("document behind a redirect -> refused (redirects not followed)", a["status"] == 400, (a["status"], a["body"][:200]))
check("no consent popup for any refused request",
      not [i for i in seen[n_seen:] if i.get("tool") == "oauth-consent"], seen[n_seen:])

# ------------------------------------------------------------------ 4: trust is per authorization, never the shared client id
# Two different Claude.ai accounts present the same CIMD client_id. The owner "Approve & trust"s the first one.
time.sleep(1)
policy.update(consent="trust", session="reject")
a1 = authorize(CIMD_ID)
code, t1 = exchange(CIMD_ID, a1) if a1["status"] == 302 else (a1["status"], {})
policy.update(consent="approve")
a2 = authorize(CIMD_ID)
code2, t2 = exchange(CIMD_ID, a2) if a2["status"] == 302 else (a2["status"], {})
s1 = sub_of(t1["access_token"]) if t1.get("access_token") else ""
s2 = sub_of(t2["access_token"]) if t2.get("access_token") else ""
check("each CIMD authorization gets its own subject (not the shared client id)",
      s1 and s2 and s1 != s2 and s1 != "oauth:" + CIMD_ID, (s1, s2))
trusted = list(json.load(open(f"{S}/trusted.json")).keys()) if os.path.exists(f"{S}/trusted.json") else []
check("'Approve & trust' stores a per-authorization key, never the bare CIMD client id",
      trusted and "oauth:" + CIMD_ID not in trusted and all(k.startswith("oauth:" + CIMD_ID + "#") for k in trusted),
      trusted)
ok1, d1 = mcp_ok(t1.get("access_token", "x"))
check("the trusted authorization skips the session popup", ok1, d1)
ok2, d2 = mcp_ok(t2.get("access_token", "x"))
check("a second account with the same CIMD client id is NOT trusted (session popup, denied here)", not ok2, d2)
trust_subject("oauth:" + CIMD_ID)      # a hand-made blanket entry must not match anything
ok2b, d2b = mcp_ok(t2.get("access_token", "x"))
check("a bare CIMD client id in trusted.json trusts nobody", not ok2b, d2b)
r = subprocess.run(CLI + ["trust", "add", "oauth:" + CIMD_ID], env=ENV, capture_output=True, text=True)
check("`mcp-gateway trust add oauth:<CIMD url>` is refused with an explanation",
      r.returncode != 0 and "per" in (r.stderr + r.stdout), (r.returncode, r.stderr[-200:]))
r = subprocess.run(CLI + ["doctor", "--no-probe", "--json"], env=ENV, capture_output=True, text=True, timeout=120)
try:
    warned = [c for c in json.loads(r.stdout)["checks"] if c["status"] == "warn" and "shared identity" in c["check"]]
except ValueError:
    warned = []
check("doctor warns about the bare CIMD entry and names the revoke command",
      warned and "trust revoke oauth:" + CIMD_ID in warned[0]["fix"], r.stdout[-300:])
policy.update(session="approve")

# ------------------------------------------------------------------ connect screen: one paste value per section
r = subprocess.run(CLI + ["connect"], env=ENV, capture_output=True, text=True)
sections, cur = {}, None
for line in r.stdout.splitlines():
    if line.startswith(" ") and not line.startswith("  ") and line.strip():
        cur = line.strip()
        sections[cur] = []
    elif cur:
        sections[cur].append(line)
bad = {k: n for k, v in sections.items() if (n := sum(("http://" in l or "https://" in l) for l in v)) > 1}
check("connect: no section shows more than one URL", sections and not bad, bad or r.stdout[-300:])
check("connect: never a :10000 URL", ":10000" not in r.stdout, r.stdout[-200:])

# ------------------------------------------------------------------ 5: DCR unchanged, same run
code, reg = post("/register", js={"client_name": "dcr-test", "redirect_uris": [REDIRECT],
                                  "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"],
                                  "token_endpoint_auth_method": "none"})
DCR_ID = reg.get("client_id", "") if isinstance(reg, dict) else ""
check("DCR /register -> client_id (not a URL)", code == 201 and DCR_ID and not DCR_ID.startswith("https://"), (code, reg))
time.sleep(1)
a = authorize(DCR_ID)
check("DCR /authorize -> 302 with code", a["status"] == 302 and "code" in a["q"], (a["status"], a["body"][:200]))
code, tok = exchange(DCR_ID, a) if a["status"] == 302 else (0, {})
check("DCR token exchange", code == 200 and tok.get("access_token"), (code, str(tok)[:200]))
check("DCR subject unchanged: oauth:<client_id>", tok.get("access_token") and sub_of(tok["access_token"]) == "oauth:" + DCR_ID,
      tok.get("access_token") and sub_of(tok["access_token"]))
ok, d = mcp_ok(tok.get("access_token", "x"))
check("MCP with the DCR token works", ok, d)
a = authorize(DCR_ID, redirect="https://claude.ai/other")
check("DCR redirect_uri still exact-match", a["status"] == 400, (a["status"], a["body"][:200]))

log.flush()
leak = [t for t in (AT, RT, AT2) if t and t in open(f"{S}/gw.log").read()]
check("no token appears in the gateway log", not leak, len(leak))
print(f"\n{'ALL PASSED' if all(results) else 'FAILED'} ({sum(results)}/{len(results)})")
sys.exit(0 if all(results) else 1)
