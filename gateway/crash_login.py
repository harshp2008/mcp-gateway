"""Safe log-in after a crash: the pieces the sudo broker uses (docs/plans/safe-login.md, docs/REBOOT.md).

Stdlib only, deployed beside sudo_broker.py (same folder). Nothing here starts a request or touches the system: the
broker calls these.

  verify(spki_der, message, der_sig)      ECDSA P-256 / SHA-256 signature check (the phone's Android Keystore key)
  parse_spki(der)                         public key bytes (X.509 SubjectPublicKeyInfo) -> point, or ValueError
  key_id(spki_der)                        short id of a key: first 16 hex of SHA-256(SPKI)
  signed_text(laptop, rid, nonce, decision, expires_at)   the exact text the phone signs
  owner_logged_in(sessions, user)         is the owner in a graphical session (from loginctl)
  find_session_crash(entries, since)      newest shell/session crash in the user journal entries
  Ledger                                  boot ledger: did the previous boot end cleanly; incidents already asked
  EventLog                                crash events for monitoring agents (docs/AGENT-EVENTS.md), with cursors

The verifier is a plain textbook implementation (affine coordinates, Python ints). It handles only public data (key,
message, signature), so its timing leaks nothing secret.
"""
import hashlib
import secrets
import threading
import json
import os
import re
import time

# ---- P-256 (secp256r1), FIPS 186-4 / SEC 2 ----------------------------------------------------------------------
P = 0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
A = P - 3
B = 0x5ac635d8aa3a93e7b3ebbd55769886bc651d06b0cc53b0f63bce3c3e27d2604b
N = 0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
G = (0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
     0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)
# DER prefix of an uncompressed P-256 SubjectPublicKeyInfo (id-ecPublicKey, prime256v1), what Android's
# PublicKey.getEncoded() gives
SPKI_PREFIX = bytes.fromhex("3059301306072a8648ce3d020106082a8648ce3d030107034200")


def on_curve(pt):
    x, y = pt
    return 0 <= x < P and 0 <= y < P and (y * y - (x * x * x + A * x + B)) % P == 0


def _add(p1, p2):
    if p1 is None:
        return p2
    if p2 is None:
        return p1
    x1, y1 = p1
    x2, y2 = p2
    if x1 == x2:
        if (y1 + y2) % P == 0:
            return None
        lam = (3 * x1 * x1 + A) * pow(2 * y1, -1, P) % P
    else:
        lam = (y2 - y1) * pow(x2 - x1, -1, P) % P
    x3 = (lam * lam - x1 - x2) % P
    return x3, (lam * (x1 - x3) - y1) % P


def _mul(k, pt):
    out = None
    while k:
        if k & 1:
            out = _add(out, pt)
        pt = _add(pt, pt)
        k >>= 1
    return out


def parse_spki(der):
    if not isinstance(der, (bytes, bytearray)) or len(der) != len(SPKI_PREFIX) + 65 or \
            not der.startswith(SPKI_PREFIX) or der[len(SPKI_PREFIX)] != 4:
        raise ValueError("not an uncompressed P-256 public key")
    raw = der[len(SPKI_PREFIX) + 1:]
    pt = (int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big"))
    if not on_curve(pt):
        raise ValueError("point is not on P-256")
    return pt


def _der_int(b, i):
    if i + 2 > len(b) or b[i] != 0x02:
        raise ValueError("bad DER integer")
    n = b[i + 1]
    if n == 0 or n > 33 or i + 2 + n > len(b):
        raise ValueError("bad DER integer length")
    v = b[i + 2:i + 2 + n]
    if v[0] & 0x80 or (n > 1 and v[0] == 0 and not v[1] & 0x80):
        raise ValueError("non-minimal DER integer")
    return int.from_bytes(v, "big"), i + 2 + n


def parse_der_sig(sig):
    if not isinstance(sig, (bytes, bytearray)) or len(sig) < 8 or sig[0] != 0x30 or sig[1] != len(sig) - 2:
        raise ValueError("bad DER signature")
    r, i = _der_int(sig, 2)
    s, i = _der_int(sig, i)
    if i != len(sig):
        raise ValueError("trailing bytes in signature")
    return r, s


def verify(spki_der, message, der_sig):
    """True only for a valid ECDSA P-256 SHA-256 signature of `message` (bytes) by the key `spki_der`."""
    try:
        q = parse_spki(spki_der)
        r, s = parse_der_sig(der_sig)
    except ValueError:
        return False
    if not (1 <= r < N and 1 <= s < N):
        return False
    e = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, -1, N)
    pt = _add(_mul(e * w % N, G), _mul(r * w % N, q))
    return pt is not None and pt[0] % N == r


def key_id(spki_der):
    return hashlib.sha256(spki_der).hexdigest()[:16]


def signed_text(laptop, rid, nonce, decision, expires_at):
    return "\n".join(["mcpgw-crash-login-v1", laptop, rid, nonce, decision, str(int(expires_at))]).encode()


