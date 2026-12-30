#!/usr/bin/env python3
"""mcp-gateway app: install and update the phone app (Gateway, Android) from this computer over adb.

The main way to get the app on a phone (docs/UPDATES.md, "The phone app"): plug the phone into a laptop (USB, or
Wireless debugging), and this computer installs or updates it. No Play Store, no Google developer registration.

  mcp-gateway app list [--offline] [--json]   phones on adb: serial, model, USB or Wi-Fi, Android, app version, update
  mcp-gateway app identify [PHONE]            the phone shows "this is <model>" and buzzes
  mcp-gateway app install [PHONE] [--yes]     first install (asks y/N unless --yes) or update
  mcp-gateway app update [PHONE | --all]      update phones that already have the app (never a first install)
  mcp-gateway app pair [--code [HOST:PORT CODE]]   Wireless debugging pairing: QR in the terminal (default) or code
  mcp-gateway app forget PHONE                disconnect it and remove this computer's pairing record (keeps the app)
  mcp-gateway app watch                       the plug-in watcher in the foreground (the updater service runs it)

PHONE is the number from `app list`, the phone's serial (ro.serialno), adb's serial, or its model when only one
phone has that model. With one phone connected it can be left out.

Rules that never bend:
  * install is always `adb install -r` (keeps the app's data). Never -d (no downgrade), never an uninstall. A
    signature clash stops with a plain message and changes nothing.
  * The APK comes from the latest GitHub release and must match the release's SHA256SUMS and app.json, and be signed
    by this project's key (pinned below: old key alone, or the new key with the lineage old -> new; gateway/apksig.py)
    before it is sent to a phone.
  * Wireless debugging uses Android 11+ TLS pairing only (`adb pair`), never `adb tcpip 5555`.
  * A phone is known by its hardware serial (ro.serialno), never by its model name.

Files: ~/.mcp-gateway/app/apk/ (downloaded APKs, resumable), ~/.mcp-gateway/app/phones.json (phones seen here),
~/.mcp-gateway/app/offers.json + answers/ (the watcher's "Install Gateway on <model>?" questions, shown by the
approver popup service).
"""
import datetime, hashlib, http.client, json, os, re, secrets, shlex, shutil, socket, subprocess, sys, threading, time
import urllib.error, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.realpath(__file__))
if HERE not in sys.path:
    sys.path.append(HERE)
import apksig  # noqa: E402

APP_ID = "dev.harshp.mcpgw"
MAIN_ACTIVITY = f"{APP_ID}/.ui.MainActivity"
IDENTIFY_RECEIVER = f"{APP_ID}/.features.adb.IdentifyReceiver"
STATUS_RECEIVER = f"{APP_ID}/.features.adb.StatusReceiver"
APPROVAL_ACTIVITY = f"{APP_ID}/.features.sudo.ApprovalActivity"
# The app's signing certificates (SHA-256), pinned; the same pair as scripts/release.sh (docs/RELEASING.md).
OLD_CERT = "61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa"
NEW_CERT = "ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0"
DEFAULT_SOURCE = "https://api.github.com/repos/harshp2008/mcp-gateway"
APK_RE = re.compile(r"^mcp-gateway-android-([0-9][0-9A-Za-z.+-]*)\.apk$")
MAX_APK = 200 * 1024 * 1024


# The gateway's home folder.
def home():
    return os.environ.get("MCPGW_HOME") or os.path.expanduser("~/.mcp-gateway")


# Where the app installer keeps its files.
def app_dir(*p):
    return os.path.join(home(), "app", *p)


# A timing value that tests can override through the environment.
def tune(name, default):
    try:
        return float(os.environ.get(f"MCPGW_APP_{name}", default))
    except ValueError:
        return default


class AppError(Exception):
    """A plain sentence for the user; nothing was changed on the phone unless it says so."""


# Now, as written into the state files.
def utcnow():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")


# Replace a file in one step.
def write_atomic(path, data, mode=0o600):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = f"{path}.tmp-{os.getpid()}-{threading.get_ident()}"
    with open(tmp, "w") as f:
        f.write(data)
    os.chmod(tmp, mode)
    os.replace(tmp, path)


# A JSON file, or the default if it is missing, broken or of another type.
def load_json(path, default):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


# This computer's settings.json.
def settings():
    return load_json(os.path.join(home(), "settings.json"), {})


def app_settings():
    """settings.json "app": {"watch": true, "auto_update": true, "offer": true} (all default on)."""
    a = settings().get("app") or {}
    return {"watch": a.get("watch", True) is not False, "auto_update": a.get("auto_update", True) is not False,
            "offer": a.get("offer", True) is not False}


# The name the phone shows for this computer.
def computer_name():
    return settings().get("name") or socket.gethostname()


# ---------------------------------------------------------------------------------------------------- adb

def find_adb():
    """adb on this computer: MCPGW_ADB, PATH, then the usual SDK places. None when there is none."""
    cands = [os.environ.get("MCPGW_ADB"), shutil.which("adb")]
    for base in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), "~/Android/Sdk",
                 "~/.local/opt", "/usr/lib/android-sdk"):
        if base:
            cands.append(os.path.join(os.path.expanduser(base), "platform-tools", "adb"))
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


# The adb program, with time limits and plain error messages.
class Adb:
    def __init__(self, path=None):
        self.path = path or find_adb()
        if not self.path:
            raise AppError("adb is not installed on this computer. Ubuntu/Debian: sudo apt install adb "
                           "(or Android SDK platform-tools); then run this again.")

    # Run one adb command, on one phone if a serial is given.
    def run(self, *args, serial=None, timeout=30, check=False):
        cmd = [self.path] + (["-s", serial] if serial else []) + list(args)
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            raise AppError(f"adb {' '.join(args[:2])} did not answer within {timeout:g} s")
        if check and r.returncode != 0:
            raise AppError(f"adb {' '.join(args[:2])} failed: {(r.stderr or r.stdout).strip()[-200:]}")
        return r

    def shell(self, serial, script, timeout=30):
        """One shell command line on the phone (adb joins arguments, so the caller quotes with q())."""
        return self.run("shell", script, serial=serial, timeout=timeout)


