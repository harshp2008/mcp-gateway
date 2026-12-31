#!/usr/bin/env python3
"""The hub's own Tailscale key (optional, off until the owner gives it one): docs/TAILSCALE_HUB_KEY.md.

A small root service on the hub that holds a Tailscale OAuth client with the `devices:core` scope and does three
things with it, only when the Gateway app asks through its paired channel:

  approve      a new device of the owner that is waiting for approval (and, in the same tap, turn its key expiry off)
  key-expiry   turn key expiry off for a device that joined in the last hour
  remove       delete an old, offline copy of such a device (the app asks the user first)

Rules (checked on the hub, on a fresh device list, before every action; see `rules_*` below):
  - the device is the owner's own (Tailscale user = the owner, no tags, not shared in) and was made by the Gateway
    app (host name starting `gateway-`);
  - approve: it is waiting for approval and was added in the last 30 minutes;
  - key expiry: it was added in the last 60 minutes and is approved;
  - remove: the old copy has the same host name as such a device, is offline, is older, and is not that device.
The helper never creates keys, never sets tags and never touches any other device.

Who may ask: a request must come from a tailnet address of the owner's Tailscale user and carry the app's pairing
token for one of the hub's paired computers (`Authorization: Bearer`, `X-Mcpgw-Computer: <name>`). The helper checks
that token with that computer's sudo broker (`GET :8768/v1/whoami`, broker 0.1.9+). The computer is taken from the
hub's own list of paired computers, never from the request, so the token is only ever shown to the broker that issued
it.

The secret: `/etc/mcpgw-tskey/client.json`, root, mode 600, in a root-only folder; read by this service only. It is
never printed, logged, put in an argument or the environment, or sent anywhere except Tailscale's token endpoint.
Every action (and every refusal of an action) is a line in `/var/lib/mcpgw-tskey/actions.jsonl` (no secrets, no
tokens), and the app shows the newest ones.

Commands (as root; `mcp-gateway tailscale-key ...` runs them with sudo):
  set [--owner LOGIN] [--user USER] [--no-check]   store the client (asks for ID and secret, or reads two lines from
                                                   stdin), check it with Tailscale, install and start the service
  status                                           on or off, client ID start, owner, service, newest actions
  log [N]                                          the newest N actions
  update                                           copy this file again (after a gateway update) and restart
  wipe                                             stop the service and delete the stored secret
  serve                                            the service itself (systemd runs it)
"""
import datetime
import getpass
import hashlib
import ipaddress
import json
import os
import pwd
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERSION = "0.1.0"
PORT = 8769                         # on the hub's tailnet address only; the sudo broker has 8768
BROKER_PORT = 8768
SCOPE = "devices:core"              # the one scope asked for, whatever else the client may have
HOST_PREFIX = "gateway-"            # the Gateway app names its node gateway-<model> (EmbeddedTailnet.hostname)
APPROVE_WINDOW = 30 * 60            # a waiting device older than this is not approved from the app
RECENT_WINDOW = 60 * 60             # key expiry and old copies: devices added in the last hour
OFFLINE_FOR = 60                    # an old copy must have been away from the control server this long
LIST_CACHE = 5.0                    # the device list for the app's card; every action reads it fresh
VERIFY_CACHE = 60.0                 # a checked pairing token is trusted this long
REFUSALS_PER_MIN = 20               # failed sign-ins past this in a minute: 429 for the rest of the minute
LOG_KEEP = 1000
API_TIMEOUT = 15
TAILNET4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
ADMIN_MACHINES = "https://login.tailscale.com/admin/machines"
ADMIN_CREDENTIALS = "https://console.tailscale.com/admin/settings/trust-credentials"

# Test seams, only for an unprivileged process with MCPGW_TSKEY_TEST_ROOT set (tests/unit_ts_hubkey.py): every path
# moves under that folder, the API base and the whois answers come from files there. Root never uses them.
_TEST_ROOT = os.environ.get("MCPGW_TSKEY_TEST_ROOT") if os.geteuid() != 0 else None
_TESTING = bool(_TEST_ROOT)


def _p(path):
    return os.path.join(_TEST_ROOT, path.lstrip("/")) if _TESTING else path


CONF_DIR = _p("/etc/mcpgw-tskey")
SECRET = os.path.join(CONF_DIR, "client.json")
STATE = _p("/var/lib/mcpgw-tskey")
LOG = os.path.join(STATE, "actions.jsonl")
LIB = _p("/usr/local/lib/mcpgw-tskey")
UNIT = _p("/etc/systemd/system/mcpgw-tskey.service")
API = "https://api.tailscale.com"
TAILSCALE = shutil.which("tailscale") or "/usr/bin/tailscale"


def now():
    return time.time()


