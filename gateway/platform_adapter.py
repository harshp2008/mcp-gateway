"""Per-OS differences for the updater, behind one small interface.

The updater (gateway/updater.py) is the same code on every computer and calls only these methods for anything that
depends on the operating system:

  os_arch()                -> ("linux", "amd64")           what this computer is
  asset_name(version)      -> release file for this computer, e.g. mcp-gateway-0.2.0-linux-amd64.tar.gz
  managed_files()          -> [(path in the install home, path in a release tree)]   the files a release replaces
  restart_service(which)   -> (ok, detail)                  restart "gateway" / "approver" through the service manager
  restart_extra_approvers() -> [(unit, outcome, detail)]    restart the remote-approver units (one per other hub)
  service_active(which)    -> True / False / None (None = no service manager for this home, e.g. a test home)
  refresh_service_files(tree) -> (changed, detail)          service definitions from the release's templates
  network_up()             -> bool                          is there a route to the internet at all
  busy(info)               -> int                           tool calls running now (0 = idle), from the gateway's /version
  link(target, path)       -> atomically make `path` a symlink to `target`
  self_replace(argv)       -> never returns: run the (new) updater in this same process / service

Linux is implemented and tested. Windows, macOS and Android are stubs: every method raises NotImplementedOnThisSystem
with a plain sentence. No code of this project has run on those systems yet ("experimental, not run yet").
"""
import glob, os, platform as _platform, shlex, subprocess, sys

HOME = os.environ.get("MCPGW_HOME") or os.path.expanduser("~/.mcp-gateway")
DEFAULT_HOME = os.path.expanduser("~/.mcp-gateway")

# The release tree mirrors the repository (VERSION, bin/, gateway/, templates/, extension/ ...). These are the files
# of an install that belong to one version; everything else in the home (settings, trust, keys, logs) is state.
_MANAGED = [
    ("bin/mcpproxyd", "bin/mcpproxyd"),
    ("bin/mcp-gateway", "bin/mcp-gateway"),
    ("approver.py", "gateway/approver.py"),
    ("devwatch.py", "gateway/devwatch.py"),
    ("devwatch_proxy.py", "gateway/devwatch_proxy.py"),
    ("updater.py", "gateway/updater.py"),
    ("platform_adapter.py", "gateway/platform_adapter.py"),
    ("VERSION", "VERSION"),
]
UNITS = {"gateway": "mcp-gateway", "approver": "mcp-gateway-approver", "updater": "mcp-gateway-updater"}


class NotImplementedOnThisSystem(RuntimeError):
    """This operating system has no working adapter yet."""


# What differs between operating systems; every method says so plainly where it is not implemented.
class Platform:
    name = "unknown"
    supported = False

    def _no(self, what):
        raise NotImplementedOnThisSystem(
            f"{self.name}: {what} is not implemented. Status of {self.name}: experimental, not run yet "
            "(no code of this project has run on it). Only Linux is supported.")

    # The (system, processor) pair that release files are named by.
    def os_arch(self): self._no("detecting the release for this computer")
    # The release file for this computer.
    def asset_name(self, version): self._no("choosing the release file")
    # The installed files that an update switches, as (home path, release path).
    def managed_files(self): self._no("the install layout")
    # Restart the gateway or updater service.
    def restart_service(self, which): self._no("restarting the service")
    # Restart the approver services that answer for other computers.
    def restart_extra_approvers(self): self._no("restarting the remote-approver services")
    # Is the service running?
    def service_active(self, which): self._no("reading the service state")
    # Install the service definitions of a release.
    def refresh_service_files(self, tree): self._no("installing service definitions")
    # Is there a network connection?
    def network_up(self): self._no("network detection")
    # How many tool calls are running now.
    def busy(self, info): self._no("idle detection")
    # Point a link at a new target in one step.
    def link(self, target, path): self._no("switching versions")
    # Restart the updater from the newly installed files.
    def self_replace(self, argv): self._no("restarting the updater")


