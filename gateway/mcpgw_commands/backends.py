"""`mcp-gateway backend`: the MCP servers behind the gateway, and the ones it knows how to set up."""

import json
import os
import shutil
import sys

from .base import PORT, RESERVED, die, load, read_env, save, slug
from .render import render
from .services import restart
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# The gortex tool set: read and search, plus rename_symbol. No file-writing or memory-writing tools.
GORTEX_TOOLS = "core,-batch_edit,-edit_file,-edit_symbol,-write_file,-save_note,-store_memory"


KNOWN_BACKENDS = {  # name -> (description, command-builder, extra settings)
    "terminal": ("open-terminal (shell + files)", lambda: [shutil.which("open-terminal") or "open-terminal", "mcp", "--cwd", os.path.expanduser("~")], {}),
    # FigCraft's MCP only works while its desktop app runs: expected to be down sometimes.
    "figcraft": ("FigCraft (Figma-style design tool)", lambda: [shutil.which("figcraft-cli") or "figcraft-cli", "mcp"],
                 {"optional": True, "hint": "start the FigCraft desktop app (its MCP needs the app running)"}),
    # Never added by itself. Needs --cwd: gortex picks its repositories from its parent's folder (docs/GORTEX.md).
    "gortex": ("gortex (code search over tracked repositories)",
               lambda: [shutil.which("gortex") or "gortex", "mcp", "--proxy", "--tools", GORTEX_TOOLS],
               # optional: the daemon can be down (laptop just booted, reindexing); never alert for it.
               {"optional": True,
                "hint": "is the gortex daemon running (`gortex daemon status`), and is the backend's cwd a tracked "
                        "folder (`gortex repos`)?",
                "probe": {"tool": "graph_stats", "arguments": {}}}),
}


NEEDS_CWD = {"gortex"}


# `backend`: list, add or remove the tool servers behind the gateway.
def cmd_backend(a):
    s = load()
    sub = a[0] if a else "list"
    if sub == "list":
        for b, spec in s["backends"].items():
            flags = " [optional]" if spec.get("optional") else ""
            where = f"   (in {spec['cwd']})" if spec.get("cwd") else ""
            p = spec.get("probe")
            check = f"   (probe: {p['tool']})" if isinstance(p, dict) and p.get("tool") else ""
            print(f"{b}{flags}: {' '.join(spec['command'])}{where}{check}"
                  + (f"   (if down: {spec['hint']})" if spec.get("hint") else ""))
        for d, spec in (s.get("devices") or {}).items():
            print(f"{d} [device]: {spec.get('url')}")
        print("known presets:", ", ".join(KNOWN_BACKENDS))
    elif sub == "add":
        usage = ("backend add NAME [--optional] [--cwd DIR] [--hint TEXT] [--precheck 'CMD ARGS'] [-- command args...]\n"
                 "  --optional   expected to be offline sometimes (e.g. needs a desktop app): never alerts\n"
                 "  --cwd        folder the server runs in (its own and its parent's working folder)\n"
                 "  --hint       what to check when it is down, shown to you and to Claude\n"
                 "  --precheck   command that must succeed before starting it, e.g. 'pgrep -x figcraft'\n"
                 "  presets: " + ", ".join(KNOWN_BACKENDS))
        if len(a) < 2:
            die_usage(usage)
        n = slug(a[1])
        if n in RESERVED:
            die(f"'{n}' is reserved for the gateway's own tools; pick another name")
        if n in (s.get("devices") or {}):
            die(f"'{n}' is already a paired device")
        opts = a[2:a.index("--")] if "--" in a else a[2:]
        extra = {}
        i = 0
        while i < len(opts):
            o = opts[i]
            if o == "--optional":
                extra["optional"] = True
            elif o in ("--cwd", "--hint", "--precheck"):
                if i + 1 >= len(opts):
                    die_usage(f"{o} needs a value\n{usage}")
                val = opts[i + 1]; i += 1
                if o == "--cwd":
                    extra["cwd"] = os.path.abspath(os.path.expanduser(val))
                    if not os.path.isdir(extra["cwd"]):
                        die(f"backend '{n}': cwd \"{extra['cwd']}\" does not exist or is not a folder")
                elif o == "--hint":
                    extra["hint"] = val
                elif o == "--precheck":
                    import shlex
                    extra["precheck"] = shlex.split(val)
            else:
                die_usage("unknown option " + o + "\n" + usage)
            i += 1
        if "--" in a:
            cmd = a[a.index("--") + 1:]
        elif n in KNOWN_BACKENDS:
            if n in NEEDS_CWD and "cwd" not in extra:
                die(f"'{n}' needs a folder to work in: mcp-gateway backend add {n} --cwd DIR   (docs/GORTEX.md)")
            cmd = KNOWN_BACKENDS[n][1]()
            extra = {**KNOWN_BACKENDS[n][2], **extra}
        else:
            die_usage("unknown preset; give a command: mcp-gateway backend add NAME -- cmd args")
        s["backends"][n] = {"command": cmd, **{k: v for k, v in s["backends"].get(n, {}).items() if k == "env"}, **extra}
        save(s); render(); restart()
        print(f"backend '{n}' added: {' '.join(cmd)}" + ("  [optional]" if extra.get("optional") else ""))
        if not shutil.which(cmd[0]) and not os.path.exists(cmd[0]):
            print(f"note: '{cmd[0]}' is not installed yet; the gateway keeps it marked down and retries by itself.")
    elif sub == "remove":
        if len(a) < 2:
            die_usage("backend remove NAME (see: mcp-gateway backend remove --help)")
        s["backends"].pop(a[1], None); save(s); render(); restart()
    elif sub == "restart":
        if len(a) != 2:
            die_usage("backend restart NAME (see: mcp-gateway backend restart --help)")
        restart_backend(s, a[1])
    else:
        die_unknown("backend subcommand", sub, KNOWN_SUBCOMMANDS["backend"], "mcp-gateway backend --help")


