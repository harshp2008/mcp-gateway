"""`mcp-gateway debug trace`: what the connected apps send, with session ids hashed, for 24 hours."""

import datetime
import json
import os

from .base import HOME, die, write_atomic
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# ---------------------------------------------------------------- debug trace
TRACE_DIR = f"{HOME}/debug"


TRACE_FILE = f"{TRACE_DIR}/session-trace.jsonl"


TRACE_FLAG = f"{TRACE_DIR}/trace-on"


def trace_state():
    """(on, until): the gateway writes the trace while the flag file holds a future time."""
    try:
        until = datetime.datetime.fromisoformat(open(TRACE_FLAG).read().strip().replace("Z", "+00:00"))
    except (OSError, ValueError):
        return False, None
    return until > datetime.datetime.now(datetime.timezone.utc), until


# The recorded trace lines.
def trace_lines():
    out = []
    for f in (TRACE_FILE + ".1", TRACE_FILE):
        try:
            for line in open(f):
                try:
                    out.append(json.loads(line))
                except ValueError:
                    pass
        except OSError:
            pass
    return out


def trace_summary(lines):
    """Plain-words summary of the trace: session ids per sign-in, how long each id lived, headers per client."""
    if not lines:
        return ["The trace is empty. Turn it on (mcp-gateway debug trace on), use your apps, then look again."]
    out = [f"{len(lines)} requests, {lines[0].get('t', '')[:19]} to {lines[-1].get('t', '')[:19]} (UTC)."]
    by_who = {}
    for r in lines:
        by_who.setdefault(r.get("who") or "?", []).append(r)
    for who, rs in by_who.items():
        clients = {}
        for r in rs:
            if r.get("method") == "initialize" and r.get("client"):
                clients[r["client"]] = clients.get(r["client"], 0) + 1
        handed = [r["new_session"] for r in rs if r.get("new_session")]
        used = {}
        for r in rs:
            sid = r.get("session")
            if sid:
                u = used.setdefault(sid, {"n": 0, "calls": 0, "first": r.get("t", ""), "last": r.get("t", ""), "404": 0})
                u["n"] += 1
                u["last"] = r.get("t", "")
                u["calls"] += r.get("method") == "tools/call"
                u["404"] += r.get("status") == 404
        out.append("")
        out.append(f"Sign-in {who}: " + (", ".join(f"{c} (connected {n}x)" for c, n in clients.items()) or "client name not seen"))
        out.append(f"  New session ids handed out: {len(handed)}. Different session ids sent back: {len(used)}.")
        for sid, u in sorted(used.items(), key=lambda kv: kv[1]["first"]):
            note = f"  - session {sid}: {u['n']} requests, {u['calls']} tool calls, {u['first'][11:19]} to {u['last'][11:19]}"
            if u["404"]:
                note += f", {u['404']}x 'unknown session' (the gateway had forgotten it)"
            out.append(note)
        heads = sorted({h for r in rs for h in r.get("headers", [])})
        out.append("  Headers seen: " + ", ".join(heads))
        for k in ("User-Agent", "X-Device"):
            vals = sorted({(r.get("values") or {}).get(k) for r in rs} - {None})
            if vals:
                out.append(f"  {k}: " + " | ".join(vals))
        paths = sorted({r.get("path") for r in rs if r.get("path")})
        out.append("  Connector paths used: " + ", ".join(paths))
        decs = {}
        for r in rs:
            if r.get("decision"):
                decs[r["decision"]] = decs.get(r["decision"], 0) + 1
        if decs:
            out.append("  Device decisions: " + ", ".join(f"{k} x{v}" for k, v in sorted(decs.items())))
    out += ["", "How to read this: if you used two chats at the same time and only ONE session id shows up for that",
            "sign-in, the app shares one session between chats. If each chat has its own id that stays the same for",
            "all its tool calls, the gateway can tell your chats apart (what device scoping relies on)."]
    return out


# `debug trace`: record one line per MCP request for a day, and summarise it.
def cmd_debug(a):
    if not a:
        die_usage("debug trace on|off|show\n  on    record one line per MCP request for 24 hours (no tokens, no content; see docs)\n"
                  "  off   stop recording (the file stays until it is 24 hours old)\n  show  summary: session ids per sign-in, headers per app")
    if a[0] != "trace":
        die_unknown("debug subcommand", a[0], KNOWN_SUBCOMMANDS["debug"], "mcp-gateway debug --help")
    if len(a) < 2:
        die_usage("debug trace on|off|show (see: mcp-gateway debug trace --help)")
    if a[1] not in ("on", "off", "show"):
        die_unknown("debug trace subcommand", a[1], ("on", "off", "show"), "mcp-gateway debug trace --help")
    if a[1] == "on":
        os.makedirs(TRACE_DIR, mode=0o700, exist_ok=True)
        until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(hours=24)
        write_atomic(TRACE_FLAG, until.isoformat(timespec="seconds") + "\n")
        print(f"Trace ON until {until.astimezone().strftime('%Y-%m-%d %H:%M')} (24 hours). Writing to {TRACE_FILE}")
        print("It records request names, header NAMES and hashed ids only: no tokens, no cookies, no chat content.")
        print("Use your apps now, then: mcp-gateway debug trace show")
    elif a[1] == "off":
        try:
            os.remove(TRACE_FLAG)
        except FileNotFoundError:
            pass
        print("Trace OFF. The file stays until it is 24 hours old (then the gateway deletes it): " + TRACE_FILE)
    else:
        on, until = trace_state()
        print(f"Trace is {'ON until ' + until.astimezone().strftime('%Y-%m-%d %H:%M') if on else 'OFF'}.")
        print("\n".join(trace_summary(trace_lines())))