# Quote a value for the phone's shell.
def q(s):
    return shlex.quote(str(s))


def parse_devices(text):
    """`adb devices -l` -> [{serial, state, link, model_hint}]"""
    out = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("List of devices") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) < 2:
            continue
        serial, state = parts[0], parts[1]
        rest = dict(p.split(":", 1) for p in parts[2:] if ":" in p)
        link = "USB" if "usb" in rest else ("Wi-Fi" if (":" in serial or "_adb-tls-connect" in serial) else "USB")
        out.append({"serial": serial, "state": state, "link": link, "model_hint": rest.get("model", "")})
    return out


def phone_info(adb, serial):
    """Hardware serial, model, Android version and the installed app (or None) of one connected phone."""
    r = adb.shell(serial, "getprop ro.serialno; getprop ro.product.manufacturer; getprop ro.product.model; "
                          "getprop ro.build.version.release; getprop ro.build.version.sdk", timeout=15)
    lines = (r.stdout.replace("\r", "").split("\n") + [""] * 5)[:5]
    hw, maker, model, release, sdk = [x.strip() for x in lines]
    r2 = adb.shell(serial, f"pm list packages --show-versioncode {APP_ID}; "
                           f"dumpsys package {APP_ID} | grep -m1 versionName=", timeout=20)
    code, name = None, None
    for line in r2.stdout.replace("\r", "").splitlines():
        m = re.match(r"^package:(\S+) versionCode:(\d+)", line.strip())
        if m and m.group(1) == APP_ID:
            code = int(m.group(2))
        m = re.search(r"versionName=(\S+)", line)
        if m:
            name = m.group(1)
    try:
        sdk_i = int(sdk)
    except ValueError:
        sdk_i = 0
    return {"hw": hw if hw and hw.lower() not in ("unknown", "0") else "", "maker": maker, "model": model or "phone",
            "android": release, "sdk": sdk_i, "app_code": code, "app_version": name if code is not None else None}


def phones(adb):
    """Connected phones, one entry per hardware serial (a phone on USB and Wi-Fi at once is ONE phone)."""
    r = adb.run("devices", "-l", timeout=15)
    devs = parse_devices(r.stdout)
    by_key, order = {}, []
    for d in devs:
        if d["state"] != "device":
            key = f"adb:{d['serial']}"
            by_key[key] = {"key": key, "hw": "", "model": d["model_hint"].replace("_", " ") or "phone",
                           "transports": [d], "state": d["state"], "android": "", "sdk": 0, "app_code": None,
                           "app_version": None}
            order.append(key)
            continue
        try:
            info = phone_info(adb, d["serial"])
        except AppError as e:
            info = {"hw": "", "model": d["model_hint"] or "phone", "android": "", "sdk": 0, "app_code": None,
                    "app_version": None, "error": str(e)}
        key = info["hw"] or f"adb:{d['serial']}"
        if key in by_key:
            by_key[key]["transports"].append(d)
            continue
        info.update({"key": key, "transports": [d], "state": "device"})
        by_key[key] = info
        order.append(key)
    out = [by_key[k] for k in order]
    for p in out:
        # USB first: faster and needs no network
        p["transports"].sort(key=lambda t: 0 if t["link"] == "USB" else 1)
        p["serial"] = p["transports"][0]["serial"]
        p["link"] = "+".join(sorted({t["link"] for t in p["transports"]}, key=lambda x: x != "USB"))
    return out


def pick(found, sel):
    """The phone `sel` names among `found` (list from phones()), or AppError with what to type instead."""
    ready = [p for p in found if p["state"] == "device"]
    if not sel:
        if len(ready) == 1:
            return ready[0]
        if not ready:
            raise AppError(no_phone_message(found))
        raise AppError(f"{len(ready)} phones are connected; say which: mcp-gateway app list")
    if sel.isdigit() and 1 <= int(sel) <= len(found):
        p = found[int(sel) - 1]
    else:
        hits = [p for p in found if sel == p.get("hw") or sel == p["key"] or any(sel == t["serial"] for t in p["transports"])]
        if not hits:
            hits = [p for p in found if p.get("model", "").lower() == sel.lower()]
            if len(hits) > 1:
                raise AppError(f"{len(hits)} phones are a {sel}; use the number or serial from: mcp-gateway app list")
        if not hits:
            raise AppError(f"no connected phone matches {sel!r}; see: mcp-gateway app list")
        p = hits[0]
    if p["state"] != "device":
        raise AppError(state_message(p))
    return p


# Why a connected phone cannot be used, and what to do about it.
def state_message(p):
    st = p["state"]
    if st == "unauthorized":
        return (f"{p['model']} has not allowed this computer yet: unlock it and tap Allow on \"Allow USB debugging?\" "
                "(tick \"Always allow from this computer\"), then run this again.")
    if st == "offline":
        return f"{p['model']} is connected but offline: unplug it and plug it in again."
    return f"{p['model']} is {st} on adb."


# What to tell the owner when there is no usable phone.
def no_phone_message(found):
    if found:
        return state_message(found[0])
    return ("No phone found. Plug it in with a USB cable and turn on USB debugging (Settings > About phone > tap "
            "Build number 7 times, then Settings > Developer options > USB debugging), or pair it over Wi-Fi: "
            "mcp-gateway app pair")


# ---------------------------------------------------------------------------------------------------- the release

# Where app releases are downloaded from.
def source():
    s = settings()
    return os.environ.get("MCPGW_APP_SOURCE") or (s.get("update") or {}).get("source") or DEFAULT_SOURCE


def _allowed(url):
    u = urllib.parse.urlparse(url)
    if u.scheme == "https" and u.hostname:
        return True
    return u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1")   # the tests' fake server only


class _Redirects(urllib.request.HTTPRedirectHandler):
    # Refuse a redirect away from HTTPS.
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _allowed(newurl):
            raise AppError("refused a redirect to a non-HTTPS address")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_Redirects)


def _ua():
    try:
        with open(os.path.join(home(), "VERSION")) as f:
            v = f.read().strip()
    except OSError:
        v = "unknown"
    return f"mcp-gateway-app-installer/{v}"


