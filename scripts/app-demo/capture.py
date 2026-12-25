"""Walk every screen of one demo app in one variant and capture it.

usage: python3 -I capture.py SANDBOX REPO PKG OUTDIR SIZE(phone|tablet) THEME(light|dark) FONT(default|large) [screen ...]
Brokers must be running in the "harsh" scenario (both laptops No limit, main laptop one trusted chat).
"""
import json, os, re, subprocess, sys, time, urllib.request

SP = os.path.dirname(os.path.abspath(__file__))
S, REPO, PKG, OUT, SIZE, THEME, FONT = sys.argv[1:8]
ONLY = set(sys.argv[8:])
sys.argv = [sys.argv[0], S]          # shot.py reads the sandbox from argv[1]
sys.path.insert(0, SP)
import shot  # noqa: E402

DARK = THEME == "dark"
SCALE = 2.0 if FONT == "large" else 1.0
H = 2340 if SIZE == "phone" else 1600
W = 1080 if SIZE == "phone" else 2560
LOG = open(os.path.join(OUT, "capture.log"), "a")


def log(*a):
    print(*a, file=LOG, flush=True)
    print(*a, flush=True)


def broker(*a):
    return subprocess.run(["python3", "-I", os.path.join(SP, "brokers.py"), S, REPO, *a], capture_output=True, text=True).stdout


def api(k, method, path, body=None):
    port = 18771 if k == "main" else 18772
    tok = open(os.path.join(S, "broker-" + k, "token")).read().strip()
    data = None if body is None else json.dumps(body).encode()
    r = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=data, method=method,
                               headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(r, timeout=30).read() or b"{}")


def clear_pending():
    for k in ("main", "old"):
        for r in api(k, "GET", "/v1/pending").get("requests", []):
            api(k, "POST", "/v1/answer", {"id": r["id"], "action": "deny"})


def nodes():
    shot.adb("shell", "uiautomator", "dump", "--display-id", shot.DISP, "/sdcard/Download/mcpgw-audit-ui.xml", check=False)
    x = shot.adb("shell", "cat", "/sdcard/Download/mcpgw-audit-ui.xml", check=False).decode(errors="ignore")
    out = []
    for m in re.finditer(r'<node [^>]*?text="([^"]*)"[^>]*?content-desc="([^"]*)"[^>]*?bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', x):
        t = (m.group(1) or "").replace("&#10;", "\n").replace("&apos;", "'").replace("&quot;", '"').replace("&amp;", "&")
        d = (m.group(2) or "").replace("&apos;", "'")
        x1, y1, x2, y2 = map(int, m.groups()[2:])
        if (t or d) and y2 > y1:
            out.append((t, d, x1, y1, x2, y2))
    return out


def find(text, desc=False, exact=False, after=None):
    ns = nodes()
    ymin = -1
    if after:
        a = [n for n in ns if n[0].startswith(after)]
        if not a:
            return None
        ymin = a[0][3]
    for n in ns:
        v = n[1] if desc else n[0]
        if (v == text if exact else v.startswith(text)) and n[3] > ymin:
            return n
    return None


