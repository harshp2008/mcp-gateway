"""`mcp-gateway connect`: what to paste into each app, and the connect window for new sign-ins."""

import datetime
import json
import os
import re
import sys

from .base import PORT, _parse_env, die, glob_mod, has_role, http_get, load, machine_name, read_env, section, slug
from .qr import print_qr
from .remote_approver import REMOTE_DIR
from .render import connect_window_off, md_enabled, md_settings
from .base import CLIENT_ALIASES, _flag_value, die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


def _remote_hubs():
    """Hubs whose popups this computer answers (`approver remote add`): name -> (tailnet URL, approvals token)."""
    out = {}
    units = os.path.expanduser("~/.config/systemd/user")
    for f in sorted(glob_mod(os.path.join(REMOTE_DIR, "*.env"))):
        name = os.path.basename(f)[:-4]
        try:
            tok = _parse_env(f).get("MCPPROXY_APPROVAL_TOKEN", "")
            with open(os.path.join(units, f"mcp-gateway-approver-{name}.service")) as fh:
                unit = fh.read()
        except OSError:
            continue
        m = re.search(r"^Environment=MCPGW_URL=(https://\S+)$", unit, re.M)
        if tok and m:
            out[name] = (m.group(1).rstrip("/"), tok)
    return out


def _connect_window_target(a):
    """Which gateway `connect open|close|status` talks to: (label, base URL, token).
    --local: this computer. --hub NAME: that hub (needs `approver remote add`). Default: the one hub this computer
    answers popups for when it is a device of a hub or has no public sign-in of its own; otherwise this computer
    (e.g. on the hub over SSH)."""
    s = load()
    hubs = _remote_hubs()
    want = _flag_value(a, "--hub", None, "mcp-gateway connect open --help")
    local = (f"this computer ({machine_name(s)})", f"http://127.0.0.1:{PORT}",
             read_env().get("MCPPROXY_APPROVAL_TOKEN", ""))
    if "--local" in a:
        return local
    if want:
        w = slug(want)
        if w not in hubs:
            die(f"this computer does not answer popups for a hub called '{w}' (known: {', '.join(hubs) or 'none'}). "
                "Run it on the hub instead, or set it up: ssh HUB mcp-gateway approver export | mcp-gateway approver remote add")
        return (f"the hub {w}", *hubs[w])
    if not hubs or (s.get("public_url") and not has_role(s, "node")):
        return local
    if len(hubs) > 1:
        die("this computer answers popups for several hubs; pick one: --hub " + " | --hub ".join(hubs))
    (name, (url, tok)), = hubs.items()
    return (f"the hub {name}", url, tok)


def cmd_connect_window(a):
    """connect open [--minutes N] | close | status [--json] [--hub NAME | --local]
    New apps can sign in (and raise an approval popup) only while a connect window is open. Default 10 minutes,
    1 to 60. Apps that are already connected keep working when it is closed."""
    what = a[0]
    body = None
    if what == "open":
        mins = 10
        raw_mins = _flag_value(a[1:], "--minutes", None, "mcp-gateway connect open --help")
        if raw_mins is not None:
            try:
                mins = int(raw_mins)
            except ValueError:
                die_usage("--minutes needs a whole number from 1 to 60")
        if not 1 <= mins <= 60:
            die_usage("a connect window is 1 to 60 minutes long")
        body = {"action": "open", "minutes": mins}
    elif what == "close":
        body = {"action": "close"}
    label, base, tok = _connect_window_target(a[1:])
    if not tok:
        die(f"no approvals token for {label}: run ./install.sh (or `mcp-gateway restart`) first")
    headers = {"Authorization": f"Bearer {tok}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    code, raw = http_get(base + "/approvals/connect-window", timeout=10, headers=headers,
                         data=None if body is None else json.dumps(body).encode(),
                         method="GET" if body is None else "POST")
    try:
        ans = json.loads(raw or b"{}")
    except ValueError:
        ans = {}
    if code == 0:
        die(f"{label} did not answer ({raw.decode(errors='replace')[:120]}). Is its gateway running? (mcp-gateway status)")
    if code == 404:
        die(f"{label} runs a gateway without the connect window (older than 0.1.5): every new sign-in raises the popup there")
    if code in (401, 403):
        die(f"{label} refused the approvals token (HTTP {code}). On a laptop: set up the hub's popups again "
            "(ssh HUB mcp-gateway approver export | mcp-gateway approver remote add)")
    if "--json" in a:
        print(json.dumps(ans, indent=2))
        sys.exit(0 if code == 200 else 1)
    if not ans.get("enabled"):
        msg = f"Connect window: off on {label} ({ans.get('reason') or 'no reason given'})."
        if code != 200:
            die(msg)
        print(msg)
        return
    if code != 200:
        die(f"nothing changed on {label}: {ans.get('reason') or raw.decode(errors='replace')[:200]}")

    def local_time(iso):
        try:
            return datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone().strftime("%H:%M:%S %Z")
        except (ValueError, AttributeError):
            return iso
    if ans.get("open"):
        mins, secs = divmod(int(ans.get("remaining_seconds") or 0), 60)
        print(f"Connect window OPEN on {label} until {local_time(ans.get('until'))} ({mins} min {secs} s left"
              + (f", opened by {ans['opened_by']}" if ans.get("opened_by") else "") + ").")
        if what == "open":
            print("Connect the app now and approve its popup (a new app still needs your Approve).\n"
                  "Close it early: mcp-gateway connect close")
    else:
        print(f"Connect window CLOSED on {label}: new apps cannot sign in, nobody is asked. "
              "Apps that are already connected keep working.")
        if what != "close":
            print("Open it before connecting an app: mcp-gateway connect open [--minutes N]")
    if ans.get("refused_while_closed"):
        print(f"Sign-in attempts refused while closed since that gateway started: {ans['refused_while_closed']} "
              f"(last at {local_time(ans.get('last_refused'))}). Attempts you did not make mean someone else has the URL; "
              "nothing was asked on your computers.")