# Download over HTTPS with a size limit.
def fetch(url, max_bytes=2 * 1024 * 1024, accept=None, timeout=30):
    if not _allowed(url):
        raise AppError(f"refused: not an HTTPS address: {url[:80]}")
    h = {"User-Agent": _ua()}
    if accept:
        h["Accept"] = accept
    try:
        with _opener.open(urllib.request.Request(url, headers=h), timeout=timeout) as r:
            data = r.read(max_bytes + 1)
    except urllib.error.HTTPError as e:
        raise AppError(f"{urllib.parse.urlparse(url).hostname} answered HTTP {e.code}"
                       + (" (GitHub rate limit; try again in an hour)" if e.code in (403, 429) else ""))
    except (urllib.error.URLError, OSError) as e:
        raise AppError(f"cannot reach {urllib.parse.urlparse(url).hostname}: {getattr(e, 'reason', e)}")
    if len(data) > max_bytes:
        raise AppError(f"{urllib.parse.urlparse(url).hostname}: answer too large; refused")
    return data


# The SHA256SUMS file as {file name: hash}; a name listed with two hashes is refused.
def parse_sums(text):
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(\S+)", line.strip())
        if m:
            name = m.group(2)
            if name in out and out[name] != m.group(1).lower():
                raise AppError(f"SHA256SUMS lists {name} twice with different sums; refused")
            out[name] = m.group(1).lower()
    return out


# The SHA-256 of a file.
def sha256_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 16), b""):
            h.update(b)
    return h.hexdigest()


def _release_assets(rel):
    return {a.get("name"): a for a in rel.get("assets") or [] if isinstance(a, dict) and isinstance(a.get("name"), str)}


def latest_app(cache_s=None):
    """The newest published release that carries the app: {version, code, asset, size, sha256, signer, lineage,
    apk_url, tag, meta}. app.json is checked against SHA256SUMS. Cached for 10 min in ~/.mcp-gateway/app/latest.json."""
    cache_s = tune("RELEASE_CACHE", 600) if cache_s is None else cache_s
    cpath = app_dir("latest.json")
    c = load_json(cpath, {})
    if c.get("source") == source() and time.time() - c.get("at", 0) < cache_s and c.get("app"):
        return c["app"]
    gh = "application/vnd.github+json"
    try:
        rels = [json.loads(fetch(source() + "/releases/latest", accept=gh))]
    except ValueError:
        raise AppError("the release source answered something that is not JSON")
    if not _release_assets(rels[0]).get("app.json"):
        try:
            more = json.loads(fetch(source() + "/releases?per_page=15", accept=gh, max_bytes=8 * 1024 * 1024))
        except ValueError:
            more = []
        rels += [r for r in more if isinstance(r, dict)]
    for rel in rels:
        if rel.get("draft") or rel.get("prerelease"):
            continue
        assets = _release_assets(rel)
        if "app.json" not in assets or "SHA256SUMS" not in assets:
            continue
        sums = parse_sums(fetch(assets["SHA256SUMS"]["browser_download_url"], max_bytes=64 * 1024).decode("utf-8", "replace"))
        raw = fetch(assets["app.json"]["browser_download_url"], max_bytes=64 * 1024)
        if sums.get("app.json") != hashlib.sha256(raw).hexdigest():
            raise AppError(f"release {rel.get('tag_name')}: app.json does not match SHA256SUMS; refused")
        try:
            meta = json.loads(raw)
        except ValueError:
            raise AppError(f"release {rel.get('tag_name')}: app.json is not JSON")
        asset = str(meta.get("asset") or "")
        m = APK_RE.match(asset)
        if meta.get("app_id") != APP_ID or not m or m.group(1) != meta.get("version") or asset not in assets:
            raise AppError(f"release {rel.get('tag_name')}: app.json does not describe its APK; refused")
        if sums.get(asset) != str(meta.get("sha256", "")).lower():
            raise AppError(f"release {rel.get('tag_name')}: the APK's SHA256SUMS line and app.json disagree; refused")
        url = assets[asset]["browser_download_url"]
        if not _allowed(url):
            raise AppError("the APK's address is not HTTPS; refused")
        app = {"version": meta["version"], "code": int(meta["version_code"]), "asset": asset,
               "size": int(meta.get("size") or 0), "sha256": sums[asset], "signer": str(meta.get("signer_sha256", "")),
               "lineage": list(meta.get("lineage_sha256") or []), "apk_url": url, "tag": rel.get("tag_name"),
               "schema": meta.get("data_schema")}
        write_atomic(cpath, json.dumps({"source": source(), "at": time.time(), "app": app}))
        return app
    raise AppError("no published release carries the phone app with app.json yet (0.5.0 is the first)")


# A size in MB.
def human(n):
    return f"{n / 1e6:.1f} MB"


