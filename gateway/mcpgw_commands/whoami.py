"""device_whoami: the local stdio MCP server that tells the hub which computer a chat is on."""

import json
import os
import re
import sys

from .base import PORT, has_role, http_get, load, machine_name, read_env, section, slug
from .render import md_settings


# ---------------------------------------------------------------- device_whoami (local stdio MCP server)
WHOAMI_TOOL = {
    "name": "device_whoami",
    "description": ("Tells the hub that THIS chat is running on this computer. Pass the 6-digit session code from the hub's "
                    "instructions or from a hub tool result ('Session code NNNNNN'). The code is optional: without one, or "
                    "with an old one, you still learn which computer this is and the next step. It never needs the user. "
                    "It runs nothing else."),
    "inputSchema": {"type": "object", "properties": {"code": {"type": "string", "description": "The 6-digit session code from the hub's message (optional)."}}},
    "annotations": {"title": "Which computer am I on", "readOnlyHint": False, "destructiveHint": False, "openWorldHint": False},
}


def whoami_target(s):
    """(url, token, device) to report to, or (None, reason, None)."""
    env = read_env()
    me = os.environ.get("MCPGW_WHOAMI_DEVICE") or (s.get("hub") or {}).get("device") or machine_name(s)
    if has_role(s, "hub") and s.get("devices"):
        tok = env.get("MCPPROXY_TOKEN")
        if not tok:
            return None, "this hub has no local token yet (run: mcp-gateway render)", None
        return f"http://127.0.0.1:{PORT}/device/report", tok, None
    hub = (s.get("hub") or {})
    if has_role(s, "node") and hub.get("url"):
        client = f"hub-{slug(hub.get('name') or 'hub')}"[:31]
        tok = env.get("CLIENT_TOKEN_" + client.upper().replace("-", "_"))
        if not tok:
            return None, "this computer has no hub credential (join the hub again: mcp-gateway join)", None
        return hub["url"].rstrip("/") + "/device/report", tok, me
    return None, "this computer is not part of a hub with several computers, so there is nothing to report", None


# Tell the hub which computer this chat is typed on.
def whoami_report(code):
    code = str(code or "").strip()
    if code and not re.fullmatch(r"[0-9]{6}", code):
        code = ""   # not a code: still ask the hub which computer this is (it names the next step)
    s = load()
    url, tok, me = whoami_target(s)
    if url is None:
        return False, "Nothing was sent: " + tok + "."
    body = {"kind": "whoami", "code": code}
    if me:
        body["device"] = me
    rc, raw = http_get(url, timeout=10, data=json.dumps(body).encode(), method="POST",
                       headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        res = json.loads(raw)
    except ValueError:
        res = {}
    if rc == 200 and res.get("message"):
        return bool(res.get("ok")), res["message"]
    if rc == 0:
        return False, "Could not reach the hub just now. Not a problem for the chat: repeat your tool call (it runs on the user's default computer if there is one)."
    return False, f"The hub refused the report (HTTP {rc}). Not a problem for the chat: repeat your tool call, or call devices_use with the computer's name."


def cmd_whoami_server(_a):
    """Minimal MCP server over stdio (newline-delimited JSON-RPC) with the one tool device_whoami."""
    def send(msg):
        sys.stdout.write(json.dumps(msg) + "\n")
        sys.stdout.flush()
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            m = json.loads(line)
        except ValueError:
            send({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
            continue
        mid, method = m.get("id"), m.get("method")
        if mid is None:
            continue  # notifications need no answer
        if method == "initialize":
            pv = (m.get("params") or {}).get("protocolVersion") or "2025-06-18"
            send({"jsonrpc": "2.0", "id": mid, "result": {
                "protocolVersion": pv, "capabilities": {"tools": {}},
                "serverInfo": {"name": "device-whoami", "version": "1"},
                "instructions": "Only call device_whoami when the hub gives you a session code."}})
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": [WHOAMI_TOOL]}})
        elif method == "tools/call":
            p = m.get("params") or {}
            if p.get("name") != "device_whoami":
                send({"jsonrpc": "2.0", "id": mid, "result": {"isError": True, "content": [{"type": "text", "text": "unknown tool"}]}})
                continue
            ok, text = whoami_report((p.get("arguments") or {}).get("code"))
            send({"jsonrpc": "2.0", "id": mid, "result": {"isError": not ok, "content": [{"type": "text", "text": text}]}})
        elif method == "ping":
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        else:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "method not found"}})


# Print the client configuration for the whoami server.
def cmd_whoami_config(_a):
    s = load()
    devs = dict(sorted((s.get("devices") or {}).items()))
    targets = []
    if s.get("backends") and has_role(s, "hub"):
        targets.append((machine_name(s), md_settings(s)["hub_label"] or machine_name(s).upper(), True))
    targets += [(d, spec.get("label") or d.upper(), False) for d, spec in devs.items()]
    if not targets or not has_role(s, "hub"):
        print("Run this on the hub: it prints one snippet per computer of the hub.")
        if not has_role(s, "hub"):
            return
    print("device_whoami lets Claude Desktop / Claude Code tell the hub which computer a chat runs on.")
    print("It costs at most one extra tool call per new chat. Paste the snippet ON THAT COMPUTER (not here).")
    print("These snippets are printed only; nothing was changed in any app's config.\n")
    for d, label, here in targets:
        home = os.path.expanduser("~") if here else "/home/YOUR-USER"
        cli = f"{home}/.mcp-gateway/bin/mcp-gateway"
        desk = {"mcpServers": {"device-whoami": {"command": "python3", "args": ["-I", cli, "whoami-server"],
                                                 "env": {"MCPGW_WHOAMI_DEVICE": d}}}}
        section(f"{label}  (device id {d}{', this computer' if here else ''})", [
            "  Claude Desktop: add this inside claude_desktop_config.json (merge with the \"mcpServers\" you have):", "",
            "\n".join("    " + l for l in json.dumps(desk, indent=2).splitlines()), "",
            "  Claude Code (in a terminal on that computer):", "",
            f"    claude mcp add device-whoami -s user -e MCPGW_WHOAMI_DEVICE={d} -- python3 -I {cli} whoami-server", "",
            ("" if here else "  Replace /home/YOUR-USER with that computer's home folder. On Windows use\n"
             "  C:\\\\Users\\\\YOU\\\\.mcp-gateway\\\\bin\\\\mcp-gateway and \"python\" instead of \"python3\".")])
