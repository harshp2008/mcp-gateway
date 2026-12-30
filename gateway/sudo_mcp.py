#!/usr/bin/env python3
"""Tiny stdio MCP server: exposes the sudo broker to AI clients as tools (Linux adapter).

  mcp-gateway backend add sudo -- /usr/bin/python3 -I ~/.local/lib/mcpgw-sudo/sudo_mcp.py

It only talks to the broker's local socket (~/.mcp-gateway/sudo.sock); the broker decides (phone approval,
per-chat approval or bypass) and runs the command. Nothing here can approve anything. Stdlib only.

Per-chat approval: the gateway puts this chat's tag in the call's _meta ("mcpgw/chat", plus a short label in
"mcpgw/chat_label"); the chat cannot set or change it (gateway/chattag.go). It is passed to the broker as is.
No tag (an older gateway, or a direct caller) = the request is sent exactly as before.
"""
import json, os, socket, sys

STATE = os.environ.get("MCPGW_HOME", os.path.expanduser("~/.mcp-gateway"))
# A root-owned broker (scripts/linux/root-broker) listens in a folder only root can write. /etc/mcpgw-sudo.conf marks
# it, so a look-alike socket in the user's own folder is never used on such a computer (tests keep their own socket).
ROOT_MODE = os.path.exists("/etc/mcpgw-sudo.conf") and os.environ.get("MCPGW_SUDO_TEST_OWNER_OK") != "1"
SOCK = "/run/mcpgw-sudo/sudo.sock" if ROOT_MODE else os.path.join(STATE, "sudo.sock")
TTL = 120
META_CHAT, META_LABEL = "mcpgw/chat", "mcpgw/chat_label"

TOOLS = [
    {
        "name": "sudo_run",
        "description": (
            "Run ONE shell command as root on this computer. Sudo IS supported here: the owner approves each "
            "command on their phone (Gateway app); once they approve one command from this chat, later ones from "
            "the same chat may run without asking for a while; or it runs at once when they turned bypass on. Use this tool "
            "instead of refusing, instead of `sudo` in a terminal (which cannot work through the gateway), and "
            "instead of workarounds. Write the command WITHOUT a leading `sudo` (it already runs as root). "
            "Waits up to 2 minutes for the approval. If the answer is 'not run: denied' or 'not run: expired', "
            "the owner said no or did not answer: tell the user and do not retry in a loop. "
            "Returns the exit code, stdout and stderr."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "command": {"type": "string", "description": "bash command line, run with /bin/bash -c as root"},
                "cwd": {"type": "string", "description": "working folder (default: home)"},
                "timeout": {"type": "integer", "description": "seconds the command may run after approval (5..3600, default 600)"},
            },
            "required": ["command"],
        },
    },
    {
        "name": "reboot_and_log_in_once",
        "description": (
            "Reboot this computer and log the owner in automatically ONCE, so the desktop (and its apps) come "
            "back without anyone at the keyboard. A normal boot still asks for the password. The owner approves "
            "it on their phone, unless they turned bypass on: then it runs at once. An earlier approval of this "
            "chat never covers it. Only use it when the user asked for a reboot. Your connection to this "
            "computer drops for about a minute."),
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "log_back_in_after_crash",
        "description": (
            "Ask this computer to log the owner back in after a crash, when it is stuck at the login screen (GNOME "
            "crashed, or it restarted without shutting down) and you need the desktop back. It only works for a crash "
            "the computer detected itself; it never logs in after a plain log-out or while someone is logged in. "
            "If the owner turned on 'Log back in without asking' on their phone, it logs in at once (or after their "
            "phone fills the saved password, up to 90 s). Otherwise their phone is asked and it logs in only after "
            "they tap Log back in: tell the user to tap it, and do not call this in a loop. Your connection may drop "
            "for about a minute while the login screen restarts."),
        "inputSchema": {"type": "object", "properties": {}},
    },
]


