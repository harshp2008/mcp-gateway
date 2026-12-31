#!/usr/bin/env python3
"""Local approval popup for mcpproxy: polls /approvals/, asks the owner, approves/rejects.

Every popup names this computer (title and text), so you can never approve the wrong machine by accident.
Popups: client access (session gate), new OAuth app, a tool call needing approval, and (multi-device)
"A new chat wants to use a device. Use THIS computer?" / "Allow THIS computer too?".
A popup whose question is gone (another computer answered first, or the chat stopped waiting) closes by
itself; a click that arrives too late changes nothing and says so.
Linux: zenity. Windows: a PowerShell window (written but NOT tested on a real Windows machine).
"""
import datetime, json, os, shutil, subprocess, sys, threading, time, unicodedata, urllib.error, urllib.request


def visible(s):
    """Popup text as shown: invisible or direction-changing characters (Unicode Cf/Cc/Co/Cs/Zl/Zp,
    e.g. U+202E RIGHT-TO-LEFT OVERRIDE, ESC, CR) become \\uXXXX, so arguments cannot look different
    from what runs (security audit 2026-12-23). Newline and tab are kept. Display only."""
    s = str(s)
    return "".join(ch if ch in "\n\t" or unicodedata.category(ch) not in ("Cf", "Cc", "Co", "Cs", "Zl", "Zp")
                   else ("\\u%04x" % ord(ch) if ord(ch) <= 0xFFFF else "\\U%08x" % ord(ch)) for ch in s)


# A popup is as wide as its longest unbroken word, so lines are broken here; long arguments are shown as their
# first and last lines (security audit D8: a long command must not hide what it does at the end).
WRAP_COLS = 64          # popup line width; a wide (CJK) character counts 2
ARGS_HEAD = 9           # display lines of the arguments shown from the start ...
ARGS_TAIL = 8           # ... and from the end (with the lines around them the popup still fits a 720 px screen)
ARGS_SHOW_ALL_MAX = 200_000    # characters the "Show all" window takes; a longer text loses its middle, and says so


def wrap_spans(text, width=WRAP_COLS):
    """(start, end) of every display line of text. A line wider than width columns is broken, after a space when
    there is one in its second half. The spans hold every character except the newlines."""
    spans, start = [], 0
    for line in text.split("\n"):
        end, i = start + len(line), start
        while True:
            cols, j, space = 0, i, -1
            while j < end:
                cols += 2 if unicodedata.east_asian_width(text[j]) in ("W", "F") else 1
                if cols > width:
                    break
                if text[j] == " ":
                    space = j
                j += 1
            if j >= end:
                spans.append((i, end))
                break
            if space >= i + width // 2:
                j = space + 1
            spans.append((i, j))
            i = j
        start = end + 1
    return spans


def wrap(text, width=WRAP_COLS):
    """text with no line wider than width columns."""
    return "\n".join(text[s:e] for s, e in wrap_spans(text, width))


def head_and_tail(text, head=ARGS_HEAD, tail=ARGS_TAIL, width=WRAP_COLS):
    """-> (what to show, characters left out). The first and last display lines of a long text, with one line in
    between that says how much is left out."""
    spans = wrap_spans(text, width)
    if len(spans) <= head + tail:
        return "\n".join(text[s:e] for s, e in spans), 0
    hidden = spans[-tail][0] - spans[head - 1][1]
    lines = [text[s:e] for s, e in spans[:head]]
    lines += ["", f"[... {hidden:,} characters NOT SHOWN ...]", ""]
    lines += [text[s:e] for s, e in spans[-tail:]]
    return "\n".join(lines), hidden


def capped(text, limit=ARGS_SHOW_ALL_MAX):
    """text for the "Show all" window: the start and the end when it is longer than limit."""
    if len(text) <= limit:
        return text
    half = limit // 2
    return f"{text[:half]}\n\n[... {len(text) - 2 * half:,} characters too long to show ...]\n\n{text[-half:]}"

HOME_DIR = os.environ.get("MCPGW_HOME", os.path.expanduser("~/.mcp-gateway"))
BASE = os.environ.get("MCPGW_URL", "http://127.0.0.1:8765")
# Remote mode: this approver answers for a gateway on ANOTHER computer (a headless hub, reached over the
# tailnet at MCPGW_URL). It never reads or writes this computer's own gateway files: the token comes only
# from the environment, and "Approve & trust" is recorded on the hub (POST /approvals/<id>/trust).
REMOTE = bool(os.environ.get("MCPGW_REMOTE"))
IS_WINDOWS = sys.platform.startswith("win")
seen = set()


