"""`tailscale-key`: the hub's own Tailscale key (docs/TAILSCALE_HUB_KEY.md). Off until the owner stores one.

The work is done by gateway/ts_hubkey.py as root (its secret is root-only), so this command finds that file and runs
it through sudo; on a hub whose gateway already runs as root it runs it directly.
"""
import os
import sys

from . import base
from .base import die

SUBCOMMANDS = ("set", "status", "log", "update", "wipe")


def helper_file():
    """gateway/ts_hubkey.py: in the release's version folder, beside the CLI's home, or in a repo checkout."""
    here = os.path.dirname(os.path.realpath(base.CLI_FILE or __file__))
    for p in (os.path.join(os.path.dirname(here), "gateway", "ts_hubkey.py"),
              os.path.join(os.path.dirname(here), "ts_hubkey.py"),
              os.path.join(base.HOME, "current", "gateway", "ts_hubkey.py"),
              os.path.join(base.HOME, "ts_hubkey.py")):
        if os.path.isfile(p):
            return p
    return None


def helper_argv(a, euid=None, user=None):
    """The command line that runs the helper for `mcp-gateway tailscale-key A...`."""
    sub = a[0] if a else "status"
    rest = list(a[1:])
    path = helper_file()
    if not path:
        die("ts_hubkey.py is missing; update the gateway (mcp-gateway update now)")
    if sub == "set" and "--user" not in rest:
        # the hub's gateway user: their settings.json lists the paired computers the helper trusts
        rest += ["--user", user or os.environ.get("USER") or ""]
    argv = ["/usr/bin/python3", "-I", path, sub] + rest
    if (os.geteuid() if euid is None else euid) != 0:
        argv = ["sudo", "--"] + argv
    return argv


def cmd_tailscale_key(a):
    if a and a[0] not in SUBCOMMANDS:
        from .base import die_unknown
        die_unknown("tailscale-key subcommand", a[0], SUBCOMMANDS, "mcp-gateway tailscale-key --help")
    argv = helper_argv(a)
    sys.stdout.flush()
    os.execvp(argv[0], argv)