class LinuxPlatform(Platform):
    """Linux: systemd user units (tested). A home other than ~/.mcp-gateway (a test home) has no services: the
    owner of that home sets MCPGW_RESTART_CMD, exactly as for `mcp-gateway restart`."""
    name = "Linux"
    supported = True
    ARCH = {"x86_64": "amd64", "amd64": "amd64", "armv7l": "armv7", "armv6l": "armv7", "aarch64": "arm64", "arm64": "arm64"}

    # Linux, with the usual release names for the processor.
    def os_arch(self):
        m = _platform.machine().lower()
        return "linux", self.ARCH.get(m, m)

    # The .tar.gz for this processor.
    def asset_name(self, version):
        osn, arch = self.os_arch()
        return f"mcp-gateway-{version}-{osn}-{arch}.tar.gz"

    # The files listed in _MANAGED.
    def managed_files(self):
        return list(_MANAGED)

    def _real_services(self):
        """Only the default home has services (install.sh: a test home never touches the real units)."""
        if os.path.realpath(HOME) != os.path.realpath(DEFAULT_HOME):
            return False
        unit = os.path.expanduser("~/.config/systemd/user/mcp-gateway.service")
        try:
            return HOME in open(unit).read()
        except OSError:
            return False

    def _sctl(self, *a):
        env = dict(os.environ, XDG_RUNTIME_DIR=os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
        return subprocess.run(["systemctl", "--user", *a], env=env, capture_output=True, text=True, timeout=60)

    # systemctl --user restart (or the test's restart command).
    def restart_service(self, which):
        if which == "gateway" and os.environ.get("MCPGW_RESTART_CMD"):
            r = subprocess.run(os.environ["MCPGW_RESTART_CMD"], shell=True, capture_output=True, text=True, timeout=60)
            return r.returncode == 0, (r.stderr or r.stdout).strip()
        if not self._real_services():
            return True, "no service manager for this home (test home): nothing to restart"
        unit = UNITS[which] + ".service"
        if which == "approver" and self._sctl("is-active", unit).stdout.strip() != "active":
            return True, "approver not running here (remote approver or no desktop): left alone"
        r = self._sctl("restart", unit)
        return r.returncode == 0, (r.stderr or r.stdout).strip() or "restarted " + unit

    def restart_extra_approvers(self):
        """`mcp-gateway approver remote add` writes one unit per other hub, mcp-gateway-approver-<hub>.service, which
        runs the same approver.py. Restart each that is enabled or active (a unit the owner disabled and stopped stays
        so). -> [(unit, "restarted" | "skipped" | "failed", detail)], [] when there is none. Never raises for one
        unit: the others are still tried."""
        if not self._real_services():
            return []
        udir = os.path.expanduser("~/.config/systemd/user")
        out = []
        for path in sorted(glob.glob(os.path.join(glob.escape(udir), "mcp-gateway-approver-*.service"))):
            unit = os.path.basename(path)
            try:
                active = self._sctl("is-active", unit).stdout.strip()
                enabled = self._sctl("is-enabled", unit).stdout.strip()
                if active != "active" and not enabled.startswith("enabled"):
                    out.append((unit, "skipped", f"{enabled or 'not enabled'}, {active or 'not active'}"))
                    continue
                r = self._sctl("restart", unit)
                if r.returncode == 0:
                    out.append((unit, "restarted", f"was {active or 'inactive'}"))
                else:
                    out.append((unit, "failed", (r.stderr or r.stdout).strip()[-200:] or f"exit {r.returncode}"))
            except Exception as e:  # noqa: BLE001 - one unit (or a hanging systemctl) must not stop the rest
                out.append((unit, "failed", f"{type(e).__name__}: {e}"[:200]))
        return out

    # systemctl --user is-active; None in a test home.
    def service_active(self, which):
        if not self._real_services():
            return None
        return self._sctl("is-active", UNITS[which] + ".service").stdout.strip() == "active"

    def refresh_service_files(self, tree):
        """Write the release's unit files (only for the default home); daemon-reload when one changed."""
        if not self._real_services():
            return False, "test home: service files left alone"
        changed = []
        udir = os.path.expanduser("~/.config/systemd/user")
        for which, unit in UNITS.items():
            src = os.path.join(tree, "templates", unit + ".service")
            if not os.path.isfile(src):
                continue
            text = open(src).read().replace("@HOME@", HOME)
            dst = os.path.join(udir, unit + ".service")
            try:
                old = open(dst).read()
            except OSError:
                old = None
            if old != text:
                tmp = dst + ".tmp"
                with open(tmp, "w") as f:
                    f.write(text)
                os.replace(tmp, dst)
                changed.append(unit)
        if changed:
            self._sctl("daemon-reload")
            if "mcp-gateway-updater" in changed:
                self._sctl("enable", "mcp-gateway-updater.service")
        return bool(changed), ("updated " + ", ".join(changed)) if changed else "service files unchanged"

    def network_up(self):
        """A default route exists (IPv4 or IPv6). MCPGW_NET_STATE_FILE (tests only) overrides: "up" / "down"."""
        f = os.environ.get("MCPGW_NET_STATE_FILE")
        if f:
            try:
                return open(f).read().strip() == "up"
            except OSError:
                return False
        try:
            for line in open("/proc/net/route").read().splitlines()[1:]:
                p = line.split()
                if len(p) > 3 and p[1] == "00000000" and int(p[3], 16) & 1:   # destination 0.0.0.0, flag UP
                    return True
        except OSError:
            pass
        try:
            for line in open("/proc/net/ipv6_route").read().splitlines():
                p = line.split()
                if len(p) > 9 and p[0] == "0" * 32 and p[1] == "00" and p[9] != "lo":
                    return True
        except OSError:
            pass
        return False

    # The running-call count the gateway reports.
    def busy(self, info):
        try:
            return int((info or {}).get("busy") or 0)
        except (TypeError, ValueError):
            return 0

    # Make the link under a temporary name and rename it over the old one.
    def link(self, target, path):
        tmp = f"{path}.lnk-{os.getpid()}"
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass
        os.symlink(target, tmp)
        os.replace(tmp, path)    # rename(2): atomic, and works on a running binary

    # Replace this process with the new updater.py.
    def self_replace(self, argv):
        sys.stdout.flush(); sys.stderr.flush()
        os.execv(sys.executable, [sys.executable, "-I", os.path.join(HOME, "updater.py"), *argv])


class WindowsPlatform(Platform):
    """Windows: not implemented (experimental, not run yet)."""
    name = "Windows"


class MacPlatform(Platform):
    """macOS: not implemented (experimental, not run yet)."""
    name = "macOS"


class AndroidPlatform(Platform):
    """Android: not implemented (experimental, not run yet)."""
    name = "Android"


# Are we on Android (which reports itself as Linux)?
def is_android():
    return "ANDROID_ROOT" in os.environ or "ANDROID_DATA" in os.environ or hasattr(sys, "getandroidapilevel")


def get_platform(name=None):
    """The adapter for this computer (or for `name`: linux, windows, macos, android)."""
    name = (name or os.environ.get("MCPGW_PLATFORM") or "").lower()
    if not name:
        if sys.platform.startswith("win"):
            name = "windows"
        elif sys.platform == "darwin":
            name = "macos"
        elif is_android():
            name = "android"
        elif sys.platform.startswith("linux"):
            name = "linux"
    return {"linux": LinuxPlatform, "windows": WindowsPlatform, "macos": MacPlatform,
            "android": AndroidPlatform}.get(name, Platform)()


# The platform and its support status, for `status`.
def describe():
    p = get_platform()
    return f"{p.name} ({'supported' if p.supported else 'experimental, not run yet'})"


if __name__ == "__main__":
    print(describe(), shlex.join(sys.argv[1:]))
