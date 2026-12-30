#!/usr/bin/env python3
"""`mcp-gateway setup`: one command per role, with sensible defaults, that can be run again at any time.

  mcp-gateway setup            asks which role (arrow-key menu)
  mcp-gateway setup hub        an always-on computer (a TV box, a mini PC) that fronts your laptops; works over SSH
  mcp-gateway setup laptop     a computer you work on: finds your hub on the tailnet, pairs, picks its tools
  mcp-gateway setup app        the phone app (Gateway): pick a phone on adb, install, open it, what to tap
  mcp-gateway setup reboot     'restart and log in once' and 'log back in after a crash': only where supported, with
                               the support level (Tested / Experimental), and the features' local on/off

Every question has a default (Enter takes it). Anything can be answered up front, which is how headless and
scripted setups work:
  --yes / --non-interactive    take the defaults for everything not given (also automatic with no terminal)
  --KEY VALUE                  answer one question (keys: `mcp-gateway setup --help`), e.g. --access tailnet
  --set KEY=VALUE              the same
  --answers FILE               many answers (docs/SETUP.md: `key = value` lines or JSON, [hub]/[laptop] sections)
  --no-upgrade                 never upgrade an existing install from these files

Re-running is safe: every step first looks at what is already set up and offers to keep it (with --yes it is
kept). An existing config is never overwritten without a question. Failures say what happened and the exact next
step; finished steps are kept. A log of every run: ~/.mcp-gateway/logs/setup-<time>.log (no secrets in it).

This module is loaded by bin/mcp-gateway (`cli` = that module) and uses only the standard library.
"""
import contextlib
import datetime
import filecmp
import importlib.util
import io
import json
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import traceback
from concurrent.futures import ThreadPoolExecutor


def _sibling(name):
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), f"{name}.py")
    spec = importlib.util.spec_from_file_location(f"mcpgw_{name}", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


tui = _sibling("tui")

BOOTSTRAP = "curl -fsSL https://raw.githubusercontent.com/harshp2008/mcp-gateway/main/install.sh | bash"
ROLE_ALIASES = {"hub": "hub", "laptop": "laptop", "device": "laptop", "node": "laptop", "computer": "laptop",
                "pc": "laptop", "desktop": "laptop", "app": "app", "phone": "app",
                "reboot": "reboot", "restart": "reboot", "crash": "reboot"}

# Every question's key: (roles it applies to, what it is). Flags are --key-with-dashes VALUE.
KEYS = {
    "role": ("all", "hub | laptop | app (instead of the first word)"),
    "go": ("all", "yes: start without the 'Go ahead?' question"),
    "upgrade": ("hub laptop", "yes | no: upgrade an existing install from these files when they are newer"),
    "name": ("hub laptop", "this computer's name: lowercase letters, digits, dashes (default: the hostname)"),
    "label": ("laptop", "how chats show this computer, e.g. \"Old laptop\""),
    "access": ("hub", "funnel (public URL for Claude.ai/Gemini web, default) | tailnet (your devices only) | url"),
    "url": ("hub", "your own public https URL (with --access url)"),
    "tools": ("hub", "none (default: the hub only fronts your laptops) | terminal (a shell on the hub too)"),
    "oauth": ("hub", "both (Claude's published identity or automatic registration, default) | dcr"),
    "connect_window": ("hub", "yes (default: new apps sign in only after `mcp-gateway connect open`) | no"),
    "approvals": ("hub", "here (popups on this computer's screen) | laptop (a laptop answers them)"),
    "updater": ("hub laptop", "yes (default: updates itself) | no"),
    "default_computer": ("hub", "which computer a chat uses when it does not say (a device name, or none)"),
    "add_laptop": ("hub", "wait (show a code and wait) | print (show a code, default without a terminal) | skip"),
    "install_tailscale": ("hub laptop", "yes | no: install Tailscale with its official installer (sudo)"),
    "tailscale_up": ("hub laptop", "yes | no: run `sudo tailscale up` now"),
    "operator": ("hub laptop", "yes | no: run `sudo tailscale set --operator=$USER` when Tailscale needs it"),
    "hub": ("laptop", "the hub: its name on your tailnet (rk3188-box) or the URL `mcp-gateway pair` printed; none = no hub"),
    "switch_hub": ("laptop", "yes | no: join another hub than the one this laptop already uses"),
    "code": ("laptop", "the pairing code from the hub (ABCD-EFGH)"),
    "code_from": ("laptop", "ssh (get the code from the hub over SSH) | type"),
    "ssh": ("laptop", "the SSH target of the hub (user@host) for the code and the approvals line"),
    "backends": ("laptop", "tool servers, comma separated: terminal,gortex,figcraft,... (none = none)"),
    "gortex_folder": ("laptop", "the folder gortex works in (holding your tracked repositories)"),
    "hub_approvals": ("laptop", "ssh | paste | no: show the hub's approval popups on this laptop"),
    "approvals_line": ("laptop", "the line from `mcp-gateway approver export --remote` on the hub (secret)"),
    "local_popups": ("laptop", "yes | no: start this laptop's own approval popups"),
    "sudo_broker": ("laptop", "yes | no: install (or update) the sudo broker, sudo approved from the phone"),
    "reboot_action": ("reboot", "install (default when not installed) | status | remove"),
    "experimental_ok": ("reboot", "no (default) | yes: set up a backend that is Experimental / not tested here"),
    "reboot_session": ("reboot", "the desktop session the one auto-login starts, when the login screen cannot tell (plasma, sway)"),
    "reboot_remove_now": ("reboot", "no (default) | yes: with --reboot-action remove, run it now with sudo"),
    "remote_restart": ("reboot", "yes | no: allow 'restart and log in once' (local on/off, sudo broker)"),
    "crash_login": ("reboot", "no | yes: ask the phone to log back in after a crash"),
    "camera_peek": ("reboot", "no | yes: the crash request can show the webcam, on demand only"),
    "reboot_once": ("laptop reboot", "skip (default) | sudo | phone | show: the opt-in 'reboot and log in once' helper"),
    "claude_apps": ("hub laptop", "yes | no: connect Claude Desktop / Claude Code on this computer"),
    "doctor": ("hub laptop", "yes (default) | no: run `mcp-gateway doctor` at the end"),
    "install_adb": ("app", "yes | no: install adb (sudo apt install adb)"),
    "phone": ("app", "the phone: its serial, its number in `mcp-gateway app list`, or its model"),
    "phone_wait": ("app", "again | wifi | stop: what to do when no phone shows up"),
    "install": ("app", "yes | no: install or update the app on the phone"),
}
BOOL_FLAGS = {"go", "upgrade", "connect_window", "updater", "install_tailscale", "tailscale_up", "operator",
              "switch_hub", "local_popups", "sudo_broker", "claude_apps", "doctor", "install_adb", "install"}

NAME_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,29}")
LABEL_RE = re.compile(r"[A-Za-z0-9 ._()'-]{1,40}")
BROKER_LIB = os.path.expanduser("~/.local/lib/mcpgw-sudo")
BROKER_WRAPPER = os.path.expanduser("~/.local/bin/mcp-gateway-sudo")
UNIT_DIR = os.path.expanduser("~/.config/systemd/user")
REBOOT_HELPER = "/usr/local/sbin/mcpgw-reboot-once"


# A setup step that could not be done: what, why and what to do next.
class StepFailed(Exception):
    def __init__(self, what, why, next_step=""):
        super().__init__(f"{what}: {why}")
        self.what, self.why, self.next_step = what, why, next_step


# ---------------------------------------------------------------------------------------------- helpers

def vkey(v):
    """Sort key of a version X.Y.Z[-pre]: a release sorts above its pre-releases; junk sorts lowest."""
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.+-]+))?", (v or "").strip())
    if not m:
        return (-1,)
    pre = m.group(4)
    return (int(m.group(1)), int(m.group(2)), int(m.group(3)), 0 if pre else 1, pre or "")


# A file's stripped text, or "".
def read_text(p):
    try:
        with open(p) as f:
            return f.read().strip()
    except OSError:
        return ""


# The host part of a URL.
def hostname(url):
    from urllib.parse import urlparse
    return urlparse(url).hostname or ""


def _is_loopback_url(url):
    return hostname(url).lower().strip("[]") in ("127.0.0.1", "localhost", "::1")


