"""Tailscale: the public Funnel paths (`funnel`) and the tailnet-only serve paths of hubs and devices."""

import subprocess

from .base import PORT, die, has_role, load, save, tailscale_status
from .render import render
from .services import restart


# ---------------------------------------------------------------- Tailscale Funnel
FUNNEL_PORT = 443          # canonical: matches the OAuth issuer (no port in the URL)


LEGACY_FUNNEL_PORTS = (10000,)   # older installs used :10000; uninstall cleans both


FUNNEL_PATHS = ["/mcp", "/token", "/register", "/authorize", "/.well-known", "/icon.png", "/favicon.ico"]


TAILNET_PORT = 8766        # tailnet-only (never public): hub <-> node traffic and the /join page


TAILNET_PATHS = ["/mcp", "/healthz", "/join", "/pair", "/device"]   # /device: popups + reports (multi-device)


# A hub also serves its approvals API on the tailnet, so a headless hub can be approved from the owner's PC
# (`mcp-gateway approver export` on the hub, `mcp-gateway approver remote add` on the PC). Bearer token only.
# /hub is the hub's own website (home, add a device, connect apps, approvals, chats, settings): tailnet only too,
# and the daemon itself refuses any request without a Tailscale identity or from another origin.
HUB_TAILNET_PATHS = ["/approvals", "/hub"]


# This computer's tailnet DNS name; exits with help if Tailscale is not ready.
def tailnet_dns():
    st = tailscale_status()
    if st is None:
        die("Tailscale isn't installed. Install:  curl -fsSL https://tailscale.com/install.sh | sh   then: sudo tailscale up")
    if st.get("BackendState") != "Running":
        die(f"Tailscale is {st.get('BackendState') or 'not running'}. Log in with:  sudo tailscale up   (then re-run this)")
    dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    if not dns:
        die("no MagicDNS name. Enable MagicDNS + HTTPS Certificates at https://login.tailscale.com/admin/dns")
    return dns


def _ts(args):
    r = subprocess.run(["tailscale"] + args, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        msg = (r.stdout + r.stderr).strip()
        hint = ""
        if "operator" in msg.lower() or "access denied" in msg.lower():
            hint = "\nFix: sudo tailscale set --operator=$USER   (then re-run)"
        elif "funnel" in msg.lower():
            hint = "\nFunnel is not allowed for this machine yet: open the link above (or https://login.tailscale.com/admin/acls), allow Funnel + HTTPS, then re-run."
        die(f"tailscale {' '.join(args[:2])} failed:\n{msg}{hint}")


def cmd_funnel(args):
    """Expose ONLY the MCP/OAuth paths publicly on https://<this-pc>.<tailnet>.ts.net (port 443)."""
    dns = tailnet_dns()
    for pth in FUNNEL_PATHS:
        _ts(["funnel", "--bg", f"--https={FUNNEL_PORT}", f"--set-path={pth}", f"http://127.0.0.1:{PORT}{pth}"])
    s = load()
    s["public_url"] = f"https://{dns}"
    save(s); render(); restart()
    print(f"Public access on. Only these paths are exposed: {' '.join(FUNNEL_PATHS)}")
    if "--quiet" in args:       # the installer prints the one final block itself
        return
    paste_block("Connector URL for Claude.ai / Gemini / any MCP app", s["public_url"] + "/mcp",
                "Next: mcp-gateway connect   (step-by-step for each app)")


# The paths published to the tailnet only.
def tailnet_paths(s=None):
    s = s if s is not None else load()
    return TAILNET_PATHS + (HUB_TAILNET_PATHS if has_role(s, "hub") else [])


def tailnet_serve():
    """Tailnet-only HTTPS (never public) for hub <-> node traffic: https://<this-pc>.<tailnet>.ts.net:8766"""
    dns = tailnet_dns()
    for pth in tailnet_paths():
        _ts(["serve", "--bg", f"--https={TAILNET_PORT}", f"--set-path={pth}", f"http://127.0.0.1:{PORT}{pth}"])
    url = f"https://{dns}:{TAILNET_PORT}"
    s = load()
    s["tailnet_url"] = url
    save(s)
    return url


def paste_block(label, value, after=""):
    """The one value the user must copy, alone and unmissable. Nothing else is printed near it."""
    bar = "=" * max(60, len(value) + 8)
    print(f"\n{bar}\n  PASTE THIS  ({label})\n\n      {value}\n\n{bar}")
    if after:
        print(after)