# ---- detection ----------------------------------------------------------------------------------------------------
GREETERS = ("gdm", "gdm3", "sddm", "lightdm", "greeter", "_greetd")


def owner_logged_in(sessions, user):
    """sessions: dicts with Name, Type, Class, State, Seat (loginctl show-session). True when `user` has a graphical
    session (or any user-class session on a seat) that is not closing."""
    for s in sessions:
        if s.get("Name") != user or s.get("State") == "closing":
            continue
        if s.get("Class") == "greeter" or s.get("Name") in GREETERS:
            continue
        if s.get("Type") in ("x11", "wayland", "mir") or (s.get("Seat") and s.get("Class") == "user"):
            return True
    return False


# A shell or session unit of the user manager dying, as the user journal shows it (25 Dec 2026 11:45:38 on Main
# laptop: "org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP"). A plain log-out stops
# these units ("Stopped ..."), it never makes them fail, so a log-out is never taken for a crash.
# Ubuntu 26.04 names the unit after the session ("org.gnome.Shell@ubuntu.service", old laptop 30 Dec 2026), so any
# instance name counts, not only wayland/x11.
SHELL_UNIT = r"(org\.gnome\.Shell@[\w.-]+\.service|gnome-shell-(wayland|x11)\.service|plasma-kwin_(wayland|x11)\.service|plasma-plasmashell\.service)"
SESSION_UNIT = r"(gnome-session-[\w@.-]+\.(service|target)|plasma-[\w@.-]+\.service)"
CRASH_RES = [
    re.compile(SHELL_UNIT + r": Main process exited, code=(dumped|killed)"),
    re.compile(SHELL_UNIT + r": Failed with result '(core-dump|signal|oom-kill|watchdog|exit-code|timeout)'"),
    re.compile(SESSION_UNIT + r": Main process exited, code=(dumped|killed)"),
    re.compile(SESSION_UNIT + r": Failed with result '(core-dump|signal|oom-kill|watchdog)'"),
]
SHELL_CRASH_TEXT = re.compile(r"GNOME Shell crashed with signal (\d+)")


def find_session_crash(entries, since=0.0):
    """entries: user-journal records (dicts with MESSAGE, __REALTIME_TIMESTAMP in µs, SYSLOG_IDENTIFIER). The newest
    crash after `since` (epoch s) as {"at", "text", "line"}, or None."""
    best = None
    for e in entries:
        msg = e.get("MESSAGE")
        if isinstance(msg, list):
            try:
                msg = bytes(msg).decode(errors="replace")
            except (TypeError, ValueError):
                continue
        if not isinstance(msg, str):
            continue
        try:
            at = int(e.get("__REALTIME_TIMESTAMP", "0")) / 1e6
        except ValueError:
            continue
        if at <= since:
            continue
        hit = None
        if e.get("SYSLOG_IDENTIFIER") == "systemd" and any(r.search(msg) for r in CRASH_RES):
            hit = "GNOME crashed" if ("gnome" in msg.lower()) else "the desktop crashed"
        elif SHELL_CRASH_TEXT.search(msg) and e.get("SYSLOG_IDENTIFIER") in ("gnome-shell", None):
            hit = "GNOME crashed"
        if hit and (best is None or at > best["at"]):
            best = {"at": at, "text": f"{hit} at {time.strftime('%H:%M', time.localtime(at))}", "line": msg[:300]}
    return best


def parse_journal_json(text):
    out = []
    for ln in text.splitlines():
        ln = ln.strip()
        if not ln:
            continue
        try:
            out.append(json.loads(ln))
        except ValueError:
            continue
    return out


SHUTDOWN_RE = re.compile(r"(Reached target .*(System Shutdown|Power-Off|System Reboot|Final Step)|"
                         r"systemd-shutdown|Journal stopped|Shutting down\.)")


def clean_end_in_journal(text):
    """True if the tail of a boot's journal shows a normal shutdown, False if it clearly does not, None if empty."""
    if not text.strip():
        return None
    return bool(SHUTDOWN_RE.search(text))


