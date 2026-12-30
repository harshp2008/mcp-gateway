#!/usr/bin/env python3
"""devwatch: a local HINT of "the user is chatting with an AI web app on THIS computer right now".

It never reads content, never sniffs packets and needs no root. On Linux it looks at:
  - established TCP and connected UDP (QUIC) sockets that belong to a browser or Claude Desktop process of
    this user and go to one of the AI hosts (claude.ai, anthropic.com, gemini.google.com, + settings), and
    whether their TCP byte counters moved during the last window (`ss -tinpH`, `ss -uanpH`);
  - how long since the last keyboard/mouse input: GNOME's org.gnome.Mutter.IdleMonitor over D-Bus (works on
    Wayland), else logind's IdleHint; if neither works the signal is dropped and `doctor` says so;
  - whether a browser opened the gateway's own host recently (the sign-in page).
It does NOT use foreground-window detection (unreliable on Wayland).

What leaves the computer (to the hub, over the authenticated device channel): {"kind": "hint", "score": 0..1,
"signals": [names from SIGNALS], "os": "linux"}. No host names, no URLs, no addresses, no content.
A hint never runs anything by itself: the hub only uses a clear winner as the default device, and every
result says where it ran.
"""
import json, os, re, shutil, socket, subprocess, sys, time

AI_HOSTS = ["claude.ai", "anthropic.com", "gemini.google.com"]
AI_PROCS = {"chrome", "chromium", "chromium-browse", "google-chrome", "brave", "brave-browser", "msedge",
            "microsoft-edge", "firefox", "firefox-bin", "librewolf", "vivaldi-bin", "opera", "claude-desktop",
            "claude", "electron"}
# Every signal name that may ever be sent. Nothing else leaves the computer.
SIGNALS = ("ai-connection", "ai-quic", "ai-busy", "input-recent", "input-idle", "gateway-page-seen")
PAYLOAD_KEYS = {"kind", "score", "signals", "os"}
BUSY_BYTES = 2048          # byte-counter change in one window that counts as "busy"
RECENT_INPUT_S = 90        # input within this many seconds = the user is at this computer
IDLE_INPUT_S = 600         # no input for this long = probably not this computer
GATEWAY_SEEN_S = 600


class Watch:
    """One OS implementation. sample() returns raw local facts (never sent); available() says which signals
    work here, in plain words, for doctor."""
    os_name = "unknown"

    # Which signals can be read here, with the reason for each that cannot.
    def available(self):
        return {"all": f"not supported on {sys.platform} yet (only Linux is implemented)"}

    # One reading of the signals.
    def sample(self):
        return None


class UnsupportedWatch(Watch):
    """Windows / macOS: a slot for a later implementation. Reports nothing (the hub then uses popups)."""
    def __init__(self, os_name):
        self.os_name = os_name


def _resolve(hosts, cache, ttl=300):
    now = time.time()
    if cache.get("t", 0) + ttl > now and cache.get("hosts") == hosts:
        return cache["ips"]
    ips = set()
    for h in hosts:
        for name in (h, "www." + h):
            try:
                for fam, _, _, _, addr in socket.getaddrinfo(name, 443, proto=socket.IPPROTO_TCP):
                    ips.add(addr[0])
            except OSError:
                pass
    cache.update(t=now, hosts=list(hosts), ips=ips)
    return ips


_SOCK_RE = re.compile(r"^(\S+)\s+\d+\s+\d+\s+(\S+)\s+(\S+)(.*)$")
_USERS_RE = re.compile(r'\("([^"]+)",pid=(\d+)')


def _peer_ip(peer):
    host = peer.rsplit(":", 1)[0]
    if host.startswith("[") and host.endswith("]"):
        host = host[1:-1]
    if host.startswith("::ffff:"):
        host = host[7:]
    return host.split("%")[0]