# ---------------------------------------------------------------- small helpers
def write_private(path, data):
    """Write `data` (bytes) to `path` as a root-only file (mode 600), atomically."""
    d = os.path.dirname(path)
    os.makedirs(d, mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def read_secret():
    """The stored client, or None. Refuses a file anyone but its owner could read or change."""
    try:
        fd = os.open(SECRET, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_mode & 0o077 or st.st_uid != os.geteuid():
            return None
        try:
            c = json.loads(f.read(65536))
        except ValueError:
            return None
    if not isinstance(c, dict) or not c.get("client_id") or not c.get("client_secret") or not c.get("owner"):
        return None
    return c


def wipe_secret():
    """Overwrite the stored secret, then delete it. True if there was one."""
    try:
        fd = os.open(SECRET, os.O_RDWR | os.O_NOFOLLOW)
    except OSError:
        return False
    try:
        size = os.fstat(fd).st_size
        os.write(fd, b"\0" * size)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.unlink(SECRET)
    return True


def log_action(entry):
    """One line per action or refused action. Never a secret or a token (the caller passes only names)."""
    entry = dict(entry)
    entry.setdefault("time", int(now()))
    os.makedirs(STATE, mode=0o700, exist_ok=True)
    line = (json.dumps(entry, sort_keys=True) + "\n").encode()
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOFOLLOW, 0o600)
    try:
        os.write(fd, line)
    finally:
        os.close(fd)
    try:
        if os.path.getsize(LOG) > LOG_KEEP * 600:
            lines = read_log(LOG_KEEP)
            write_private(LOG, b"".join((json.dumps(e, sort_keys=True) + "\n").encode() for e in lines))
    except OSError:
        pass


def read_log(limit=20):
    try:
        with open(LOG, "rb") as f:
            raw = f.read().splitlines()[-max(1, limit):]
    except OSError:
        return []
    out = []
    for r in raw:
        try:
            out.append(json.loads(r))
        except ValueError:
            pass
    return out


def parse_time(s):
    """Tailscale's RFC 3339 time (`2026-12-31T10:20:30Z`, maybe with fractions) as unix seconds, or None."""
    if not s or not isinstance(s, str) or s.startswith("0001-"):
        return None
    s = s.strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(\.\d+)?(Z|[+-]\d{2}:\d{2})$", s)
    if not m:
        return None
    tz = "+00:00" if m.group(3) == "Z" else m.group(3)
    try:
        return datetime.datetime.strptime(m.group(1) + tz.replace(":", ""), "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except ValueError:
        return None


def is_tailnet_ip(ip):
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a in TAILNET4 or a in TAILNET6 or (_TESTING and a.is_loopback)


# ---------------------------------------------------------------- the rules (pure, unit-tested)
def short_name(d):
    """The MagicDNS name's first label (`gateway-sm-x616b-1`), else the host name."""
    return (d.get("name") or "").split(".")[0] or d.get("hostname") or "?"


def is_ours(d, owner):
    """The owner's own Gateway-app device: their user, untagged, not shared in, host name gateway-..."""
    return (isinstance(d, dict) and str(d.get("user") or "").lower() == owner.lower() and not d.get("tags")
            and not d.get("isExternal") and str(d.get("hostname") or "").lower().startswith(HOST_PREFIX)
            and bool(d.get("nodeId")))


def age(d, t):
    c = parse_time(d.get("created"))
    return None if c is None else t - c


def offline(d, t):
    if d.get("connectedToControl"):
        return False
    seen = parse_time(d.get("lastSeen"))
    return seen is None or t - seen >= OFFLINE_FOR


def rules_approve(d, owner, t):
    """None when this device may be approved from the app, else the reason it may not."""
    if not is_ours(d, owner):
        return "not_yours"
    if d.get("authorized") is not False:
        return "already_approved"
    a = age(d, t)
    if a is None or a < -300 or a > APPROVE_WINDOW:
        return "too_old"
    return None


def rules_recent(d, owner, t):
    """None when this device joined in the last hour, is the owner's Gateway device and is approved."""
    if not is_ours(d, owner):
        return "not_yours"
    a = age(d, t)
    if a is None or a < -300 or a > RECENT_WINDOW:
        return "too_old"
    if d.get("authorized") is False:
        return "not_approved"
    return None


def old_copies(new, devices, owner, t):
    """Offline, older devices with the same host name as `new` (the copy left by a reinstall or cleared data)."""
    out = []
    nc = parse_time(new.get("created"))
    for o in devices:
        if (not is_ours(o, owner) or o.get("nodeId") == new.get("nodeId")
                or str(o.get("hostname") or "").lower() != str(new.get("hostname") or "").lower()
                or not offline(o, t)):
            continue
        oc = parse_time(o.get("created"))
        if nc is not None and oc is not None and oc >= nc:
            continue
        out.append(o)
    return out


def rules_remove(old, new, devices, owner, t):
    """None when `old` may be removed as an old copy of `new`."""
    why = rules_recent(new, owner, t)
    if why:
        return "new_" + why
    if old.get("nodeId") not in {o.get("nodeId") for o in old_copies(new, devices, owner, t)}:
        return "not_an_old_copy"
    return None


def view(d, devices, owner, t):
    """What the app sees of one recent device. Nothing about any other device of the tailnet."""
    return {"id": d.get("nodeId"), "name": short_name(d), "hostname": d.get("hostname"), "os": d.get("os"),
            "created": d.get("created"), "approved": d.get("authorized") is not False,
            "key_expiry_off": bool(d.get("keyExpiryDisabled")), "expires": d.get("expires"),
            "online": bool(d.get("connectedToControl")),
            "old_copies": [{"id": o.get("nodeId"), "name": short_name(o), "last_seen": o.get("lastSeen"),
                            "created": o.get("created")} for o in old_copies(d, devices, owner, t)]}


def card(devices, owner, t):
    """The app's card: devices waiting for approval (30 min) and devices that joined in the last hour."""
    waiting, recent = [], []
    for d in devices:
        if rules_approve(d, owner, t) is None:
            waiting.append(view(d, devices, owner, t))
        elif rules_recent(d, owner, t) is None:
            recent.append(view(d, devices, owner, t))
    return {"waiting": waiting, "recent": recent}


# ---------------------------------------------------------------- Tailscale's API
class ApiError(Exception):
    def __init__(self, message, http=0):
        super().__init__(message)
        self.http = http


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A redirect is an error: the secret, a token or a phone's pairing token never follows one to another host."""

    def redirect_request(self, *a, **k):
        return None


# no proxy from the environment, no redirects: requests go straight to Tailscale or to the computer's broker
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)


class Tailscale:
    """The OAuth client: one access token at a time (1 hour), in memory only."""

    def __init__(self, conf):
        self.conf = conf
        self.api = API
        if _TESTING and os.environ.get("MCPGW_TSKEY_TEST_API"):
            self.api = os.environ["MCPGW_TSKEY_TEST_API"].rstrip("/")
        self.tailnet = conf.get("tailnet") or "-"
        self._token = None
        self._token_until = 0.0
        self._list = (0.0, None)
        self.lock = threading.Lock()

    def _open(self, req):
        try:
            with OPENER.open(req, timeout=API_TIMEOUT) as r:
                body = r.read(4_000_000)
                return r.status, body
        except urllib.error.HTTPError as e:
            return e.code, e.read(65536)
        except (urllib.error.URLError, OSError) as e:
            raise ApiError("cannot reach Tailscale's API: " + type(e).__name__)

    def token(self):
        if self._token and now() < self._token_until:
            return self._token
        form = urllib.parse.urlencode({"client_id": self.conf["client_id"],
                                       "client_secret": self.conf["client_secret"],
                                       "grant_type": "client_credentials", "scope": SCOPE}).encode()
        req = urllib.request.Request(self.api + "/api/v2/oauth/token", data=form, method="POST",
                                     headers={"Content-Type": "application/x-www-form-urlencoded",
                                              "Accept": "application/json"})
        code, body = self._open(req)
        form = None
        if code != 200:
            # Tailscale's error text, never the request (which holds the secret)
            raise ApiError("Tailscale refused the hub's key (HTTP %d): %s" % (code, _err_text(body)), code)
        try:
            j = json.loads(body)
            tok, life = j["access_token"], int(j.get("expires_in") or 3600)
        except (ValueError, KeyError, TypeError):
            raise ApiError("Tailscale's token answer was not understood")
        self._token, self._token_until = tok, now() + max(60, life - 120)
        return tok

    def call(self, method, path, body=None):
        for attempt in (1, 2):
            data = None if body is None else json.dumps(body).encode()
            req = urllib.request.Request(self.api + "/api/v2" + path, data=data, method=method,
                                         headers={"Authorization": "Bearer " + self.token(),
                                                  "Accept": "application/json",
                                                  "Content-Type": "application/json"})
            code, raw = self._open(req)
            if code == 401 and attempt == 1:         # the token ended early (client rotated?): one new token
                self._token = None
                continue
            if code < 200 or code > 299:
                raise ApiError("Tailscale answered HTTP %d: %s" % (code, _err_text(raw)), code)
            try:
                return json.loads(raw) if raw.strip() else {}
            except ValueError:
                return {}
        raise ApiError("Tailscale refused the hub's token", 401)

    def devices(self, fresh=False):
        with self.lock:
            t, lst = self._list
            if not fresh and lst is not None and now() - t < LIST_CACHE:
                return lst
            j = self.call("GET", "/tailnet/%s/devices" % urllib.parse.quote(self.tailnet, safe="-"))
            lst = [d for d in (j.get("devices") or []) if isinstance(d, dict)]
            self._list = (now(), lst)
            return lst

    def forget_list(self):
        with self.lock:
            self._list = (0.0, None)

    def authorize(self, node_id):
        return self.call("POST", "/device/%s/authorized" % _id(node_id), {"authorized": True})

    def key_expiry_off(self, node_id):
        return self.call("POST", "/device/%s/key" % _id(node_id), {"keyExpiryDisabled": True})

    def delete(self, node_id):
        return self.call("DELETE", "/device/%s" % _id(node_id))


def _id(node_id):
    s = str(node_id or "")
    if not re.match(r"^[A-Za-z0-9_-]{1,64}$", s):
        raise ApiError("bad device id")
    return s


def _err_text(body):
    try:
        j = json.loads(body)
        return str(j.get("message") or j.get("error") or "")[:200]
    except (ValueError, AttributeError):
        return (body or b"")[:200].decode(errors="replace")


# ---------------------------------------------------------------- who is asking
def whois_login(ip):
    """The Tailscale login of the node at `ip` (its user), or None."""
    if _TESTING:
        try:
            with open(os.path.join(_TEST_ROOT, "whois.json")) as f:
                return json.load(f).get(ip)
        except (OSError, ValueError):
            return None
    try:
        out = subprocess.run([TAILSCALE, "whois", "--json", ip], capture_output=True, text=True, timeout=10)
        if out.returncode != 0:
            return None
        j = json.loads(out.stdout)
        if (j.get("Node") or {}).get("Tags"):
            return None                              # a tagged node has no user
        return (j.get("UserProfile") or {}).get("LoginName")
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def my_login():
    """This hub's own Tailscale login (the owner, when the hub is signed in as them), or None."""
    try:
        out = subprocess.run([TAILSCALE, "status", "--json", "--self"], capture_output=True, text=True, timeout=10)
        j = json.loads(out.stdout)
        uid = str(j["Self"]["UserID"])
        return (j.get("User") or {}).get(uid, {}).get("LoginName")
    except (OSError, ValueError, KeyError, TypeError, subprocess.TimeoutExpired):
        return None


def my_tailnet_ip():
    if _TESTING:
        return "127.0.0.1"
    try:
        out = subprocess.run([TAILSCALE, "ip", "-4"], capture_output=True, text=True, timeout=10)
        ip = out.stdout.split()[0] if out.returncode == 0 and out.stdout.split() else ""
        return ip if is_tailnet_ip(ip) else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def my_tailnet_ips():
    """Every tailnet address of this hub (IPv4 and IPv6); an empty set when Tailscale does not answer."""
    if _TESTING:
        try:
            with open(os.path.join(_TEST_ROOT, "self_ips.json")) as f:
                return set(json.load(f))
        except (OSError, ValueError, TypeError):
            return set()
    try:
        out = subprocess.run([TAILSCALE, "ip"], capture_output=True, text=True, timeout=10)
        return {ip for ip in out.stdout.split() if is_tailnet_ip(ip)} if out.returncode == 0 else set()
    except (OSError, subprocess.TimeoutExpired):
        return set()


def paired_computers(conf):
    """{name: host} of the computers paired to this hub, read from the gateway user's settings.json (data only)."""
    home = conf.get("gateway_home") or ""
    path = os.path.join(home, ".mcp-gateway", "settings.json")
    try:
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    except OSError:
        return {}
    with os.fdopen(fd, "rb") as f:
        st = os.fstat(f.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_size > 2_000_000:
            return {}
        try:
            s = json.loads(f.read())
        except ValueError:
            return {}
    out = {}
    for name, spec in ((s.get("devices") or {}) if isinstance(s, dict) else {}).items():
        try:
            host = urllib.parse.urlparse(str((spec or {}).get("url") or "")).hostname
        except ValueError:
            host = None
        if host:
            out[str(name)] = host
    return out


def tailnet_peer_ips(host):
    """A peer's tailnet addresses by its MagicDNS or host name, from `tailscale status` (for a hub whose system
    resolver does not ask MagicDNS)."""
    try:
        out = subprocess.run([TAILSCALE, "status", "--json"], capture_output=True, text=True, timeout=10)
        peers = (json.loads(out.stdout).get("Peer") or {}).values()
    except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
        return []
    h = host.lower().rstrip(".")
    for p in peers:
        names = {str(p.get("DNSName") or "").lower().rstrip("."), str(p.get("HostName") or "").lower()}
        if h in names or h.split(".")[0] == str(p.get("DNSName") or "").lower().split(".")[0]:
            return [ip for ip in (p.get("TailscaleIPs") or []) if is_tailnet_ip(ip)]
    return []


def broker_url(host):
    if _TESTING:
        try:
            with open(os.path.join(_TEST_ROOT, "brokers.json")) as f:
                return json.load(f)[host]
        except (OSError, ValueError, KeyError):
            return None
    try:
        ips = {a[4][0] for a in socket.getaddrinfo(host, BROKER_PORT, proto=socket.IPPROTO_TCP)}
    except OSError:
        ips = set()
    ips = sorted(ip for ip in ips if is_tailnet_ip(ip)) or tailnet_peer_ips(host)
    if not ips:
        return None                                  # only ever a tailnet address: the token stays on the tailnet
    ip = ips[0]
    return "http://%s:%d" % ("[%s]" % ip if ":" in ip else ip, BROKER_PORT)


class Gate:
    """Checks a request's pairing token with the broker that issued it; counts refusals."""

    def __init__(self, conf):
        self.conf = conf
        self.ok = {}                 # sha256(name + token) -> (phone, computer, until)
        self.refusals = []
        self.lock = threading.Lock()

    def limited(self):
        with self.lock:
            t = now()
            self.refusals = [r for r in self.refusals if t - r < 60]
            return len(self.refusals) >= REFUSALS_PER_MIN

    def refuse(self):
        with self.lock:
            self.refusals.append(now())

    def check(self, peer_ip, auth_header, computer):
        """(phone name, computer) or raises PermissionError(reason)."""
        owner = self.conf["owner"]
        if not is_tailnet_ip(peer_ip):
            raise PermissionError("not_tailnet")
        if (whois_login(peer_ip) or "").lower() != owner.lower():
            raise PermissionError("not_your_device")
        if not auth_header or not auth_header.startswith("Bearer ") or not computer:
            raise PermissionError("unauthorized")
        token = auth_header[7:].strip()
        key = hashlib.sha256((computer + "\0" + token).encode()).hexdigest()
        with self.lock:
            hit = self.ok.get(key)
            if hit and now() < hit[2]:
                return hit[0], hit[1]
        host = paired_computers(self.conf).get(computer)
        if not host:
            raise PermissionError("unknown_computer")
        url = broker_url(host)
        if not url:
            raise PermissionError("computer_not_on_tailnet")
        broker_ip = urllib.parse.urlparse(url).hostname
        if broker_ip in my_tailnet_ips():
            # the hub's settings.json belongs to the hub's own user: a chat there could point a "computer" at the
            # hub and answer for any token itself. A computer's broker is never on the hub.
            raise PermissionError("computer_is_hub")
        if (whois_login(broker_ip) or "").lower() != owner.lower():
            raise PermissionError("computer_not_yours")
        req = urllib.request.Request(url + "/v1/whoami", headers={"Authorization": "Bearer " + token,
                                                                  "Accept": "application/json"})
        try:
            with OPENER.open(req, timeout=8) as r:
                j = json.loads(r.read(65536) or b"{}")
        except urllib.error.HTTPError as e:
            raise PermissionError("token_rejected" if e.code in (401, 403) else
                                  "broker_too_old" if e.code == 404 else "broker_error")
        except (urllib.error.URLError, OSError, ValueError):
            raise PermissionError("broker_unreachable")
        if not j.get("ok") or j.get("service") != "mcpgw-sudo":
            raise PermissionError("token_rejected")
        phone = str(j.get("phone") or "phone")[:40]
        with self.lock:
            self.ok[key] = (phone, computer, now() + VERIFY_CACHE)
        return phone, computer


# ---------------------------------------------------------------- the service
class Service:
    def __init__(self, conf):
        self.conf = conf
        self.ts = Tailscale(conf)
        self.gate = Gate(conf)
        self.act_lock = threading.Lock()

    def find(self, devices, node_id):
        for d in devices:
            if d.get("nodeId") == node_id:
                return d
        return None

    def card(self):
        t = now()
        c = card(self.ts.devices(), self.conf["owner"], t)
        c.update({"ok": True, "enabled": True, "log": read_log(20)})
        return c

    def _log(self, action, d, who, result, **more):
        if d is not None and not is_ours(d, self.conf["owner"]):
            d = None                                 # the app shows this log: never another device's name
        e = {"action": action, "device": short_name(d) if d else None, "id": (d or {}).get("nodeId"),
             "by": {"phone": who[0], "computer": who[1], "from": who[2]}, "result": result}
        e.update(more)
        log_action(e)
        return e

    def approve(self, who, node_id, key_off):
        with self.act_lock:
            t = now()
            devices = self.ts.devices(fresh=True)
            d = self.find(devices, node_id)
            why = "no_such_device" if d is None else rules_approve(d, self.conf["owner"], t)
            if why:
                self._log("approve", d, who, "refused: " + why)
                return {"ok": False, "error": why}
            done = []
            try:
                self.ts.authorize(node_id)
                done.append("approved")
                self._log("approve", d, who, "ok")
                if key_off and not d.get("keyExpiryDisabled"):
                    self.ts.key_expiry_off(node_id)
                    done.append("key_expiry_off")
                    self._log("key-expiry-off", d, who, "ok")
            except ApiError as e:
                self._log("key-expiry-off" if done else "approve", d, who, "failed: " + str(e))
                return {"ok": False, "error": "tailscale", "message": str(e), "done": done}
            finally:
                self.ts.forget_list()
            return {"ok": True, "done": done, "device": short_name(d)}

    def key_off(self, who, node_id):
        with self.act_lock:
            t = now()
            devices = self.ts.devices(fresh=True)
            d = self.find(devices, node_id)
            why = "no_such_device" if d is None else rules_recent(d, self.conf["owner"], t)
            if why:
                self._log("key-expiry-off", d, who, "refused: " + why)
                return {"ok": False, "error": why}
            if d.get("keyExpiryDisabled"):
                return {"ok": True, "done": [], "device": short_name(d)}
            try:
                self.ts.key_expiry_off(node_id)
            except ApiError as e:
                self._log("key-expiry-off", d, who, "failed: " + str(e))
                return {"ok": False, "error": "tailscale", "message": str(e)}
            finally:
                self.ts.forget_list()
            self._log("key-expiry-off", d, who, "ok")
            return {"ok": True, "done": ["key_expiry_off"], "device": short_name(d)}

    def remove(self, who, old_id, new_id, confirmed):
        with self.act_lock:
            t = now()
            devices = self.ts.devices(fresh=True)
            old, new = self.find(devices, old_id), self.find(devices, new_id)
            if confirmed is not True:
                why = "not_confirmed"
            elif old is None or new is None:
                why = "no_such_device"
            else:
                why = rules_remove(old, new, devices, self.conf["owner"], t)
            if why:
                self._log("remove-old-copy", old, who, "refused: " + why, of=short_name(new) if new else None)
                return {"ok": False, "error": why}
            try:
                self.ts.delete(old_id)
            except ApiError as e:
                self._log("remove-old-copy", old, who, "failed: " + str(e), of=short_name(new))
                return {"ok": False, "error": "tailscale", "message": str(e)}
            finally:
                self.ts.forget_list()
            self._log("remove-old-copy", old, who, "ok", of=short_name(new))
            return {"ok": True, "done": ["removed"], "device": short_name(old)}


SERVICE = None


class Handler(BaseHTTPRequestHandler):
    server_version = "mcpgw-tskey/" + VERSION

    def log_message(self, *a):
        pass                                         # no request lines (they would carry nothing useful anyway)

    def _reply(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _who(self):
        """(phone, computer, caller node) after the checks, or None (the reply has been sent)."""
        peer = self.client_address[0]
        if not is_tailnet_ip(peer):
            self._reply(403, {"ok": False, "error": "not_tailnet"})
            return None
        if SERVICE.gate.limited():
            self._reply(429, {"ok": False, "error": "too_many_refusals", "retry_after": 60})
            return None
        try:
            phone, computer = SERVICE.gate.check(peer, self.headers.get("Authorization"),
                                                 (self.headers.get("X-Mcpgw-Computer") or "").strip()[:64])
        except PermissionError as e:
            SERVICE.gate.refuse()
            reason = str(e)
            log_action({"action": "refused-caller", "result": reason, "from": peer,
                        "computer": (self.headers.get("X-Mcpgw-Computer") or "")[:64]})
            self._reply(401 if reason in ("unauthorized", "token_rejected") else 403, {"ok": False, "error": reason})
            return None
        return phone, computer, peer

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path == "/v1/hello":
            if not is_tailnet_ip(self.client_address[0]):
                return self._reply(403, {"ok": False, "error": "not_tailnet"})
            return self._reply(200, {"service": "mcpgw-tskey", "version": VERSION, "enabled": True})
        if path == "/v1/devices":
            if self._who() is None:
                return
            try:
                return self._reply(200, SERVICE.card())
            except ApiError as e:
                return self._reply(200, {"ok": False, "error": "tailscale", "message": str(e),
                                         "enabled": True, "log": read_log(20)})
        self._reply(404, {"ok": False, "error": "not_found"})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path not in ("/v1/approve", "/v1/key-expiry", "/v1/remove"):
            return self._reply(404, {"ok": False, "error": "not_found"})
        who = self._who()
        if who is None:
            return
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > 4096:
            return self._reply(400, {"ok": False, "error": "bad_length"})
        try:
            body = json.loads(self.rfile.read(n) or b"{}")
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self._reply(400, {"ok": False, "error": "bad_json"})
        try:
            if path == "/v1/approve":
                r = SERVICE.approve(who, str(body.get("id") or ""), body.get("key_expiry_off") is True)
            elif path == "/v1/key-expiry":
                r = SERVICE.key_off(who, str(body.get("id") or ""))
            else:
                r = SERVICE.remove(who, str(body.get("id") or ""), str(body.get("of") or ""),
                                   body.get("confirmed"))
        except ApiError as e:
            r = {"ok": False, "error": "tailscale", "message": str(e)}
        self._reply(200, r)


def cmd_serve():
    global SERVICE
    conf = read_secret()
    if not conf:
        print("mcpgw-tskey: no Tailscale key stored (mcp-gateway tailscale-key set); nothing to do", flush=True)
        return 0
    SERVICE = Service(conf)
    if _TESTING:
        bind, port = "127.0.0.1", int(os.environ.get("MCPGW_TSKEY_TEST_PORT", "0"))
    else:
        port = PORT
        bind = None
        for _ in range(120):                         # Tailscale may come up after us
            bind = my_tailnet_ip()
            if bind:
                break
            time.sleep(5)
        if not bind:
            print("mcpgw-tskey: no tailnet address; not serving", flush=True)
            return 1
    srv = ThreadingHTTPServer((bind, port), Handler)
    srv.daemon_threads = True
    print("mcpgw-tskey %s: serving on %s:%d for %s" % (VERSION, bind, srv.server_address[1], conf["owner"]),
          flush=True)
    if _TESTING and os.environ.get("MCPGW_TSKEY_TEST_PORTFILE"):
        with open(os.environ["MCPGW_TSKEY_TEST_PORTFILE"], "w") as f:
            f.write(str(srv.server_address[1]))
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


# ---------------------------------------------------------------- admin commands (root)
UNIT_TEXT = """[Unit]
Description=MCP gateway: the hub's Tailscale key (approve, key expiry, old copies; docs/TAILSCALE_HUB_KEY.md)
After=network-online.target tailscaled.service
Wants=network-online.target

[Service]
ExecStart=/usr/bin/python3 -I {lib}/ts_hubkey.py serve
User=root
Restart=on-failure
RestartSec=10
UMask=0077
NoNewPrivileges=yes
ProtectSystem=strict
ReadWritePaths={state}
ProtectHome=read-only
PrivateTmp=yes
PrivateDevices=yes
ProtectKernelTunables=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
RestrictSUIDSGID=yes
LockPersonality=yes
CapabilityBoundingSet=
SystemCallArchitectures=native

[Install]
WantedBy=multi-user.target
"""


def _need_root():
    if not _TESTING and os.geteuid() != 0:
        print("This needs root: run it as  mcp-gateway tailscale-key ...  (it asks sudo), or with sudo.",
              file=sys.stderr)
        sys.exit(2)


def _systemctl(*args):
    if _TESTING:
        with open(os.path.join(_TEST_ROOT, "systemctl.log"), "a") as f:
            f.write(" ".join(args) + "\n")
        return 0
    return subprocess.run(["systemctl"] + list(args)).returncode


def _install_code():
    """Copy this file to the root-owned folder the service runs from (the user's copy could be changed by them)."""
    os.makedirs(LIB, mode=0o755, exist_ok=True)
    os.chmod(LIB, 0o755)
    dst = os.path.join(LIB, "ts_hubkey.py")
    tmp = dst + ".tmp"
    shutil.copyfile(os.path.realpath(__file__), tmp)
    os.chmod(tmp, 0o644)
    os.replace(tmp, dst)
    os.makedirs(os.path.dirname(UNIT), exist_ok=True)
    with open(UNIT + ".tmp", "w") as f:
        f.write(UNIT_TEXT.format(lib=LIB if not _TESTING else "/usr/local/lib/mcpgw-tskey",
                                 state=STATE if not _TESTING else "/var/lib/mcpgw-tskey"))
    os.chmod(UNIT + ".tmp", 0o644)
    os.replace(UNIT + ".tmp", UNIT)
    os.makedirs(STATE, mode=0o700, exist_ok=True)


def _gateway_user(arg):
    """The hub's gateway user (whose settings.json lists the paired computers)."""
    name = arg or os.environ.get("SUDO_USER") or pwd.getpwuid(os.getuid()).pw_name
    try:
        return pwd.getpwnam(name)
    except KeyError:
        print("No such user: %s" % name, file=sys.stderr)
        sys.exit(2)


def _read_client(no_tty_ok=True):
    if sys.stdin.isatty():
        print("From the Tailscale admin console (Settings > Trust credentials > the new OAuth client):")
        cid = input("Client ID: ").strip()
        sec = getpass.getpass("Client secret (not shown): ").strip()
    else:
        lines = sys.stdin.read(4096).splitlines()
        cid = lines[0].strip() if lines else ""
        sec = lines[1].strip() if len(lines) > 1 else ""
    return cid, sec


def cmd_set(args):
    _need_root()
    opts = {"--owner": None, "--user": None}
    no_check = "--no-check" in args
    i = 0
    while i < len(args):
        if args[i] in opts and i + 1 < len(args):
            opts[args[i]] = args[i + 1]
            i += 2
            continue
        if args[i] != "--no-check":
            print("Unknown option: %s" % args[i], file=sys.stderr)
            return 2
        i += 1
    user = _gateway_user(opts["--user"])
    owner = opts["--owner"] or (os.environ.get("MCPGW_TSKEY_TEST_OWNER") if _TESTING else my_login())
    if not owner:
        print("Could not read this hub's Tailscale user. Give it:  --owner you@example.com  (your Tailscale login)",
              file=sys.stderr)
        return 2
    cid, sec = _read_client()
    if not re.match(r"^[A-Za-z0-9_-]{4,128}$", cid):
        print("That client ID does not look right (letters and digits, as the admin console shows it).",
              file=sys.stderr)
        return 2
    if not sec.startswith("tskey-client-") or len(sec) > 512 or not re.match(r"^[A-Za-z0-9_-]+$", sec):
        print("That secret does not look like an OAuth client secret (it starts with tskey-client-).",
              file=sys.stderr)
        return 2
    home = os.environ.get("MCPGW_TSKEY_TEST_GATEWAY_HOME") if _TESTING else None
    conf = {"client_id": cid, "client_secret": sec, "owner": owner, "tailnet": "-",
            "gateway_user": user.pw_name, "gateway_home": home or user.pw_dir, "set_at": int(now()),
            "version": VERSION}
    if not no_check:
        try:
            n = len(Tailscale(conf).devices(fresh=True))
        except ApiError as e:
            sec = conf["client_secret"] = None
            print("Tailscale did not accept it: %s\nNothing was stored. Check that the client has the devices:core"
                  " scope (write), then run this again." % e, file=sys.stderr)
            return 1
        print("Tailscale accepted the key (it sees %d devices in your tailnet)." % n)
    write_private(SECRET, json.dumps(conf).encode())
    os.chmod(CONF_DIR, 0o700)
    sec = conf["client_secret"] = None
    _install_code()
    _systemctl("daemon-reload")
    _systemctl("enable", "mcpgw-tskey.service")
    _systemctl("restart", "mcpgw-tskey.service")
    log_action({"action": "key-stored", "result": "ok", "client": cid[:6] + "...", "owner": owner})
    print("On. The hub keeps the key in %s (root only) and listens on its tailnet address, port %d." % (SECRET, PORT))
    print("Gateway apps paired with your computers can now approve new devices with one tap.")
    print("To turn it off:  mcp-gateway tailscale-key wipe   (then delete the client in the admin console)")
    return 0


def cmd_wipe(args):
    _need_root()
    _systemctl("disable", "--now", "mcpgw-tskey.service")
    had = wipe_secret()
    for p in (UNIT, os.path.join(LIB, "ts_hubkey.py")):
        try:
            os.unlink(p)
        except OSError:
            pass
    _systemctl("daemon-reload")
    log_action({"action": "key-wiped", "result": "ok" if had else "nothing stored"})
    print("The stored secret was deleted from this hub." if had else "No secret was stored on this hub.")
    print("Now delete the OAuth client itself: %s  (the client, Revoke, Revoke)." % ADMIN_CREDENTIALS)
    print("The list of past actions stays in %s (no secrets in it)." % LOG)
    return 0


def _describe(e):
    t = datetime.datetime.fromtimestamp(e.get("time") or 0).strftime("%d %b %H:%M")
    by = e.get("by") or {}
    who = ("%s via %s" % (by.get("phone"), by.get("computer"))) if by else (e.get("from") or "")
    return "%s  %-16s %-22s %s  %s" % (t, e.get("action"), e.get("device") or "", e.get("result"), who)


def cmd_status(args):
    _need_root()
    c = read_secret()
    if not c:
        print("Off: no Tailscale key is stored on this hub (docs/TAILSCALE_HUB_KEY.md).")
    else:
        print("On: client %s..., owner %s, set %s, gateway user %s" % (
            c["client_id"][:6], c["owner"], datetime.datetime.fromtimestamp(c.get("set_at") or 0).strftime(
                "%d %b %Y %H:%M"), c.get("gateway_user")))
    if not _TESTING:
        subprocess.run(["systemctl", "--no-pager", "--lines=0", "status", "mcpgw-tskey.service"])
    for e in read_log(5):
        print("  " + _describe(e))
    return 0


def cmd_log(args):
    _need_root()
    n = int(args[0]) if args and args[0].isdigit() else 20
    for e in read_log(n):
        print(_describe(e))
    return 0


def cmd_update(args):
    _need_root()
    if not read_secret():
        print("No key stored: nothing to update.")
        return 0
    _install_code()
    _systemctl("daemon-reload")
    _systemctl("restart", "mcpgw-tskey.service")
    print("Updated the helper to %s and restarted it." % VERSION)
    return 0


def main(argv):
    cmds = {"serve": lambda a: cmd_serve(), "set": cmd_set, "wipe": cmd_wipe, "status": cmd_status, "log": cmd_log,
            "update": cmd_update}
    if not argv or argv[0] not in cmds:
        print(__doc__.split("Commands", 1)[1].split("\n", 1)[1] if len(argv) == 0 else
              "Unknown command: %s (set, status, log, update, wipe)" % argv[0])
        return 0 if not argv else 2
    return cmds[argv[0]](argv[1:]) or 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main(sys.argv[1:]))