def tap(n):
    shot.adb("shell", "input", "-d", shot.DISP, "tap", str((n[2] + n[4]) // 2), str((n[3] + n[5]) // 2))


def tap_text(text, **kw):
    n = find(text, **kw)
    if not n:
        log("  not found:", text)
        return False
    tap(n)
    return True


def swipe_up(dy, ms=1500):
    y0 = int(H * 0.85)
    shot.adb("shell", "input", "-d", shot.DISP, "swipe", str(W // 2), str(y0), str(W // 2), str(max(5, y0 - dy)), str(ms))
    time.sleep(0.9)


def swipe_down(dy, ms=1500):
    y0 = int(H * 0.15)
    shot.adb("shell", "input", "-d", shot.DISP, "swipe", str(W // 2), str(y0), str(W // 2), str(min(H - 5, y0 + dy)), str(ms))
    time.sleep(0.9)


VIS = min(H, 1600) - 60          # uiautomator gives no bounds below 1600 px


def scroll_to(text, top=None, tries=14):
    """Scroll down in small steps until [text] shows in the upper part of the screen."""
    top = top if top is not None else int(H * 0.12)
    for _ in range(tries):
        n = find(text)
        if n and top - 40 <= n[3] <= min(VIS - 300, top + int(H * 0.25)):
            return True
        if n and n[3] < top - 40:
            swipe_down(top - n[3] + 40)
            continue
        if n:
            swipe_up(n[3] - top)
            continue
        swipe_up(int(H * 0.3))
    log("  scroll: not found:", text)
    return False


def to_end():
    for _ in range(4):
        swipe_up(int(H * 0.6), ms=300)


def cap(name):
    if ONLY and name not in ONLY:
        return
    time.sleep(1.2)
    p = os.path.join(OUT, f"{SIZE}-{name}-{THEME}-{FONT}.png")
    shot.cap(p)
    log("  shot", os.path.basename(p))


def tap_lowest_red():
    """Tap the lowest red text on screen (the last button, below the dump's reach). True if found."""
    from PIL import Image
    probe = os.path.join(S, "probe.png")
    shot.cap(probe)
    im = Image.open(probe).convert("RGB")
    px = im.load()
    run = []
    for y in range(im.height - 1, im.height // 2, -2):
        xs = [x for x in range(0, im.width, 3) if px[x, y][0] > px[x, y][1] + 60 and px[x, y][0] > px[x, y][2] + 40]
        if len(xs) >= 8:
            run.append((y, xs))
        elif run:
            break
    if not run:
        return False
    ys = [y for y, _ in run]; xs = [x for _, l in run for x in l]
    shot.adb("shell", "input", "-d", shot.DISP, "tap", str(sum(xs) // len(xs)), str(sum(ys) // len(ys)))
    return True


def want(*names):
    return not ONLY or any(n in ONLY for n in names)


def launch(*extras, setup_ok=True, step=0, devices=("main-laptop", "old-laptop")):
    shot.prefs(PKG, DARK, SCALE, setup_ok, step, devices)
    shot.start(PKG, *extras)
    time.sleep(3.5)


def back():
    shot.adb("shell", "input", "-d", shot.DISP, "keyevent", "4")
    time.sleep(1)


log(f"== {PKG} {SIZE} {THEME} {FONT} {time.strftime('%H:%M:%S')}")
clear_pending()

# ---- Home, as Harsh saw it
if want("home", "home-end", "home-menu", "dialog-tailscale"):
    launch()
    cap("home")
    if want("home-menu"):
        tap_text("More", desc=True); cap("home-menu"); back()
    if want("dialog-tailscale"):
        tap_text("Built-in Tailscale"); cap("dialog-tailscale"); back()
    if want("home-end"):
        to_end(); cap("home-end")

# ---- a request waiting, and the approval screen
if want("home-request", "approval"):
    api("main", "POST", "/v1/bypass", {"action": "off"})
    waiter = subprocess.Popen(["python3", "-I", os.path.join(SP, "brokers.py"), S, REPO, "submitwait", "main"],
                              stdout=open(os.path.join(OUT, "waiter.log"), "a"), stderr=subprocess.STDOUT, start_new_session=True)
    for _ in range(40):
        if api("main", "GET", "/v1/pending").get("requests"):
            break
        time.sleep(0.25)
    launch()
    cap("home-request")
    shot.approval(PKG)
    time.sleep(2)
    cap("approval")
    if want("approval-end"):
        to_end(); cap("approval-end")
    clear_pending()
    waiter.wait(timeout=30)
    broker("bypass", "main")

# ---- the main laptop's screen (No limit, one trusted chat)
if want("computer", "computer-bypass", "computer-chats", "computer-end", "tooltip", "dialog-remove", "dialog-password"):
    launch("--es", "computer", "main-laptop")
    cap("computer")
    if want("tooltip"):
        if not find("About: Don't ask me for", desc=True):
            scroll_to("Don't ask me for")
        tap_text("About: Don't ask me for", desc=True); time.sleep(0.8); cap("tooltip"); back()
        launch("--es", "computer", "main-laptop")
    if scroll_to("Don't ask me for"):
        cap("computer-bypass")
    if scroll_to("Trust a chat"):
        cap("computer-chats")
    to_end(); cap("computer-end")
    if want("dialog-password"):
        launch("--es", "computer", "main-laptop")
        scroll_to("Password on this phone")
        b = find("Set", exact=True) or find("Change", exact=True)
        if b:
            tap(b)
        else:
            # below the dump's reach: the Set button sits under the card's title and its two-line note
            t = find("Password on this phone")
            if t:
                h = t[5] - t[3]
                shot.adb("shell", "input", "-d", shot.DISP, "tap", str(t[2] + int(40 * SCALE * W / 1080)), str(t[3] + int(h * 3.6)))
        time.sleep(1.5); cap("dialog-password"); back(); back()
    if want("dialog-remove"):
        launch("--es", "computer", "main-laptop")
        to_end()
        # the last item; uiautomator gives no bounds below 1600 px, so tap it by position
        time.sleep(1.5)
        if not tap_text("Remove this computer") and not tap_lowest_red():
            log("  not found: Remove this computer (no red text)")
        time.sleep(1.2); cap("dialog-remove"); back()

# ---- the old laptop with bypass off: its screen, and turning bypass on
if want("computer-off", "computer-off-end", "dialog-bypass"):
    api("old", "POST", "/v1/bypass", {"action": "off"})
    launch("--es", "computer", "old-laptop")
    cap("computer-off")
    to_end(); cap("computer-off-end")
    if want("dialog-bypass"):
        launch("--es", "computer", "old-laptop")
        scroll_to("Don't ask me for")
        n = find("4 h", exact=True, after="Don't ask me for")
        if n:
            tap(n); time.sleep(2.5); cap("dialog-bypass")
            if want("dialog-bypass-end"):
                to_end(); cap("dialog-bypass-end")
            back()
        else:
            log("  not found: 4 h chip")
    broker("bypass", "old")

# ---- an offline computer, setup to finish, nothing paired
if want("home-offline"):
    shot.prefs(PKG, DARK, SCALE, True, 0)
    launch(devices=("main-laptop", "old-laptop", "spare-laptop"))
    cap("home-offline")
if want("home-setup"):
    launch(setup_ok=False); cap("home-setup")
if want("home-empty"):
    launch(devices=()); cap("home-empty")

# ---- History, Updates, Add a computer
if want("history"):
    launch("--es", "log", "main-laptop"); time.sleep(2); cap("history")
    if tap_text("All", exact=True):
        time.sleep(2); cap("history-all")
if want("updates"):
    launch("--ez", "updates", "true"); time.sleep(4); cap("updates")
if want("add-computer"):
    launch("--es", "demo_route", "add"); time.sleep(4); cap("add-computer")

# ---- Setup, every step
for step in range(7):
    if want(f"onboarding-{step + 1}"):
        launch("--es", "demo_route", "onboarding", step=step)
        time.sleep(1.5 if step != 4 else 5)
        cap(f"onboarding-{step + 1}")

shot.adb("shell", "am", "force-stop", "--user", "0", PKG)
log(f"== done {time.strftime('%H:%M:%S')}")
