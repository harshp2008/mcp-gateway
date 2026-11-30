#!/usr/bin/env python3
"""Local approval popup for mcpproxy: polls /approvals/, asks via zenity, approves/rejects."""
import datetime, json, os, subprocess, sys, threading, time, urllib.request

HOME_DIR = os.environ.get("MCPGW_HOME", os.path.expanduser("~/.mcp-gateway"))
BASE = os.environ.get("MCPGW_URL", "http://127.0.0.1:8765")
seen = set()


def token():
    """From the service environment, else straight from gateway.env (first boot: the file may be
    written after systemd read it)."""
    t = os.environ.get("MCPPROXY_APPROVAL_TOKEN")
    if t:
        return t
    try:
        for line in open(HOME_DIR + "/gateway.env"):
            if line.startswith("MCPPROXY_APPROVAL_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


def can_show_popups():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


def api(method, path):
    req = urllib.request.Request(BASE + path, method=method,
                                 headers={"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
        return json.loads(body) if body else None


def heartbeat():
    """The gateway refuses gated requests at once ("approval service not running") when nobody polls.
    The main loop blocks while a popup is open, so poll from here too. No display = no heartbeat:
    better a clear refusal than popups nobody can see."""
    while True:
        if can_show_popups() and token():
            try:
                api("GET", "/approvals/")
            except Exception:
                pass
        time.sleep(5)


def write_atomic(path, data):
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def trust_subject(subject):
    path = HOME_DIR + "/trusted.json"
    try:
        d = json.load(open(path))
        if not isinstance(d, dict):
            raise ValueError("not an object")
    except FileNotFoundError:
        d = {}
    except ValueError:
        # torn by a power cut: keep it aside, start a fresh list (fail closed: nobody else is trusted)
        q = f"{path}.corrupt-{datetime.datetime.now().strftime('%Y%m%dT%H%M%S')}"
        os.replace(path, q)
        print("trust list was corrupt; moved to", q, file=sys.stderr, flush=True)
        d = {}
    d[subject] = {"trusted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
    write_atomic(path, json.dumps(d, indent=2))

def ask_session(item):
    """returns 'trust' | 'once' | 'deny'"""
    client = (item.get("rule") or "").partition("|")[2] or "unknown client"
    subject = str(item.get("user"))
    can_trust = subject.startswith("client:")
    text = (f"Allow this client to use the MCP gateway?\n\n"
            f"Credential: {subject}\nClient says it is: {client}\n"
            f"Session: {str(item.get('session'))[:8]}\n\n"
            + ("'Trust this client' lets this credential in without asking again until you revoke it "
               "(mcp-gateway trust revoke). Dangerous terminal commands are blocked by dcg."
               if can_trust else "This shared token cannot be trusted permanently; allowing for 1 hour."))
    cmd = ["zenity", "--question", "--title=MCP gateway: client access", "--width=500",
           "--cancel-label=Deny", "--timeout=280", "--no-markup", f"--text={text}"]
    if can_trust:
        cmd += ["--ok-label=Trust this client", "--extra-button=Allow 1 hour"]
    else:
        cmd += ["--ok-label=Allow 1 hour"]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        return "trust" if can_trust else "once"
    if "Allow 1 hour" in r.stdout:
        return "once"
    return "deny"

def ask_oauth(item):
    a = item.get("args") or {}
    if a.get("client_id_host"):
        who = (f"App name (from its published identity at {a.get('client_id_host')}): {a.get('client_name') or '(none)'}\n"
               f"Identity document: {a.get('client_id')}\n")
    else:
        who = (f"App name (self-declared, can be fake): {a.get('client_name') or '(none)'}\n"
               f"Client id: {str(a.get('client_id'))[:10]}...\n")
    if a.get("client_id_host"):
        scope = ("Approving trusts only THIS sign-in (this one account's connection) until you revoke it "
                 f"(mcp-gateway trust revoke {item.get('user')}). Any other account of the same app asks again.")
    else:
        scope = "Approving trusts this client until you revoke it (mcp-gateway trust revoke)."
    text = ("A NEW app wants OAuth access to your MCP gateway (full access: terminal, figma...).\n\n"
            + who + f"Redirects to: {a.get('redirect_host')}\n\n"
            "Only approve if YOU just started connecting this app (e.g. Gemini). "
            + scope + " Dangerous terminal commands are blocked by dcg.")
    r = subprocess.run(["zenity", "--question", "--title=MCP gateway: NEW OAuth client", "--width=520",
                        "--ok-label=Approve & trust", "--cancel-label=Deny", "--timeout=280",
                        "--no-markup", f"--text={text}"], capture_output=True)
    return "trust" if r.returncode == 0 else "deny"

def ask(item):
    if item.get("tool") == "oauth-consent":
        return ask_oauth(item)
    if str(item.get("rule", "")).startswith("session-gate"):
        return ask_session(item)   # 'trust' | 'once' | 'deny'
    args = json.dumps(item.get("args"), indent=2, ensure_ascii=False)
    if len(args) > 1500:
        args = args[:1500] + "\n…(truncated)"
    text = f"Tool: {item.get('tool')}\nCaller: {item.get('user')}\n\nArguments:\n{args}"
    r = subprocess.run(
        ["zenity", "--question", "--title=MCP gateway approval", "--width=520",
         "--ok-label=Approve", "--cancel-label=Deny", "--timeout=280",
         "--no-markup", f"--text={text}"],
        capture_output=True)
    return r.returncode == 0   # 0 = Approve; 1 = Deny; 5 = timeout (-> deny)

threading.Thread(target=heartbeat, daemon=True).start()
while True:
    if not can_show_popups() or not token():
        # no desktop session (or no token yet): wait; the gateway refuses gated requests clearly meanwhile
        time.sleep(3)
        continue
    try:
        for item in api("GET", "/approvals/") or []:
            iid = item["id"]
            if iid in seen:
                continue
            seen.add(iid)
            res = ask(item)
            if res == "trust":
                trust_subject(str(item.get("user")))
            ok = res in (True, "trust", "once")
            api("POST", f"/approvals/{iid}/{'approve' if ok else 'reject'}")
            print(time.strftime("%F %T"), iid, item.get("tool") or item.get("rule"), res if isinstance(res, str) else ("APPROVED" if ok else "DENIED"), flush=True)
    except Exception as e:
        print("err:", e, file=sys.stderr, flush=True)
    time.sleep(1)