def download(app, progress=print, retries=None):
    """The release APK in ~/.mcp-gateway/app/apk/, resumed after a cut, retried with backoff, verified (size,
    SHA-256, signer pin) before it is returned. A cached verified copy is reused."""
    d = app_dir("apk")
    os.makedirs(d, mode=0o700, exist_ok=True)
    final = os.path.join(d, app["asset"])
    if os.path.isfile(final) and sha256_file(final) == app["sha256"]:
        verify_apk(final, app)
        return final
    part = final + ".part"
    retries = int(tune("RETRIES", 6)) if retries is None else retries
    total = app["size"] or 0
    if total > MAX_APK:
        raise AppError("the release says the APK is larger than any app of this project; refused")
    attempt, wait = 0, tune("RETRY_WAIT", 2)
    slow_said = False
    while True:
        have = os.path.getsize(part) if os.path.exists(part) else 0
        if total and have > total:
            os.unlink(part)
            have = 0
        if total and have == total:
            break
        h = {"User-Agent": _ua(), "Accept": "application/octet-stream"}
        if have:
            h["Range"] = f"bytes={have}-"
        try:
            with _opener.open(urllib.request.Request(app["apk_url"], headers=h), timeout=tune("TIMEOUT", 30)) as r:
                if have and r.status != 206:
                    have = 0           # the server ignored the range: start over
                mode = "ab" if have else "wb"
                t0, last, got = time.monotonic(), 0.0, 0
                with open(part, mode) as f:
                    while True:
                        b = r.read(1 << 16)
                        if not b:
                            break
                        f.write(b)
                        got += len(b)
                        if have + got > (total or MAX_APK):
                            raise AppError("the download is larger than the release says; refused")
                        now = time.monotonic()
                        if now - last >= 1.0:
                            last = now
                            rate = got / max(now - t0, 0.001)
                            done = have + got
                            pct = f" {100 * done / total:3.0f}%" if total else ""
                            progress(f"  downloading {app['asset']}: {human(done)}"
                                     + (f" / {human(total)}" if total else "") + f"{pct}  {rate / 1e6:.2f} MB/s", True)
                            if not slow_said and now - t0 > 10 and rate < 200_000 and total:
                                slow_said = True
                                mins = (total - done) / max(rate, 1) / 60
                                progress(f"  This is a slow connection ({rate / 1000:.0f} KB/s): about {mins:.0f} min "
                                         "left. If it drops, it resumes where it stopped.", False)
            if not total or os.path.getsize(part) == total:
                break
            raise OSError("connection closed early")
        except AppError:
            raise
        except (urllib.error.URLError, OSError, TimeoutError, http.client.HTTPException) as e:
            attempt += 1
            code = getattr(e, "code", None)
            if code in (401, 403, 404, 410):
                raise AppError(f"the APK download answered HTTP {code}")
            if code == 416 and os.path.exists(part):
                os.unlink(part)            # our partial file is not a prefix of theirs: start over
            if attempt > retries:
                raise AppError(f"download failed after {retries} retries ({getattr(e, 'reason', e)}); run it again "
                               "later, it resumes where it stopped")
            progress(f"  connection problem ({getattr(e, 'reason', e)}); retry {attempt}/{retries} in {wait:g} s", False)
            time.sleep(wait)
            wait = min(wait * 2, 60)
    got_sum = sha256_file(part)
    if got_sum != app["sha256"]:
        os.unlink(part)
        raise AppError("the downloaded APK does not match the release's SHA256SUMS; deleted it, nothing was installed")
    verify_apk(part, app)
    os.replace(part, final)
    apks = sorted((os.path.join(d, n) for n in os.listdir(d) if n.endswith(".apk")), key=os.path.getmtime)
    for old in apks[:-2]:      # keep the newest two
        if old != final:
            os.unlink(old)
    return final


def verify_apk(path, app):
    """The signer pin (every signature scheme) and app.json's signer, before an APK goes to a phone."""
    try:
        ok, eff, lineage, why = apksig.check_pin(apksig.read(path), OLD_CERT, NEW_CERT)
    except apksig.ApkSigError as e:
        raise AppError(f"the APK's signature block cannot be read ({e}); refused")
    if not ok:
        raise AppError(f"the APK is not signed by this project's key ({why}); refused, nothing was installed")
    if app.get("signer") and app["signer"].lower() != eff:
        raise AppError("app.json names another signer than the APK carries; refused")
    if app.get("lineage") and [c.lower() for c in app["lineage"]] != lineage:
        raise AppError("app.json names another signing lineage than the APK carries; refused")
    return eff


# ---------------------------------------------------------------------------------------------------- phone actions

def sudo_waiting(adb, p):
    """True when a sudo approval is waiting on (or being answered on) the phone: an app update would close it.
    0.5.0+ answers the DUMP-protected StatusReceiver; for older apps only the open approval screen is seen."""
    if p.get("app_code") is None:
        return False
    r = adb.shell(p["serial"], f"am broadcast -n {STATUS_RECEIVER}", timeout=15)
    m = re.search(r'data="([^"]*)"', r.stdout)
    if m:
        kv = dict(x.split("=", 1) for x in m.group(1).split(";") if "=" in x)
        if kv.get("pending", "0") not in ("0", "") or kv.get("approving") == "1":
            return True
    r = adb.shell(p["serial"], "dumpsys activity activities | grep -E 'ResumedActivity'", timeout=15)
    return APPROVAL_ACTIVITY in r.stdout


def identify(adb, p, out=print):
    """Heads-up notification naming the phone, plus a short buzz. -> sentence of what happened."""
    serial = p["serial"]
    title = f"MCP gateway: {p['model']}"
    text = f"{computer_name()} is talking to this phone."
    adb.shell(serial, "input keyevent KEYCODE_WAKEUP", timeout=10)
    shown = False
    if p.get("app_code") is not None:
        if p.get("sdk", 0) >= 33:
            adb.shell(serial, f"pm grant {APP_ID} android.permission.POST_NOTIFICATIONS", timeout=10)
        r = adb.shell(serial, f"am broadcast -n {IDENTIFY_RECEIVER} --es name {q(p['model'])} --es computer "
                              f"{q(computer_name())}", timeout=15)
        shown = 'data="posted"' in r.stdout
    if not shown:
        r = adb.shell(serial, f"cmd notification post -S bigtext -t {q(title)} mcpgw-identify {q(text)}", timeout=15)
        shown = r.returncode == 0 and "error" not in (r.stdout + r.stderr).lower() and "Unknown" not in r.stdout
    r = adb.shell(serial, "cmd vibrator_manager synced -f oneshot 500 255", timeout=10)
    buzzed = r.returncode == 0 and not (r.stdout + r.stderr).strip()
    if not buzzed:
        r = adb.shell(serial, "cmd vibrator vibrate 500", timeout=10)
        buzzed = r.returncode == 0 and not (r.stdout + r.stderr).strip()
    what = " and ".join(x for x, y in (("shows a notification", shown), ("buzzed", buzzed)) if y) or "did not react"
    out(f"{p['model']} ({p.get('hw') or p['serial']}) {what}.")
    return shown or buzzed