# Send one request to the broker over its socket and wait for the answer.
def ask(msg, wait):
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    s.settimeout(wait)
    try:
        s.connect(SOCK)
    except OSError:
        how = "systemctl status mcpgw-sudo" if ROOT_MODE else "systemctl --user status mcp-gateway-sudo"
        return {"error": f"the sudo broker is not running on this computer ({how})"}
    s.sendall((json.dumps(msg) + "\n").encode())
    buf = b""
    while not buf.endswith(b"\n"):
        chunk = s.recv(65536)
        if not chunk:
            break
        buf += chunk
    return json.loads(buf or b"{}")


def chat_of(meta):
    """{"chat": tag, "chat_label": label} from the call's _meta, or {} (no tag: ask exactly as before)."""
    if not isinstance(meta, dict):
        return {}
    tag, label = meta.get(META_CHAT), meta.get(META_LABEL)
    if not isinstance(tag, str) or not tag:
        return {}
    return {"chat": tag, "chat_label": label if isinstance(label, str) else ""}


# Run one tool; returns (text, is_error).
def call(name, args, meta=None):
    chat = chat_of(meta)
    if name == "sudo_run":
        cmd = str(args.get("command") or "").strip()
        if not cmd:
            return "not run: empty command", True
        t = int(min(max(int(args.get("timeout") or 600), 5), 3600))
        cwd = args.get("cwd") if isinstance(args.get("cwd"), str) else os.path.expanduser("~")
        r = ask({"action": "run", "cmd": cmd, "cwd": cwd, "timeout": t, **chat}, TTL + t + 30)
    elif name == "reboot_and_log_in_once":
        r = ask({"action": "reboot-once", **chat}, TTL + 60)       # bypass covers it, a chat grant never does
    elif name == "log_back_in_after_crash":
        # the chat tag is what tells the broker an agent asks through the gateway (docs/plans/safe-login.md 3.8)
        r = ask({"action": "crash-login", **chat}, 90 + 240)
        if "error" in r:
            return f"not logged in: {r['error']}", True
        if r.get("ok"):
            return (f"logged back in after the crash ({r.get('mode', 'relogin')}; approved by "
                    f"{r.get('approved_by', '?')}). The desktop comes back in about a minute."), False
        return f"not logged in: the log-in helper failed (exit code {r.get('exit_code')}): {r.get('message', '')}", True
    else:
        return f"unknown tool {name}", True
    if "error" in r:
        return f"not run: {r['error']}", True
    how = r.get("approved_by")
    if how == "chat":
        how = "chat (the owner approved this chat earlier)"
    text = (f"exit code {r.get('exit_code')} (approved by {how})\n"
            f"--- stdout ---\n{r.get('stdout', '')}\n--- stderr ---\n{r.get('stderr', '')}")
    return text, r.get("exit_code") not in (0, None)


def harden_process():
    """Non-dumpable (prctl PR_SET_DUMPABLE 0): the per-chat tags pass through this process, so another
    process of the same user must not read them with ptrace or /proc/PID/mem (ptrace_scope 0)."""
    if not sys.platform.startswith("linux"):
        return False
    try:
        import ctypes
        return ctypes.CDLL(None, use_errno=True).prctl(4, 0, 0, 0, 0) == 0
    except (OSError, AttributeError):
        return False


def main():
    harden_process()
    for line in sys.stdin:
        try:
            m = json.loads(line)
        except ValueError:
            continue
        if "id" not in m:
            continue
        meth, p = m.get("method"), m.get("params") or {}
        if meth == "initialize":
            res = {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                   "serverInfo": {"name": "mcpgw-sudo", "version": "0.1.0"},
                   "instructions": "sudo is supported on this computer through the sudo_run tool (phone approval). "
                                   "After a crash to the login screen, log_back_in_after_crash asks to log back in."}
        elif meth == "tools/list":
            res = {"tools": TOOLS}
        elif meth == "tools/call":
            text, err = call(p.get("name"), p.get("arguments") or {}, p.get("_meta"))
            res = {"content": [{"type": "text", "text": text}], "isError": bool(err)}
        elif meth == "ping":
            res = {}
        else:
            print(json.dumps({"jsonrpc": "2.0", "id": m["id"],
                              "error": {"code": -32601, "message": "method not found"}}), flush=True)
            continue
        print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": res}), flush=True)


if __name__ == "__main__":
    main()
