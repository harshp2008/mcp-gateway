"""Who may connect: `name`, `url`, `client`, `trust` and the Gemini `extension`."""

import datetime
import json
import os
import re
import shutil

from .base import (HOME, TRUST, die, load, load_json_file, machine_name, quarantine, read_env, save, slug,
    write_atomic, write_env)
from .render import render
from .services import restart
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# `name`: show or set this computer's name.
def cmd_name(a):
    s = load()
    if a:
        s["name"] = slug(" ".join(a))
        save(s); render(); restart()
    print(f"this PC: {machine_name(s)}  (connector/server name: mcp-{machine_name(s)})"
          + ("" if s.get("name") else "   [default = hostname]"))
    if a:
        print("Web apps cache the old name: remove + re-add the connector (e.g. in Gemini) to see it.")


# `url`: show or set the public address.
def cmd_url(a):
    s = load()
    if a:
        s["public_url"] = a[0].rstrip("/")
        save(s); render(); restart()
    print(s.get("public_url") or "(none - local only. To get one: mcp-gateway funnel)")


# `client`: add, show the token of or remove a static-token client.
def cmd_client(a):
    if not a:
        die_usage("client add NAME | client token NAME | client remove NAME\n"
                  "  token prints only the token, for use in $(...), so it never sits on screen")
    if a[0] not in ("add", "token", "remove"):
        die_unknown("client subcommand", a[0], KNOWN_SUBCOMMANDS["client"], "mcp-gateway client --help")
    if len(a) < 2:
        die_usage(f"client {a[0]} NAME (see: mcp-gateway client {a[0]} --help)")
    n = a[1]
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,30}", n):
        die("name: lowercase letters, digits, dashes")
    s = load()
    var = "CLIENT_TOKEN_" + n.upper().replace("-", "_")
    if a[0] == "token":
        if n not in s["clients"]:
            die(f"no client '{n}'. Create it: mcp-gateway client add {n}")
        tok = read_env().get(var)
        if not tok:
            render()
            tok = read_env().get(var)
        print(tok)
        return
    if a[0] == "remove":
        if n in s["clients"]:
            s["clients"].remove(n); save(s)
            env = read_env(); env.pop(var, None); write_env(env)
            render(); restart()
        print(f"client '{n}' removed (its token no longer works)")
        return
    if n in s["clients"]:
        print(f"client '{n}' already exists. Its token: mcp-gateway client token {n}")
        return
    s["clients"].append(n); save(s); render(); restart()
    print(f"client '{n}' created (subject client:{n}).")
    print(f"Use its token without showing it:  Authorization: Bearer $(mcp-gateway client token {n})")


# Who is allowed without asking.
def load_trust():
    d = load_json_file(TRUST, {}, "trust list")
    return d if isinstance(d, dict) else {}


# Store that list.
def save_trust(d):
    write_atomic(TRUST, json.dumps(d, indent=2))


# `trust`: list, add or remove them.
def cmd_trust(a):
    sub = a[0] if a else "list"
    d = load_trust()
    if sub == "list":
        for k, v in d.items():
            print(k, "trusted", v.get("trusted_at"), "expires", v.get("expires") or "never")
        if not d:
            print("(nobody trusted)")
        return
    if sub == "revoke":
        if len(a) < 2:
            die_usage("trust revoke SUBJECT (see: mcp-gateway trust revoke --help)")
        d.pop(a[1], None)
    elif sub == "reset":
        # A corrupt trust list means "nobody trusted" (fail closed). This keeps the bad file for
        # inspection and starts an empty list; clients get one approval popup each again.
        if os.path.exists(TRUST):
            print("old trust list kept at", quarantine(TRUST))
        d = {}
    elif sub == "add":
        if len(a) < 2:
            die_usage("trust add SUBJECT [DAYS] (see: mcp-gateway trust add --help)")
        if a[1].startswith("oauth:https://") and "#" not in a[1]:
            # A CIMD client id is an app's published identity, shared by every account of that app: trusting it
            # would let any future Claude.ai account in without a popup. The gateway ignores such entries anyway.
            die(f"{a[1]} is an app's shared identity (every account of that app uses it), so it cannot be trusted.\n"
                "Trust is per sign-in: click \"Approve & trust\" on the popup when you connect, or add the\n"
                "per-sign-in credential the popup shows (oauth:<url>#<id>).")
        now = datetime.datetime.now(datetime.timezone.utc)
        e = {"trusted_at": now.isoformat(timespec="seconds")}
        if len(a) > 2:
            e["expires"] = (now + datetime.timedelta(days=float(a[2]))).isoformat(timespec="seconds")
        d[a[1]] = e
    else:
        die_unknown("trust subcommand", sub, KNOWN_SUBCOMMANDS["trust"], "mcp-gateway trust --help")
    save_trust(d)
    print("ok")


# `ext`: build the browser extension with this gateway's address in it.
def make_ext(args=(), quiet=False):
    only = []
    args = list(args)
    if args and args[0] == "--only":
        only = args[1:]
        if not only:
            die_usage("extension --only NAME [NAME...]   e.g. --only mcp-main-laptop")
    src = f"{HOME}/app/extension"
    dst = f"{HOME}/extension"
    if not os.path.isdir(src):
        die("extension files missing; re-run install.sh")
    prefixes = [re.sub(r"[-_\s]+", " ", n.lower()).strip() + ("" if only else " ") for n in only] or ["mcp "]
    os.makedirs(dst, exist_ok=True)
    shutil.copy(f"{src}/manifest.json", f"{dst}/manifest.json")
    js = open(f"{src}/content.js").read()
    js = re.sub(r'const ALLOW = \[.*?\];', "const ALLOW = " + json.dumps(prefixes) + ";", js, count=1)
    open(f"{dst}/content.js", "w").write(js)
    if quiet:
        return
    what = ("only: " + ", ".join(only)) if only else "every connector named mcp-* (all your PCs)"
    print(f"""Chrome extension written to: {dst}
Auto-clicks Gemini's "Allow once" card for {what}.

Install (Chrome / Chromium / Edge / Brave) - once per browser, covers ALL your gateway PCs:
  1. open chrome://extensions
  2. turn on "Developer mode" (top right)
  3. click "Load unpacked" and pick: {dst}
  4. reload gemini.google.com
  Test: ask Gemini to use @mcp-{machine_name(load())}; the card should click itself
  (DevTools console shows "[gw-autoallow] active").
It is the same extension for every PC. On a laptop without a gateway just clone the repo and load its extension/ folder.
Safety: dangerous shell commands are still blocked by dcg on each gateway; remove the extension to get the cards back.""")