def token():
    """From the service environment, else straight from gateway.env (first boot: the file may be
    written after systemd read it)."""
    t = os.environ.get("MCPPROXY_APPROVAL_TOKEN")
    if t or REMOTE:
        return t
    try:
        for line in open(os.path.join(HOME_DIR, "gateway.env")):
            if line.startswith("MCPPROXY_APPROVAL_TOKEN="):
                return line.split("=", 1)[1].strip().strip('"')
    except OSError:
        pass
    return None


# Is there a desktop to show a popup on?
def can_show_popups():
    if IS_WINDOWS:
        return True     # the Scheduled Task runs in the logged-in user's desktop session
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


# Call the gateway's approval API with this computer's token.
def api(method, path):
    req = urllib.request.Request(BASE + path, method=method,
                                 headers={"Authorization": f"Bearer {token()}"})
    with urllib.request.urlopen(req, timeout=10) as r:
        body = r.read()
        return json.loads(body) if body else None


def this_computer():
    """This machine's display name (MCP_LABEL from gateway.env), used when an item names none."""
    lab = os.environ.get("MCP_LABEL")
    if not lab and not REMOTE:
        try:
            for line in open(os.path.join(HOME_DIR, "gateway.env")):
                if line.startswith("MCP_LABEL="):
                    lab = line.split("=", 1)[1].strip().strip('"')
        except OSError:
            pass
    return (lab or "this computer").split(" (hostname")[0]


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


# Replace a file in one step, readable by the owner only.
def write_atomic(path, data):
    tmp = f"{path}.tmp-{os.getpid()}"
    with open(tmp, "w") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


# Add a client to the trusted list.
def trust_subject(subject):
    path = os.path.join(HOME_DIR, "trusted.json")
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


# ---------------------------------------------------------------- popups (one interface, one class per OS)
class Popup:
    """ask() shows a question and returns 'ok', 'extra', 'cancel', 'timeout' or 'gone' (closed because the
    question disappeared). still_pending() is polled every second while the popup is open."""

    can_show_all = False      # True when the popup kind also has show() for a whole long text

    # The command line that shows the popup.
    def command(self, title, text, ok, cancel, extra, timeout):
        raise NotImplementedError

    # Read the answer: ok, cancel, extra or timeout.
    def result(self, returncode, stdout, extra):
        raise NotImplementedError

    # Show the popup and wait; close it if the question is answered elsewhere.
    def ask(self, title, text, ok, cancel, extra=None, timeout=280, still_pending=None):
        p = subprocess.Popen(self.command(title, text, ok, cancel, extra, timeout),
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        return self.wait(p, extra, still_pending)

    def wait(self, p, extra, still_pending):
        """The popup's answer; 'gone' if its question disappeared while it was open."""
        while p.poll() is None:
            time.sleep(1)
            if still_pending is not None and p.poll() is None and not still_pending():
                p.terminate()
                try:
                    p.wait(5)
                except subprocess.TimeoutExpired:
                    p.kill()
                return "gone"
        out = p.stdout.read() if p.stdout else ""
        return self.result(p.returncode, out, extra)


# Popups through zenity (Linux).
class ZenityPopup(Popup):
    can_show_all = True

    # The zenity command line.
    def command(self, title, text, ok, cancel, extra, timeout):
        cmd = ["zenity", "--question", f"--title={title}", "--width=520", f"--ok-label={ok}",
               f"--cancel-label={cancel}", f"--timeout={int(timeout)}", "--no-markup", f"--text={wrap(text)}"]
        if extra:
            cmd.append(f"--extra-button={extra}")
        return cmd

    # The command line of the scrollable window that holds a whole text (the text arrives on stdin).
    def show_command(self, title, ok, cancel, timeout):
        return ["zenity", "--text-info", f"--title={title}", "--width=920", "--height=600", f"--ok-label={ok}",
                f"--cancel-label={cancel}", f"--timeout={int(timeout)}"]

    def show(self, title, text, ok, cancel, timeout, still_pending=None):
        """Show a long text in a scrollable window. -> 'ok', 'cancel', 'timeout' or 'gone'."""
        p = subprocess.Popen(self.show_command(title, ok, cancel, timeout), stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, text=True)

        def feed():
            try:
                p.stdin.write(wrap(text))      # a long word would not wrap by itself
                p.stdin.close()
            except (OSError, ValueError):
                pass                      # the window was closed before it read everything
        threading.Thread(target=feed, daemon=True).start()
        return self.wait(p, None, still_pending)

    # zenity's exit code and output as an answer.
    def result(self, rc, out, extra):
        if rc == 0:
            return "ok"
        if extra and extra in (out or ""):
            return "extra"
        return "timeout" if rc == 5 else "cancel"


# PowerShell: a small topmost window with up to three buttons and a countdown (WinForms, no modules needed).
# The text arrives base64-encoded so no quoting in it can break the script. Written for Windows, NOT tested
# on a real Windows machine.
WIN_POPUP_PS = r"""
param([string]$t64,[string]$b64,[string]$ok,[string]$cancel,[string]$extra,[int]$secs)
Add-Type -AssemblyName System.Windows.Forms
$enc=[System.Text.Encoding]::UTF8
$f=New-Object System.Windows.Forms.Form
$f.Text=$enc.GetString([Convert]::FromBase64String($t64)); $f.TopMost=$true; $f.Width=560; $f.Height=330
$f.StartPosition='CenterScreen'; $f.FormBorderStyle='FixedDialog'; $f.MaximizeBox=$false
$l=New-Object System.Windows.Forms.Label; $l.Text=$enc.GetString([Convert]::FromBase64String($b64))
$l.SetBounds(15,15,515,220); $f.Controls.Add($l)
$script:r='timeout'
function Btn($txt,$val,$x){ $b=New-Object System.Windows.Forms.Button; $b.Text=$txt; $b.SetBounds($x,245,160,30)
  $b.Add_Click({ $script:r=$val; $f.Close() }.GetNewClosure()); $f.Controls.Add($b) }
Btn $ok 'ok' 15
if($extra -ne ''){ Btn $extra 'extra' 185 }
Btn $cancel 'cancel' 355
$tm=New-Object System.Windows.Forms.Timer; $tm.Interval=[Math]::Max(1,$secs)*1000
$tm.Add_Tick({ $script:r='timeout'; $f.Close() }); $tm.Start()
[void]$f.ShowDialog(); Write-Output $script:r
"""


# Popups through PowerShell (Windows).
class WindowsPopup(Popup):
    # The PowerShell command line; texts are passed base64-encoded.
    def command(self, title, text, ok, cancel, extra, timeout):
        import base64
        b = lambda s: base64.b64encode(s.encode("utf-8")).decode()
        return ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command",
                "& {" + WIN_POPUP_PS + "}", b(title), b(text), ok, cancel, extra or "", str(int(timeout))]

    # The word the script printed.
    def result(self, rc, out, extra):
        word = (out or "").strip().splitlines()[-1:] or ["cancel"]
        return word[0] if word[0] in ("ok", "extra", "cancel", "timeout") else "cancel"


