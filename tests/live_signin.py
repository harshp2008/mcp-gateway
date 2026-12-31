"""Signing a Google-style client in and keeping it signed in, end to end, against the REAL mcpproxyd binary.

A hub with the website on runs on a spare port in a throwaway home. The test adds the headers `tailscale serve`
would add (identity for the owner's tailnet device, the Funnel marker for the public internet). It registers
like Gemini's connector does (DCR, a googleusercontent.com callback). Never touches the live gateway (8765),
its files, or Tailscale.

  python3 -I tests/live_signin.py [path/to/mcpproxyd]
"""
import atexit, base64, hashlib, json, os, secrets, shutil, signal, subprocess, sys, tempfile, threading, time
import urllib.error, urllib.parse, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BIN = sys.argv[1] if len(sys.argv) > 1 else os.path.join(REPO, ".work", "mcpproxyd")
PORT = 18776
URL = f"http://127.0.0.1:{PORT}"
ISSUER = "https://signin-sandbox.example-tailnet.ts.net"
ORIGIN = ISSUER + ":8766"
REDIRECT = "https://oauth-redirect.googleusercontent.com/r/user_bound_sandbox"
OWNER = {"Tailscale-User-Login": "owner@example.com"}
FUNNEL = {"Tailscale-Funnel-Request": "?1"}
S = tempfile.mkdtemp(prefix="mcpgw-signin-")
procs, results = [], []


def cleanup():
    for p in procs:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass
    shutil.rmtree(S, ignore_errors=True)


atexit.register(cleanup)


def check(name, ok, detail=""):
    results.append(bool(ok))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"   [{str(detail)[:300]}]"), flush=True)


os.makedirs(f"{S}/bin")
shutil.copy(BIN, f"{S}/bin/mcpproxyd")
shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), f"{S}/bin/mcp-gateway")
shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), f"{S}/mcpgw_commands")   # the CLI's modules (PR 42)
json.dump({"name": "signin-sandbox", "role": "hub", "public_url": ISSUER, "tailnet_url": ORIGIN,
           "clients": [], "backends": {}}, open(f"{S}/settings.json", "w"))
ENV = dict(os.environ, MCPGW_HOME=S, MCPGW_PORT=str(PORT), MCPGW_NO_NOTIFY="1")
CLI = [sys.executable, "-I", f"{S}/bin/mcp-gateway"]
r = subprocess.run(CLI + ["render"], env=ENV, capture_output=True, text=True)
cfg = open(f"{S}/config.yaml").read()
check("render: the website and the sign-in are on", r.returncode == 0 and "\nweb:\n" in cfg and "auth_server:" in cfg,
      r.stderr + cfg[-600:])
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

popups = []
polled = threading.Event()      # set after each poll the running gateway answered


def owner():          # answers every popup with Approve, like the owner clicking it
    done = set()
    while True:
        try:
            req = urllib.request.Request(URL + "/approvals/", headers={"Authorization": "Bearer " + APPROVAL})
            waiting = json.loads(urllib.request.urlopen(req, timeout=5).read() or b"[]")
            polled.set()
            for it in waiting:
                if it["id"] in done:
                    continue
                done.add(it["id"])
                popups.append(it)
                urllib.request.urlopen(urllib.request.Request(f"{URL}/approvals/{it['id']}/approve", method="POST",
                                       headers={"Authorization": "Bearer " + APPROVAL}), timeout=5)
        except Exception:
            pass
        time.sleep(0.3)


threading.Thread(target=owner, daemon=True).start()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


opener = urllib.request.build_opener(NoRedirect)


def http(path, headers=None, form=None, js=None):
    data = None
    headers = dict(headers or {})
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
    if js is not None:
        data, headers["Content-Type"] = json.dumps(js).encode(), "application/json"
    try:
        r = opener.open(urllib.request.Request(URL + path, data=data, headers=headers), timeout=30)
        return r.status, r.headers, r.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.headers, e.read().decode(errors="replace")


def authorize_path(client_id, redirect=REDIRECT):
    v = secrets.token_urlsafe(48)
    ch = base64.urlsafe_b64encode(hashlib.sha256(v.encode()).digest()).rstrip(b"=").decode()
    return v, "/authorize?" + urllib.parse.urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect,
        "state": secrets.token_hex(8), "code_challenge": ch, "code_challenge_method": "S256"})


def code_of(headers):
    return urllib.parse.parse_qs(urllib.parse.urlparse(headers.get("Location") or "").query).get("code", [""])[0]


