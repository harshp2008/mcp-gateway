"""`role`, `pair` and `join`: how a computer becomes a hub or one of its devices."""

import datetime
import json
import os
import secrets
import sys
import time

from .access import load_trust, save_trust
from .base import (ask, die, has_role, http_get, load, load_module, machine_name, read_env, save, slug, step,
    tailscale_status, write_atomic, write_env)
from .desktop import cmd_desktop, whoami_wanted
from .qr import print_qr
from .render import PAIR_CODES, PAIR_RESULTS, fold_pair_results, render, web_yaml
from .services import restart
from .tailnet import tailnet_serve
from .base import die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# ---------------------------------------------------------------- roles, pairing
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"   # no 0/O, 1/I/L: easy to read aloud and type


def ensure_tailnet_url(s):
    """This machine's tailnet-only address (hub <-> node). MCPGW_TAILNET_URL overrides (test instances)."""
    if os.environ.get("MCPGW_TAILNET_URL"):
        s["tailnet_url"] = os.environ["MCPGW_TAILNET_URL"].rstrip("/")
        save(s)
        return s["tailnet_url"]
    url = tailnet_serve()
    s.update(load())
    return url


# Add a role to the settings.
def set_role(s, role):
    roles = set((s.get("role") or "standalone").split("+")) - {"standalone"}
    roles.add(role)
    s["role"] = "+".join(sorted(roles)) or "standalone"


# `role`: show or change whether this is a hub, a node or standalone.
def cmd_role(a):
    s = load()
    if not a:
        print(f"role: {s.get('role', 'standalone')}")
        print("  standalone = this computer is the gateway and the controlled device (default)")
        print("  hub        = an always-on computer that fronts other devices (mcp-gateway pair)")
        print("  node       = a device that a hub fronts (mcp-gateway join)")
        return
    want = a[0]
    if want not in ("standalone", "hub", "node", "hub+node"):
        die_unknown("role", want, KNOWN_SUBCOMMANDS["role"], "mcp-gateway role --help")
    if want == "standalone":
        s["role"] = "standalone"
        if s.get("devices"):
            print("note: paired devices stay configured; remove them with: mcp-gateway devices remove NAME")
    else:
        for r in want.split("+"):
            set_role(s, r)
        if "hub" in want:
            ensure_tailnet_url(s)
    save(s); render(); restart()
    print(f"role: {s['role']}")


