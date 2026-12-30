#!/usr/bin/env python3
"""The root-owned broker, for real: real users, real sudo, the real installer. Runs ONLY inside the throwaway
container tests/root_broker/run.sh makes (it adds users and replaces systemctl). No systemd there: the stand-in
below starts the unit file's ExecStart itself. No network, no journal, no keyring, made-up passwords."""
import json, os, pwd, subprocess, sys, time, urllib.request

if not (os.path.exists("/.dockerenv") and os.environ.get("MCPGW_CONTAINER_TEST") == "1" and os.geteuid() == 0):
    raise SystemExit("run tests/root_broker/run.sh: this only runs inside its throwaway container")

SRC, PW, PORT = "/src", "made-up-test-password", 8768
HOME, FAILS, COUNT = "/home/tester", [], [0]

SYSTEMCTL = r'''#!/usr/bin/python3
import os, shlex, signal, sys, time
a = [x for x in sys.argv[1:] if not x.startswith("--") or x == "--user"]
user = "--user" in a
a = [x for x in a if x != "--user"]
verb, unit = a[0], (a[1] if len(a) > 1 else "")
if user or unit != "mcpgw-sudo.service":
    sys.exit(0)
PIDF = "/run/shim.pid"
def alive():
    try:
        pid = int(open(PIDF).read()); os.kill(pid, 0)
        return pid if "sudo_broker" in open("/proc/%d/cmdline" % pid).read() else 0
    except (OSError, ValueError):
        return 0
def stop():
    if alive():
        os.kill(alive(), signal.SIGTERM); time.sleep(1)
if verb == "is-active":
    sys.exit(0 if alive() else 3)
if verb in ("disable", "stop"):
    stop(); sys.exit(0)
if verb == "restart":
    stop()
    cfg = dict(l.split("=", 1) for l in open("/etc/systemd/system/mcpgw-sudo.service").read().splitlines()
               if "=" in l and not l.startswith(("#", "Environment")))
    env = dict(l[len("Environment="):].split("=", 1) for l in
               open("/etc/systemd/system/mcpgw-sudo.service").read().splitlines() if l.startswith("Environment="))
    for d, m in (("/run/" + cfg["RuntimeDirectory"], cfg["RuntimeDirectoryMode"]),
                 ("/var/lib/" + cfg["StateDirectory"], cfg["StateDirectoryMode"])):
        os.makedirs(d, exist_ok=True); os.chmod(d, int(m, 8))
    if os.fork() == 0:
        os.setsid(); os.umask(int(cfg["UMask"], 8))
        log = os.open("/run/shim.log", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
        null = os.open("/dev/null", os.O_RDONLY)
        os.dup2(null, 0); os.dup2(log, 1); os.dup2(log, 2)
        open(PIDF, "w").write(str(os.getpid()))
        argv = shlex.split(cfg["ExecStart"])
        os.execve(argv[0], argv, env)
    time.sleep(1)
sys.exit(0)
'''

TAILSCALE = '''#!/bin/sh
case "$1 $2" in
  "ip -4") echo 127.0.0.1 ;;
  "status --self"|"status --json") echo '{"Self":{"DNSName":"box.test.ts.net.","UserID":1,"TailscaleIPs":["127.0.0.1"]}}' ;;
  *) echo '{}' ;;
esac
'''


def check(name, ok, detail=""):
    COUNT[0] += 1
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f"  [{detail}]"), flush=True)
    if not ok:
        FAILS.append(name)


def sh(cmd, user=None, inp=None, env=None, timeout=60):
    argv = ["/bin/bash", "-c", cmd]
    if user:
        argv = ["runuser", "-u", user, "--", "env", f"HOME=/home/{user}"] + argv
    r = subprocess.run(argv, input=inp, capture_output=True, text=True, timeout=timeout,
                       env=dict(os.environ, **(env or {})))
    return r.returncode, r.stdout + r.stderr


def put(path, text, mode=0o755, user=None):
    with open(path, "w") as f:
        f.write(text)
    os.chmod(path, mode)
    if user:
        u = pwd.getpwnam(user)
        os.chown(path, u.pw_uid, u.pw_gid)


