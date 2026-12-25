"""Two throwaway sudo brokers for the screenshot demo (fake sudo, temporary homes, loopback only).

usage: python3 -I brokers.py SANDBOX REPO CMD [ARGS]
  start                 start both brokers (main-laptop :18771, old-laptop :18772), pair one phone each
  stop                  stop both
  tokens                print name url token per line
  reset                 stop, wipe the homes, start, pair (fresh state)
  scenario NAME         put the brokers into a named state (see SCENARIOS)
  request NAME [chat]   leave one pending request on NAME (main|old) in the background
"""
import json, os, signal, subprocess, sys, time, urllib.request

S, REPO, CMD = sys.argv[1], sys.argv[2], sys.argv[3]
ARGS = sys.argv[4:]
BROKER = os.path.join(REPO, "gateway", "sudo_broker.py")
B = {"main": ("main-laptop", 18771), "old": ("old-laptop", 18772)}
CHAT = "c12c3e" + "0" * 26          # a 32-hex chat tag, label below
CHAT_LABEL = "claude-code #c12c3e"


def home(k):
    return os.path.join(S, "broker-" + k)


def env(k):
    e = dict(os.environ)
    e.update(PATH=os.path.join(S, "fakebin") + ":" + e["PATH"], MCPGW_HOME=home(k), MCPGW_SUDO_BIND="127.0.0.1",
             MCPGW_SUDO_PORT=str(B[k][1]), MCPGW_SUDO_TEST_OWNER_OK="1", MCPGW_SUDO_ARM_DELAY="6")
    return e


def fake_sudo():
    d = os.path.join(S, "fakebin")
    os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "sudo")
    # Checks the password ("testpw") and runs NOTHING: prints a line, exits 0.
    open(p, "w").write('#!/bin/bash\nwhile [ $# -gt 0 ]; do case "$1" in -S|-k) shift;; -p) shift 2;; --) shift; break;; *) break;; esac; done\n'
                       'IFS= read -r pw\n[ "$pw" = testpw ] || { echo "sudo: 1 incorrect password attempt" >&2; exit 1; }\n'
                       'echo "(demo: not run) $*"\nexit 0\n')
    os.chmod(p, 0o755)


def start():
    fake_sudo()
    for k in B:
        os.makedirs(home(k), exist_ok=True)
        pidf = os.path.join(home(k), "pid")
        out = subprocess.run(["python3", "-I", BROKER, "pair", "audit-tablet"], env=env(k), capture_output=True, text=True).stdout
        tok = out.strip().split("token=")[-1]
        open(os.path.join(home(k), "token"), "w").write(tok)
        log = open(os.path.join(home(k), "serve.log"), "a")
        p = subprocess.Popen(["python3", "-I", BROKER, "serve"], env=env(k), stdout=log, stderr=log, start_new_session=True)
        open(pidf, "w").write(str(p.pid))
    time.sleep(1.5)
    for k in B:
        print(k, api(k, "GET", "/v1/info").get("version"))


def stop():
    for k in B:
        pidf = os.path.join(home(k), "pid")
        if os.path.exists(pidf):
            try:
                os.killpg(int(open(pidf).read()), signal.SIGTERM)
            except ProcessLookupError:
                pass
            os.remove(pidf)