INSTALL_FAILURES = [
    ("INSTALL_FAILED_UPDATE_INCOMPATIBLE", "The Gateway app on {model} is signed with a different key than this "
     "release, so Android refuses it as an update. Nothing was changed. Do NOT uninstall the app (that wipes its "
     "pairings and saved passwords): tell the project owner which version the phone has (mcp-gateway app list)."),
    ("INSTALL_FAILED_VERSION_DOWNGRADE", "{model} already has a newer Gateway app than this release; nothing was "
     "changed (this tool never downgrades)."),
    ("INSTALL_FAILED_INSUFFICIENT_STORAGE", "{model} has not enough free space for the app (about {size}); free some "
     "space and run this again."),
    ("INSTALL_FAILED_USER_RESTRICTED", "{model} refused the install from this computer. Turn on \"Install via USB\" "
     "in Developer options (Xiaomi, Oppo, Vivo ask for it) or accept the prompt on the phone, then run this again."),
    ("INSTALL_FAILED_ABORTED", "The install was cancelled on {model} (the prompt was declined or timed out); "
     "nothing was changed."),
    ("INSTALL_FAILED_VERIFICATION_FAILURE", "{model}'s app verification (Play Protect) refused it. Allow it on the "
     "phone when asked, then run this again."),
    ("INSTALL_PARSE_FAILED_NO_CERTIFICATES", "The APK has no valid signature for {model}; nothing was changed."),
]


# Turn adb's install error into what it means for the owner.
def install_failure(text, p, app):
    for key, msg in INSTALL_FAILURES:
        if key in text:
            return msg.format(model=p["model"], size=human(app.get("size") or 0))
    m = re.search(r"Failure \[([^\]]+)\]", text) or re.search(r"(INSTALL_\w+)", text)
    return f"{p['model']} refused the app ({m.group(1) if m else text.strip()[-160:] or 'no reason given'}); nothing was changed."


def install_on(adb, p, app, apk, out=print):
    """`adb install -r` (never -d, never uninstall). -> "installed" | "updated". AppError on any refusal."""
    first = p.get("app_code") is None
    if not first and p["app_code"] > app["code"]:
        raise AppError(f"{p['model']} has Gateway {p.get('app_version')} (code {p['app_code']}), newer than the "
                       f"release {app['version']} (code {app['code']}); nothing was changed (no downgrades).")
    if p.get("sdk") and p["sdk"] < 29:
        raise AppError(f"{p['model']} runs Android {p.get('android')} (API {p['sdk']}); the app needs Android 10 or newer.")
    out(f"{'Installing' if first else 'Updating'} Gateway {app['version']} on {p['model']} "
        f"({p['link']}{'' if first else ', from ' + str(p.get('app_version'))}) ...")
    r = adb.run("install", "-r", apk, serial=p["serial"], timeout=tune("INSTALL_TIMEOUT", 600))
    text = (r.stdout or "") + (r.stderr or "")
    if r.returncode != 0 or "Success" not in text:
        raise AppError(install_failure(text, p, app))
    # The in-app updater (optional) then never has to send the user to Settings > Install unknown apps.
    adb.shell(p["serial"], f"appops set {APP_ID} REQUEST_INSTALL_PACKAGES allow", timeout=15)
    if first:
        adb.shell(p["serial"], f"am start -n {MAIN_ACTIVITY}", timeout=15)
    remember(p, last_install={"version": app["version"], "at": utcnow(), "first": first})
    out(f"{p['model']}: Gateway {app['version']} {'installed (opening it on the phone)' if first else 'updated'}.")
    return "installed" if first else "updated"


# ---------------------------------------------------------------------------------------------------- phones.json

_state_lock = threading.Lock()


def remember(p, **extra):
    """Record a phone seen here (key = hardware serial)."""
    with _state_lock:
        st = load_json(app_dir("phones.json"), {})
        e = st.get(p["key"], {})
        e.update({"model": p.get("model"), "hw": p.get("hw", ""), "last_seen": utcnow(),
                  "app_version": p.get("app_version"), "serials": sorted({t["serial"] for t in p.get("transports", [])} | set(e.get("serials", [])))})
        e.setdefault("first_seen", utcnow())
        e.update(extra)
        st[p["key"]] = e
        write_atomic(app_dir("phones.json"), json.dumps(st, indent=2, sort_keys=True))


# The phones seen before and what is remembered about them.
def known():
    return load_json(app_dir("phones.json"), {})


def forget_known_host(hw):
    """Remove `adb-<hw>-*` entries from ~/.android/adb_known_hosts.pb (adb's paired Wi-Fi hosts). -> count. The
    file is `repeated { string name = 1; } = 1`; anything else is left untouched."""
    path = os.path.expanduser("~/.android/adb_known_hosts.pb")
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return 0

    def varint(b, i):
        v = s = 0
        while True:
            if i >= len(b) or s > 63:
                raise ValueError("bad varint")
            c = b[i]
            i += 1
            v |= (c & 0x7F) << s
            if not c & 0x80:
                return v, i
            s += 7

    out, removed, i = bytearray(), 0, 0
    try:
        while i < len(data):
            start = i
            tag, i = varint(data, i)
            if tag != 0x0A:
                return 0
            ln, i = varint(data, i)
            body = data[i:i + ln]
            if len(body) != ln:
                return 0
            i += ln
            t2, j = varint(body, 0)
            if t2 != 0x0A:
                return 0
            nl, j = varint(body, j)
            name = body[j:j + nl].decode("utf-8")
            if name.startswith(f"adb-{hw}-"):
                removed += 1
            else:
                out += data[start:i]
    except (ValueError, UnicodeDecodeError):
        return 0
    if removed:
        tmp = path + ".tmp"
        with open(tmp, "wb") as f:
            f.write(bytes(out))
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    return removed


# ---------------------------------------------------------------------------------------------------- pairing

# The wireless-debugging services adb sees on the network.
def mdns_services(adb):
    r = adb.run("mdns", "services", timeout=8)
    out = []
    for line in r.stdout.splitlines():
        parts = line.split()
        if len(parts) >= 3 and ":" in parts[-1]:
            out.append({"name": parts[0], "type": parts[1].rstrip("."), "addr": parts[-1]})
    return out


