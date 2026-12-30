"""`mcp-gateway approver`: showing a headless hub's approval popups on another computer."""

import os
import sys

from .base import HOME, die, glob_mod, has_role, load, machine_name, read_env, save, slug, write_atomic
from .services import sctl
from .base import _flag_value, die_unknown, die_usage
from .helptext import KNOWN_SUBCOMMANDS


# ---------------------------------------------------------------- remote approver (headless hub)
REMOTE_DIR = os.path.join(HOME, "remote-approvers")


def cmd_approver(a):
    """approver export                  (hub) one line for the PC: tailnet URL + approvals token, to stdout only
    approver remote add [--label L]   (PC) read that line from stdin; popups for the hub on this computer
    approver remote list | remove NAME"""
    sub = a[0] if a else ""
    if not sub:
        die_usage(cmd_approver.__doc__)
    if sub not in ("export", "remote"):
        die_unknown("approver subcommand", sub, KNOWN_SUBCOMMANDS["approver"], "mcp-gateway approver --help")
    if sub == "export":
        s = load()
        if not has_role(s, "hub"):
            die("only a hub exports its approvals (this computer is not a hub)")
        url = (s.get("tailnet_url") or "").rstrip("/")
        tok = read_env().get("MCPPROXY_APPROVAL_TOKEN", "")
        if not url or not tok:
            die("no tailnet URL or approvals token yet: run `mcp-gateway role hub` first")
        if sys.stdout.isatty() and "--force" not in a:
            die("this prints a secret: pipe it to the PC instead, e.g.\n"
                "  ssh HUB mcp-gateway approver export | mcp-gateway approver remote add\n(or add --force)")
        print(f"mcpgw-approver {slug(machine_name(s))} {url} {tok}")
        if "--remote" in a:
            s["approver"] = "remote"
            save(s)
        return
    if len(a) < 2:
        die_usage(cmd_approver.__doc__)
    what = a[1]
    units = os.path.expanduser("~/.config/systemd/user")
    if what == "add":
        label_arg = _flag_value(a[2:], "--label", None, "mcp-gateway approver remote add --help")
        line = sys.stdin.readline().split()
        if len(line) != 4 or line[0] != "mcpgw-approver":
            die("expected one line from `mcp-gateway approver export` on the hub, on stdin")
        _, hub, url, tok = line
        hub = slug(hub)
        if not url.startswith("https://"):
            die("the hub's approvals URL must be its tailnet https:// address")
        label = label_arg if label_arg is not None else f"{hub.upper()} (hub)"
        import urllib.request, urllib.error
        req = urllib.request.Request(url + "/approvals/", headers={"Authorization": f"Bearer {tok}"})
        try:
            urllib.request.urlopen(req, timeout=10).read()
        except (urllib.error.URLError, OSError) as e:
            die(f"the hub's approvals API did not answer at {url}/approvals/ ({e}). "
                "On the hub: tailscale serve must route /approvals (see docs).")
        os.makedirs(REMOTE_DIR, mode=0o700, exist_ok=True)
        envf = os.path.join(REMOTE_DIR, f"{hub}.env")
        write_atomic(envf, f"MCPPROXY_APPROVAL_TOKEN={tok}\n")
        os.makedirs(units, exist_ok=True)
        unit = f"mcp-gateway-approver-{hub}.service"
        write_atomic(os.path.join(units, unit), "\n".join([
            "[Unit]", f"Description=MCP gateway approval popups for the hub {hub} (remote)",
            "After=graphical-session.target", "PartOf=graphical-session.target", "StartLimitIntervalSec=0", "",
            "[Service]", f"WorkingDirectory={HOME}", f"Environment=MCPGW_HOME={REMOTE_DIR}",
            "Environment=MCPGW_REMOTE=1", f"Environment=MCPGW_URL={url}", f"Environment=\"MCP_LABEL={label}\"",
            "Environment=MCPGW_NO_DEVWATCH=1", f"EnvironmentFile={envf}",
            f"ExecStart=/usr/bin/python3 -I {HOME}/approver.py", "Restart=always", "RestartSec=5", "",
            "[Install]", "WantedBy=graphical-session.target", ""]), mode=0o644)
        sctl("daemon-reload")
        r = sctl("enable", "--now", unit)
        if r.returncode != 0:
            die(f"could not start {unit}: {r.stderr.strip()}")
        print(f"Popups for the hub '{hub}' now appear on this computer ({unit}).")
        print("When this computer is off or logged out, the hub refuses every request that needs a click.")
    elif what == "list":
        for f in sorted(glob_mod(os.path.join(REMOTE_DIR, "*.env"))):
            n = os.path.basename(f)[:-4]
            act = sctl("is-active", f"mcp-gateway-approver-{n}.service").stdout.strip()
            print(f"{n}: {act}")
    elif what == "remove":
        if len(a) < 3:
            die_usage("approver remote remove NAME (see: mcp-gateway approver remote remove --help)")
        hub = slug(a[2])
        unit = f"mcp-gateway-approver-{hub}.service"
        sctl("disable", "--now", unit)
        for f in (os.path.join(units, unit), os.path.join(REMOTE_DIR, f"{hub}.env")):
            if os.path.exists(f):
                os.remove(f)
        sctl("daemon-reload")
        print(f"removed {unit}")
    else:
        die_unknown("approver remote subcommand", what, ("add", "list", "remove"), "mcp-gateway approver remote --help")
