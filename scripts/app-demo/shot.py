"""Screenshot driver for the Gateway demo apps on the tablet's off-screen scrcpy display.

Library + CLI:  python3 -I shot.py SANDBOX CMD ...
  prefs PKG dark(0|1) font setup_ok(0|1) step     write the demo prefs + paired computers, force-stop
  start PKG [am-extras...]                        launch MainActivity on the virtual display
  approval PKG                                    open the approval screen for the pending request on main
  cap OUT.png                                     capture the virtual display
  tap X Y | swipe X1 Y1 X2 Y2 [ms] | key CODE      input on the virtual display
  dump                                            UI tree (text + bounds) of the virtual display
  display                                         find the scrcpy display, write SANDBOX/display.json
Never point it at the real app (dev.harshp.mcpgw): PKG is always a demo id.
"""
import json, os, re, shlex, subprocess, sys, time, urllib.request
from xml.sax.saxutils import escape

SER = "R52X708AEHK"
S = sys.argv[1]
ST = json.load(open(os.path.join(S, "display.json"))) if os.path.exists(os.path.join(S, "display.json")) else {}
DISP, SFID = str(ST.get("disp", "")), str(ST.get("sfid", ""))


def adb(*a, inp=None, out=None, check=True):
    r = subprocess.run(["adb", "-s", SER, *a], input=inp, stdout=out or subprocess.PIPE, stderr=subprocess.PIPE)
    if check and r.returncode != 0:
        raise SystemExit(f"adb {' '.join(a)}: {r.stderr.decode()[:300]}")
    return r.stdout if out is None else None


def tokens():
    out = {}
    for k, name, port in (("main", "main-laptop", 18771), ("old", "old-laptop", 18772)):
        out[name] = (f"http://127.0.0.1:{port}", open(os.path.join(S, "broker-" + k, "token")).read().strip())
    out["spare-laptop"] = ("http://127.0.0.1:18779", "nothing-listens-here")     # shows as offline
    return out


def write_pref(pkg, name, body):
    xml = "<?xml version='1.0' encoding='utf-8' standalone='yes' ?>\n<map>\n" + body + "</map>\n"
    adb("shell", f"run-as {pkg} sh -c 'mkdir -p shared_prefs && cat > shared_prefs/{name}.xml'", inp=xml.encode())


def prefs(pkg, dark, font, setup_ok, step, devices=("main-laptop", "old-laptop")):
    if pkg == "dev.harshp.mcpgw":
        raise SystemExit("refusing: that is the real Gateway app")
    adb("shell", "am", "force-stop", "--user", "0", pkg)
    t = tokens()
    lst = [{"name": n, "url": t[n][0], "token": t[n][1]} for n in devices]
    write_pref(pkg, "devices", f'    <string name="list">{escape(json.dumps(lst), {chr(34): "&quot;"})}</string>\n')
    write_pref(pkg, "app", '    <boolean name="onboarded" value="true" />\n')
    write_pref(pkg, "demo", f'    <boolean name="dark" value="{"true" if dark else "false"}" />\n'
                            f'    <float name="font" value="{font}" />\n'
                            f'    <boolean name="setup_ok" value="{"true" if setup_ok else "false"}" />\n'
                            f'    <int name="step" value="{step}" />\n')


def start(pkg, *extras):
    adb("shell", "am", "start", "--user", "0", "--display", DISP, "-W", "-n", f"{pkg}/dev.harshp.mcpgw.ui.MainActivity", *[shlex.quote(e) for e in extras])


def approval(pkg):
    url, tok = tokens()["main-laptop"]
    r = urllib.request.Request(url + "/v1/pending?wait=2", headers={"Authorization": "Bearer " + tok})
    req = json.loads(urllib.request.urlopen(r, timeout=10).read())["requests"][0]
    ex = ["--es", "device", "main-laptop", "--es", "id", req["id"], "--es", "cmd", req["cmd"], "--es", "cwd", req.get("cwd", ""),
          "--ed", "requested_at", str(req["requested_at"]), "--ed", "expires_at", str(req["expires_at"]),
          "--ez", "needs_password", "true" if req.get("needs_password") else "false"]
    if req.get("chat"):
        ex += ["--es", "chat", req["chat"], "--ei", "grant_hours", str(req.get("grant_hours", 0))]
    adb("shell", "am", "start", "--user", "0", "--display", DISP, "-W", "-n",
        f"{pkg}/dev.harshp.mcpgw.features.sudo.ApprovalActivity", *[shlex.quote(e) for e in ex])


def cap(path):
    with open(path, "wb") as f:
        adb("exec-out", "screencap", "-d", SFID, "-p", out=f)


def dump():
    adb("shell", "uiautomator", "dump", "--display-id", DISP, "/sdcard/Download/mcpgw-audit-ui.xml", check=False)
    x = adb("shell", "cat", "/sdcard/Download/mcpgw-audit-ui.xml", check=False).decode(errors="ignore")
    adb("shell", "rm", "-f", "/sdcard/Download/mcpgw-audit-ui.xml", check=False)
    for m in re.finditer(r'<node [^>]*?text="([^"]*)"[^>]*?content-desc="([^"]*)"[^>]*?bounds="(\[[^"]*)"', x):
        if m.group(1) or m.group(2):
            print(m.group(3), m.group(1) or ("desc:" + m.group(2)))


def find_display():
    """The scrcpy virtual display: its logical id (for am/input/uiautomator) and SurfaceFlinger id (for screencap)."""
    d = adb("shell", "dumpsys", "display").decode(errors="ignore")
    m = re.search(r'DisplayInfo\{"scrcpy", displayId (\d+)', d)
    f = adb("shell", "dumpsys", "SurfaceFlinger", "--display-id").decode(errors="ignore")
    m2 = re.search(r'Display (\d+) \(Virtual display\): displayName="scrcpy"', f)
    if not (m and m2):
        raise SystemExit("no scrcpy display: start scrcpy with --new-display first")
    json.dump({"disp": int(m.group(1)), "sfid": m2.group(1)}, open(os.path.join(S, "display.json"), "w"))
    print("display", m.group(1), m2.group(1))


if __name__ == "__main__":
    c, a = sys.argv[2], sys.argv[3:]
    if c == "display":
        find_display()
    elif c == "prefs":
        prefs(a[0], a[1] == "1", float(a[2]), a[3] == "1", int(a[4]), tuple(a[5:]) or ("main-laptop", "old-laptop"))
    elif c == "start":
        start(a[0], *a[1:])
    elif c == "approval":
        approval(a[0])
    elif c == "cap":
        cap(a[0])
    elif c == "tap":
        adb("shell", "input", "-d", DISP, "tap", a[0], a[1])
    elif c == "swipe":
        adb("shell", "input", "-d", DISP, "swipe", *a[:4], a[4] if len(a) > 4 else "400")
    elif c == "key":
        adb("shell", "input", "-d", DISP, "keyevent", a[0])
    elif c == "dump":
        dump()