# The popup kind for this system.
def popup():
    return WindowsPopup() if IS_WINDOWS else ZenityPopup()


def notify(title, text):
    """A short desktop note (never blocks). Linux: notify-send. Elsewhere: the log only."""
    print(f"note: {title}: {text}", flush=True)
    if not IS_WINDOWS and shutil.which("notify-send"):
        subprocess.run(["notify-send", "-a", "MCP gateway", title, text], capture_output=True)


# ---------------------------------------------------------------- the questions
# A function telling whether the question is still open.
def pending_check(iid):
    def still():
        try:
            return any(x.get("id") == iid for x in (api("GET", "/approvals/") or []))
        except Exception:
            return True     # gateway briefly unreachable: keep the popup
    return still


def ask_session(item, dev, still):
    """returns 'trust' | 'once' | 'deny'"""
    client = (item.get("rule") or "").partition("|")[2] or "unknown client"
    subject = str(item.get("user"))
    can_trust = subject.startswith("client:")
    text = (f"Allow this client to use the MCP gateway on {dev}?\n\n"
            f"Credential: {subject}\nClient says it is: {client}\n"
            f"Session: {str(item.get('session'))[:8]}\n\n"
            + ("'Trust this client' lets this credential in without asking again until you revoke it "
               "(mcp-gateway trust revoke). Dangerous terminal commands are blocked by dcg."
               if can_trust else "This shared token cannot be trusted permanently; allowing for 1 hour."))
    if can_trust:
        r = popup().ask(f"{dev}: MCP gateway client access", text, "Trust this client", "Deny", "Allow 1 hour", 280, still)
        return {"ok": "trust", "extra": "once"}.get(r, "deny")
    r = popup().ask(f"{dev}: MCP gateway client access", text, "Allow 1 hour", "Deny", None, 280, still)
    return "once" if r == "ok" else "deny"