# The address, server name and connector link that clients use.
def connect_info(s):
    n = machine_name(s)
    url = (s.get("public_url") or "").rstrip("/")
    server = f"mcp-{n}"
    connector = f"{url}/mcp" if url else None
    local = f"http://127.0.0.1:{PORT}/mcp"
    cimd = s.get("oauth_client_mode", "cimd") == "cimd"
    claude_option = "Use Claude's published identity" if cimd else "Register automatically"
    scoped = {}
    if md_enabled(s):
        base = connector or local
        scoped["all"] = {"label": "All computers (the AI must name one per call)", "url": base + "/all"}
        if s.get("backends"):
            scoped[n] = {"label": (md_settings(s)["hub_label"] or n.upper()) + " only", "url": f"{base}/d/{n}"}
        for d, spec in sorted((s.get("devices") or {}).items()):
            scoped[d] = {"label": (spec.get("label") or d.upper()) + " only", "url": f"{base}/d/{d}"}
    return {
        "server_name": server, "machine": n.upper(), "role": s.get("role", "standalone"),
        "connector_url": connector, "local_url": local, "scoped_urls": scoped,
        "clients": {
            "claude": {"where": "claude.ai > Settings > Connectors > Add custom connector (Claude Desktop shows the same connectors)",
                       "name": server, "url": connector, "oauth_client": claude_option,
                       "oauth_fallback": "Register automatically" if cimd else None},
            "claude-code": {"command": (f"claude mcp add --transport http {server} {local} "
                                        f"--header \"Authorization: Bearer $(mcp-gateway client token claude-code)\""),
                            "needs_client": "claude-code" not in s["clients"]},
            "gemini": {"where": "gemini.google.com > Settings > Connectors > Add custom connector",
                       "name": server, "url": connector, "auth": "OAuth"},
            "other": {"url": connector or local, "auth": "OAuth 2.1 (discovery: <url>/.well-known/oauth-protected-resource)"
                      + " or header Authorization: Bearer <client token>"},
        },
    }