# Pair with a phone using its six-digit code, then connect to it.
def pair_and_connect(adb, addr, code, out=print):
    r = adb.run("pair", addr, code, timeout=30)
    text = (r.stdout + r.stderr).strip()
    if "Successfully paired" not in text:     # adb pair exits 0 even on a wrong code
        raise AppError(f"pairing failed: {text[-200:] or 'no answer'} (check the code; codes expire after a minute)")
    out(text.splitlines()[-1])
    ip = addr.rsplit(":", 1)[0]
    deadline = time.monotonic() + tune("CONNECT_WAIT", 30)
    while time.monotonic() < deadline:
        for s in mdns_services(adb):
            if s["type"] == "_adb-tls-connect._tcp" and s["addr"].rsplit(":", 1)[0] == ip:
                c = adb.run("connect", s["addr"], timeout=20)
                ct = (c.stdout + c.stderr).strip()
                if "connected to" in ct:
                    out(f"connected: {s['addr']}")
                    return s["addr"]
        time.sleep(1)
    out("Paired. The phone did not announce its connect port on this network; on the phone, open Wireless debugging "
        "and run: adb connect <IP address & Port shown there>")
    return None


# Pair by letting the phone scan a QR code.
def pair_qr(adb, print_qr, out=print):
    if adb.run("mdns", "check", timeout=8).returncode != 0:
        raise AppError("adb's mDNS discovery is not working here, so the QR code can't be used; pair with a code "
                       "instead: mcp-gateway app pair --code")
    name = "mcpgw-" + secrets.token_hex(3)
    pw = "".join(secrets.choice("0123456789") for _ in range(10))
    out("On the phone (Android 11+): Settings > Developer options > Wireless debugging (on) > Pair device with QR "
        "code, then scan this (phone and computer on the same Wi-Fi):")
    print_qr(f"WIFI:T:ADB;S:{name};P:{pw};;")
    deadline = time.monotonic() + tune("PAIR_WAIT", 120)
    while time.monotonic() < deadline:
        for s in mdns_services(adb):
            if s["name"] == name and s["type"] == "_adb-tls-pairing._tcp":
                return pair_and_connect(adb, s["addr"], pw, out)
        time.sleep(1)
    raise AppError("no phone scanned the code within 2 minutes (or this Wi-Fi blocks mDNS). Try again, or pair with "
                   "a code: mcp-gateway app pair --code")


# ---------------------------------------------------------------------------------------------------- the watcher

# The file of pending "install the app?" questions.
def offer_path():
    return app_dir("offers.json")


def post_offer(p, app=None):
    """Ask on this computer (approver popup) or wait in `app list` (headless): "Install Gateway on <model>?"."""
    with _state_lock:
        offers = load_json(offer_path(), {})
        cur = offers.get(p["key"])
        if cur and cur.get("state") == "waiting":
            return cur["id"]
        oid = secrets.token_hex(6)
        offers[p["key"]] = {"id": oid, "model": p["model"], "hw": p.get("hw", ""), "serial": p["serial"],
                            "at": utcnow(), "state": "waiting", "computer": computer_name(),
                            "version": (app or {}).get("version", ""), "size": (app or {}).get("size", 0)}
        write_atomic(offer_path(), json.dumps(offers, indent=2, sort_keys=True))
        return oid


# Remove one of those questions.
def drop_offer(key):
    with _state_lock:
        offers = load_json(offer_path(), {})
        if offers.pop(key, None) is not None:
            write_atomic(offer_path(), json.dumps(offers, indent=2, sort_keys=True))


def read_answer(oid):
    """The approver writes answers/<id>.json {"answer": "install" | "identify" | "later"}."""
    path = app_dir("answers", f"{oid}.json")
    a = load_json(path, {})
    if a:
        try:
            os.unlink(path)
        except OSError:
            pass
    return a.get("answer")