# Ask whether a new app may connect.
def ask_oauth(item, dev, still):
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
    text = visible(f"A NEW app wants OAuth access to the MCP gateway on {dev} (full access: terminal, figma...).\n\n"
            + who + f"Redirects to: {a.get('redirect_host')}\n\n"
            "Only approve if YOU just started connecting this app (e.g. Gemini). "
            + scope + " Dangerous terminal commands are blocked by dcg.")
    r = popup().ask(f"{dev}: MCP gateway NEW OAuth client", text, "Approve & trust", "Deny", None, 280, still)
    return "trust" if r == "ok" else "deny"


def ask_device(item, dev, still):
    """Multi-device: 'Use THIS computer?' (pick) or 'Allow THIS computer too?' (add). True = accept."""
    a = item.get("args") or {}
    secs = int(a.get("timeout_s") or 60)
    if item.get("tool") == "device-add":
        frm = a.get("from") or "another computer"
        text = (f"A chat that already uses {frm} wants to also run tools on THIS computer ({dev}).\n\n"
                f"Allow {dev} in that chat?\n\n"
                f"Click \"Allow {dev}\" only if you asked the AI to use {dev}. If you did not, click \"Not this one\": "
                "nothing changes.")
        r = popup().ask(f"{dev}: allow this computer too?", text, f"Allow {dev}", "Not this one", None, secs, still)
    else:
        text = ("A new chat wants to run tools on one of your computers.\n\n"
                f"Use THIS computer ({dev}) for it?\n\n"
                f"Click \"Use this computer\" only if you are chatting on {dev} right now. If you are on another "
                "computer, click \"Not this one\" here (or answer the same question there). Nothing runs until one "
                f"computer is chosen; this question closes by itself after {secs} seconds.")
        r = popup().ask(f"{dev}: use THIS computer for a new chat?", text, "Use this computer", "Not this one", None, secs, still)
    if r == "gone":
        return "gone"
    return r == "ok"


# Ask whether one tool call may run.
def ask_tool(item, dev, still):
    full = visible(json.dumps(item.get("args"), indent=2, ensure_ascii=False))
    args, hidden = head_and_tail(full)
    p = popup()
    show_all = bool(hidden) and p.can_show_all
    note = ""
    if hidden:
        note = (f"LONG: {hidden:,} characters in the middle are not shown. "
                + ('Read them with "Show all".\n' if show_all else "Deny if unsure.\n"))
    title = visible(f"{dev} wants to run: {item.get('tool')}")
    text = (visible(f"Computer: {dev}\nCaller: {item.get('user')}\n\n")      # the tool is named in the title
            + note + "Arguments:\n" + args)
    deadline = time.time() + 280
    while True:
        left = deadline - time.time()
        if left < 1:
            return False
        r = p.ask(title, text, "Approve", "Deny", "Show all" if show_all else None, left, still)
        if r == "extra" and show_all:
            # reading never approves: "Back" returns to the question, anything else denies
            r = p.show(visible(f"All arguments: {item.get('tool')}"), capped(full),
                       "Back to the question", "Deny", max(1, deadline - time.time()), still)
            if r == "ok":
                continue
            return "gone" if r == "gone" else False
        return "gone" if r == "gone" else r == "ok"


# Show the popup that fits a pending question.
def ask(item):
    dev = (item.get("device") or "").split(" (hostname")[0] or this_computer()
    still = pending_check(item["id"])
    tool = item.get("tool") or ""
    if tool == "oauth-consent":
        return ask_oauth(item, dev, still)
    if tool in ("device-pick", "device-add"):
        return ask_device(item, dev, still)
    if str(item.get("rule", "")).startswith("session-gate"):
        return ask_session(item, dev, still)   # 'trust' | 'once' | 'deny'
    return ask_tool(item, dev, still)


# Send the owner's answer back to the gateway.
def answer(item, res):
    iid = item["id"]
    if res == "gone":
        print(time.strftime("%F %T"), iid, item.get("tool") or item.get("rule"), "CLOSED (question gone)", flush=True)
        return
    ok = res in (True, "trust", "once")
    if res == "trust" and REMOTE:
        # record trust on the hub while the question is still pending (afterwards it is gone)
        try:
            api("POST", f"/approvals/{iid}/trust")
        except urllib.error.HTTPError as e:
            why = e.read().decode("utf-8", "replace").strip()[:200]
            notify("Approved once, not trusted", f"The hub refused to remember this client ({e.code}: {why}).")
            print(time.strftime("%F %T"), iid, "trust refused by the hub:", e.code, why, flush=True)
            res = "once"
    try:
        api("POST", f"/approvals/{iid}/{'approve' if ok else 'reject'}")
    except urllib.error.HTTPError as e:
        if e.code in (404, 409):
            if ok and item.get("tool") in ("device-pick", "device-add"):
                notify("Too late", "Another computer was already chosen for that chat, or it stopped waiting. Nothing ran here.")
            print(time.strftime("%F %T"), iid, "answer arrived too late (already resolved); nothing changed", flush=True)
            return
        raise
    if res == "trust" and not REMOTE:
        trust_subject(str(item.get("user")))
    print(time.strftime("%F %T"), iid, item.get("tool") or item.get("rule"), res if isinstance(res, str) else ("APPROVED" if ok else "DENIED"), flush=True)