def parse_ss(text, with_info):
    """Parse `ss -tinpH` / `ss -uanpH` output into [{proc, peer_ip, bytes}] (bytes = sent+received or None)."""
    out = []
    cur = None
    for line in text.splitlines():
        if with_info and line[:1] in ("\t", " ") and cur is not None:
            sent = re.search(r"\bbytes_sent:(\d+)", line)
            recv = re.search(r"\bbytes_received:(\d+)", line)
            if sent or recv:
                cur["bytes"] = int(sent.group(1) if sent else 0) + int(recv.group(1) if recv else 0)
            continue
        m = _SOCK_RE.match(line.strip())
        if not m:
            cur = None
            continue
        state, _local, peer, rest = m.groups()
        u = _USERS_RE.search(rest)
        cur = {"state": state, "peer_ip": _peer_ip(peer), "proc": u.group(1) if u else "", "bytes": None,
               "key": f"{u.group(2) if u else ''}|{peer}|{_local}"}
        out.append(cur)
    return out


# Signals on Linux: connections to AI sites and how long since the owner touched the computer.
class LinuxWatch(Watch):
    os_name = "linux"

    def __init__(self, ai_hosts=None, gateway_host="", run=None):
        self.ai_hosts = list(ai_hosts or AI_HOSTS)
        self.gateway_host = gateway_host
        self.run = run or (lambda cmd: subprocess.run(cmd, capture_output=True, text=True, timeout=5))
        self._cache, self._gwcache = {}, {}
        self._last_bytes = {}
        self._gateway_seen_at = 0.0
        self._idle_how = None

    # --- input idle time (Wayland-safe) ---
    def idle_seconds(self):
        """Seconds since the last input, or None when no method works here."""
        if shutil.which("gdbus"):
            try:
                r = self.run(["gdbus", "call", "--session", "--dest", "org.gnome.Mutter.IdleMonitor",
                              "--object-path", "/org/gnome/Mutter/IdleMonitor/Core",
                              "--method", "org.gnome.Mutter.IdleMonitor.GetIdletime"])
                m = re.search(r"uint64 (\d+)", r.stdout or "")
                if r.returncode == 0 and m:
                    self._idle_how = "gnome-idle-monitor"
                    return int(m.group(1)) / 1000.0
            except (OSError, subprocess.SubprocessError):
                pass
        sid = os.environ.get("XDG_SESSION_ID")
        if sid and shutil.which("loginctl"):
            try:
                r = self.run(["loginctl", "show-session", sid, "-p", "IdleHint", "-p", "IdleSinceHint"])
                hint = re.search(r"IdleHint=(yes|no)", r.stdout or "")
                since = re.search(r"IdleSinceHint=(\d+)", r.stdout or "")
                if r.returncode == 0 and hint:
                    self._idle_how = "logind"
                    if hint.group(1) == "no":
                        return 0.0
                    if since and int(since.group(1)) > 0:
                        return max(0.0, time.time() - int(since.group(1)) / 1e6)
                    return float(IDLE_INPUT_S)
            except (OSError, subprocess.SubprocessError):
                pass
        self._idle_how = None
        return None

    # Which of those work on this computer.
    def available(self):
        av = {}
        av["connections"] = "ok (ss)" if shutil.which("ss") else "MISSING: the `ss` command (package iproute2)"
        idle = self.idle_seconds()
        av["input idle time"] = (f"ok ({self._idle_how})" if idle is not None else
                                 "not available here (no GNOME idle monitor, no logind idle hint): this signal is skipped")
        av["foreground window"] = "not used (unreliable on Wayland, by design)"
        return av

    def sample(self):
        """Raw local facts. Kept on this computer; only score() and its signal names are sent."""
        ips = _resolve(self.ai_hosts, self._cache)
        gw_ips = _resolve([self.gateway_host], self._gwcache) if self.gateway_host else set()
        facts = {"ai_tcp": 0, "ai_udp": 0, "busy_bytes": 0, "idle_s": None, "gateway_seen_s": None}
        if shutil.which("ss"):
            try:
                tcp = parse_ss(self.run(["ss", "-tinpH", "state", "established"]).stdout or "", True)
            except (OSError, subprocess.SubprocessError):
                tcp = []
            try:
                udp = parse_ss(self.run(["ss", "-uanpH"]).stdout or "", False)
            except (OSError, subprocess.SubprocessError):
                udp = []
            now_bytes = {}
            for s in tcp:
                if s["proc"] not in AI_PROCS:
                    continue
                if s["peer_ip"] in ips:
                    facts["ai_tcp"] += 1
                    if s["bytes"] is not None:
                        now_bytes[s["key"]] = s["bytes"]
                        prev = self._last_bytes.get(s["key"])
                        if prev is not None and s["bytes"] > prev:
                            facts["busy_bytes"] += s["bytes"] - prev
                if s["peer_ip"] in gw_ips:
                    self._gateway_seen_at = time.time()
            for s in udp:
                if s["proc"] in AI_PROCS and s["state"] == "ESTAB" and s["peer_ip"] in ips:
                    facts["ai_udp"] += 1
            self._last_bytes = now_bytes
        facts["idle_s"] = self.idle_seconds()
        if self._gateway_seen_at:
            facts["gateway_seen_s"] = time.time() - self._gateway_seen_at
        return facts