class Ctx:
    """One setup run: the CLI module, the questions, what was done and what is left."""

    def __init__(self, cli, ui, role, no_upgrade=False):
        self.cli, self.ui, self.role, self.no_upgrade = cli, ui, role, no_upgrade
        self.done, self.todo = [], []
        self.home = cli.HOME
        self.real = os.path.realpath(cli.HOME) == os.path.realpath(os.path.expanduser("~/.mcp-gateway"))
        self.cli_path = os.path.realpath(getattr(cli, "__file__", "") or sys.argv[0])
        self.log_path = ""
        self._log = None

    # -------------------------------------------------------------- log (no secrets: answers are not logged)
    # Start the log file of this setup run.
    def open_log(self):
        try:
            d = os.path.join(self.home, "logs")
            os.makedirs(d, mode=0o700, exist_ok=True)
            self.log_path = os.path.join(d, f"setup-{datetime.datetime.now().strftime('%Y%m%d-%H%M%S')}.log")
            fd = os.open(self.log_path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            self._log = os.fdopen(fd, "a")
        except OSError:
            self._log = None

    # Write one line to that log.
    def log(self, s):
        if self._log:
            self._log.write(f"{datetime.datetime.now().strftime('%H:%M:%S')} {s}\n")
            self._log.flush()

    # Note a finished step for the summary.
    def did(self, s):
        self.done.append(s)
        self.log("done: " + s)
        self.ui.ok(s)

    # Note something left for the owner to do, with the command for it.
    def later(self, s, cmd=""):
        self.todo.append((s, cmd))
        self.log(f"to do: {s} | {cmd}")
        self.ui.warn(s + (f"\n      next: {cmd}" if cmd else ""))

    # -------------------------------------------------------------- calling the CLI's own functions
    def call(self, what, fn, *a, next_step="", quiet=False):
        """Run a CLI function. Its `die(...)` (SystemExit with a message) becomes StepFailed with the next step."""
        buf = io.StringIO()
        try:
            if quiet:
                with contextlib.redirect_stdout(buf):
                    return fn(*a)
            return fn(*a)
        except SystemExit as e:
            if e.code in (0, None):
                return None
            msg = str(e.code)
            if msg.startswith("error: "):
                msg = msg[7:]
            self.log(f"step failed: {what}: {msg}\n{buf.getvalue()}")
            raise StepFailed(what, msg, next_step)
        finally:
            if quiet and buf.getvalue():
                self.log(f"[{what}] " + buf.getvalue().strip())

    # -------------------------------------------------------------- external programs
    def run(self, cmd, tty=False, capture=False, timeout=None, env=None, stdin_text=None):
        """tty: the program talks to the terminal itself (sudo's password prompt, a login link)."""
        self.log("run: " + " ".join(shlex.quote(c) for c in cmd))
        kw = {"timeout": timeout, "env": env}
        if tty and self.ui.term:
            kw["stdin"] = self.ui.term.fin
            if not capture:
                kw["stdout"] = self.ui.term.fout
                kw["stderr"] = self.ui.term.fout
        elif stdin_text is not None:
            kw["input"] = stdin_text
        else:
            kw["stdin"] = subprocess.DEVNULL
        if capture:
            kw["stdout"] = subprocess.PIPE
            if not tty:
                kw["stderr"] = subprocess.PIPE
        try:
            r = subprocess.run(cmd, text=True, **kw)
        except FileNotFoundError:
            return subprocess.CompletedProcess(cmd, 127, "", f"{cmd[0]}: not found")
        except subprocess.TimeoutExpired:
            return subprocess.CompletedProcess(cmd, 124, "", f"{cmd[0]}: timed out")
        if self.ui.term and tty:
            self.ui.term.fout.flush()
        return r

    # systemctl --user (does nothing in a test home).
    def sctl(self, *a):
        if not self.real:
            return subprocess.CompletedProcess(a, 0, "", "")
        return self.cli.sctl(*a)

    # Whether a user service is active and enabled.
    def unit_state(self, unit):
        if not self.real:
            return "", ""
        return (self.cli.sctl("is-active", unit).stdout.strip(), self.cli.sctl("is-enabled", unit).stdout.strip())


# ---------------------------------------------------------------------------------------------- what is here

# What is already set up on this computer.
def detect(ctx):
    cli = ctx.cli
    st = {"installed": os.path.isfile(cli.SETTINGS) and os.path.exists(os.path.join(cli.HOME, "bin", "mcpproxyd")),
          "version": read_text(os.path.join(cli.HOME, "VERSION"))}
    s = cli.load() if os.path.isfile(cli.SETTINGS) else {"role": "", "backends": {}, "devices": {}}
    st["settings"] = s
    st["role"] = s.get("role") or ""
    st["hub"] = s.get("hub") or {}
    st["name"] = s.get("name") or ""
    st["broker"] = os.path.isfile(os.path.join(BROKER_LIB, "sudo_broker.py"))
    st["reboot_once"] = os.path.exists(REBOOT_HELPER)
    return st


def find_tree(ctx):
    """The release (or repository) files this command came from, if they can install: install.sh + VERSION and a
    prebuilt gateway or the patch to build it. None for an installed copy (HOME/bin/mcp-gateway)."""
    here = os.path.dirname(os.path.dirname(ctx.cli_path))
    if os.environ.get("MCPGW_SETUP_TREE"):
        here = os.environ["MCPGW_SETUP_TREE"]
    if os.path.realpath(here) == os.path.realpath(ctx.home):
        return None
    if all(os.path.isfile(os.path.join(here, f)) for f in ("install.sh", "VERSION")) and (
            os.path.isfile(os.path.join(here, "bin", "mcpproxyd"))
            or os.path.isfile(os.path.join(here, "patches", "mcpproxy.patch"))):
        return here
    return None


def source(ctx, tree_rel, flat_rel=None):
    """A file of the release: from the files this command runs from, the current version, or the flat install."""
    tree = os.path.dirname(os.path.dirname(ctx.cli_path))
    cands = [os.path.join(tree, tree_rel), os.path.join(ctx.home, "current", tree_rel)]
    if flat_rel:
        cands.append(os.path.join(ctx.home, flat_rel))
    for p in cands:
        if os.path.exists(p):
            return p
    return None


# Is there a desktop session to show windows on?
def has_display():
    return bool(os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY"))


# ---------------------------------------------------------------------------------------------- shared steps

# Install or upgrade the gateway here if needed.
def ensure_installed(ctx, st, role_flag, name, extra=(), env_extra=None):
    ui = ctx.ui
    tree = find_tree(ctx)
    tv = read_text(os.path.join(tree, "VERSION")) if tree else ""
    if st["installed"]:
        if tv and vkey(tv) > vkey(st["version"]) and not ctx.no_upgrade:
            if ui.confirm("upgrade", f"Upgrade mcp-gateway here from {st['version'] or '?'} to {tv}? "
                                     "(trust, sign-ins, keys and settings are kept)", True):
                run_installer(ctx, tree, ["--from-setup"], env_extra)
                ctx.did(f"upgraded mcp-gateway to {tv}")
                return
        ui.ok(f"mcp-gateway {st['version'] or '(unknown version)'} is installed here (it updates itself)")
        return
    if not tree:
        raise StepFailed("Installing", "these files cannot install mcp-gateway (no install.sh next to this command)",
                         f"use the one-line installer:  {BOOTSTRAP}")
    args = ["--from-setup"] + (["--role", role_flag] if role_flag else []) + (["--name", name] if name else []) + list(extra)
    run_installer(ctx, tree, args, env_extra)
    ctx.did(f"installed mcp-gateway {tv}")


# Run the release's install.sh.
def run_installer(ctx, tree, args, env_extra=None):
    env = dict(os.environ)
    env.update(env_extra or {})
    ctx.ui.say("")
    r = ctx.run(["bash", os.path.join(tree, "install.sh"), *args], env=env)
    if r.returncode != 0:
        raise StepFailed("Installing", "the installer stopped (its message and the log's path are just above)",
                         f"fix what it says, then run:  mcp-gateway setup {ctx.role}   (finished steps are kept)")


def tailscale_ready(ctx, why):
    """Tailscale installed, logged in. Offers to fix both (through sudo itself). False = noted as still to do."""
    if os.environ.get("MCPGW_TAILNET_URL"):
        return True          # test instances and hand-made setups give the tailnet address themselves
    cli, ui = ctx.cli, ctx.ui
    st = cli.tailscale_status()
    if st is None:
        ui.warn(f"Tailscale is not installed. It is needed {why}.")
        if ui.interactive and ui.confirm("install_tailscale", "Install Tailscale now with its official installer? "
                                                              "(sudo asks for your password)", True):
            ctx.run(["sh", "-c", "curl -fsSL https://tailscale.com/install.sh | sh"], tty=True)
            st = cli.tailscale_status()
        if st is None:
            ctx.later("install Tailscale and log in (same account on every computer)",
                      "curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up")
            return False
    if st.get("BackendState") != "Running":
        ui.warn(f"Tailscale is {st.get('BackendState') or 'not running'} here. It is needed {why}.")
        if ui.interactive and ui.confirm("tailscale_up", "Log in to Tailscale now? (`sudo tailscale up` prints a login "
                                                         "link: open it, use the same account as your other computers)", True):
            ctx.run(["sudo", "tailscale", "up"], tty=True)
            st = cli.tailscale_status() or {}
        if st.get("BackendState") != "Running":
            ctx.later("log in to Tailscale (same account on every computer)", "sudo tailscale up")
            return False
    ui.ok("Tailscale connected (" + ((st.get("Self") or {}).get("DNSName") or "").rstrip(".") + ")")
    return True


def with_operator(ctx, what, fn, *a, next_step=""):
    """Run a CLI step that changes `tailscale serve/funnel`; when Tailscale says this user may not, offer
    `sudo tailscale set --operator=$USER` once and try again."""
    try:
        return ctx.call(what, fn, *a, next_step=next_step, quiet=True)
    except StepFailed as e:
        low = e.why.lower()
        if "operator" not in low and "access denied" not in low:
            raise
        user = os.environ.get("USER") or ""
        ctx.ui.warn("Tailscale needs to let this user change its settings (one time).")
        if ctx.ui.interactive and ctx.ui.confirm("operator", f"Run `sudo tailscale set --operator={user}` now? "
                                                             "(sudo asks for your password)", True):
            r = ctx.run(["sudo", "tailscale", "set", f"--operator={user}"], tty=True)
            if r.returncode == 0:
                return ctx.call(what, fn, *a, next_step=next_step, quiet=True)
        raise StepFailed(what, "Tailscale does not let this user change it yet",
                         f"sudo tailscale set --operator={user}   then: mcp-gateway setup {ctx.role}")


# Offer to run `doctor` at the end.
def run_doctor(ctx):
    if not ctx.ui.confirm("doctor", "Check everything now (mcp-gateway doctor)?", True):
        return
    ctx.ui.step("Check")
    try:
        ctx.cli.cmd_doctor([])
        ctx.did("doctor: all good")
    except SystemExit as e:
        if e.code not in (0, None):
            ctx.later("doctor found problems: run the fix line under each FAIL above", "mcp-gateway doctor")
    except Exception as e:  # noqa: BLE001 - a broken check must not undo a finished setup
        ctx.log("doctor crashed: " + traceback.format_exc())
        ctx.later(f"the check itself failed ({type(e).__name__}: {e}); setup is done", "mcp-gateway doctor")


# Apply the settings and restart the gateway.
def restart_gateway(ctx):
    ctx.call("Applying settings", ctx.cli.render, True, quiet=True)
    if not ctx.real and not os.environ.get("MCPGW_RESTART_CMD"):
        return
    if not ctx.cli.restart(quiet=True):
        ctx.later("the gateway did not answer after the restart", "mcp-gateway doctor")


# Turn the automatic updater service on or off.
def set_updater(ctx, on):
    if not ctx.real:
        return
    act, en = ctx.unit_state("mcp-gateway-updater.service")
    if on and (act != "active" or en != "enabled"):
        r = ctx.sctl("enable", "--now", "mcp-gateway-updater.service")
        if r.returncode == 0:
            ctx.did("updater on (this computer keeps itself on the latest release)")
        else:
            ctx.later("the updater service did not start", "systemctl --user enable --now mcp-gateway-updater")
    elif not on and (act == "active" or en == "enabled"):
        ctx.sctl("disable", "--now", "mcp-gateway-updater.service")
        ctx.did("updater off (later: systemctl --user enable --now mcp-gateway-updater)")
    else:
        ctx.ui.ok("updater " + ("on" if on else "off") + " (as before)")


# Offer to connect Claude Desktop and Claude Code on this computer.
def wire_claude_apps(ctx, whoami_only):
    found = os.path.exists(ctx.cli.DESKTOP_CFG) or shutil.which("claude-desktop") or shutil.which("claude")
    if not found or not ctx.real:
        return
    if not ctx.ui.confirm("claude_apps", "Connect Claude Desktop / Claude Code on this computer to the gateway? "
                                         "(asks before closing Claude Desktop)", True):
        return
    ctx.ui.step("Claude apps")
    try:
        ctx.call("Claude apps", ctx.cli.cmd_desktop, ["--whoami-only"] if whoami_only else [],
                 next_step="mcp-gateway desktop" + (" --whoami-only" if whoami_only else ""))
        ctx.did("Claude apps on this computer wired to the gateway")
    except StepFailed as e:
        ctx.later(f"Claude apps not wired ({e.why})", e.next_step)


# Tell the owner if `mcp-gateway` is not yet on their PATH.
def path_note(ctx):
    if ctx.real and not shutil.which("mcp-gateway"):
        ctx.later("`mcp-gateway` is in ~/.local/bin, which this shell does not search yet",
                  "open a new terminal (or log out and in); until then: ~/.local/bin/mcp-gateway")


# ---------------------------------------------------------------------------------------------- hub

# This tailnet's DNS suffix.
def tailnet_suffix(ctx):
    st = ctx.cli.tailscale_status() or {}
    dns = ((st.get("Self") or {}).get("DNSName") or "").rstrip(".")
    return dns.split(".", 1)[1] if "." in dns else ""


def pair_code(ctx):
    """A one-time code that does not wait (cmd_pair --no-wait): printed with the laptop's command."""
    ctx.call("Pairing code", ctx.cli.cmd_pair, ["--no-wait", "--no-qr"], next_step="mcp-gateway pair")


# `setup hub`.
def setup_hub(ctx):
    cli, ui = ctx.cli, ctx.ui
    st = detect(ctx)
    s = st["settings"]
    ui.title("Set up this computer as a HUB")
    ui.note("A hub is an always-on computer (a TV box, a mini PC, a desktop) that fronts your laptops: Claude has ONE\n"
            "connector for the hub, and each chat runs its tools on the laptop it picks. Run this on the hub itself\n"
            "(over SSH is fine).")
    if st["installed"]:
        ui.ok(f"already installed here: role {st['role'] or 'standalone'}, version {st['version'] or '?'}"
              " (each question shows what is set now; Enter keeps it)")
    if "node" in (st["role"] or "").split("+"):
        ui.warn("This computer is also a device of the hub " + (st["hub"].get("name") or "?") + ". That stays.")
    armv7 = os.uname().machine.lower() in ("armv7l", "armv6l")

    ui.step("Questions")
    name = ui.text("name", "Name of this hub (shown in apps and on your laptops)",
                   default=st["name"] or cli.slug(socket.gethostname()), transform=cli.slug,
                   validate=lambda v: None if NAME_RE.fullmatch(v) else "use 1-30 lowercase letters, digits or dashes")
    pub = s.get("public_url") or ""
    cur_access = "funnel"
    if st["installed"]:
        cur_access = "tailnet"
        if pub:
            cur_access = "funnel" if pub.endswith(".ts.net") else "url"
    access = ui.choose("access", "How should Claude.ai / Gemini on the web reach it?", [
        ("funnel", "Public URL with Tailscale Funnel", "web apps can reach it (recommended)"),
        ("tailnet", "Tailnet only", "only your own devices: Claude Desktop/Code on them, no web apps"),
        ("url", "My own public URL", "you run your own reverse proxy in front of it"),
    ], default=cur_access)
    url = ""
    if access == "url":
        url = ui.text("url", "Your public https URL (without /mcp)", default=pub,
                      transform=lambda v: v.rstrip("/").removesuffix("/mcp"),
                      validate=lambda v: None if re.fullmatch(r"https://[A-Za-z0-9.-]+(:\d+)?(/[^\s]*)?", v)
                      else "it must start with https://")
    tools = "none"
    if not st["installed"]:
        if armv7:
            ui.ok("tools on the hub: none (32-bit ARM has no command guard build; the hub fronts your laptops)")
        else:
            tools = ui.choose("tools", "Should the hub have tools of its own?", [
                ("none", "No, it only fronts my laptops", "best for a small always-on box (default)"),
                ("terminal", "A terminal on the hub too", "chats can run commands on the hub itself"),
            ], default="none")
    cur_oauth = "dcr" if s.get("oauth_client_mode") == "dcr" else "both"
    oauth = ui.choose("oauth", "How may apps sign in (OAuth)?", [
        ("both", "Claude's published identity or automatic registration", "works with Claude.ai, Gemini, others (default)"),
        ("dcr", "Automatic registration only", "turns Claude's published-identity path off"),
    ], default=cur_oauth)
    cw = ui.confirm("connect_window", "Keep the connect window on? (new apps can sign in only after you run "
                                      "`mcp-gateway connect open`; strangers cannot raise a popup)",
                    not cli.connect_window_off(s))
    if s.get("approver") == "remote":
        cur_appr = "laptop"
    elif st["installed"]:
        cur_appr = "here"
    else:
        cur_appr = "here" if has_display() else "laptop"
    approvals = ui.choose("approvals", "Where should approval popups appear (new apps, risky calls)?", [
        ("here", "On this computer's screen", "this hub has a desktop you look at"),
        ("laptop", "On my laptop", "this hub has no screen; `setup laptop` offers to show them there"),
    ], default=cur_appr)
    upd_on = True
    if st["installed"]:
        act, en = ctx.unit_state("mcp-gateway-updater.service")
        upd_on = en == "enabled" or not ctx.real
    updater = ui.confirm("updater", "Keep the hub up to date by itself? (hub first, laptops follow)", upd_on)
    devs = s.get("devices") or {}
    default_dev = None
    if len(devs) >= 2:          # with one computer every chat uses it; the question starts to matter at two
        cur_d, _ = cli.md_prefs(s)
        default_dev = ui.choose("default_computer", "Which computer should a chat use when it does not say?",
                                [(d, spec.get("label") or d.upper(), d) for d, spec in sorted(devs.items())]
                                + [("none", "None: ask in the chat", "")], default=cur_d or "none")
    if ui.interactive and not ui.confirm("go", "Go ahead with these answers?", True):
        raise tui.Abort()

    ui.step("Install")
    env_extra = {"MCPGW_NO_UPDATER": "1"} if not updater else {}
    extra = ["--no-funnel"] + (["--no-backends"] if tools == "none" else [])
    ensure_installed(ctx, st, "hub", name, extra, env_extra)
    st = detect(ctx)
    s = cli.load()

    ui.step("Tailnet")
    ts_ok = tailscale_ready(ctx, "so your laptops (and the web, through Funnel) can reach the hub")
    if ts_ok:
        if not cli.has_role(s, "hub") or not s.get("tailnet_url"):
            cli.set_role(s, "hub")
            cli.save(s)
            try:
                with_operator(ctx, "Making the hub reachable on the tailnet", cli.ensure_tailnet_url, s,
                              next_step="mcp-gateway role hub")
            except StepFailed as e:
                ts_ok = False
                ctx.later(f"the hub is not reachable on the tailnet yet ({e.why})", e.next_step)
            s = cli.load()
        if ts_ok:
            ctx.did(f"hub reachable by your devices (tailnet only): {s.get('tailnet_url')}")
    else:
        if not cli.has_role(s, "hub"):
            cli.set_role(s, "hub")
            cli.save(s)
        if not s.get("tailnet_url"):
            ctx.later("make the hub reachable on the tailnet once Tailscale is logged in", "mcp-gateway role hub")
        else:
            ui.warn(f"until Tailscale runs here, your laptops cannot reach the hub at {s['tailnet_url']}")

    ui.step("Settings")
    s = cli.load()
    changed = []
    if name and s.get("name") != name:
        s["name"] = name
        changed.append(f"name {name}")
    if oauth == "dcr" and s.get("oauth_client_mode") != "dcr":
        s["oauth_client_mode"] = "dcr"
        changed.append("OAuth: automatic registration only")
    elif oauth == "both" and s.get("oauth_client_mode") == "dcr":
        s.pop("oauth_client_mode")
        changed.append("OAuth: published identity or automatic registration")
    o = s.get("oauth") if isinstance(s.get("oauth"), dict) else {}
    if not cw and o.get("connect_window") is not False:
        o["connect_window"] = False
        s["oauth"] = o
        changed.append("connect window OFF")
        ui.warn("With the connect window off, anyone who has the public URL can raise a sign-in popup on your screens.")
    elif cw and o.get("connect_window") is False:
        o.pop("connect_window")
        if o:
            s["oauth"] = o
        else:
            s.pop("oauth", None)
        changed.append("connect window on")
    if approvals == "laptop" and s.get("approver") != "remote":
        s["approver"] = "remote"
        changed.append("popups answered from a laptop")
    elif approvals == "here" and s.get("approver") == "remote":
        s.pop("approver")
        changed.append("popups on this screen")
    if changed:
        cli.save(s)
        restart_gateway(ctx)
        ctx.did("settings: " + ", ".join(changed))
    else:
        ui.ok("settings unchanged (OAuth " + ("automatic registration only" if oauth == "dcr" else "on")
              + ", connect window " + ("on" if cw else "OFF") + ")")
    if ctx.real:
        if approvals == "laptop":
            ctx.sctl("disable", "--now", "mcp-gateway-approver.service")
        else:
            r = ctx.sctl("enable", "--now", "mcp-gateway-approver.service")
            if r.returncode != 0 or not has_display():
                ctx.later("popups appear only while someone is logged in to this computer's desktop",
                          "log in to the desktop, or: mcp-gateway setup hub --approvals laptop")

    ui.step("Public access")
    s = cli.load()
    if access == "funnel":
        if ts_ok:
            try:
                with_operator(ctx, "Public URL (Tailscale Funnel)", cli.cmd_funnel, ["--quiet"],
                              next_step="mcp-gateway funnel")
                s = cli.load()
                ctx.did(f"public URL for web apps: {s.get('public_url')}/mcp")
            except StepFailed as e:
                ctx.later(f"no public URL yet ({e.why})", e.next_step)
        else:
            ctx.later("turn on the public URL once Tailscale works", "mcp-gateway funnel")
    elif access == "url":
        if s.get("public_url") != url:
            s["public_url"] = url
            cli.save(s)
            restart_gateway(ctx)
        ctx.did(f"public URL: {url}/mcp (your reverse proxy must forward it to 127.0.0.1:{cli.PORT})")
    else:
        if s.get("public_url"):
            old = s["public_url"]
            s["public_url"] = ""
            cli.save(s)
            restart_gateway(ctx)
            ctx.did("tailnet only: this hub no longer gives out its public URL")
            if old.endswith(".ts.net"):
                ctx.later("Funnel still forwards the old public paths; to turn it off",
                          "tailscale funnel --https=443 off")
        else:
            ui.ok("tailnet only (no public URL): Claude Desktop/Code on your devices; web apps cannot reach it")

    ui.step("Updates")
    set_updater(ctx, updater)

    s = cli.load()
    if default_dev is not None:
        cur_d, _ = cli.md_prefs(s)
        want = "" if default_dev == "none" else default_dev
        if want != cur_d:
            ctx.call("Default computer", cli.md_set_prefs, s, want, quiet=True)
            ctx.did("default computer: " + (want or "none (a chat that does not say is asked)"))

    if has_display():
        wire_claude_apps(ctx, whoami_only=True)
    if ctx.real or os.environ.get("MCPGW_RESTART_CMD"):
        run_doctor(ctx)

    ui.step("Add your laptops")
    s = cli.load()
    if not s.get("tailnet_url"):
        ctx.later("pairing needs the hub on the tailnet first", "mcp-gateway role hub   then: mcp-gateway pair")
    else:
        how = ui.choose("add_laptop", "Add a laptop now?", [
            ("wait", "Show a code and wait for the laptop", "up to 10 minutes: run `setup laptop` on it meanwhile"),
            ("print", "Show a code and finish", "the laptop has 10 minutes to use it"),
            ("skip", "Not now", "later: mcp-gateway pair"),
        ], default="wait" if ui.interactive else "print")
        if how in ("wait", "print"):
            ui.note("On the laptop run (it finds this hub by itself and asks for the code):\n"
                    f"    {BOOTSTRAP} -s -- laptop\n"
                    "or, where mcp-gateway is already installed:  mcp-gateway setup laptop")
        if how == "wait":
            ctx.call("Pairing", cli.cmd_pair, ["--no-qr"], next_step="mcp-gateway pair")
            ctx.done.append("a laptop joined")
        elif how == "print":
            pair_code(ctx)

    s = cli.load()
    pub = s.get("public_url") or ""
    where = "on the laptop you set up for them (mcp-gateway setup laptop)" if s.get("approver") == "remote" else "on this hub's screen"
    nxt = []
    if pub:
        nxt.append("Connect Claude (once): here run  mcp-gateway connect open  (a 10-minute window), then in Claude.ai\n"
                   "   Settings > Connectors > Add custom connector, paste  " + pub + "/mcp  and approve the popup\n"
                   f"   ({where}). Step by step for every app: mcp-gateway connect")
    else:
        nxt.append("Connect Claude: with no public URL, Claude Desktop/Code on your devices use it (mcp-gateway connect\n"
                   "   prints the steps); for Claude.ai on the web: mcp-gateway setup hub --access funnel")
    nxt.append("Each laptop: " + BOOTSTRAP + " -s -- laptop   (or: mcp-gateway setup laptop)\n"
               "   It needs a pairing code: here `mcp-gateway pair`"
               + (f", or the hub website {s['tailnet_url']}/hub/ > Add device" if cli.web_yaml(s) else "") + ".")
    if s.get("approver") == "remote":
        nxt.append("Approvals: `setup laptop` on your laptop offers to show this hub's popups there. Until one does,\n"
                   "   the hub refuses everything that needs a click.")
    nxt.append("Any time: mcp-gateway doctor   (what is wrong and the fix for each item)")
    path_note(ctx)
    return nxt


# ---------------------------------------------------------------------------------------------- laptop

def find_hubs(ctx, timeout=4.0):
    """Hubs on the tailnet: online Linux computers of the same Tailscale user whose tailnet port answers
    /pair/info (no secrets, no sign-in). Returns ([{name, url, host}], why-empty)."""
    cli = ctx.cli
    st = cli.tailscale_status()
    if st is None:
        return [], "Tailscale is not installed here, so no hub can be found by itself"
    if st.get("BackendState") != "Running":
        return [], f"Tailscale is {st.get('BackendState') or 'not running'} here"
    me = st.get("Self") or {}
    uid = me.get("UserID")
    cands = []
    for p in (st.get("Peer") or {}).values():
        dns = (p.get("DNSName") or "").rstrip(".")
        if not dns or not p.get("Online") or (p.get("OS") or "").lower() != "linux":
            continue
        if uid is not None and p.get("UserID") not in (None, uid):
            continue
        cands.append((dns, p.get("HostName") or dns.split(".")[0]))
    if not cands:
        return [], "no other Linux computer of yours is online on the tailnet"
    ctx.ui.say(f"  Looking for hubs on your tailnet (asking {len(cands)} computer{'s' if len(cands) != 1 else ''}) ...")

    def probe(c):
        url = f"https://{c[0]}:{cli.TAILNET_PORT}"
        code, body = cli.http_get(url + "/pair/info", timeout=timeout)
        if code != 200:
            return None
        try:
            info = json.loads(body)
        except ValueError:
            return None
        if not isinstance(info, dict) or not info.get("hub_name"):
            return None
        return {"name": cli.slug(str(info["hub_name"])), "url": url, "host": c[0]}

    with ThreadPoolExecutor(max_workers=8) as ex:
        hubs = [h for h in ex.map(probe, cands) if h]
    if not hubs:
        return [], f"none of the {len(cands)} Linux computers on your tailnet answered as a hub"
    return sorted(hubs, key=lambda h: h["name"]), ""


def hub_url_of(ctx, text, found):
    """What the person typed -> the hub's tailnet URL (https://host:8766). None if it cannot be one."""
    t = text.strip()
    if not t:
        return None
    for h in found:
        if t.lower() in (h["name"], h["host"].lower(), h["host"].split(".")[0].lower(), h["url"].lower()):
            return h["url"]
    if "://" in t:
        t = t.split("/join")[0].rstrip("/")
        if t.startswith("https://") or re.match(r"^http://(127\.0\.0\.1|localhost|\[::1\])(:\d+)?$", t):
            return t
        return None
    if not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", t):
        return None
    host, _, port = t.partition(":")
    if "." not in host:
        suf = tailnet_suffix(ctx)
        if suf:
            host = f"{host}.{suf}"
    return f"https://{host}:{port or ctx.cli.TAILNET_PORT}"


# Ask an address whether it is a hub; returns (info, error text).
def hub_info(ctx, url):
    code, body = ctx.cli.http_get(url.rstrip("/") + "/pair/info", timeout=10)
    if code != 200:
        return None, (body.decode(errors="replace")[:120] if isinstance(body, bytes) else str(body)) or f"HTTP {code}"
    try:
        info = json.loads(body)
        return (info if isinstance(info, dict) and info.get("hub_name") else None), "it answered, but not as a hub"
    except ValueError:
        return None, "it answered, but not as a hub"


# Why a typed pairing code cannot be right, or None.
def code_ok(cli, v):
    c = re.sub(r"[\s-]", "", v.upper())
    if len(c) != 8 or any(ch not in cli.CODE_ALPHABET for ch in c):
        return "a code is 8 letters/digits like ABCD-EFGH (from `mcp-gateway pair` on the hub)"
    return None


def ssh_hub(ctx, target, remote_args, interactive):
    """Run the hub's mcp-gateway over SSH; stdout is returned (never printed or logged: it can hold a secret)."""
    cmd = ["ssh", "-o", "ConnectTimeout=10"]
    if not interactive:
        cmd += ["-o", "BatchMode=yes"]
    cmd += [target, '"$HOME/.mcp-gateway/bin/mcp-gateway" ' + " ".join(shlex.quote(a) for a in remote_args)]
    r = ctx.run(cmd, tty=interactive, capture=True, timeout=120)
    return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()


# Can that computer be reached over SSH without a password?
def ssh_works(ctx, target):
    if not shutil.which("ssh"):
        return False
    r = ctx.run(["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=5", target, "true"], capture=True, timeout=15)
    return r.returncode == 0


# The tool servers that can be offered for this computer.
def backend_options(ctx, s, fresh=False):
    cur = s.get("backends") or {}
    opts = []
    if fresh or "terminal" in cur or shutil.which("open-terminal"):
        opts.append(("terminal", "Terminal (shell + files)", "chats run commands here; dcg blocks dangerous ones"))
    if "gortex" in cur or shutil.which("gortex"):
        opts.append(("gortex", "gortex (code search)", "search and read your tracked repositories"))
    if "figcraft" in cur or shutil.which("figcraft-cli"):
        opts.append(("figcraft", "FigCraft", "Figma-style design tool (needs its app running)"))
    for n in sorted(cur):
        if n not in ("terminal", "gortex", "figcraft", "sudo"):
            opts.append((n, n, "already set up here"))
    return opts


# `setup laptop`.
def setup_laptop(ctx):
    cli, ui = ctx.cli, ctx.ui
    st = detect(ctx)
    s = st["settings"]
    ui.title("Set up this computer as a LAPTOP of your hub")
    ui.note("It joins your hub, so the hub's one connector can run tools here. It can also show the hub's approval\n"
            "popups, approve sudo from your phone, and connect Claude Desktop/Code on this computer.")
    if st["installed"]:
        ui.ok(f"already installed here: role {st['role'] or 'standalone'}, version {st['version'] or '?'}"
              " (each question shows what is set now; Enter keeps it)")
    roles = (st["role"] or "").split("+")
    if "hub" in roles:
        ui.warn("This computer is a hub. `setup laptop` makes it ALSO a device of another hub.")
        if not ui.confirm("go", "Go on anyway?", False):
            raise tui.Abort()

    ui.step("Questions")
    name = ui.text("name", "Name of this computer (lowercase, shown in tool results)",
                   default=st["hub"].get("device") or st["name"] or cli.slug(socket.gethostname()), transform=cli.slug,
                   validate=lambda v: None if NAME_RE.fullmatch(v) else "use 1-30 lowercase letters, digits or dashes")
    cur_label = ""
    if st["hub"].get("device"):
        cur_label = ""          # the hub keeps the label; asking again would not change it there
    label = ui.text("label", "How chats should show it", default=cur_label or name.replace("-", " ").capitalize(),
                    validate=lambda v: None if LABEL_RE.fullmatch(v) else "1-40 letters, digits, spaces or . _ ( ) ' -")

    # ---- the hub
    hub_url = ""
    ts_ok = None
    joined = bool(st["hub"].get("url")) and "node" in roles
    if joined:
        keep = ui.choose("switch_hub", f"This computer is already a device of the hub {st['hub'].get('name')}. Keep it?", [
            ("no", f"Keep the hub {st['hub'].get('name')}", st["hub"].get("url")),
            ("yes", "Join another hub", "its tools move to the new hub"),
        ], default="no")
        if keep == "no":
            hub_url = st["hub"]["url"]
    if not hub_url:
        given = ui.given("hub")
        if given is not None and given.strip().lower() in ("none", "no", "skip"):
            hub_url = "none"
        elif given:
            if "://" in given:
                pre = hub_url_of(ctx, given, [])
                if not pre:
                    raise tui.AnswerError(f"hub={given!r} is not a hub name or https URL")
                is_local = _is_loopback_url(pre)
            else:
                if not re.fullmatch(r"[A-Za-z0-9.-]+(:\d+)?", given.strip()):
                    raise tui.AnswerError(f"hub={given!r} is not a hub name or https URL")
                is_local = False
            if not is_local and not os.environ.get("MCPGW_TAILNET_URL"):
                ts_ok = tailscale_ready(ctx, "to find and reach your hub")
                if not ts_ok:
                    raise StepFailed("Finding the hub", "Tailscale is not ready on this computer",
                                     "install Tailscale and log in (sudo tailscale up), then run: mcp-gateway setup laptop")
            u = hub_url_of(ctx, given, [])
            if not u:
                raise tui.AnswerError(f"hub={given!r} is not a hub name or https URL")
            ui._echo_answer("Hub", u, "given")
            hub_url = u
        else:
            if not os.environ.get("MCPGW_TAILNET_URL"):
                ts_ok = tailscale_ready(ctx, "to find and reach your hub")
            if ts_ok is False:
                found, why = [], ""
            else:
                found, why = find_hubs(ctx)
            if found:
                ui.ok("found: " + ", ".join(f"{h['name']} ({h['host']})" for h in found))
            elif why:
                ui.warn(why + ".")
            opts = [(h["url"], f"{h['name']}", h["host"]) for h in found]
            opts += [("type", "Type the hub's address", "its name on your tailnet, or the URL from `mcp-gateway pair`"),
                     ("none", "No hub for now", "this computer works on its own (standalone)")]
            pick = ui.choose("hub_pick", "Which hub should this computer join?", opts,
                             default=found[0]["url"] if len(found) == 1 else ("type" if ui.interactive else "none"))
            if pick == "type":
                def check(v):
                    u = hub_url_of(ctx, v, found)
                    if not u:
                        return "type the hub's tailnet name (e.g. rk3188-box) or its https:// URL"
                    info, why2 = hub_info(ctx, u)
                    return None if info else f"no hub answered at {u} ({why2})"
                typed = ui.text("hub_typed", "Hub address", validate=check)
                hub_url = hub_url_of(ctx, typed, found)
            else:
                hub_url = pick
    info = None
    if hub_url and hub_url != "none":
        info, why = hub_info(ctx, hub_url)
        if not info:
            raise StepFailed("Finding the hub", f"no hub answered at {hub_url} ({why})",
                             "check that the hub is on and both computers are on the same tailnet (tailscale status),"
                             " then run: mcp-gateway setup laptop")
        ui.ok(f"hub '{info['hub_name']}' answers at {hub_url}")
    need_join = bool(info) and not (joined and st["hub"].get("url", "").rstrip("/") == hub_url.rstrip("/"))
    code, code_from, target = "", "", ""
    if need_join:
        code = ui.given("code") or ""
        if code:
            why = code_ok(cli, code)
            if why:
                raise tui.AnswerError("code: " + why)
            ui._echo_answer("Pairing code", "(given)", "")
        else:
            target = ui.given("ssh") or hostname(hub_url)
            web = f"{hub_url}/hub/"
            opts = [("ssh", f"Get it from the hub over SSH (ssh {target})", "runs `mcp-gateway pair` there for you"),
                    ("type", "Type it", f"on the hub: mcp-gateway pair, or its website {web} > Add device")]
            dflt = "type"
            if ui.interactive and ssh_works(ctx, target):
                dflt = "ssh"
            elif not ui.interactive:
                if not ui.given("ssh") and ui.given("code_from") is None:
                    raise tui.AnswerError(
                        f"joining the hub {info['hub_name']} needs its one-time pairing code: add --code ABCD-EFGH "
                        f"(on the hub: mcp-gateway pair), or --ssh HOST to fetch it over SSH, or --hub none")
                dflt = "ssh"
            code_from = ui.choose("code_from", "The hub's one-time pairing code", opts, default=dflt)
            if code_from == "type":
                code = ui.text("code", "Pairing code (like ABCD-EFGH)", validate=lambda v: code_ok(cli, v))

    # ---- tools, approvals, sudo, reboot-once (questions now, work below)
    s = cli.load() if os.path.isfile(cli.SETTINGS) else {"backends": {}}
    bopts = backend_options(ctx, s, fresh=not st["installed"])
    cur = set((s.get("backends") or {}).keys()) - {"sudo"}
    checked = cur if st["installed"] else {"terminal"}
    chosen = ui.checklist("backends", "Tools on this computer (Space ticks, Enter goes on)", bopts, checked) if bopts else []
    gortex_dir = ""
    if "gortex" in chosen and "gortex" not in cur:
        d0 = os.path.expanduser("~/Documents/GITHUB PROJECTS")
        gortex_dir = ui.text("gortex_folder", "Folder gortex should work in (holding your tracked repositories)",
                             default=d0 if os.path.isdir(d0) else os.path.expanduser("~"),
                             transform=lambda v: os.path.abspath(os.path.expanduser(v)),
                             validate=lambda v: None if os.path.isdir(v) else "that folder does not exist")
    hub_name = cli.slug(info["hub_name"]) if info else ""
    hub_appr = "no"
    if info:
        have = os.path.exists(os.path.join(cli.REMOTE_DIR, f"{hub_name}.env"))
        if have:
            ui.ok(f"this computer already shows the popups of the hub {hub_name}")
        else:
            tgt = ui.given("ssh") or target or hostname(hub_url)
            hub_appr = ui.choose("hub_approvals", f"Show the hub {hub_name}'s approval popups on this computer?", [
                ("ssh", f"Yes, fetch its approvals line over SSH (ssh {tgt})", "needed when the hub has no screen"),
                ("paste", "Yes, I will paste the line", "from `mcp-gateway approver export --remote` on the hub"),
                ("no", "No", "the hub shows its popups elsewhere"),
            ], default=("ssh" if ui.interactive and shutil.which("ssh") else "no"))
            target = target or tgt
    broker_src = source(ctx, "gateway/sudo_broker.py", "sudo_broker.py")
    broker_do = False
    if broker_src or st["broker"]:
        if st["broker"]:
            same = (not broker_src) or filecmp.cmp(broker_src, os.path.join(BROKER_LIB, "sudo_broker.py"), shallow=False)
            if same:
                ui.ok("sudo broker installed (same as this release)")
            else:
                broker_do = ui.confirm("sudo_broker", "Update the sudo broker to this release? (paired phones and "
                                                      "settings are kept)", True)
        else:
            ui.note("The sudo broker lets chats run sudo here only after you approve each command on your phone\n"
                    "(Gateway app). Read its limits first: docs/SUDO.md, \"What it does NOT protect against\".")
            broker_do = ui.confirm("sudo_broker", "Install the sudo broker?", False)
    reboot_how, reboot_extra = "skip", []
    rdir = source(ctx, "scripts/linux/reboot-once", "app/reboot-once") if (st["broker"] or broker_do) else None
    reb = reboot_status(ctx, rdir, "reboot") if rdir and not st["reboot_once"] and os.path.exists(
        os.path.join(rdir, "mcpgw-login-backend")) else {}
    if reb.get("supported"):
        # offered only where this computer's login screen has a backend; its support level is in the question
        reboot_how = ui.choose("reboot_once", "Install 'restart and log in once'? (lets a chat restart this computer "
                                              "and come back logged in, after you approve on the phone; needs root "
                                              f"once; {reb.get('level_text')} here)", [
            ("skip", "Not now", "later: mcp-gateway setup reboot"),
            ("sudo", "Yes, with sudo here", "sudo asks for your password"),
            ("phone", "Yes, approved on the phone", "through the sudo broker; needs a paired phone"),
            ("show", "Show me the command", "you run it yourself"),
        ], default="skip")
        if reboot_how != "skip" and reb.get("level") != "tested":
            ui.warn("Experimental / not tested on this kind of computer: it may fail. Nothing logs you in without "
                    "your phone's yes.")
            if ui.confirm("experimental_ok", "Install it anyway?", False):
                reboot_extra.append("--experimental-ok")
            else:
                reboot_how = "skip"
                ctx.later("'restart and log in once' not installed (Experimental / not tested here)",
                          "mcp-gateway setup reboot")
    upd_on = True
    if st["installed"]:
        upd_on = ctx.unit_state("mcp-gateway-updater.service")[1] == "enabled" or not ctx.real
    updater = ui.confirm("updater", "Keep this computer up to date by itself? (follows the hub)", upd_on)
    if ui.interactive and not ui.confirm("go", "Go ahead with these answers?", True):
        raise tui.Abort()

    # ---- do it
    ui.step("Install")
    ensure_installed(ctx, st, "", name, [], {"MCPGW_NO_UPDATER": "1"} if not updater else {})
    st = detect(ctx)

    ui.step("Join the hub")
    if code:
        c = re.sub(r"[\s-]", "", code.upper())
        code = c[:4] + "-" + c[4:]
    if not info:
        ui.ok("no hub: this computer works on its own (later: mcp-gateway setup laptop)")
    elif not need_join:
        ui.ok(f"already a device of the hub {st['hub'].get('name')} ({hub_url})")
    else:
        local = _is_loopback_url(hub_url)
        if not local:
            ready = ts_ok if ts_ok is not None else tailscale_ready(ctx, "to reach the hub")
            if not ready:
                raise StepFailed("Joining the hub", "Tailscale is not ready on this computer",
                                 "sudo tailscale up   then: mcp-gateway setup laptop")
        if code_from == "ssh":
            ui.say(f"  Getting a pairing code from the hub over SSH ({target}) ...")
            rc, out, err = ssh_hub(ctx, target, ["pair", "--no-wait", "--code-only"], ui.interactive)
            code = out.splitlines()[-1].strip().upper() if out else ""
            if rc != 0 or code_ok(cli, code):
                raise StepFailed("Getting the pairing code", f"ssh {target} did not give a code"
                                 + (f" ({err.splitlines()[-1]})" if err else f" (exit {rc})"),
                                 "on the hub run  mcp-gateway pair  and then here:  mcp-gateway setup laptop --code CODE")
        old = os.environ.get("MCPGW_NO_WHOAMI")
        os.environ["MCPGW_NO_WHOAMI"] = "1"           # the Claude apps step below wires device_whoami
        try:
            ctx.call("Joining the hub", cli.cmd_join, [hub_url, code, "--name", name, "--label", label],
                     next_step="get a new code (on the hub: mcp-gateway pair) and run:  mcp-gateway setup laptop")
        finally:
            if old is None:
                os.environ.pop("MCPGW_NO_WHOAMI", None)
            else:
                os.environ["MCPGW_NO_WHOAMI"] = old
        ctx.did(f"joined the hub {hub_name} as '{name}' ({label})")

    ui.step("Tools")
    s = cli.load()
    cur = set(s.get("backends") or {}) - {"sudo"}
    for n in [o[0] for o in bopts if o[0] in chosen and o[0] not in cur]:
        args = ["add", n] + (["--cwd", gortex_dir] if n == "gortex" else [])
        try:
            ctx.call(f"Adding {n}", cli.cmd_backend, args, quiet=True, next_step=f"mcp-gateway backend add {n}")
            ctx.did(f"tool server added: {n}")
        except StepFailed as e:
            ctx.later(f"{n} not added ({e.why})", e.next_step)
    for n in sorted(cur - set(chosen)):          # unticked in the list (or left out of --backends): asked already
        ctx.call(f"Removing {n}", cli.cmd_backend, ["remove", n], quiet=True)
        ctx.did(f"tool server removed: {n} (back: mcp-gateway backend add {n})")
    s = cli.load()
    ui.ok("tools here: " + (", ".join(sorted(s.get("backends") or {})) or "none"))

    ui.step("Approvals")
    if not has_display():
        ui.ok("no desktop session in this shell: this computer's own popups show when you are logged in to its desktop")
    if ctx.real and has_display() and s.get("approver") != "remote":
        act, en = ctx.unit_state("mcp-gateway-approver.service")
        if act == "active":
            ui.ok("approval popups run on this computer's desktop")
        elif ui.confirm("local_popups", "Start this computer's approval popups now?", True):
            r = ctx.sctl("enable", "--now", "mcp-gateway-approver.service")
            (ctx.did if r.returncode == 0 else lambda m: ctx.later(m, "systemctl --user restart mcp-gateway-approver"))(
                "approval popups on this computer" if r.returncode == 0 else "the popup service did not start")
    if hub_appr in ("ssh", "paste"):
        line = ""
        if hub_appr == "ssh":
            ui.say(f"  Fetching the hub's approvals line over SSH ({target}) ...")
            rc, out, err = ssh_hub(ctx, target, ["approver", "export", "--remote"], ui.interactive)
            line = out.splitlines()[-1].strip() if out else ""
            if rc != 0 or not line.startswith("mcpgw-approver "):
                ctx.later(f"could not fetch the hub's approvals line over SSH ({(err.splitlines() or ['exit ' + str(rc)])[-1]})",
                          f"ssh {target} mcp-gateway approver export --remote | mcp-gateway approver remote add")
                line = ""
        else:
            line = ui.text("approvals_line", "Paste the line from `mcp-gateway approver export --remote` on the hub",
                           secret=True, validate=lambda v: None if v.startswith("mcpgw-approver ") and len(v.split()) == 4
                           else "it starts with mcpgw-approver and has 4 parts")
        if line:
            old_stdin = sys.stdin
            sys.stdin = io.StringIO(line + "\n")
            try:
                ctx.call("Hub popups on this computer", cli.cmd_approver, ["remote", "add"], quiet=True,
                         next_step="ssh HUB mcp-gateway approver export --remote | mcp-gateway approver remote add")
                ctx.did(f"the hub {hub_name}'s popups now appear on this computer")
            except StepFailed as e:
                ctx.later(f"hub popups not set up ({e.why})", e.next_step)
            finally:
                sys.stdin = old_stdin

    ui.step("Sudo from the phone")
    if broker_do:
        install_broker(ctx)
    elif not st["broker"]:
        ui.ok("sudo broker not installed (optional; later: mcp-gateway setup laptop --sudo-broker yes)")
    st = detect(ctx)
    if st["broker"]:
        s = cli.load()
        if "sudo" not in (s.get("backends") or {}):
            s["backends"]["sudo"] = {"command": ["/usr/bin/python3", "-I", os.path.join(BROKER_LIB, "sudo_mcp.py")],
                                     "hint": "Sudo approved from your phone. Check: systemctl --user status mcp-gateway-sudo"}
            cli.save(s)
            restart_gateway(ctx)
            ctx.did("tool server 'sudo' added (sudo_run, approved on the phone)")
    if reboot_how != "skip":
        install_reboot_once(ctx, reboot_how, reboot_extra)

    ui.step("Updates")
    set_updater(ctx, updater)

    wire_claude_apps(ctx, whoami_only=False)
    if ctx.real or os.environ.get("MCPGW_RESTART_CMD"):
        run_doctor(ctx)
    path_note(ctx)
    nxt = []
    if info:
        nxt.append(f"Nothing more on this computer: chats reach it through the hub {hub_name}'s connector\n"
                   "   (the hub adds it within about 10 seconds; on the hub: mcp-gateway devices list).")
    else:
        nxt.append("Join a hub later: mcp-gateway setup laptop   (or use this computer on its own: mcp-gateway connect)")
    if detect(ctx)["broker"]:
        nxt.append("Phone: install the Gateway app from this computer:  mcp-gateway setup app   (USB cable or Wi-Fi)")
    nxt.append("Any time: mcp-gateway doctor   (what is wrong and the fix for each item)")
    return nxt


# Install the sudo broker that the phone app approves through.
def install_broker(ctx):
    ui = ctx.ui
    if ctx.real and os.path.exists("/etc/mcpgw-sudo.conf"):     # a second, user-level broker must not be put back
        ui.ok("sudo broker is root-owned here (update: sudo scripts/linux/root-broker/install.sh)")
        return
    b = source(ctx, "gateway/sudo_broker.py", "sudo_broker.py")
    m = source(ctx, "gateway/sudo_mcp.py", "sudo_mcp.py")
    cl = source(ctx, "gateway/crash_login.py", "crash_login.py")      # since 0.1.4 (crash log-in); optional
    unit = source(ctx, "templates/mcp-gateway-sudo.service", "app/templates/mcp-gateway-sudo.service")
    if not (b and m and unit):
        ctx.later("the sudo broker's files are not in this release copy", "mcp-gateway update now   then: mcp-gateway setup laptop")
        return
    os.makedirs(BROKER_LIB, exist_ok=True)
    for src, dst in ((b, "sudo_broker.py"), (m, "sudo_mcp.py")) + (((cl, "crash_login.py"),) if cl else ()):
        tmp = os.path.join(BROKER_LIB, f".{dst}.new")
        shutil.copyfile(src, tmp)
        os.chmod(tmp, 0o755)
        os.replace(tmp, os.path.join(BROKER_LIB, dst))
    os.makedirs(os.path.dirname(BROKER_WRAPPER), exist_ok=True)
    tmp = BROKER_WRAPPER + ".new"
    with open(tmp, "w") as f:
        f.write(f"#!/bin/sh\nexec /usr/bin/python3 -I {shlex.quote(os.path.join(BROKER_LIB, 'sudo_broker.py'))} \"$@\"\n")
    os.chmod(tmp, 0o755)
    os.replace(tmp, BROKER_WRAPPER)
    if not ctx.real:
        ctx.did(f"sudo broker files in {BROKER_LIB} (test home: no service started)")
        return
    os.makedirs(UNIT_DIR, exist_ok=True)
    shutil.copyfile(unit, os.path.join(UNIT_DIR, "mcp-gateway-sudo.service"))
    ctx.sctl("daemon-reload")
    r = ctx.sctl("enable", "mcp-gateway-sudo.service")
    r2 = ctx.sctl("restart", "mcp-gateway-sudo.service")
    import time
    time.sleep(3)                    # it exits at once without a Tailscale address: look again after a moment
    up = ctx.unit_state("mcp-gateway-sudo.service")[0] == "active"
    if r.returncode == 0 and r2.returncode == 0 and up:
        ctx.did("sudo broker running (mcp-gateway-sudo); phones pair with it from the Gateway app")
    else:
        ctx.later("the sudo broker does not stay up (it needs Tailscale running here)",
                  "journalctl --user -u mcp-gateway-sudo -n 30")
    if not shutil.which("tailscale"):
        ctx.later("the phone reaches the broker over Tailscale, which is not installed here",
                  "curl -fsSL https://tailscale.com/install.sh | sh && sudo tailscale up")


def install_reboot_once(ctx, how, extra=()):
    """Run (or show) `install.sh USER [extra...]`. extra: --experimental-ok after setup's own yes, --session NAME."""
    d = source(ctx, "scripts/linux/reboot-once", "app/reboot-once")
    keep = os.path.join(ctx.home, "app", "reboot-once")
    show_dir = keep if os.path.isdir(keep) else d
    user = os.environ.get("USER") or ""
    if not d:
        ctx.later("the reboot-once files are not in this release copy", "mcp-gateway update now")
        return
    cmd = ["bash", os.path.join(d, "install.sh"), user] + list(extra)
    shown = " ".join(["sudo bash", shlex.quote(os.path.join(show_dir, "install.sh")), shlex.quote(user)]
                     + [shlex.quote(a) for a in extra])
    if how == "show" or not ctx.real:
        ctx.later("install 'restart and log in once' (as root, once)", shown)
        return
    if how == "sudo":
        r = ctx.run(["sudo"] + cmd, tty=True)
    else:
        ctx.ui.say("  Asking your phone to approve it (the request waits up to 2 minutes) ...")
        r = ctx.run([BROKER_WRAPPER, "run", "--"] + cmd, capture=True, timeout=180)
    if r.returncode == 0 and os.path.exists(REBOOT_HELPER):
        ctx.did("'restart and log in once' installed (a chat asks for it; you approve on the phone, unless bypass is on)")
    else:
        ctx.later("'restart and log in once' was not installed", shown)


# ---------------------------------------------------------------------------------------------- reboot (and crash log-in)

def reboot_status(ctx, d, mode, session=""):
    """The login backend's view of this computer (support level and why), as a dict; no root needed.
    MCPGW_TEST_LOGIN_ROOT / MCPGW_TEST_LOGIN_PLATFORM (tests only) read a temporary root instead of this computer."""
    pre = []
    if os.environ.get("MCPGW_TEST_LOGIN_ROOT"):
        pre = ["--root", os.environ["MCPGW_TEST_LOGIN_ROOT"]]
        if os.environ.get("MCPGW_TEST_LOGIN_PLATFORM"):
            pre += ["--platform", os.environ["MCPGW_TEST_LOGIN_PLATFORM"]]
    r = ctx.run([sys.executable, "-I", os.path.join(d, "mcpgw-login-backend")] + pre
                + ["status" if not pre[2:] else "detect", "--mode", mode] + (["--session", session] if session else []),
                capture=True, timeout=60)
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        return {}


KEYRING_NAMES = {"gnome-keyring": "GNOME keyring", "kwallet": "KWallet", "none": "none found"}


def keyring_text(st):
    """One line on what happens to the keyring after the one auto-login (the keyring step)."""
    kr, how = st.get("keyring") or "none", st.get("keyring_unlock") or "none"
    if kr == "none":
        return "no keyring module found: nothing to unlock"
    name = KEYRING_NAMES.get(kr, kr)
    if how == "at log-in":
        if st.get("tpm2"):
            return f"{name} unlocks at the auto-login (the password is sealed to this computer's TPM for that one log-in)"
        return (f"{name}: no usable TPM here, so nothing is sealed; apps that need it wait and your phone sends the "
                "password after the log-in")
    if st.get("display_manager") == "greetd":
        return (f"{name}: greetd's auto-login has no PAM password step, so apps that need it wait and your phone sends "
                "the password after the log-in")
    return (f"{name}: not unlocked at the auto-login yet; the installer adds that step to "
            f"/etc/pam.d/{st.get('pam_service') or '?'} (needs gcc and libpam0g-dev)")


# Say what restart and crash log-in support this computer has.
def show_reboot_status(ui, reb, rel, installed):
    ui.say("")
    ui.say(f"  This computer: {reb.get('os') or '?'}, login screen {reb.get('display_manager') or '?'}")
    if reb.get("supported"):
        ui.say(f"  Restart and log in once:       {reb.get('level_text')}"
               + (f" ({reb['tested_on']})" if reb.get("tested_on") else ""))
        ui.say(f"  Log back in after a crash:     {rel.get('level_text')}"
               + (f" ({rel['tested_on']})" if rel.get("tested_on") else ""))
        ui.say(f"  Keyring:                       {keyring_text(reb)} [{reb.get('keyring_level_text') or '?'}]")
        if reb.get("session"):
            ui.say(f"  Session after the auto-login:  {reb['session']}")
    else:
        ui.say(f"  Not supported here: {reb.get('reason') or 'unknown'}")
    ui.say(f"  Installed: {'yes' if installed else 'no'}" + (" (armed for one log-in now)" if reb.get("armed") else ""))


def setup_reboot(ctx):
    """mcp-gateway setup reboot: offer 'restart and log in once' and 'log back in after a crash' only where this
    computer supports them; say why not otherwise; show the support level and ask before anything Experimental.
    Steps: 1 support and level, 2 install (with the session when the login screen needs one), 3 the keyring step,
    4 the features' local on/off. Re-run it any time: it shows the status and offers what is missing."""
    ui = ctx.ui
    d = source(ctx, "scripts/linux/reboot-once", "app/reboot-once")
    if not d or not os.path.exists(os.path.join(d, "mcpgw-login-backend")):
        ctx.later("the reboot helper files are not in this copy", "mcp-gateway update now   then: mcp-gateway setup reboot")
        return []
    reb, rel = reboot_status(ctx, d, "reboot"), reboot_status(ctx, d, "relogin")
    installed = bool(reb.get("installed"))
    show_reboot_status(ui, reb, rel, installed)
    action = ui.choose("reboot_action", "What do you want to do?", [
        ("install", "Set it up", "install the helper and choose the features"),
        ("status", "Only show the status", "change nothing"),
        ("remove", "Remove it", "undo everything the helper installed"),
    ], default="status" if installed else "install")
    if action == "status":
        return []
    shown_dir = os.path.join(ctx.home, "app", "reboot-once") if os.path.isdir(os.path.join(ctx.home, "app", "reboot-once")) else d
    if action == "remove":
        cmd = f"sudo bash {shlex.quote(os.path.join(shown_dir, 'install.sh'))} --remove"
        if ui.confirm("reboot_remove_now", "Remove it now with sudo (asks for your password here)?", False) and ctx.real:
            r = ctx.run(["sudo", "bash", os.path.join(d, "install.sh"), "--remove"], tty=True)
            if r.returncode == 0:
                ctx.did("reboot helper removed")
                return []
        ctx.later("remove the reboot helper (as root, once)", cmd)
        return []
    extra = []
    if not reb.get("supported") and "--session" in (reb.get("reason") or "") and reb.get("backend"):
        # the one thing this login screen could not tell by itself: which session to start
        hint = "a command such as sway" if reb.get("backend") == "greetd" else "a session name such as plasma"
        s = ui.text("reboot_session", f"Which desktop session should the one auto-login start? ({hint})",
                    required=False)
        if s:
            reb, rel = reboot_status(ctx, d, "reboot", s), reboot_status(ctx, d, "relogin", s)
            if reb.get("supported"):
                extra += ["--session", s]
                ui.ok(f"session: {s}")
    if not reb.get("supported"):
        ctx.later(f"not supported here: {reb.get('reason')}",
                  "docs/REBOOT.md, \"Why not every Linux system?\", says what differs and what is covered")
        return []
    if reb.get("level") != "tested" or rel.get("level") != "tested":
        ui.warn("Part of this is Experimental / not tested on this kind of computer: it has not been tried on real\n"
                "      hardware like this one yet, so it may fail. Nothing logs you in without your phone's yes.")
        if not ui.confirm("experimental_ok", "Set it up anyway?", False):
            ctx.later("not set up (Experimental / not tested here)", "mcp-gateway setup reboot --experimental-ok yes")
            return []
        extra.append("--experimental-ok")
    if not installed:
        ui.note("Step 2: install the helper. It needs root once: the root helpers, the reset after the log-in, and\n"
                "the keyring step below. Undo any time: mcp-gateway setup reboot, then Remove it.")
        how = ui.choose("reboot_once", "Install the helper? (needs root once)", [
            ("sudo", "Yes, with sudo here", "sudo asks for your password"),
            ("phone", "Yes, approved on the phone", "through the sudo broker; needs a paired phone"),
            ("show", "Show me the command", "you run it yourself"),
            ("skip", "Not now", "later: mcp-gateway setup reboot"),
        ], default="sudo" if ui.interactive and ctx.real else "show")
        if how != "skip":
            install_reboot_once(ctx, how, extra)
            if ctx.real:
                reb = reboot_status(ctx, d, "reboot")
    # Step 3: the keyring. Said plainly, so a prompt after a restart is expected or not.
    ui.say(f"  Keyring step: {keyring_text(reb)}")
    if (installed and reb.get("keyring") not in (None, "none") and reb.get("keyring_unlock") == "phone"
            and reb.get("pam_service")):
        ctx.later("add the keyring step (the installer again; it keeps everything else)",
                  " ".join(["sudo bash", shlex.quote(os.path.join(shown_dir, "install.sh")),
                            shlex.quote(os.environ.get("USER") or "")] + [shlex.quote(a) for a in extra]))
    if not os.path.isfile(os.path.join(BROKER_LIB, "sudo_broker.py")) and ctx.real:
        ctx.later("the features are switched in the sudo broker, which is not installed here",
                  "mcp-gateway setup laptop --sudo-broker yes")
        return []
    feats = {}
    if ctx.real:
        r = ctx.run([BROKER_WRAPPER, "features"], capture=True, timeout=30)
        for ln in (r.stdout or "").splitlines():
            f = ln.split()
            if len(f) >= 2:
                feats[f[0]] = f[1] == "on"
    for name, q, dflt in (
            ("remote_restart", "Allow 'restart and log in once' from a chat (your phone approves it)?", True),
            ("crash_login", "Ask your phone to log this computer back in after a crash?", False),
            ("camera_peek", "Let the crash request show the webcam (only on demand, nothing saved)?", False)):
        cur = feats.get(name, dflt)
        want = ui.confirm(name, q, cur)
        if want == cur:
            continue
        cmd = [BROKER_WRAPPER, "features", name, "on" if want else "off"]
        if ctx.real:
            r = ctx.run(cmd, capture=True, timeout=30)
            if r.returncode == 0:
                ctx.did(f"{name} {'on' if want else 'off'}")
                continue
        ctx.later(f"turn {name} {'on' if want else 'off'}", " ".join(cmd))
    return ["In the Gateway app: open this computer, then \"Log back in after a crash\" > Set up\n"
            "(adds your phone's fingerprint-locked key; asks for this computer's password once)",
            "Test it once by hand when you can: docs/REBOOT.md, \"Manual test of the crash log-in\"",
            "Re-run any time: mcp-gateway setup reboot (status, set up, remove)"]


# ---------------------------------------------------------------------------------------------- app

# The connected phones and the latest app release.
def app_rows(ctx):
    r = ctx.run([sys.executable, "-I", ctx.cli_path, "app", "list", "--json"], capture=True, timeout=120,
                env=dict(os.environ, MCPGW_HOME=ctx.home))
    try:
        d = json.loads(r.stdout or "{}")
    except ValueError:
        return [], None, (r.stderr or r.stdout or "").strip()[-200:]
    return d.get("phones") or [], d.get("release"), d.get("release_error")


# `setup app`: install the phone app.
def setup_app(ctx):
    ui = ctx.ui
    ui.title("Install the phone app (Gateway)")
    ui.note("Gateway approves sudo on your computers from the phone. It is installed from this computer over adb:\n"
            "no Play Store. The APK is checked (SHA-256 and this project's signing key) before it reaches the phone.")
    if not shutil.which("adb"):
        ui.warn("adb is not installed here.")
        if ui.interactive and shutil.which("apt-get") and ui.confirm(
                "install_adb", "Install it now (sudo apt install adb; sudo asks for your password)?", True):
            ctx.run(["sudo", "apt-get", "install", "-y", "adb"], tty=True)
        if not shutil.which("adb"):
            ctx.later("install adb", "sudo apt install adb   then: mcp-gateway setup app")
            return ["Then: mcp-gateway setup app"]
    ui.step("Phone")
    for attempt in range(1, 30):
        rows, rel, rel_err = app_rows(ctx)
        if rows:
            break
        ui.warn("No phone found on adb.")
        ui.note("On the phone, once: Settings > About phone > tap Build number 7 times; then Settings > Developer\n"
                "options > USB debugging on. Plug it in and tap Allow on \"Allow USB debugging?\" (tick Always allow).\n"
                "No cable (Android 11+): choose Wi-Fi below.")
        what = ui.choose("phone_wait", "What now?", [
            ("again", "Search again", "after plugging in and tapping Allow"),
            ("wifi", "Pair over Wi-Fi", "shows a QR for Developer options > Wireless debugging"),
            ("stop", "Stop here", "later: mcp-gateway setup app"),
        ], default="again" if ui.interactive else "stop")
        if what == "stop":
            ctx.later("no phone connected yet", "mcp-gateway setup app")
            return []
        if what == "wifi":
            ctx.run([sys.executable, "-I", ctx.cli_path, "app", "pair"], tty=True,
                    env=dict(os.environ, MCPGW_HOME=ctx.home))
    else:
        ctx.later("no phone connected yet", "mcp-gateway setup app")
        return []
    if rel_err:
        ui.warn(f"the latest release could not be read ({rel_err}); install checks it again")
    opts = [(r["serial"], f"{r['model']} ({r['link']})", f"app: {r['app']}; {r['update']}") for r in rows]
    serial = ui.choose("phone", "Which phone?", opts, default=rows[0]["serial"])
    row = next(r for r in rows if r["serial"] == serial)
    if row.get("update") == "up to date":
        ctx.did(f"Gateway on {row['model']} is up to date ({row['app']})")
    else:
        verb = "Install" if row.get("app") == "not installed" else "Update"
        ver = (rel or {}).get("version") or "the latest release"
        if not ui.confirm("install", f"{verb} Gateway {ver} on {row['model']}?", True):
            ctx.later("app not installed", f"mcp-gateway app install {serial}")
            return []
        r = ctx.run([sys.executable, "-I", ctx.cli_path, "app", "install", serial, "--yes"], tty=bool(ui.term),
                    env=dict(os.environ, MCPGW_HOME=ctx.home))
        if r.returncode != 0:
            raise StepFailed("Installing the app", "adb install did not finish (the reason is just above)",
                             f"fix what it says, then: mcp-gateway app install {serial}")
        ctx.did(f"Gateway {verb.lower()}ed on {row['model']} (from now on, plugging it in here updates it by itself)")
    return ["On the phone, in the Gateway app (it is open now):\n"
            "   1. Allow notifications, and allow it to run in the background (Samsung: Battery > Unrestricted).\n"
            "   2. Built-in Tailscale: Sign in with the SAME account as your computers. The browser opens; after the\n"
            "      sign-in the app comes back by itself. If your tailnet approves new devices, approve the phone in\n"
            "      the Tailscale admin page (Machines).\n"
            "   3. Pair your computers: computers running the sudo broker are listed by themselves; tap one and type\n"
            "      its sudo password once (the computer checks it). Repeat for each computer.",
            "A computer without the sudo broker is not listed: on it run  mcp-gateway setup laptop --sudo-broker yes"]


# ---------------------------------------------------------------------------------------------- main

USAGE = __doc__.split("\n\n")[0] + "\n\n" + __doc__.split("\n\n")[1]


# The help of `mcp-gateway setup`.
def help_text():
    out = [USAGE, "", "Answers (flag --key-with-dashes VALUE, or key = value in an answers file):"]
    for role in ("hub", "laptop", "app", "reboot"):
        out.append(f"  {role}:")
        for k, (roles, what) in KEYS.items():
            if role in roles.split() or roles == "all":
                out.append(f"    --{k.replace('_', '-'):18} {what}")
    out += ["", "Examples:",
            "  ssh tvbox mcp-gateway setup hub --yes --access funnel --approvals laptop",
            "  mcp-gateway setup laptop --hub rk3188-box --code ABCD-EFGH --yes",
            f"  {BOOTSTRAP} -s -- laptop --answers ~/laptop.answers --yes",
            "More: docs/SETUP.md"]
    return "\n".join(out)


# Read the role and the answers from the arguments and answer files.
def parse(argv):
    role, answers, files = None, {}, []
    yes = no_upgrade = False
    i = 0
    while i < len(argv):
        a = argv[i]
        if a in ("-y", "--yes", "--non-interactive"):
            yes = True
        elif a in ("-h", "--help", "help"):
            return None
        elif a == "--no-upgrade":
            no_upgrade = True
        elif a == "--answers" or a.startswith("--answers="):
            if "=" in a:
                files.append(a.split("=", 1)[1])
            else:
                if i + 1 >= len(argv):
                    raise tui.AnswerError("--answers needs a file")
                files.append(argv[i + 1]); i += 1
        elif a == "--set":
            if i + 1 >= len(argv) or "=" not in argv[i + 1]:
                raise tui.AnswerError("--set needs KEY=VALUE")
            k, v = argv[i + 1].split("=", 1)
            answers[tui.norm_key(k)] = v; i += 1
        elif a.startswith("--"):
            k, eq, v = a[2:].partition("=")
            k = tui.norm_key(k)
            if k not in KEYS:
                raise tui.AnswerError(f"unknown option {a} (see: mcp-gateway setup --help)")
            if not eq:
                if i + 1 < len(argv) and not argv[i + 1].startswith("--"):
                    v = argv[i + 1]; i += 1
                elif k in BOOL_FLAGS:
                    v = "yes"
                else:
                    raise tui.AnswerError(f"{a} needs a value (see: mcp-gateway setup --help)")
            answers[k] = v
        elif role is None and a.lower() in ROLE_ALIASES:
            role = ROLE_ALIASES[a.lower()]
        else:
            raise tui.AnswerError(f"unexpected {a!r}: the role is hub, laptop, app or reboot")
        i += 1
    return role, answers, files, yes, no_upgrade


def main(argv, cli, ui=None):
    try:
        parsed = parse(argv)
    except tui.AnswerError as e:
        print(f"setup: {e}", file=sys.stderr)
        return 2
    if parsed is None:
        print(help_text())
        return 0
    role, answers, files, yes, no_upgrade = parsed
    try:
        merged = {}
        for f in files:
            merged.update(tui.load_answers(os.path.expanduser(f), role or answers.get("role")))
        merged.update(answers)
    except (OSError, tui.AnswerError) as e:
        print(f"setup: answers file: {e}", file=sys.stderr)
        return 2
    if not role and merged.get("role"):
        role = ROLE_ALIASES.get(str(merged["role"]).lower())
        if files and role:      # section of the file for the role now known
            for f in files:
                scoped = tui.load_answers(os.path.expanduser(f), role)
                for k, v in scoped.items():
                    merged.setdefault(k, v)
    ui = ui or tui.UI(merged, interactive=False if yes else None)
    if not ui.interactive and not yes and not role:
        print("setup: no terminal to ask on. Say which role:  mcp-gateway setup hub|laptop|app  (add --yes to take the"
              " defaults)", file=sys.stderr)
        return 2
    if not ui.interactive and not yes:
        ui.say("(no terminal: taking the defaults for everything not given; --yes silences this note)")
    st = None
    try:
        if not role:
            st_role = ""
            try:
                st_role = (cli.load().get("role") or "") if os.path.isfile(cli.SETTINGS) else ""
            except SystemExit:
                pass
            dflt = "hub" if "hub" in st_role else ("laptop" if st_role else "laptop")
            role = ui.choose("role", "What is this computer for?", [
                ("hub", "Hub", "an always-on computer that fronts your laptops (a TV box, a mini PC)"),
                ("laptop", "Laptop", "a computer you work on, joined to your hub"),
                ("app", "Phone app", "install Gateway on a phone plugged into this computer"),
            ], default=dflt)
        ctx = Ctx(cli, ui, role, no_upgrade)
        ctx.open_log()
        ctx.log(f"setup {role} (interactive={ui.interactive}, given={sorted(merged)})")
        nxt = {"hub": setup_hub, "laptop": setup_laptop, "app": setup_app, "reboot": setup_reboot}[role](ctx)
        unused = [k for k in ui.unused() if k != "role"]
        if unused:
            ui.warn("not used in this run (other role, or the step did not ask): " + ", ".join(unused))
        summary(ctx, nxt, ok=True)
        return 3 if ctx.todo else 0          # 3: finished, with steps left to do (listed)
    except (tui.Abort, KeyboardInterrupt):
        print("\n\nSetup stopped. Every finished step is kept; nothing is half-done.\n"
              f"To go on:  mcp-gateway setup {role or ''}".rstrip(), file=sys.stderr)
        return 130
    except tui.AnswerError as e:
        print(f"\nsetup: {e}", file=sys.stderr)
        print("Next: give that answer (mcp-gateway setup --help lists them), or run it in a terminal to be asked.",
              file=sys.stderr)
        return 2
    except StepFailed as e:
        c = locals().get("ctx")
        if c:
            c.log(f"stopped: {e.what}: {e.why}")
            summary(c, [], ok=False)
        ui.say("")
        ui.bad(f"Setup stopped at: {e.what}")
        ui.note(f"What happened: {e.why}")
        if e.next_step:
            ui.note(f"Next: {e.next_step}")
        if c and c.log_path:
            ui.note(f"Log: {c.log_path}")
        return 1
    except Exception as e:  # noqa: BLE001 - never a raw traceback for the person; the log has it
        c = locals().get("ctx")
        tb = traceback.format_exc()
        if c:
            c.log("unexpected error:\n" + tb)
        ui.say("")
        ui.bad(f"Setup hit an unexpected problem: {type(e).__name__}: {e}")
        ui.note("Every finished step is kept. Run `mcp-gateway doctor` to see where things stand, then run setup again.")
        if c and c.log_path:
            ui.note(f"The details are in {c.log_path} (please include it if you report this).")
        return 1


# What was done and what is left to do.
def summary(ctx, nxt, ok=True):
    ui = ctx.ui
    ui.say("")
    bar = "=" * 70
    ui.say(bar)
    ui.say(("  DONE: " if ok else "  STOPPED: ") + {"hub": "hub setup", "laptop": "laptop setup", "app": "phone app",
                                                    "reboot": "reboot and crash log-in setup"}[ctx.role])
    if ctx.done:
        ui.say("")
        for d in ctx.done:
            ui.ok(d)
    if ctx.todo:
        ui.say("")
        ui.say("  Still to do:")
        for i, (what, cmd) in enumerate(ctx.todo, 1):
            ui.say(f"    {i}. {what}" + (f"\n         {cmd}" if cmd else ""))
    if nxt:
        ui.say("")
        ui.say("  What to do next:")
        for i, n in enumerate(nxt, 1):
            lines = [x.strip() for x in n.splitlines()]
            ui.say(f"    {i}. " + ("\n       ".join(lines)))
    if ctx.log_path:
        ui.say("")
        ui.say(f"  Log of this run: {ctx.log_path}")
    ui.say(bar)