def token(**form):
    st, _, body = http("/token", form=form)
    try:
        return st, json.loads(body)
    except ValueError:
        return st, {"raw": body}


st, _, body = http("/register", js={"client_name": "Google", "redirect_uris": [REDIRECT],
                                    "token_endpoint_auth_method": "none"})
CID = json.loads(body).get("client_id", "")
check("register like Gemini (DCR, googleusercontent callback)", st == 201 and CID, (st, body))

# ---- the window is closed (the default)
_, path = authorize_path(CID)
st, _, page = http(path)
check("public request, no identity: the waiting page, no popup",
      st == 403 and 'http-equiv="refresh"' in page and not popups, (st, page[:200]))
check("the waiting page links the hub's Connect page", f'href="{ORIGIN}/hub/connect"' in page, page)
st, _, _ = http(path, headers=dict(FUNNEL, **OWNER))
time.sleep(1)
check("Funnel request is refused even with a forged identity", st == 403 and not popups, (st, popups))

# ---- the owner's own tailnet device: first try
verifier, p = authorize_path(CID)
st, h, body = http(p, headers=OWNER)
code = code_of(h)
check("owner's tailnet device: first try reaches the popup and gets a code", st == 302 and code and len(popups) == 1,
      (st, body[:200], popups))
st, tok = token(grant_type="authorization_code", code=code, client_id=CID, redirect_uri=REDIRECT,
                code_verifier=verifier)
RT = tok.get("refresh_token", "")
check("token exchange", st == 200 and RT, (st, tok))
_, p2 = authorize_path(CID, redirect=REDIRECT)
st, _, _ = http("/authorize?" + urllib.parse.urlencode({"client_id": CID, "redirect_uri": "https://evil.example/cb"}),
                headers=OWNER)
check("owner's device with an unknown callback still needs a window", st == 403 and len(popups) == 1, (st, popups))

# ---- keeping it signed in
st1, a = token(grant_type="refresh_token", refresh_token=RT, client_id=CID)
st2, b = token(grant_type="refresh_token", refresh_token=RT, client_id=CID)
check("the same refresh token twice (lost or repeated answer): both work",
      st1 == 200 and st2 == 200 and a.get("refresh_token") != b.get("refresh_token"), (st1, a, st2, b))
st3, c = token(grant_type="refresh_token", refresh_token=b.get("refresh_token", ""), client_id=CID)
check("the next renewal works", st3 == 200, (st3, c))
st4, d = token(grant_type="refresh_token", refresh_token=RT, client_id=CID)
st5, e = token(grant_type="refresh_token", refresh_token=a.get("refresh_token", ""), client_id=CID)
check("after that, the old token and the unused twin are dead",
      st4 == 400 and d.get("error") == "invalid_grant" and st5 == 400, (st4, d, st5, e))

# ---- a restart keeps it
os.killpg(gw.pid, signal.SIGKILL)
gw.wait()
gw = subprocess.Popen([f"{S}/bin/mcpproxyd", "-config", f"{S}/config.yaml", "-env-file", f"{S}/gateway.env"],
                      env=ENV, stdout=log, stderr=log, start_new_session=True)
procs.append(gw)
for _ in range(100):
    try:
        if urllib.request.urlopen(URL + "/healthz", timeout=1).status == 200:
            break
    except Exception:
        time.sleep(0.1)
st6, f = token(grant_type="refresh_token", refresh_token=c.get("refresh_token", ""), client_id=CID)
check("renewal after a gateway restart", st6 == 200, (st6, f))
# A new sign-in is refused until the popup service has polled this gateway once: wait for that, not for luck.
polled.clear()
polled.wait(10)

# ---- the waiting page carries its sign-in on once a window opens
verifier, path = authorize_path(CID)
st, _, _ = http(path)
n = len(popups)
r = subprocess.run(CLI + ["connect", "open", "--local"], env=ENV, capture_output=True, text=True)
st2, h, _ = http(path)
check("the same request succeeds after `connect open`",
      st == 403 and r.returncode == 0 and st2 == 302 and code_of(h) and len(popups) == n + 1, (st, st2, r.stderr))

logs = open(f"{S}/gw.log").read()
check("the log says why a renewal was refused", "refresh token refused" in logs and "refresh token exchanged" in logs)
secrets_seen = [t for t in [RT, a.get("refresh_token"), b.get("refresh_token"), c.get("refresh_token"),
                            f.get("refresh_token")] if t]
check("no refresh token in the log", not [t for t in secrets_seen if t in logs])

print(f"\n{sum(results)}/{len(results)} PASS")
sys.exit(0 if all(results) else 1)