def cmd_connect(a):
    """connect [claude|claude-code|gemini|other|devices] [--qr] [--json]: how to connect each app.
    connect open [--minutes N] | close | status [--json] [--hub NAME | --local]: the connect window (new apps
    can sign in only while it is open; default 10 minutes, 1 to 60)."""
    if a and a[0] in ("open", "close", "status"):
        return cmd_connect_window(a)
    s = load()
    info = connect_info(s)
    if "--json" in a:
        print(json.dumps(info, indent=2)); return
    want = [x for x in a if not x.startswith("--")]
    if want and want[0] in ("devices", "scoped"):
        sc = info["scoped_urls"]
        if not sc:
            print("Scoped connector URLs exist only when this hub has multi-device on (2 or more paired devices).")
            return
        section("One connector per computer (optional)", [
            "  Add the same hub more than once in an app, one connector per URL below. A chat in that",
            "  connector can only use that computer: no popup, no question. Which apps accept several",
            "  connectors to the same hub is NOT verified yet (see docs/MULTIDEVICE-CHECKS.md).", ""] +
            [f"  {v['label']}:\n        {v['url']}\n" for v in sc.values()])
        if "--qr" in a:
            for v in sc.values():
                print(f"\nQR code: {v['label']}  ({v['url']})")
                print_qr(v["url"])
        return
    which = CLIENT_ALIASES.get(want[0]) if want else None
    if want and not which:
        die_unknown("connect target", want[0], KNOWN_SUBCOMMANDS["connect"], "mcp-gateway connect --help")
    show = [which] if which else ["claude", "claude-code", "gemini", "other"]
    c = info["clients"]
    url = info["connector_url"]
    print(f"Server: {info['server_name']}  (tools run on {info['machine']}; role: {info['role']})")
    if has_role(s, "node") and (s.get("hub") or {}).get("url"):
        print(f"Note: this computer is also a device of the hub at {s['hub']['url']}; "
              "to use all devices through ONE connector, run `mcp-gateway connect` on the hub instead.")
    no_url = ["  This app needs a public HTTPS URL, and this computer has none yet.",
              "  Run:  mcp-gateway funnel      then run  mcp-gateway connect  again."]
    if "claude" in show:
        cc = c["claude"]
        if not url:
            section("Claude.ai and Claude Desktop", no_url)
        else:
            lines = [f"  1. Open: {cc['where']}",
                     f"  2. Name:  {cc['name']}",
                     f"  3. OAuth client: choose \"{cc['oauth_client']}\"",
                     ]
            if cc.get("oauth_fallback"):
                lines.append(f"     (if Connect fails with that, remove the connector and add it again with \"{cc['oauth_fallback']}\")")
            lines += ["  4. PASTE THIS as the URL:", "", f"        {url}", "",
                      f"  5. Click Connect, then approve the popup on {info['machine']} (\"Approve & trust\")."]
            if not connect_window_off(s):
                lines.insert(0, "  0. First open a connect window (10 minutes):  mcp-gateway connect open")
            section("Claude.ai and Claude Desktop", lines)
    if "claude-code" in show:
        cc = c["claude-code"]
        lines = []
        if cc["needs_client"]:
            lines += ["  First, once:  mcp-gateway client add claude-code", ""]
        lines += ["  PASTE THIS into a terminal on this computer:", "", f"    {cc['command']}", "",
                  "  The first use shows a popup on this computer: \"Trust this client\"."]
        section("Claude Code (on this computer)", lines)
        if url:
            section("Claude Code (on another computer)",
                    ["  PASTE THIS into a terminal on that computer:", "",
                     f"    claude mcp add --transport http {info['server_name']} {url}", "",
                     "  Then " + ("open a connect window (mcp-gateway connect open), " if not connect_window_off(s) else "")
                     + "run /mcp in Claude Code and sign in (OAuth). Approve the popup on "
                     f"{info['machine']} (\"Approve & trust\")."])
    if "gemini" in show:
        cc = c["gemini"]
        if not url:
            section("Gemini (web)", no_url)
        else:
            section("Gemini (web)", ([] if connect_window_off(s) else
                                     ["  0. First open a connect window (10 minutes):  mcp-gateway connect open"]) +
                                    [f"  1. Open: {cc['where']}", f"  2. Name:  {cc['name']}", "  3. Authentication: OAuth",
                                     "  4. PASTE THIS as the URL:", "", f"        {url}", "",
                                     f"  5. Approve the popup on {info['machine']}. In chats, @mention {cc['name']}.",
                                     "  Optional: stop Gemini's per-call Allow cards: mcp-gateway extension"])
    if "other" in show:
        section("Any other MCP client", ["  URL (streamable HTTP):", "", f"        {c['other']['url']}", "",
                                         "  Auth: OAuth 2.1 with discovery, or a static header:",
                                         "        Authorization: Bearer $(mcp-gateway client token NAME)   (create: mcp-gateway client add NAME)"])
    if info["scoped_urls"] and not which:
        print("\nSeveral computers: you can also add one connector per computer (no popup, no question in those chats).\n"
              "  See the URLs with:  mcp-gateway connect devices")
    if "--qr" in a:
        target = url or info["local_url"]
        print(f"\nQR code of the URL above ({target}): scan it to copy it on your phone")
        print_qr(target)