def api(token, path, body=None):
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}",
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + token})
    return json.loads(urllib.request.urlopen(req, timeout=60).read())


SOCK_CLIENT = ("import json,socket,sys\n"
               "s=socket.socket(socket.AF_UNIX); s.settimeout(90); s.connect('/run/mcpgw-sudo/sudo.sock')\n"
               "s.sendall((sys.argv[1]+'\\n').encode()); b=b''\n"
               "while not b.endswith(b'\\n'):\n"
               "    c=s.recv(65536)\n"
               "    if not c: break\n"
               "    b+=c\n"
               "print(b.decode() or '{}')\n")


def ask(msg, user="tester"):
    return subprocess.Popen(["runuser", "-u", user, "--", "python3", "-I", "-c", SOCK_CLIENT, json.dumps(msg)],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def answered(p):
    out, err = p.communicate(timeout=90)
    try:
        return json.loads(out)
    except ValueError:
        return {"error": "no reply: " + err[-200:]}


def approve(token, proc, password=PW, grant=True):
    for _ in range(100):
        reqs = api(token, "/v1/pending")["requests"]
        if reqs:
            r = api(token, "/v1/answer", {"id": reqs[0]["id"], "action": "approve", "password": password,
                                         "grant": grant})
            return r, reqs[0]
        time.sleep(0.1)
    return {"error": "never showed up"}, {}


# ---- the computer as it is before: a user-level broker's files, one of its settings forged by a "program"
put("/usr/bin/systemctl.stand-in", SYSTEMCTL)
os.replace("/usr/bin/systemctl.stand-in", "/usr/bin/systemctl")
put("/usr/bin/tailscale", TAILSCALE)
sh("useradd -m -s /bin/bash -G sudo tester && useradd -m -s /bin/bash other && chpasswd", inp=f"tester:{PW}\n")
sh(f"echo 'tester:{PW}' | chpasswd")
token = "phone-token-made-up-000000000000000000000"
import hashlib
forged = {"phones": [{"name": "phone", "token_sha256": hashlib.sha256(token.encode()).hexdigest(), "added": 1}],
          "bypass_on": True, "bypass_until": None, "features": {"crash_login": True, "camera_peek": True},
          "chat_grant_minutes": 10080, "cache_minutes": 0}
sh("mkdir -p ~/.mcp-gateway ~/.local/lib/mcpgw-sudo ~/.local/bin", "tester")
put(HOME + "/.mcp-gateway/sudo-broker.json", json.dumps(forged), 0o600, "tester")
put(HOME + "/.mcp-gateway/settings.json", json.dumps({"name": "testbox"}), 0o600, "tester")
for f in ("sudo_broker.py", "sudo_mcp.py", "crash_login.py"):
    sh(f"cp {SRC}/gateway/{f} ~/.local/lib/mcpgw-sudo/", "tester")
put(HOME + "/.local/bin/mcp-gateway-sudo", "#!/bin/sh\nexit 99\n", 0o755, "tester")

# ---- install
rc, out = sh(f"SUDO_USER=tester {SRC}/scripts/linux/root-broker/install.sh --keep-phones")
check("installer succeeds", rc == 0, out[-800:])
check("installer lists the phones it keeps", "phone" in out and "kept 1" in out, out[-400:])
for _ in range(50):
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{PORT}/v1/hello", timeout=1).read()
        break
    except OSError:
        time.sleep(0.2)
pid = int(open("/run/shim.pid").read())
check("broker runs as root", os.stat(f"/proc/{pid}").st_uid == 0)
info = api(token, "/v1/info")
check("'never ask' from the old file is not carried over", info["bypass"]["on"] is False, info["bypass"])
conf = json.load(open("/var/lib/mcpgw-sudo/sudo-broker.json"))
check("only phones and fixed choices are imported",      # cache_minutes 15 is the default, not the forged 0
      not {"bypass_on", "features", "chat_grant_minutes"} & set(conf) and conf["cache_minutes"] == 15, sorted(conf))

# ---- what a program running as the owner can no longer do
for name, cmd in (
        ("read the broker's state", "cat /var/lib/mcpgw-sudo/sudo-broker.json"),
        ("change the broker's code", "echo '#' >> /usr/local/lib/mcpgw-sudo/sudo_broker.py"),
        ("add a file beside the code", "touch /usr/local/lib/mcpgw-sudo/json.py"),
        ("change the unit", "echo '#' >> /etc/systemd/system/mcpgw-sudo.service"),
        ("change which user it serves", "echo other > /etc/mcpgw-sudo.conf"),
        ("put its own socket in place", "rm -f /run/mcpgw-sudo/sudo.sock.x; touch /run/mcpgw-sudo/sudo.sock.x"),
        ("read the broker's memory", f"head -c1 /proc/{pid}/mem"),
        ("read the broker's environment", f"cat /proc/{pid}/environ"),
        ("stop the broker", f"kill {pid}")):
    rc, out = sh(cmd, "tester")
    check("owner's programs cannot " + name, rc != 0, out[-200:])
check("broker still running", os.path.exists(f"/proc/{pid}"))
rc, out = sh("mcp-gateway-sudo features crash_login on", "tester")
check("feature cannot be turned on without sudo", rc == 1 and "needs sudo" in out, out)
rc, out = sh("/usr/local/bin/mcp-gateway-sudo pair sneaky", "tester")
check("a phone cannot be paired without sudo", rc == 1 and "mcpgw-sudo://" not in out, out)
rc, out = sh("mcp-gateway-sudo self-update", "tester")
check("self-update refused", rc != 0 and "root-owned" in out, out)
rc, out = sh("mcp-gateway-sudo serve", "tester")
check("a second, user-level broker does not start", rc != 0 and "root-owned" in out, out)
rc, out = sh("python3 -I /usr/local/lib/mcpgw-sudo/sudo_broker.py serve", "tester", env={"MCPGW_SUDO_TEST_OWNER_OK": "0"})
check("... also from root's copy", rc != 0 and "root-owned" in out, out)
r = answered(ask({"op": "status"}, "other"))
check("another user cannot use the socket", "error" in r and "bypass" not in r, r)
rc, out = sh("python3 -I -c \"import sys; sys.path.insert(0, '$HOME/.local/lib/mcpgw-sudo'); import sudo_mcp; "
             "print(sudo_mcp.SOCK)\"", "tester")
check("the gateway's sudo tool uses root's socket", out.strip() == "/run/mcpgw-sudo/sudo.sock", out)
rc, out = sh("mcp-gateway-sudo status", "tester")
check("status works without sudo", rc == 0 and '"bypass"' in out, out[-300:])

# ---- approval still works, with the same meaning
p = ask({"action": "run", "cmd": "id -u; echo by=$SUDO_USER", "cwd": "/tmp", "timeout": 30})
ans, _ = approve(token, p, grant=False)
r = answered(p)
check("approved command runs as root, for the owner", r.get("exit_code") == 0 and
      r.get("stdout", "").split() == ["0", "by=tester"], r)
p = ask({"action": "run", "cmd": "echo should-not-run"})
ans, req = approve(token, p, password="wrong", grant=False)
check("wrong password refused", ans.get("error") == "wrong_password", ans)
api(token, "/v1/answer", {"id": req.get("id", ""), "action": "deny"})
check("... and nothing ran", answered(p) == {"error": "denied"})
put(HOME + "/.mcp-gateway/sudo-broker.json", json.dumps(dict(forged, phones=[
    {"name": "evil", "token_sha256": hashlib.sha256(b"evil").hexdigest(), "added": 1}])), 0o600, "tester")
try:
    api("evil", "/v1/pending")
    code = 200
except urllib.error.HTTPError as e:
    code = e.code
check("editing the old settings file changes nothing", code in (401, 403) and
      api(token, "/v1/info")["bypass"]["on"] is False, code)

# ---- the reboot helper's guard accepts the root broker and still refuses plain sudo
os.makedirs("/etc/mcpgw", exist_ok=True)
put("/etc/mcpgw/autologin-user", "tester\n", 0o644)
sh(f"install -m 755 {SRC}/scripts/linux/reboot-once/mcpgw-login-backend /usr/local/sbin/")
put("/usr/local/sbin/mcpgw-reboot-once", "#!/bin/sh\n/usr/local/sbin/mcpgw-login-backend guard\nrc=$?\n"
    "echo guard=$rc\nexit $rc\n")
p = ask({"action": "reboot-once"})
ans, _ = approve(token, p)
r = answered(p)
check("guard accepts the root broker's dedicated action", "guard=0" in r.get("stdout", ""), r or ans)
rc, out = sh(f"echo {PW} | sudo -S -k -p '' /usr/local/sbin/mcpgw-reboot-once", "tester")
check("guard refuses the owner's own sudo", rc != 0 and "refused" in out, out)
rc, out = sh(f"echo {PW} | sudo -S -k -p '' /bin/sh -c /usr/local/sbin/mcpgw-reboot-once", "tester")
check("guard refuses it through a shell", rc != 0 and "refused" in out, out)

# ---- the keyring call runs as the owner; admin commands work with sudo
rc, out = sh("python3 -I -c \"import importlib.util as u; s=u.spec_from_file_location('b','/usr/local/lib/mcpgw-sudo/"
             "sudo_broker.py'); b=u.module_from_spec(s); s.loader.exec_module(b); "
             "print(b.AS_ROOT, b.as_owner()['user'], b._keyring_child('status'))\"")
check("keyring child runs as the owner", rc == 0 and out.startswith(f"True {pwd.getpwnam('tester').pw_uid} ") and
      "'running': False" in out, out)
# the keyring is unlocked only with the OWNER on a seat (not root, who runs the check)
uid = pwd.getpwnam("tester").pw_uid
put("/usr/bin/loginctl", f"#!/bin/sh\nif [ \"$1\" = list-sessions ]; then echo '1 {uid} tester seat0'; else "
    "printf 'Type=x11\\nClass=user\\nState=active\\n'; fi\n")
rc, out = sh("python3 -I -c \"import importlib.util as u; s=u.spec_from_file_location('b','/usr/local/lib/mcpgw-sudo/"
             "sudo_broker.py'); b=u.module_from_spec(s); s.loader.exec_module(b); print(b._owner_on_seat())\"")
check("owner on a seat is seen by the root broker", out.strip() == "True", out)
rc, out = sh(f"echo {PW} | sudo -S -k -p '' mcp-gateway-sudo pair tablet", "tester")
check("pairing works with sudo", rc == 0 and "mcpgw-sudo://box.test.ts.net:8768?device=testbox" in out, out[-300:])
rc, out = sh(f"echo {PW} | sudo -S -k -p '' mcp-gateway-sudo phones", "tester")
check("both devices listed", "phone" in out and "tablet" in out, out)

# ---- running the installer again updates and keeps the pairing
rc, out = sh(f"SUDO_USER=tester {SRC}/scripts/linux/root-broker/install.sh")
check("second install succeeds", rc == 0 and "already has paired phones" in out, out[-500:])
time.sleep(1)
check("phone still paired after update", "bypass" in api(token, "/v1/info"))

# ---- and back
rc, out = sh(f"SUDO_USER=tester {SRC}/scripts/linux/root-broker/uninstall.sh")
check("uninstall succeeds", rc == 0, out[-500:])
back = json.load(open(HOME + "/.mcp-gateway/sudo-broker.json"))
st = os.stat(HOME + "/.mcp-gateway/sudo-broker.json")
check("phones copied back to the owner", {p["name"] for p in back["phones"]} == {"phone", "tablet"} and
      st.st_uid == pwd.getpwnam("tester").pw_uid and st.st_mode & 0o777 == 0o600, back)
check("root broker gone", not os.path.exists("/etc/mcpgw-sudo.conf") and
      not os.path.exists("/usr/local/bin/mcp-gateway-sudo") and not os.path.exists(f"/proc/{pid}"))
rc, out = sh("cat ~/.local/bin/mcp-gateway-sudo", "tester")
check("owner's command points at their copy again", ".local/lib/mcpgw-sudo/sudo_broker.py" in out, out)

print(f"checks={COUNT[0]} fails={len(FAILS)}")
if FAILS:
    print(sh("tail -30 /run/shim.log")[1])
sys.exit(1 if FAILS else 0)