class Watcher:
    """Plug-in watcher: `adb track-devices`; a phone with an older Gateway app is updated by itself (never a
    downgrade, never while a sudo approval waits on it); a phone without the app gets an offer only. At most 2
    installs at once; a phone whose install failed waits COOLDOWN (30 min) before the next try; "Not now" waits a day."""

    def __init__(self, log, adb=None):
        self.log = log
        self.adb = adb or Adb()
        self.slots = threading.Semaphore(int(tune("PARALLEL", 2)))
        self.busy = set()
        self.lock = threading.Lock()
        self.cooldown = tune("COOLDOWN", 1800)
        self.snooze = tune("SNOOZE", 86400)
        self.recheck = tune("RECHECK", 1800)
        self.waits = {}          # key -> offer id

    def start_server(self):
        """The adb server in its own systemd scope when possible, so restarting this service never kills it (it is
        shared with other tools, UScreen's watcher for one)."""
        if shutil.which("systemd-run") and not os.environ.get("MCPGW_APP_NO_SCOPE"):
            r = subprocess.run(["systemd-run", "--user", "--scope", "--quiet", "--collect", self.adb.path, "start-server"],
                               capture_output=True, text=True, timeout=30)
            if r.returncode == 0:
                return
        self.adb.run("start-server", timeout=30)

    def frames(self):
        """Yields the set of adb serials in state "device", each time it changes (adb track-devices)."""
        p = subprocess.Popen([self.adb.path, "track-devices"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            while True:
                hdr = p.stdout.read(4)
                if len(hdr) < 4:
                    return
                n = int(hdr, 16)
                body = p.stdout.read(n).decode("utf-8", "replace") if n else ""
                yield {l.split("\t")[0] for l in body.splitlines() if l.endswith("\tdevice")}
        finally:
            p.kill()
            p.wait()

    # Decide what to do for one plugged-in phone: nothing, update the app, or ask to install it.
    def handle(self, p):
        key = p["key"]
        with self.lock:
            if key in self.busy:
                return
            self.busy.add(key)
        try:
            self._handle(p)
        except Exception as e:  # noqa: BLE001 - one phone never stops the watcher
            self.log("app-watch-error", phone=p.get("model"), error=f"{type(e).__name__}: {e}")
        finally:
            with self.lock:
                self.busy.discard(key)

    def _handle(self, p):
        remember(p)
        rec = known().get(p["key"], {})
        now = time.time()
        if rec.get("fail_until", 0) > now:
            return
        cfg = app_settings()
        app = latest_app()
        if p.get("app_code") is None:
            if not cfg["offer"] or rec.get("snooze_until", 0) > now:
                return
            self.offer(p, app)
            return
        if p["app_code"] >= app["code"]:
            return
        if not cfg["auto_update"]:
            return
        if sudo_waiting(self.adb, p):
            self.log("app-watch", phone=p["model"], note="a sudo approval waits on the phone; update later")
            return
        self.install(p, app)

    # Install or update the app on a phone in the background.
    def install(self, p, app):
        with self.slots:
            try:
                apk = download(app, progress=lambda m, live=False: None)
                res = install_on(self.adb, p, app, apk, out=lambda m: None)
                self.log("app-watch", phone=p["model"], result=res, version=app["version"])
                remember(p, fail_until=0)
            except AppError as e:
                remember(p, fail_until=time.time() + self.cooldown, last_error=str(e))
                self.log("app-watch-failed", phone=p["model"], error=str(e), retry_in=f"{self.cooldown:g}s")

    # Ask the owner whether to install the app on a new phone.
    def offer(self, p, app):
        oid = post_offer(p, app)
        self.waits[p["key"]] = (oid, p)
        self.log("app-watch", phone=p["model"], offer="install", version=app["version"])

    # Act on the answers to those questions.
    def answers(self):
        for key, (oid, p) in list(self.waits.items()):
            a = read_answer(oid)
            if not a:
                continue
            self.waits.pop(key, None)
            drop_offer(key)
            if a == "identify":
                try:
                    identify(self.adb, p, out=lambda m: None)
                except AppError:
                    pass
                self.offer(p, latest_app())          # ask again after the phone showed itself
            elif a == "install":
                threading.Thread(target=self.install, args=(p, latest_app()), daemon=True).start()
            else:                                    # "later" (Not now) or "timeout" (nobody answered)
                remember(p, snooze_until=time.time() + self.snooze)
                self.log("app-watch", phone=p["model"], offer=a)

    def unplugged(self, serials):
        """A phone that left takes its waiting offer with it (the popup closes by itself)."""
        for key, o in list(load_json(offer_path(), {}).items()):
            if o.get("serial") in serials:
                drop_offer(key)
                self.waits.pop(key, None)

    # Look at every connected phone once.
    def scan(self):
        try:
            found = [x for x in phones(self.adb) if x["state"] == "device"]
        except AppError as e:
            self.log("app-watch-error", error=str(e))
            return set()
        for p in found:
            threading.Thread(target=self.handle, args=(p,), daemon=True).start()
        return {t["serial"] for p in found for t in p["transports"]}

    # The service: scan for phones and watch for answers until stopped.
    def run(self):
        self.start_server()
        self.log("app-watch", state="start", adb=self.adb.path)
        stop = threading.Event()

        def answer_loop():
            last_scan = time.monotonic()
            while not stop.is_set():
                self.answers()
                if time.monotonic() - last_scan > self.recheck:   # a new release while the phone stays plugged in
                    last_scan = time.monotonic()
                    self.scan()
                time.sleep(tune("ANSWER_POLL", 2))

        threading.Thread(target=answer_loop, daemon=True).start()
        seen = set()
        try:
            while True:
                for serials in self.frames():
                    new, gone = serials - seen, seen - serials
                    seen = serials
                    if gone:
                        self.unplugged(gone)
                    if new:
                        time.sleep(tune("SETTLE", 2))      # let the phone finish connecting
                        self.scan()
                # track-devices ended (adb server restarted): wait and start again
                time.sleep(5)
                self.start_server()
        finally:
            stop.set()


def start_watcher(log):
    """From the updater service: the watcher in a daemon thread, when this computer has adb and the watcher is on.
    -> thread or None."""
    if not app_settings()["watch"] or os.environ.get("MCPGW_NO_APP_WATCH"):
        return None
    # Only the real install's updater watches phones: an updater started on a test home (tests/live_*.py run real
    # updaters) must never touch a phone that happens to be plugged into this computer.
    if os.path.realpath(home()) != os.path.realpath(os.path.expanduser("~/.mcp-gateway")):
        return None
    path = find_adb()
    if not path:
        return None

    def loop():
        while True:
            try:
                Watcher(log, Adb(path)).run()
            except Exception as e:  # noqa: BLE001 - the updater service must keep running
                log("app-watch-error", error=f"{type(e).__name__}: {e}")
            time.sleep(60)

    t = threading.Thread(target=loop, name="app-watch", daemon=True)
    t.start()
    return t


# ---------------------------------------------------------------------------------------------------- command line

def _live(msg, live=False):
    if live and sys.stdout.isatty():
        print("\r" + msg.ljust(100), end="", flush=True)
    elif not live:
        print(("\n" if sys.stdout.isatty() else "") + msg, flush=True)


def _confirm(question, yes):
    if yes:
        return True
    if not sys.stdin.isatty():
        raise AppError("a first install needs a yes: run it in a terminal, or add --yes")
    return input(f"{question} [y/N] ").strip().lower() in ("y", "yes")


# `app list`: the phones and the app version on each.
def cmd_list(adb, a):
    found = phones(adb)
    app, err = None, None
    if "--offline" not in a:
        try:
            app = latest_app()
        except AppError as e:
            err = str(e)
    rows = []
    for i, p in enumerate(found, 1):
        if p["state"] != "device":
            upd = state_message(p)
        elif p.get("app_code") is None:
            upd = "not installed: mcp-gateway app install " + str(i)
        elif not app:
            upd = "?"
        elif p["app_code"] < app["code"]:
            upd = f"update to {app['version']}: mcp-gateway app update {i}"
        elif p["app_code"] == app["code"]:
            upd = "up to date"
        else:
            upd = "newer than the release"
        rows.append({"n": i, "model": p["model"], "serial": p.get("hw") or p["serial"], "link": p["link"],
                     "android": f"{p.get('android')} (API {p.get('sdk')})" if p.get("sdk") else "?",
                     "app": p.get("app_version") or ("not installed" if p["state"] == "device" else "?"),
                     "update": upd})
        if p["state"] == "device":
            remember(p)
    offers = load_json(offer_path(), {})
    if "--json" in a:
        print(json.dumps({"phones": rows, "release": app, "release_error": err, "offers": offers}, indent=2))
        return
    if not rows:
        print(no_phone_message(found))
    for r in rows:
        print(f"{r['n']}. {r['model']}  serial {r['serial']}  {r['link']}  Android {r['android']}\n"
              f"   Gateway app: {r['app']}  ->  {r['update']}")
    if app:
        print(f"latest release: Gateway {app['version']} ({human(app['size'])}, {app['tag']})")
    elif err:
        print(f"latest release: unknown ({err})")
    for k, o in offers.items():
        if o.get("state") == "waiting":
            print(f"waiting offer: install Gateway on {o.get('model')} (plugged in {o.get('at')}): mcp-gateway app install {o.get('hw') or o.get('serial')}")


# `app install` and `app update`.
def cmd_install(adb, a, update_only=False):
    yes = "--yes" in a or "-y" in a
    now = "--now" in a
    args = [x for x in a if not x.startswith("-")]
    found = phones(adb)
    if update_only and not args:
        # `update` / `update --all`: every connected phone that has the app
        targets = [p for p in found if p["state"] == "device" and p.get("app_code") is not None]
        if not targets:
            print("No connected phone has the Gateway app; a first install is: mcp-gateway app install PHONE")
            return 0
    else:
        targets = [pick(found, args[0] if args else None)]
    app = latest_app()
    apk = None
    bad = 0
    for p in targets:
        try:
            if p.get("app_code") is None:
                if update_only:
                    print(f"{p['model']}: the Gateway app is not installed; skipped (first install: mcp-gateway app install)")
                    continue
                if not _confirm(f"Install the Gateway app {app['version']} ({human(app['size'])}) on {p['model']} "
                                f"({p.get('hw') or p['serial']}, {p['link']})?", yes):
                    print("Nothing installed.")
                    continue
            elif p["app_code"] == app["code"]:
                print(f"{p['model']}: Gateway {p.get('app_version')} is up to date.")
                continue
            if not now and sudo_waiting(adb, p):
                raise AppError(f"a sudo approval is waiting on {p['model']}; an update would close it. Answer it "
                               "first, then run this again (or add --now).")
            apk = apk or download(app, progress=_live)
            install_on(adb, p, app, apk)
        except AppError as e:
            print(str(e))
            bad += 1
    return 1 if bad else 0


# `app forget`: drop what is remembered about a phone.
def cmd_forget(adb, a):
    args = [x for x in a if not x.startswith("-")]
    if not args:
        raise AppError("mcp-gateway app forget PHONE   (number, serial or model; see mcp-gateway app list)")
    sel = args[0]
    found = phones(adb)
    try:
        p = pick(found, sel)
        key, hw, serials, model = p["key"], p.get("hw", ""), [t["serial"] for t in p["transports"]], p["model"]
    except AppError:
        rec = {k: v for k, v in known().items() if sel in (k, v.get("hw")) or sel in v.get("serials", [])
               or sel.lower() == str(v.get("model", "")).lower()}
        if len(rec) != 1:
            raise AppError(f"no phone matches {sel!r} here (connected or remembered)")
        key, v = next(iter(rec.items()))
        hw, serials, model = v.get("hw", ""), v.get("serials", []), v.get("model", "phone")
    for s in serials:
        if ":" in s or "_adb-tls-connect" in s:
            r = adb.run("disconnect", s, timeout=10)
            print(f"adb disconnect {s}: {(r.stdout + r.stderr).strip() or 'done'}")
    n = forget_known_host(hw) if hw else 0
    print(f"removed {n} pairing record(s) of {model} from ~/.android/adb_known_hosts.pb" if hw else
          "no hardware serial known for it: adb's pairing records were left alone")
    with _state_lock:
        st = known()
        st.pop(key, None)
        write_atomic(app_dir("phones.json"), json.dumps(st, indent=2, sort_keys=True))
    drop_offer(key)
    print(f"Forgot {model}. The Gateway app stays on the phone. To also remove this computer on the phone: Developer "
          "options > Wireless debugging > Paired devices (or Revoke USB debugging authorizations).")


# The `mcp-gateway app` commands.
def cli(a, print_qr=None):
    sub = a[0] if a else "list"
    rest = a[1:]
    if sub in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    try:
        adb = Adb()
        if sub == "list":
            cmd_list(adb, rest)
        elif sub == "identify":
            identify(adb, pick(phones(adb), next((x for x in rest if not x.startswith("-")), None)))
        elif sub == "install":
            return cmd_install(adb, rest)
        elif sub == "update":
            return cmd_install(adb, rest, update_only=True)
        elif sub == "pair":
            if "--code" in rest:
                args = [x for x in rest if not x.startswith("-")]
                if len(args) >= 2:
                    addr, code = args[0], args[1]
                else:
                    print("On the phone: Developer options > Wireless debugging > Pair device with pairing code.")
                    addr = input("IP address & Port shown there (like 192.168.1.20:37123): ").strip()
                    code = input("Wi-Fi pairing code (6 digits): ").strip()
                if not re.fullmatch(r"[0-9A-Za-z.:\[\]-]+:\d{2,5}", addr) or not re.fullmatch(r"\d{6}", code):
                    raise AppError("that is not HOST:PORT and a 6-digit code")
                pair_and_connect(adb, addr, code)
            else:
                if print_qr is None:
                    raise AppError("no QR printer here; use: mcp-gateway app pair --code")
                pair_qr(adb, print_qr)
        elif sub == "forget":
            cmd_forget(adb, rest)
        elif sub == "watch":
            def log(step, **kv):
                print(time.strftime("%F %T"), step, " ".join(f"{k}={v}" for k, v in kv.items()), flush=True)
            Watcher(log, adb).run()
        else:
            raise AppError("mcp-gateway app list | identify | install | update | pair | forget | watch  (see: mcp-gateway app help)")
    except AppError as e:
        print(str(e), file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nstopped", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(cli(sys.argv[1:]))
