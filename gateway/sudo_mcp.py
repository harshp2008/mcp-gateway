#!/usr/bin/env python3
"""Tiny stdio MCP server: exposes the sudo broker to AI clients as tools (Linux adapter).

  mcp-gateway backend add sudo -- /usr/bin/python3 -I ~/.local/lib/mcpgw-sudo/sudo_mcp.py

It only talks to the broker's local socket (~/.mcp-gateway/sudo.sock); the broker decides (phone approval,
per-chat approval or bypass) and runs the command. Nothing here can approve anything. Stdlib only.

Per-chat approval: the gateway puts this chat's tag in the call's _meta ("mcpgw/chat", plus a short label in
"mcpgw/chat_label"); the chat cannot set or change it (gateway/chattag.go). It is passed to the broker as is.
No tag (an older gateway, or a direct caller) = the request is sent exactly as before.
"""
import json, os, socket, sys, time

STATE = os.environ.get("MCPGW_HOME", os.path.expanduser("~/.mcp-gateway"))
SOCK = os.path.join(STATE, "sudo.sock")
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
    {
        "name": "wait_for_crash",
        "description": (
            "For monitoring agents: wait until this computer is at the login screen after a crash it detected "
            "(GNOME crashed, or it restarted without shutting down), then return at once with the crash. Use it to "
            "watch the computer: call it, and when it returns a crash, call log_back_in_after_crash to ask for the "
            "log-in (the owner's rules decide: their phone is asked unless they turned on 'Log back in without "
            "asking'). It waits up to `timeout` seconds (default 240) and then returns 'no crash yet' with a cursor: "
            "call it again with that cursor to keep watching. Without a cursor, a crash that is still open answers "
            "at once; with the cursor only a new crash does, so do not loop on the same one. If the computer itself "
            "is down (kernel crash, power), this call fails as offline: wait and call again; after it boots, the "
            "unclean restart is reported as a crash. The answer ends with a JSON line (events, cursor, state). "
            "It carries no secrets and never logs anything in."),
        "inputSchema": {
            "type": "object",
            "properties": {
                "timeout": {"type": "integer", "description": "seconds to wait for a crash (0..280, default 240)"},
                "cursor": {"type": "string", "description": "the cursor from the last answer, to hear only new events"},
                "all_events": {"type": "boolean",
                               "description": "return on any event (broker started, log-in started or failed, "
                                              "owner back), not only a crash; default false"},
            },
        },
    },
]
WAIT_DEFAULT, WAIT_MAX = 240, 280     # under the hub's 6 min call floor and Claude Code's 5 min HTTP idle limit


def ask(msg, wait):
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:      # closed after each call (0.1.7)
        s.settimeout(wait)
        try:
            s.connect(SOCK)
        except OSError:
            return {"error": "the sudo broker is not running on this computer "
                             "(systemctl --user status mcp-gateway-sudo)"}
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
    elif name == "wait_for_crash":
        return wait_for_crash(args)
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


def _clock(t):
    try:
        return time.strftime("%H:%M:%S", time.localtime(float(t)))
    except (TypeError, ValueError):
        return "?"


def wait_for_crash(args):
    """The universal fallback (docs/AGENT-EVENTS.md): one blocking call; any MCP client can use it."""
    try:
        wait = int(args.get("timeout") if args.get("timeout") is not None else WAIT_DEFAULT)
    except (TypeError, ValueError):
        return "not run: timeout must be a number of seconds", True
    wait = min(max(wait, 0), WAIT_MAX)
    cursor = args.get("cursor") if isinstance(args.get("cursor"), str) and args.get("cursor") else None
    crash_only = not bool(args.get("all_events"))
    r = ask({"op": "events", "cursor": cursor, "wait": wait, "crash_only": crash_only}, wait + 30)
    if "error" in r:
        return f"not run: {r['error']}", True
    st = r.get("state") or {}
    evs = r.get("events") or []
    laptop = st.get("laptop") or "this computer"
    crash = next((e for e in reversed(evs) if e.get("name") == "crash.at_login_screen"), None)
    if crash:
        d = crash.get("data") or {}
        head = (f"CRASH: {laptop} is at the login screen: {d.get('text', 'it crashed')} (incident {d.get('incident')}"
                f"{', already open when you asked' if r.get('already_open') else ''}). To get the desktop back, call "
                "log_back_in_after_crash (it logs in at once only if the owner turned on 'Log back in without "
                "asking'" + (", which is on" if (st.get("without_asking") or {}).get("on") else ", which is off: "
                             "their phone is asked") + "). Then call wait_for_crash again with the cursor below "
                "to keep watching.")
    elif evs:
        head = "events: " + "; ".join(f"{e.get('name')} at {_clock(e.get('time'))}" for e in evs) + \
               ". Call wait_for_crash again with the cursor below to keep watching."
    else:
        where = {True: "logged in", False: "at the login screen", None: "not checked yet"}[st.get("logged_in")]
        head = (f"no crash in the last {wait} s ({laptop}: {where}). Call wait_for_crash again with the cursor below "
                "to keep watching.")
    if r.get("truncated"):
        head += " Some older events were dropped (the laptop's event log was reset or you were away long)."
    out = {"crashed": bool(crash), "events": evs, "cursor": r.get("cursor"), "truncated": bool(r.get("truncated")),
           "state": st}
    return head + "\n" + json.dumps(out, separators=(",", ":")), False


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
                                   "After a crash to the login screen, log_back_in_after_crash asks to log back in. "
                                   "Monitoring agents: wait_for_crash blocks until a crash happens."}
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