def cmd_pair(a):
    """Hub: print a one-time code (8 chars, 10 minutes, single use) and wait for the device to join.

    Usage: mcp-gateway pair [--yes] [--no-qr] [--no-wait | --code-only]
      --yes        make this computer a hub first without asking, if it is not one yet
      --no-qr      do not print the QR code of the join link
      --no-wait    print the code and the device's command, then return (the hub adds the device by itself when
                   its website is on, as for a website code; otherwise run `mcp-gateway restart` after the join)
      --code-only  like --no-wait, printing only the code (for `ssh HUB mcp-gateway pair --code-only`)
    On the device: mcp-gateway join <hub URL> <CODE>  (or ./install.sh --role node --hub <URL> --code <CODE>)"""
    import glob, hashlib
    s = load()
    code_only = "--code-only" in a
    no_wait = code_only or "--no-wait" in a
    if code_only and not has_role(s, "hub"):
        die("this computer is not a hub (on the hub: mcp-gateway setup hub)")
    if not has_role(s, "hub"):
        print("This computer is not a hub yet. A hub is an always-on computer that fronts your other devices.")
        if not ask("Make this computer a hub now?", False, "--yes" in a):
            print("Nothing changed. Later: mcp-gateway role hub")
            return
        set_role(s, "hub")
        ensure_tailnet_url(s)
        save(s); render(); restart(quiet=True)
    hub = (s.get("tailnet_url") or "").rstrip("/") or ensure_tailnet_url(s)
    code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(8))
    shown = code[:4] + "-" + code[4:]
    os.makedirs(PAIR_CODES, mode=0o700, exist_ok=True)
    expires = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(minutes=10)
    h = hashlib.sha256(code.encode()).hexdigest()           # the code itself is never written to disk
    meta = {"expires": expires.isoformat(timespec="seconds")}
    if no_wait and web_yaml(s):
        meta["by"] = "web"          # nobody waits here: the hub applies the join itself, exactly as for a website code
    write_atomic(f"{PAIR_CODES}/{h}.json", json.dumps(meta))
    if code_only:
        print(shown)
        return
    join_url = f"{hub}/join?code={shown}"
    print("\nOn the device you want to add, run this (or open the link on it):")
    print(f"\n    mcp-gateway join {hub} {shown}\n")
    print(f"Link: {join_url}")
    if "--no-qr" not in a:
        print_qr(join_url)
    print(f"The code works once and expires at {expires.astimezone().strftime('%H:%M')} (10 minutes).")
    print(f"With the easy setup, on the device:  mcp-gateway setup laptop --hub {hub} --code {shown}")
    if no_wait:
        print("The hub adds the device by itself within about 10 seconds of the join." if web_yaml(s) else
              "After the device joined, run here:  mcp-gateway restart   (the hub website is off, so nothing waits for it)")
        return
    print("Waiting for the device ... (Ctrl+C stops waiting; the code stays valid until it expires)", flush=True)
    deadline = time.time() + 600
    try:
        while time.time() < deadline:
            if glob.glob(f"{PAIR_RESULTS}/*.json"):
                names = fold_pair_results(s)
                render()
                restart(quiet=True)
                for n in names:
                    print(f"\nSUCCESS: device '{n}' joined this hub. Its tools now appear in this hub's connector.")
                print("Next: in Claude/Gemini start a new chat (or refresh the connector) to see the new tools.")
                return
            if os.path.exists(f"{PAIR_CODES}/{h}.burned"):
                die("too many wrong codes were tried, so pairing is locked for 10 minutes. Then: mcp-gateway pair")
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nStopped waiting. If the device joins later, apply it with: mcp-gateway restart")
        return
    print("\nThe code expired without a device joining. Get a new one: mcp-gateway pair")
    sys.exit(1)


