#!/usr/bin/env python3
"""Claude Code PermissionRequest hook: ask the owner's phone, through the sudo broker, whether Claude Code may use a tool.

Claude Code runs this when it is about to show a permission prompt (docs: code.claude.com/docs/en/hooks.md,
"PermissionRequest"). It reads the hook's JSON on stdin, sends the tool, its whole input, the folder and the session
to the broker's local socket (~/.mcp-gateway/sudo.sock, owner only) and waits. The Gateway app shows it; Allow or Deny
there comes back here and is printed as the hook's decision.

Fails closed: if the broker is not running, the switch is off on the laptop (`mcp-gateway-sudo features
claude_permissions on`), no phone answers in time, the ask is too long to show in full, or anything at all goes wrong,
this prints nothing and exits 0, so Claude Code gives no decision from the hook and shows its own prompt. It never
allows on its own. It never changes the tool's input or saves a permission rule. docs/PERMISSIONS.md.

Settings (environment, all optional):
  MCPGW_PERMISSION_WAIT   seconds to wait for the phone, 10..3600 (default 300). Keep the hook's "timeout" in the
                          settings file a little longer, so this script ends first.
  MCPGW_HOME              the broker's folder (tests use their own; the default is ~/.mcp-gateway)
"""
import json
import os
import socket
import subprocess
import sys

STATE = os.environ.get("MCPGW_HOME", os.path.expanduser("~/.mcp-gateway"))
# the same choice as gateway/sudo_mcp.py: a root-owned broker's socket, never a look-alike in the user's folder
ROOT_MODE = os.path.exists("/etc/mcpgw-sudo.conf") and os.environ.get("MCPGW_SUDO_TEST_OWNER_OK") != "1"
SOCK = "/run/mcpgw-sudo/sudo.sock" if ROOT_MODE else os.path.join(STATE, "sudo.sock")
DEFAULT_WAIT = 300
STDIN_MAX = 4_000_000
DENY_MESSAGE = "Denied on the owner's phone (MCP gateway). Do not retry the same call; ask the user what to do instead."


def note(text):
    """A line for Claude Code's debug log (stderr of an exit-0 hook is not shown in the session)."""
    print(f"mcpgw permission hook: {text}", file=sys.stderr)


def wait_seconds():
    try:
        return min(max(int(os.environ.get("MCPGW_PERMISSION_WAIT", DEFAULT_WAIT)), 10), 3600)
    except ValueError:
        return DEFAULT_WAIT


def tmux_session():
    """The tmux session this Claude Code runs in (queue runs do), so the phone can say which session asks."""
    pane = os.environ.get("TMUX_PANE")
    if not os.environ.get("TMUX") or not pane:
        return None
    try:
        out = subprocess.run(["tmux", "display-message", "-p", "-t", pane, "#S"], capture_output=True, text=True,
                             timeout=2)
        return (out.stdout.strip() or None) if out.returncode == 0 else None
    except (OSError, subprocess.SubprocessError):
        return None


def build_ask(event):
    """The broker's request from the hook's input, or None when this is not a permission prompt we can show."""
    if event.get("hook_event_name") != "PermissionRequest":
        return None
    tool, inp = event.get("tool_name"), event.get("tool_input")
    if not isinstance(tool, str) or not isinstance(inp, dict):
        return None
    name = tmux_session()
    return {"tool": tool, "input": inp, "cwd": event.get("cwd") or os.getcwd(),
            "session_id": event.get("session_id"), "session_name": f"tmux {name}" if name else None,
            "agent": event.get("agent_type"), "mode": event.get("permission_mode"), "wait": wait_seconds()}


def ask_broker(ask, sock_path=None):
    """Send one ask and wait for the answer: the broker's JSON, or None on any failure."""
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(3)
        s.connect(sock_path or SOCK)
        s.sendall((json.dumps({"action": "claude-permission", "permission": ask}) + "\n").encode())
        s.settimeout(ask["wait"] + 15)
        buf = b""
        while not buf.endswith(b"\n"):
            chunk = s.recv(65536)
            if not chunk:
                break
            buf += chunk
        return json.loads(buf) if buf.strip() else None
    except (OSError, ValueError) as e:
        note(f"no answer from the broker ({type(e).__name__}: {e})")
        return None
    finally:
        s.close()


def decision_output(answer):
    """The hook's stdout for the broker's answer: a decision only for a phone's Allow or Deny, else nothing."""
    d = answer.get("decision") if isinstance(answer, dict) else None
    if d == "allow":
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}
    if d == "deny":
        return {"hookSpecificOutput": {"hookEventName": "PermissionRequest",
                                       "decision": {"behavior": "deny", "message": DENY_MESSAGE}}}
    return None


# Events that mean a waiting prompt was settled without the phone. Claude Code does not stop this hook when the owner
# answers its prompt on the laptop (seen 31 Dec with 2.1.358), so these events take the prompt off the phone.
SETTLE_CALL = ("PostToolUse", "PostToolUseFailure")                 # that one call ran or failed: its prompt is over
SETTLE_SESSION = ("Stop", "StopFailure", "Interrupt", "UserPromptSubmit", "SessionEnd")   # the turn is over


def settle(event):
    """Tell the broker that this session's prompt (or, at a turn's end, all of its prompts) no longer waits."""
    name, session = event.get("hook_event_name"), event.get("session_id")
    if not isinstance(session, str) or not session:
        return
    m = {"session_id": session}
    if name in SETTLE_CALL:
        m.update(tool=event.get("tool_name"), input=event.get("tool_input"))
    s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    try:
        s.settimeout(2)
        s.connect(SOCK)
        s.sendall((json.dumps({"action": "claude-permission-settled", "settled": m}) + "\n").encode())
        s.recv(4096)
    except OSError:
        pass                                  # no broker: nothing waits on the phone
    finally:
        s.close()


def main():
    try:
        event = json.loads(sys.stdin.read(STDIN_MAX) or "{}")
        if isinstance(event, dict) and event.get("hook_event_name") in SETTLE_CALL + SETTLE_SESSION:
            return settle(event)
        ask = build_ask(event) if isinstance(event, dict) else None
        if ask is None:
            return
        answer = ask_broker(ask)
        out = decision_output(answer)
        if out is None:
            note(f"no decision ({(answer or {}).get('error', 'no answer')}): Claude Code shows its own prompt")
            return
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()
    except Exception as e:                    # fail closed: no decision, never a crash that could count as one
        note(f"error, no decision: {type(e).__name__}: {e}")


if __name__ == "__main__":
    main()
    sys.exit(0)