def restart_backend(s, n):
    """Ask the running gateway to restart ONE backend with its current settings (cmd/mcpproxyd/admin.go). Only
    that backend's entry is applied; the other backends and open chats are not touched."""
    import urllib.request, urllib.error, urllib.parse
    if n in (s.get("devices") or {}):
        die(f"'{n}' is a paired computer, not a tool server here; run this on that computer for one of its backends")
    s = render()                     # settings.json -> config.yaml, which the gateway reads again
    if n not in s["backends"]:
        die(f"no backend '{n}' in settings.json (after removing one: mcp-gateway restart)")
    req = urllib.request.Request(f"http://127.0.0.1:{PORT}/admin/backends/{urllib.parse.quote(n, safe='')}/restart",
                                 data=b"", method="POST",
                                 headers={"Authorization": "Bearer " + read_env().get("MCPPROXY_APPROVAL_TOKEN", "")})
    direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # the token never goes to a proxy
    try:
        with direct.open(req, timeout=180) as r:
            code, body = r.status, r.read()
    except urllib.error.HTTPError as e:
        code, body = e.code, e.read()
    except Exception as e:  # noqa: BLE001
        die(f"the gateway does not answer on 127.0.0.1:{PORT} ({e}). Start it: mcp-gateway restart")
    try:
        ans = json.loads(body)
    except ValueError:
        ans = None
    if not isinstance(ans, dict):
        if code in (404, 405):
            die("the running gateway is older than this command and cannot restart one backend. Run: mcp-gateway restart")
        die(f"the gateway answered HTTP {code}: {body.decode(errors='replace')[:200]}")
    if code != 200:
        die(ans.get("error") or f"HTTP {code}")
    changed = "with its new settings" if ans.get("config_changed") else "with unchanged settings"
    if ans.get("ok"):
        print(f"backend '{n}' restarted {changed}: up  ({ans.get('sessions_restarted', 0)} open chat session(s) "
              "reconnected to it)")
        if ans.get("sessions_failed"):
            print(f"note: {ans['sessions_failed']} session(s) could not reconnect to it; they retry by themselves")
    else:
        print(f"backend '{n}' restarted {changed} but it is DOWN: {ans.get('reason')}")
        for line in (ans.get("stderr") or [])[-3:]:
            print("  its output: " + line)
        print("The gateway keeps retrying it; other backends are not affected.")
    if ans.get("pending_full_restart"):
        print("Also changed, and waiting for a full restart (mcp-gateway restart): "
              + ", ".join(ans["pending_full_restart"]))
    if not ans.get("ok"):
        sys.exit(1)