def cmd_join(a):
    """Device: join a hub with the code `mcp-gateway pair` printed on the hub."""
    from urllib.parse import urlparse
    vals = {}
    pos = []
    i = 0
    while i < len(a):
        x = a[i]
        if x == "--":
            pos.extend(a[i + 1:])
            break
        if x in ("--name", "--label", "--node-url"):
            if i + 1 >= len(a) or a[i + 1] == "--":
                die_usage(f"{x} needs a value (see: mcp-gateway join --help)")
            vals[x] = a[i + 1]
            i += 2
            continue
        if "=" in x and x.split("=", 1)[0] in ("--name", "--label", "--node-url"):
            k, v = x.split("=", 1)
            if not v:
                die_usage(f"{k} needs a value (see: mcp-gateway join --help)")
            vals[k] = v
            i += 1
            continue
        if x.startswith("--"):
            die_usage(f"unknown option {x} (see: mcp-gateway join --help)")
        pos.append(x)
        i += 1
    if len(pos) < 2:
        die_usage("join HUB_URL CODE [--name NAME] [--label LABEL]\n  (both are printed by `mcp-gateway pair` on the hub)")
    hub, code = pos[0].rstrip("/"), pos[1]
    if "/join" in hub:
        hub = hub.split("/join")[0]
    s = load()
    name = slug(vals.get("--name") or machine_name(s))
    label = vals.get("--label") or name.upper()
    n = 4
    host = urlparse(hub).hostname or ""
    loopback = host in ("127.0.0.1", "localhost", "::1")
    step(1, n, "Checking that the hub is reachable")
    if not loopback:
        st = tailscale_status()
        if st is None or st.get("BackendState") != "Running":
            print("FAIL")
            die("this computer is not on your tailnet. Run:  sudo tailscale up   (log in with the SAME account as the hub),\n"
                "  then run this join command again.")
    rc, body = http_get(hub + "/pair/info", timeout=10)
    try:
        info = json.loads(body) if rc == 200 else None
    except ValueError:
        info = None
    if not info:
        print("FAIL")
        die(f"cannot reach the hub at {hub} ({body.decode(errors='replace')[:120]}).\n"
            "  Check: both computers are on the same tailnet (tailscale status), the hub is on,\n"
            "  and the URL is the one `mcp-gateway pair` printed on the hub.")
    hub_name = slug(info.get("hub_name") or "hub")
    print(f"ok (hub '{hub_name}')")
    step(2, n, "Making this computer reachable by the hub (tailnet only, never public)")
    node = (vals.get("--node-url") or "").rstrip("/") or (s.get("tailnet_url") or "") or ensure_tailnet_url(s)
    s = load()
    print("ok")
    step(3, n, "Creating the hub's credential on this computer")
    client = f"hub-{hub_name}"[:31]
    var = "CLIENT_TOKEN_" + client.upper().replace("-", "_")
    created = client not in s["clients"]
    if created:
        s["clients"].append(client)
    role_before = s.get("role") or "standalone"
    set_role(s, "node")
    s["hub"] = {"url": hub, "name": hub_name, "device": name}
    save(s)
    trust = load_trust()
    trusted_before = f"client:{client}" in trust
    trust[f"client:{client}"] = {"trusted_at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                                 "note": "hub (mcp-gateway join)"}
    save_trust(trust)
    render()
    if not restart(quiet=True):
        print("FAIL")
        die("this computer's gateway did not come back after the change. Check: mcp-gateway doctor")
    token = read_env()[var]
    print("ok")
    step(4, n, "Registering with the hub (the hub tests the connection back to this computer)")
    payload = json.dumps({"code": code, "name": name, "label": label, "url": node + "/mcp",
                          "health_url": node + "/healthz", "token": token}).encode()
    rc, body = http_get(hub + "/pair/register", timeout=30, data=payload, method="POST",
                        headers={"Content-Type": "application/json"})
    try:
        res = json.loads(body)
    except ValueError:
        res = {"ok": False, "error": body.decode(errors="replace")[:200]}
    if rc != 200 or not res.get("ok"):
        print("FAIL")
        # undo step 3 so no credential stays trusted for nothing
        s = load()
        if created and client in s["clients"]:
            s["clients"].remove(client)
            env = read_env(); env.pop(var, None); write_env(env)
        s["hub"] = {}
        s["role"] = role_before          # a failed join leaves this computer what it was (not a node of nothing)
        save(s)
        if not trusted_before:
            trust = load_trust(); trust.pop(f"client:{client}", None); save_trust(trust)
        render(); restart(quiet=True)
        if rc == 426:
            # The hub cannot serve this computer's version: check for an update at once (from the release source,
            # never from the hub), then the same join command works.
            print(res.get("error") or "update needed")
            print("Checking for an update now ...")
            try:
                r = load_module("updater").check("update-needed")
            except SystemExit:
                r = "failed"
            die("this computer " + ("was updated; run the same join command again (get a new code if this one expired)."
                                    if r == "updated" else f"could not update ({r}); see: mcp-gateway update log"))
        die(res.get("error") or f"the hub answered HTTP {rc}")
    print("ok")
    print(f"\nSUCCESS: this computer is now device '{name}' ({label}) of the hub '{hub_name}'.")
    print("Both directions work: this computer reached the hub, and the hub reached this computer.")
    print("Next: nothing more here. The hub adds this computer by itself within about 10 seconds (its website's\n"
          "      Home page shows it; a `mcp-gateway pair` running on the hub finishes by itself). Then use the HUB's\n"
          "      connector in your apps (the website's Connect apps page, or `mcp-gateway connect` on the hub).")
    # install.sh sets MCPGW_NO_WHOAMI: its own Desktop step does this (one restart), or --no-desktop was given.
    if not os.environ.get("MCPGW_NO_WHOAMI") and whoami_wanted(load()):
        print()
        try:
            cmd_desktop(["--whoami-only"])
        except (Exception, SystemExit) as e:
            print(f"Joined, but device_whoami was not wired into the Claude apps ({e}). Later: mcp-gateway desktop --whoami-only")