class Ledger:
    """~/.mcp-gateway/boots.json: one record per boot (start, clean_stop) and the crash incidents already handled.
    The broker marks clean_stop when it is stopped (SIGTERM: a shutdown, a restart, an update). A boot whose record
    has no clean_stop ended without that: a kernel crash, a power cut or a watchdog reset."""

    KEEP = 20

    def __init__(self, path):
        self.path = path
        try:
            with open(path) as f:
                self.d = json.load(f)
        except (OSError, ValueError):
            self.d = {}
        self.d.setdefault("boots", [])
        self.d.setdefault("handled", [])
        self.d.setdefault("closed", [])        # 0.1.6: someone logged in after it (never logged in again for it)

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w") as f:
            json.dump(self.d, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)

    def start(self, boot_id, t=None):
        """Record this boot (idempotent). Returns the previous boot's record (or None)."""
        boots = self.d["boots"]
        prev = None
        cur = next((b for b in boots if b["id"] == boot_id), None)
        if cur is None:
            prev = boots[-1] if boots else None
            boots.append({"id": boot_id, "start": t or time.time(), "clean_stop": False})
        else:
            i = boots.index(cur)
            prev = boots[i - 1] if i else None
            cur["clean_stop"] = False          # running again in this boot
        self.d["boots"] = boots[-self.KEEP:]
        self.save()
        return prev

    def stop(self, boot_id):
        for b in self.d["boots"]:
            if b["id"] == boot_id:
                b["clean_stop"] = True
        self.save()

    def previous(self, boot_id):
        boots = self.d["boots"]
        for i, b in enumerate(boots):
            if b["id"] == boot_id:
                return boots[i - 1] if i else None
        return boots[-1] if boots else None

    def handled(self, incident):
        return incident in self.d["handled"]

    def mark(self, incident):
        if incident not in self.d["handled"]:
            self.d["handled"] = (self.d["handled"] + [incident])[-50:]
            self.save()

    def close(self, incident):
        """Someone logged in after this incident (he did at the laptop, or a crash log-in worked): the crash watch
        never asks about it again, and an agent's ask never logs in for it again (docs/plans/safe-login.md 3.8)."""
        self.mark(incident)
        if incident not in self.d["closed"]:
            self.d["closed"] = (self.d["closed"] + [incident])[-50:]
            self.save()

    def closed(self, incident):
        return incident in self.d["closed"]


# ---- crash events for monitoring agents (docs/AGENT-EVENTS.md) ------------------------------------------------------
# What a watcher hears: the laptop's broker started (it booted, or the broker restarted), the laptop is at the login
# screen after a crash it detected, a crash log-in started or failed, and the owner is back. Events carry no secrets:
# no password, no token, no chat tag, no command. The shape follows the MCP events extension (SEP-3415): eventId, name,
# timestamp (ISO 8601), data, cursor.
EVENT_NAMES = ("laptop.started", "crash.at_login_screen", "crash.log_in_started", "crash.log_in_failed",
               "crash.recovered")


class EventLog:
    """~/.mcp-gateway/crash-events.json: the last KEEP events with a sequence number. A cursor is "<journal>.<seq>";
    the journal id changes only when the file is lost or damaged, so an old cursor is then seen as a gap (truncated),
    never silently mistaken for a position in the new log. Thread-safe; wait() blocks without polling."""

    KEEP = 200

    def __init__(self, path, clock=time.time):
        self.path, self.clock = path, clock
        self.cv = threading.Condition()
        try:
            with open(path) as f:
                d = json.load(f)
            if not (isinstance(d, dict) and isinstance(d.get("journal"), str) and isinstance(d.get("seq"), int)
                    and isinstance(d.get("events"), list)):
                raise ValueError("bad event log")
        except (OSError, ValueError):
            d = {"journal": secrets.token_hex(4), "seq": 0, "events": []}
        self.d = d

    def cursor(self):
        with self.cv:
            return f"{self.d['journal']}.{self.d['seq']}"

    def _save(self):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(self.d, f)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except OSError:
            pass                     # memory still has it; a watcher only loses history across a broker restart

    def emit(self, name, data, t=None):
        t = self.clock() if t is None else t
        with self.cv:
            self.d["seq"] += 1
            seq = self.d["seq"]
            ev = {"eventId": f"{self.d['journal']}-{seq}", "name": name,
                  "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + f".{int(t * 1000) % 1000:03d}Z",
                  "data": dict(data), "cursor": f"{self.d['journal']}.{seq}", "seq": seq, "time": t}
            self.d["events"] = (self.d["events"] + [ev])[-self.KEEP:]
            self._save()
            self.cv.notify_all()
        return ev

    def events(self):
        with self.cv:
            return list(self.d["events"])

    def _after(self, cursor):
        """(events after cursor, truncated). No cursor = start from now (nothing)."""
        if not cursor:
            return [], False
        j, _, n = str(cursor).partition(".")
        evs = self.d["events"]
        if j != self.d["journal"] or not n.isdigit() or int(n) > self.d["seq"]:
            return list(evs), True   # another log (lost or damaged file): everything we have, flagged
        n = int(n)
        first = evs[0]["seq"] if evs else self.d["seq"] + 1
        return [e for e in evs if e["seq"] > n], n < first - 1

    def wait(self, cursor, timeout, match=None):
        """Block up to timeout s for events after cursor (those match() accepts, if given).
        Returns (events, new_cursor, truncated). The cursor moves past events match() skips too."""
        end = self.clock() + max(0.0, float(timeout))
        if not cursor:
            cursor = self.cursor()
        trunc_any = False
        with self.cv:
            while True:
                evs, trunc = self._after(cursor)
                trunc_any = trunc_any or trunc
                hit = [e for e in evs if match is None or match(e)]
                new = f"{self.d['journal']}.{self.d['seq']}"
                if hit or self.clock() >= end:
                    return hit, new, trunc_any
                cursor = new          # skipped events stay skipped
                self.cv.wait(timeout=min(5.0, max(0.05, end - self.clock())))