def api(k, method, path, body=None):
    tok = open(os.path.join(home(k), "token")).read().strip()
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(f"http://127.0.0.1:{B[k][1]}{path}", data=data, method=method,
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(r, timeout=30) as f:
        return json.loads(f.read() or b"{}")


def submit(k, cmd, chat=False, wait=True, tag=CHAT, label=CHAT_LABEL):
    """A request through the broker's socket, as `mcp-gateway-sudo run` sends it (optionally chat-tagged)."""
    import socket
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(300)
    s.connect(os.path.join(home(k), "sudo.sock"))
    msg = {"action": "run", "cmd": cmd, "cwd": "/home/harsh/Documents/GITHUB PROJECTS/mcp-gateway", "timeout": 60}
    if chat:
        msg.update(chat=tag, chat_label=label)
    s.sendall((json.dumps(msg) + "\n").encode())
    if not wait:
        return s
    buf = b""
    while not buf.endswith(b"\n"):
        c = s.recv(65536)
        if not c:
            break
        buf += c
    return json.loads(buf or b"{}")


def pending_id(k):
    for _ in range(50):
        r = api(k, "GET", "/v1/pending?wait=1").get("requests", [])
        if r:
            return r[0]["id"]
        time.sleep(0.2)
    raise SystemExit("no pending request on " + k)


def approved(k, cmd, chat=False, password=True, deny=False):
    import threading
    res = {}
    t = threading.Thread(target=lambda: res.update(submit(k, cmd, chat)))
    t.start()
    rid = pending_id(k)
    body = {"id": rid, "action": "deny" if deny else "approve"}
    if password and not deny:
        body["password"] = "testpw"
    a = api(k, "POST", "/v1/answer", body)
    t.join(30)
    return a


def bypass_on(k, hours):
    api(k, "POST", "/v1/settings", {"bypass_hours": hours})
    a = api(k, "POST", "/v1/bypass", {"action": "arm"})
    time.sleep(max(0, a.get("confirm_after", time.time()) - time.time()) + 0.5)
    return api(k, "POST", "/v1/bypass", {"action": "confirm", "password": "testpw"})


def history(k):
    for c in ["apt update", "systemctl restart tailscaled", "journalctl -u mcp-gateway --since today"]:
        approved(k, c, password=True)
    approved(k, "rm -rf /var/cache/apt/archives/partial", deny=True)


SCENARIOS = {
    # Harsh's phone at 05:39: both laptops "No limit", main laptop has one trusted chat, 12 h trust.
    "harsh": lambda: (history("main"), api("main", "POST", "/v1/settings", {"chat_grant_hours": 12, "cache_minutes": 15}),
                      approved("main", "docker compose up -d", chat=True), bypass_on("main", "none"),
                      history("old"), bypass_on("old", "none")),
    # The same data as the 0.7.1 screenshot set: main laptop 4 h bypass with one chat, old laptop no password held.
    "standard": lambda: (history("main"), api("main", "POST", "/v1/settings", {"chat_grant_hours": 12, "cache_minutes": 15}),
                         approved("main", "docker compose up -d", chat=True), bypass_on("main", 4),
                         api("old", "POST", "/v1/forget", {})),
    # Nothing on: no bypass, no chat, no history.
    "empty": lambda: None,
}

if CMD == "start":
    start()
elif CMD == "stop":
    stop()
elif CMD == "reset":
    stop()
    subprocess.run(["rm", "-rf", home("main"), home("old")])
    start()
elif CMD == "tokens":
    for k in B:
        print(B[k][0], f"http://127.0.0.1:{B[k][1]}", open(os.path.join(home(k), "token")).read().strip())
elif CMD == "scenario":
    SCENARIOS[ARGS[0]]()
    for k in B:
        i = api(k, "GET", "/v1/info")
        print(k, "bypass", i.get("bypass"), "until", i.get("bypass_until"), "cached", i.get("cached"), "grants", i.get("chat_grants"))
elif CMD == "bypass":
    print(bypass_on(ARGS[0], ARGS[1] if len(ARGS) > 1 else "none"))
elif CMD == "submitwait":
    print(submit(ARGS[0], "apt install libfuse2t64", chat=True, tag="a83f19" + "0" * 26, label="claude-code #a83f19"))
elif CMD == "request":
    k = ARGS[0]
    pid = os.fork()
    if pid == 0:
        os.setsid()
        try:
            submit(k, "apt install libfuse2t64", chat=len(ARGS) > 1, tag="a83f19" + "0" * 26, label="claude-code #a83f19")
        finally:
            os._exit(0)
    pending_id(k)
    print("pending on", k)