def score(facts):
    """facts -> (score 0..1, [signal names]). Pure function: unit-tested."""
    if not facts:
        return 0.0, []
    sig = []
    s = 0.0
    if facts.get("ai_tcp", 0) > 0:
        sig.append("ai-connection")
        s += 0.35
    if facts.get("ai_udp", 0) > 0:
        sig.append("ai-quic")
        s += 0.35 if "ai-connection" not in sig else 0.05
    if facts.get("busy_bytes", 0) >= BUSY_BYTES:
        sig.append("ai-busy")
        s += 0.3
    idle = facts.get("idle_s")
    if idle is not None:
        if idle <= RECENT_INPUT_S:
            sig.append("input-recent")
            s += 0.2
        elif idle >= IDLE_INPUT_S:
            sig.append("input-idle")
            s -= 0.4
    gw = facts.get("gateway_seen_s")
    if gw is not None and gw <= GATEWAY_SEEN_S:
        sig.append("gateway-page-seen")
        s += 0.1
    if not ({"ai-connection", "ai-quic"} & set(sig)):
        s = min(s, 0.2)    # no AI connection at all: never more than "unlikely"
    return round(max(0.0, min(1.0, s)), 2), sig


def payload(sc, signals, os_name):
    """The ONLY thing sent to the hub."""
    p = {"kind": "hint", "score": float(sc), "signals": [x for x in signals if x in SIGNALS], "os": os_name}
    assert set(p) == PAYLOAD_KEYS
    return p


# The watcher for this operating system.
def make_watch(ai_hosts=None, gateway_host=""):
    if sys.platform.startswith("linux"):
        return LinuxWatch(ai_hosts, gateway_host)
    if sys.platform.startswith("win"):
        return UnsupportedWatch("windows")
    if sys.platform == "darwin":
        return UnsupportedWatch("macos")
    return UnsupportedWatch(sys.platform)


def run_loop(report, watch, interval=10.0, report_every=20.0, once=False, log=print):
    """Sample every `interval` s; send the best score of the last window every `report_every` s."""
    best, best_sig, last_sent = 0.0, [], 0.0
    while True:
        facts = watch.sample()
        sc, sig = score(facts)
        if sc >= best:
            best, best_sig = sc, sig
        if once or time.time() - last_sent >= report_every:
            if facts is not None:
                p = payload(best, best_sig, watch.os_name)
                try:
                    report(p)
                except Exception as e:  # noqa: BLE001 - a hint is optional; never crash the loop
                    log(f"devwatch: report failed: {e}")
            best, best_sig, last_sent = 0.0, [], time.time()
            if once:
                return sc, sig
        time.sleep(interval)


if __name__ == "__main__":
    w = make_watch()
    print(json.dumps({"available": w.available(), "sample": w.sample(), "score": score(w.sample())}, indent=2))