# ---------------------------------------------------------------- the phone app's plug-in offers
# The updater's plug-in watcher (gateway/app_install.py) writes HOME/app/offers.json when a phone WITHOUT the Gateway
# app is plugged in: {key: {id, model, hw, serial, version, size, state: "waiting", ...}}. This shows one popup per
# offer and writes the answer to HOME/app/answers/<id>.json: {"answer": "install" | "identify" | "later" | "timeout"}.
# A popup closes by itself when its offer is gone (phone unplugged, answered elsewhere). Local approver only.
APP_OFFERS = os.path.join(HOME_DIR, "app", "offers.json")


def _offers():
    try:
        with open(APP_OFFERS) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def app_offers_once(shown, pop=None):
    """Show every new waiting offer once. -> the answers written (for the tests)."""
    written = []
    for key, o in list(_offers().items()):
        oid = str(o.get("id") or "")
        if o.get("state") != "waiting" or not oid.isalnum() or oid in shown:
            continue
        shown.add(oid)
        model = visible(o.get("model") or "a phone")[:60]
        size = f" (about {int(o.get('size') or 0) / 1e6:.0f} MB)" if o.get("size") else ""
        text = (f"A phone without the Gateway app is plugged into {this_computer()}:\n\n    {model}   serial "
                f"{visible(o.get('hw') or o.get('serial') or '?')[:40]}\n\nInstall the Gateway app "
                f"{visible(o.get('version') or '')[:30]}{size} on it? Nothing on the phone is removed.\n\n"
                "Identify makes the phone show a notification and buzz, so you can check it is the right one.\n"
                "Not now: no more questions for this phone for a day (mcp-gateway app install still works).")

        def still(k=key, i=oid):
            return (_offers().get(k) or {}).get("id") == i
        res = (pop or popup()).ask(f"Install Gateway on {model}?", text, "Install", "Not now", extra="Identify",
                                   timeout=600, still_pending=still)
        ans = {"ok": "install", "extra": "identify", "cancel": "later", "timeout": "timeout"}.get(res)
        if ans:
            os.makedirs(os.path.join(HOME_DIR, "app", "answers"), mode=0o700, exist_ok=True)
            write_atomic(os.path.join(HOME_DIR, "app", "answers", f"{oid}.json"), json.dumps({"answer": ans}))
            written.append((oid, ans))
            print(time.strftime("%F %T"), "phone app offer", model, ans, flush=True)
    return written


# Ask about installing the phone app when the app watcher offers it.
def app_offers_runner():
    if REMOTE or IS_WINDOWS:
        return
    shown = set()
    while True:
        time.sleep(3)
        if not can_show_popups():
            continue
        try:
            app_offers_once(shown)
        except Exception as e:  # noqa: BLE001 - never stops the approval popups
            print("app offers:", e, file=sys.stderr, flush=True)


# ---------------------------------------------------------------- the activity hint (multi-device)
def devwatch_runner():
    """Keeps `mcp-gateway devwatch run` going (Linux, multi-device only). It exits by itself when there is
    nothing to do (no hub, watchdog off); then it is retried every 10 minutes."""
    cli = os.path.join(HOME_DIR, "bin", "mcp-gateway")
    if IS_WINDOWS or REMOTE or os.environ.get("MCPGW_NO_DEVWATCH") or not os.path.exists(cli):
        return
    while True:
        start = time.time()
        try:
            subprocess.run([sys.executable, "-I", cli, "devwatch", "run"], stdout=subprocess.DEVNULL,
                           env=dict(os.environ, MCPGW_HOME=HOME_DIR))
        except OSError as e:
            print("devwatch:", e, file=sys.stderr, flush=True)
        time.sleep(600 if time.time() - start < 30 else 60)


def main():
    threading.Thread(target=heartbeat, daemon=True).start()
    threading.Thread(target=devwatch_runner, daemon=True).start()
    threading.Thread(target=app_offers_runner, daemon=True).start()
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
                answer(item, ask(item))
        except Exception as e:
            print("err:", e, file=sys.stderr, flush=True)
        time.sleep(1)


if __name__ == "__main__":
    main()
