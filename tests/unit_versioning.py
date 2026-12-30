#!/usr/bin/env python3
"""Versioning and automatic update: the update rule, the release checks (HTTPS, SHA-256, archive shape), the switch
between versions with automatic roll back, the per-OS adapter (Linux real, others honest stubs), and the text the
installer, the release tooling and the docs show. No network, no service manager: a throwaway home per test with
fake gateway binaries (shell scripts); the real multi-device run is tests/live_versioning.py.

  python3 -I tests/unit_versioning.py
"""
import atexit, contextlib, hashlib, importlib, io, json, os, shutil, subprocess, sys, tarfile, tempfile, threading, time, unittest
import http.server, re, warnings
warnings.simplefilter("ignore", ResourceWarning)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from helpers import remove_sandbox  # noqa: E402
sys.path.append(os.path.join(REPO, "gateway"))
ROOT = os.environ.get("MCPGW_TEST_ROOT") or tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
os.makedirs(ROOT, exist_ok=True)
_n = [0]


@atexit.register
def _cleanup():
    if not os.environ.get("MCPGW_TEST_ROOT"):
        remove_sandbox(ROOT)


def fresh(**env):
    """A new throwaway home; the modules re-read it."""
    _n[0] += 1
    home = os.path.join(ROOT, f"home{_n[0]}")
    os.makedirs(os.path.join(home, "bin"))
    os.environ["MCPGW_HOME"] = home
    for k in [k for k in os.environ if k.startswith("MCPGW_UPD_") or k in ("MCPGW_NET_STATE_FILE", "MCPGW_RESTART_CMD")]:
        del os.environ[k]
    os.environ.update({k: str(v) for k, v in env.items()})
    import platform_adapter, updater
    importlib.reload(platform_adapter)
    importlib.reload(updater)
    return home, updater


def fake_gateway(path, version, protocol=1):
    with open(path, "w") as f:
        f.write(f'#!/bin/sh\nif [ "$1" = -version ]; then echo "mcpproxyd {version} protocol {protocol} (serves devices 1..1)"; exit 0; fi\nexit 1\n')
    os.chmod(path, 0o755)


def make_tree(base, version, protocol=1, broken_updater=False):
    """A release tree like scripts/release.sh makes, with a fake gateway."""
    t = os.path.join(base, f"mcp-gateway-{version}-linux-amd64")
    os.makedirs(os.path.join(t, "bin"))
    os.makedirs(os.path.join(t, "gateway"))
    open(os.path.join(t, "VERSION"), "w").write(version + "\n")
    fake_gateway(os.path.join(t, "bin", "mcpproxyd"), version, protocol)
    shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(t, "bin", "mcp-gateway"))
    for f in ("approver.py", "devwatch.py", "devwatch_proxy.py", "updater.py", "platform_adapter.py"):
        shutil.copy(os.path.join(REPO, "gateway", f), os.path.join(t, "gateway", f))
    shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(t, "gateway", "mcpgw_commands"),
                    ignore=shutil.ignore_patterns("__pycache__"))
    if broken_updater:
        open(os.path.join(t, "gateway", "updater.py"), "a").write("\ndef broken(:\n")
    return t


def tgz_of(tree, out):
    with tarfile.open(out, "w:gz") as tf:
        tf.add(tree, arcname=os.path.basename(tree))
    return out


def flat_install(home, version):
    """What install.sh leaves: plain files."""
    fake_gateway(os.path.join(home, "bin", "mcpproxyd"), version)
    shutil.copy(os.path.join(REPO, "bin", "mcp-gateway"), os.path.join(home, "bin", "mcp-gateway"))
    for f in ("approver.py", "devwatch.py", "devwatch_proxy.py", "updater.py", "platform_adapter.py"):
        shutil.copy(os.path.join(REPO, "gateway", f), os.path.join(home, f))
    shutil.copytree(os.path.join(REPO, "gateway", "mcpgw_commands"), os.path.join(home, "mcpgw_commands"),
                    ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    open(os.path.join(home, "VERSION"), "w").write(version + "\n")
    json.dump({"name": "t", "public_url": "", "role": "standalone", "backends": {}, "clients": []},
              open(os.path.join(home, "settings.json"), "w"))
    open(os.path.join(home, "config.yaml"), "w").write("# config of " + version + "\n")
    open(os.path.join(home, "gateway.env"), "w").write("SECRET=old\n")


class Rule(unittest.TestCase):
    def setUp(self):
        _, self.u = fresh()

    def test_semver_order(self):
        u = self.u
        order = ["", "dev", "0.0.9", "0.1.0-alpha", "0.1.0-alpha.1", "0.1.0-alpha.beta", "0.1.0-beta.2",
                 "0.1.0-beta.11", "0.1.0-rc.1", "0.1.0", "0.1.1", "0.2.0", "1.0.0", "10.0.0"]
        for i, a in enumerate(order):
            for b in order[i + 1:]:
                if u.parse(a) or u.parse(b):
                    self.assertEqual(u.cmp(a, b), -1, (a, b))
                    self.assertEqual(u.cmp(b, a), 1, (b, a))
        self.assertEqual(u.cmp("v0.1.0", "0.1.0+build.5"), 0)
        self.assertEqual(u.norm("v1.2.3"), "1.2.3")
        self.assertEqual(u.norm("1.2"), "")

    def test_update_rule(self):
        d = self.u.decide
        self.assertEqual(d("0.1.0", "0.2.0")[0], "update")
        self.assertEqual(d("0.2.0", "0.2.0")[0], "none")
        self.assertEqual(d("", "0.2.0")[0], "update")              # installed before versioning: behind
        a, why = d("0.3.0-dev", "0.2.0")                          # a development build is never downgraded
        self.assertEqual(a, "none")
        self.assertIn("never downgraded automatically", why)
        self.assertEqual(d("0.3.0", "0.2.0")[0], "none")
        a, why = d("0.3.0", "0.2.0", pinned=True)                 # the hub's pin is the way back
        self.assertEqual(a, "update")
        self.assertIn("pinned", why)
        a, why = d("0.1.0", "0.2.0", bad={"0.2.0": "health check failed"})
        self.assertEqual(a, "none")
        self.assertIn("failed here before", why)
        self.assertEqual(d("0.1.0", "0.3.0", bad={"0.2.0": "x"})[0], "update")   # a newer release is tried
        self.assertEqual(d("0.1.0", "")[0], "none")

    def test_hub_first(self):
        d = self.u.decide
        a, why = d("0.1.0", "0.2.0", hub_version="0.1.0", is_node=True, deferred_since=1000, now=1000 + 3600)
        self.assertEqual(a, "defer")
        self.assertIn("hub first", why)
        self.assertEqual(d("0.1.0", "0.2.0", hub_version="0.2.0", is_node=True)[0], "update")
        self.assertEqual(d("0.1.0", "0.2.0", hub_version="0.1.0", is_node=True, deferred_since=0, now=25 * 3600)[0], "update")
        self.assertEqual(d("0.1.0", "0.2.0", hub_version="", is_node=True)[0], "update")    # hub unknown: no wait
        self.assertEqual(d("0.1.0", "0.2.0", hub_version="0.1.0", is_node=False)[0], "update")  # the hub itself
        self.assertEqual(d("0.3.0", "0.2.0", pinned=True, hub_version="0.2.0", is_node=True)[0], "update")


class Source(unittest.TestCase):
    def setUp(self):
        _, self.u = fresh()

    def test_https_only(self):
        a = self.u._allowed
        self.assertTrue(a("https://api.github.com/repos/x/y"))
        self.assertTrue(a("http://127.0.0.1:9/x"))
        self.assertFalse(a("http://example.com/x"))
        self.assertFalse(a("ftp://example.com/x"))
        self.assertFalse(a("file:///etc/passwd"))
        with self.assertRaises(self.u.FetchError):
            self.u.fetch("http://example.com/releases/latest")

    def test_sums(self):
        h = "a" * 64
        s = self.u.parse_sums(f"{h}  mcp-gateway-0.2.0-linux-amd64.tar.gz\n{'b' * 64} *SHA-other\nnonsense\n")
        self.assertEqual(s, {"mcp-gateway-0.2.0-linux-amd64.tar.gz": h, "SHA-other": "b" * 64})

    def test_unsafe_archives(self):
        u = self.u
        base = os.path.join(ROOT, f"arch{_n[0]}")
        os.makedirs(base)
        top = "mcp-gateway-0.2.0-linux-amd64"
        for bad in ("../evil", "/abs", "other-top/x", top + "/../../x"):
            p = os.path.join(base, "a.tar.gz")
            with tarfile.open(p, "w:gz") as tf:
                ti = tarfile.TarInfo(bad)
                ti.size = 1
                tf.addfile(ti, io.BytesIO(b"x"))
            with self.assertRaises(u.InstallError, msg=bad):
                u.extract(p, os.path.join(base, "out"), top)
        p = os.path.join(base, "l.tar.gz")
        with tarfile.open(p, "w:gz") as tf:
            ti = tarfile.TarInfo(top + "/bin/mcpproxyd")
            ti.type, ti.linkname = tarfile.SYMTYPE, "/bin/sh"
            tf.addfile(ti)
        with self.assertRaises(u.InstallError):
            u.extract(p, os.path.join(base, "out2"), top)


class Platforms(unittest.TestCase):
    def test_linux_adapter(self):
        _, u = fresh()
        import platform_adapter as pa
        lp = pa.LinuxPlatform()
        for m, want in (("x86_64", "amd64"), ("armv7l", "armv7"), ("aarch64", "arm64")):
            lp.os_arch = lambda m=m: ("linux", lp.ARCH[m])
            self.assertEqual(lp.asset_name("0.2.0"), f"mcp-gateway-0.2.0-linux-{want}.tar.gz")
        f = os.path.join(ROOT, f"net{_n[0]}")
        os.environ["MCPGW_NET_STATE_FILE"] = f
        open(f, "w").write("down")
        self.assertFalse(lp.network_up())
        open(f, "w").write("up")
        self.assertTrue(lp.network_up())
        del os.environ["MCPGW_NET_STATE_FILE"]
        self.assertIsInstance(lp.network_up(), bool)   # the real /proc reading runs without error
        self.assertEqual(lp.busy({"busy": 2}), 2)
        self.assertEqual(lp.busy(None), 0)
        self.assertIsNone(lp.service_active("gateway"))  # a test home has no service manager

    def test_other_systems_are_honest_stubs(self):
        fresh()
        import platform_adapter as pa
        for name, label in (("windows", "Windows"), ("macos", "macOS"), ("android", "Android")):
            p = pa.get_platform(name)
            self.assertFalse(p.supported)
            for call in (lambda: p.os_arch(), lambda: p.asset_name("0.1.0"), lambda: p.managed_files(),
                         lambda: p.restart_service("gateway"), lambda: p.network_up(), lambda: p.busy({}),
                         lambda: p.link("a", "b"), lambda: p.self_replace([]), lambda: p.refresh_service_files("t"),
                         lambda: p.service_active("gateway"), lambda: p.restart_extra_approvers()):
                with self.assertRaises(pa.NotImplementedOnThisSystem) as cm:
                    call()
                self.assertIn("experimental, not run yet", str(cm.exception))
                self.assertIn(label, str(cm.exception))

    def test_updater_refuses_on_stub_platform(self):
        home, _ = fresh()
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "updater.py"), "run"],
                           env=dict(os.environ, MCPGW_HOME=home, MCPGW_PLATFORM="windows"), capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 3, r.stderr)
        self.assertIn("not implemented", r.stderr)


class Switch(unittest.TestCase):
    """install -> swap -> health -> roll back, with the health check replaced (the live test runs the real one)."""

    def setUp(self):
        self.home, self.u = fresh(MCPGW_RESTART_CMD="true", MCPGW_UPD_IDLE_MAX="0")
        flat_install(self.home, "0.1.0")
        self.u.local_info = lambda timeout=3: {"busy": 0}

    def release(self, tree, tamper=False):
        """A fake GitHub release served from a local HTTP server."""
        d = tempfile.mkdtemp(prefix="rel-", dir=ROOT)
        os.makedirs(d, exist_ok=True)
        name = os.path.basename(tree) + ".tar.gz"
        tgz = tgz_of(tree, os.path.join(d, name))
        h = hashlib.sha256(open(tgz, "rb").read()).hexdigest()
        if tamper:
            h = "0" * 64
        open(os.path.join(d, "SHA256SUMS"), "w").write(f"{h}  {name}\n")
        srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), lambda *a: http.server.SimpleHTTPRequestHandler(*a, directory=d))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.shutdown)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        v = open(os.path.join(tree, "VERSION")).read().strip()
        return {"version": v, "assets": {name: f"{base}/{name}", "SHA256SUMS": f"{base}/SHA256SUMS"}}

    def test_update_switches_atomically_and_keeps_previous(self):
        u, home = self.u, self.home
        u.healthy = lambda v, timeout=None, legacy_ok=False: True
        rel = self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0"))
        self.assertEqual(u.install(rel), "updated")
        self.assertTrue(u.linked())
        self.assertEqual(open(os.path.join(home, "VERSION")).read().strip(), "0.2.0")
        self.assertIn("mcpproxyd 0.2.0", subprocess.run([os.path.join(home, "bin", "mcpproxyd"), "-version"],
                                                        capture_output=True, text=True).stdout)
        self.assertEqual(u.tree_version(os.path.realpath(u.PREV)), "0.1.0")    # the old version is kept
        self.assertTrue(os.path.isfile(os.path.join(os.path.realpath(u.PREV), "gateway", "mcpgw_commands", "base.py")),
                        "the snapshot of a flat install keeps the CLI's modules")
        self.assertEqual(os.readlink(os.path.join(home, "bin", "mcpproxyd")), "../current/bin/mcpproxyd")
        self.assertNotIn("pending", u.load_state())
        log = open(u.LOGF).read()
        for step in ("download", "verified", "staged", "idle", "layout", "switched", "rendered", "restart", "updated"):
            self.assertRegex(log, rf"Z {step}( |\n)", step)

    def test_failing_health_check_rolls_back(self):
        u, home = self.u, self.home
        seen = []
        u.healthy = lambda v, timeout=None, legacy_ok=False: (seen.append(v), v == "0.1.0")[1]
        rel = self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0"))
        self.assertEqual(u.install(rel), "rolled-back")
        self.assertEqual(seen[:2], ["0.2.0", "0.1.0"])
        self.assertEqual(open(os.path.join(home, "VERSION")).read().strip(), "0.1.0")
        self.assertIn("mcpproxyd 0.1.0", subprocess.run([os.path.join(home, "bin", "mcpproxyd"), "-version"],
                                                        capture_output=True, text=True).stdout)
        self.assertEqual(open(os.path.join(home, "gateway.env")).read(), "SECRET=old\n")   # config restored
        st = u.load_state()
        self.assertIn("0.2.0", st["bad"])
        self.assertEqual(st["last_result"]["result"], "rolled-back")
        self.assertNotIn("pending", st)
        self.assertEqual(u.decide("0.1.0", "0.2.0", bad=st["bad"])[0], "none")   # not retried by itself

    def test_bad_checksum_is_refused_and_nothing_changes(self):
        u, home = self.u, self.home
        u.healthy = lambda *a, **k: self.fail("must not get to the health check")
        rel = self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0"), tamper=True)
        with self.assertRaises(u.InstallError) as cm:
            u.install(rel)
        self.assertIn("checksum mismatch", str(cm.exception))
        self.assertFalse(os.path.islink(os.path.join(home, "bin", "mcpproxyd")))   # untouched flat install
        self.assertEqual(open(os.path.join(home, "VERSION")).read().strip(), "0.1.0")
        self.assertEqual([n for n in os.listdir(u.VERS) if not n.startswith(".")], [])   # nothing staged
        self.assertIn("checksum-mismatch", open(u.LOGF).read())

    def test_archive_that_lies_or_breaks_is_refused_before_the_switch(self):
        u = self.u
        u.healthy = lambda *a, **k: self.fail("must not get to the health check")
        t = make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0")
        open(os.path.join(t, "VERSION"), "w").write("0.9.9\n")
        with self.assertRaises(u.InstallError):
            u.install(self.release(t))
        t = make_tree(os.path.join(ROOT, f"t{_n[0]}b"), "0.2.0", broken_updater=True)
        with self.assertRaises(u.InstallError) as cm:
            u.install(self.release(t))
        self.assertIn("does not compile", str(cm.exception))
        t = make_tree(os.path.join(ROOT, f"t{_n[0]}c"), "0.2.0")
        open(os.path.join(t, "gateway", "mcpgw_commands", "doctor.py"), "a").write("\ndef broken(:\n")
        with self.assertRaises(u.InstallError) as cm:
            u.install(self.release(t))
        self.assertIn("mcpgw_commands/doctor.py in the archive does not compile", str(cm.exception))
        self.assertFalse(os.path.islink(os.path.join(self.home, "bin", "mcpproxyd")))

    def test_waits_for_running_calls(self):
        u = self.u
        calls = iter([{"busy": 2}, {"busy": 1}, {"busy": 0}])
        u.local_info = lambda timeout=3: next(calls)
        u.IDLE_MAX, u.IDLE_POLL = 30, 0.01
        self.assertTrue(u.wait_idle())
        u.local_info = lambda timeout=3: {"busy": 1}
        u.IDLE_MAX = 0.05
        self.assertFalse(u.wait_idle())     # max wait reached: updates anyway, and says so
        self.assertIn("idle-timeout", open(u.LOGF).read())

    def test_interrupted_update_is_rolled_back_at_next_start(self):
        u, home = self.u, self.home
        u.healthy = lambda v, timeout=None, legacy_ok=False: True
        self.assertEqual(u.install(self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0"))), "updated")
        # Simulate a power cut right after switching to 0.3.0: the journal says pending.
        new = os.path.join(u.VERS, "0.3.0-x")
        shutil.copytree(make_tree(os.path.join(ROOT, f"t{_n[0]}c"), "0.3.0"), new)
        old = os.path.realpath(u.CUR)
        u.backup_state(old)
        u.plat().link(os.path.relpath(new, home), u.CUR)
        st = u.load_state()
        st["pending"] = {"target": "0.3.0", "to": os.path.relpath(new, home), "from": os.path.relpath(old, home),
                         "from_version": "0.2.0", "started": "x"}
        u.save_state(st)
        u.healthy = lambda v, timeout=None, legacy_ok=False: v == "0.2.0"
        u.resume_pending()
        self.assertEqual(open(os.path.join(home, "VERSION")).read().strip(), "0.2.0")
        self.assertIn("0.3.0", u.load_state()["bad"])

    def test_manual_rollback_goes_to_previous(self):
        u, home = self.u, self.home
        u.healthy = lambda v, timeout=None, legacy_ok=False: True
        u.install(self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0")))
        self.assertEqual(u.manual_rollback(), 0)
        self.assertEqual(open(os.path.join(home, "VERSION")).read().strip(), "0.1.0")
        self.assertIn("0.2.0", u.load_state()["bad"])

    def test_install_sh_over_a_linked_install_then_update_again(self):
        """`./install.sh` writes plain files over the links; the next update links them again from a new snapshot."""
        u, home = self.u, self.home
        u.healthy = lambda v, timeout=None, legacy_ok=False: True
        u.install(self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}"), "0.2.0")))
        for p in ("bin/mcpproxyd", "VERSION"):
            os.unlink(os.path.join(home, p))
        fake_gateway(os.path.join(home, "bin", "mcpproxyd"), "0.2.5")
        open(os.path.join(home, "VERSION"), "w").write("0.2.5\n")
        self.assertFalse(u.linked())
        self.assertEqual(u.install(self.release(make_tree(os.path.join(ROOT, f"t{_n[0]}d"), "0.3.0"))), "updated")
        self.assertEqual(u.tree_version(os.path.realpath(u.PREV)), "0.2.5")
        self.assertTrue(u.linked())


# A fake `systemctl` for ONE test home (never the real one: it is first on PATH only for that test). It records every
# call and answers from files next to it: <unit>.active / .enabled hold the answer, <unit>.fail makes restart fail.
FAKE_SYSTEMCTL = """#!/bin/sh
d="$(dirname "$0")"
[ "$1" = --user ] && shift
echo "$*" >> "$d/calls"
case "$1" in
  is-active) cat "$d/$2.active" 2>/dev/null || { echo inactive; exit 3; } ;;
  is-enabled) cat "$d/$2.enabled" 2>/dev/null || { echo disabled; exit 1; } ;;
  restart) if [ -e "$d/$2.fail" ]; then echo "Job for $2 failed." >&2; exit 1; fi ;;
esac
exit 0
"""


class ExtraApprovers(unittest.TestCase):
    """The remote-approver units, mcp-gateway-approver-<hub>.service (`mcp-gateway approver remote add`)."""

    def setUp(self):
        saved = {k: os.environ.get(k) for k in ("HOME", "PATH", "XDG_RUNTIME_DIR")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        base = tempfile.mkdtemp(prefix="appr-", dir=ROOT)
        self.user = os.path.join(base, "user")
        self.units = os.path.join(self.user, ".config", "systemd", "user")
        self.bin = os.path.join(base, "bin")
        self.home = os.path.join(self.user, ".mcp-gateway")      # the DEFAULT home of this fake user: it has services
        for d in (self.units, self.bin, os.path.join(self.home, "bin")):
            os.makedirs(d)
        open(os.path.join(self.bin, "systemctl"), "w").write(FAKE_SYSTEMCTL)
        os.chmod(os.path.join(self.bin, "systemctl"), 0o755)
        open(os.path.join(self.units, "mcp-gateway.service"), "w").write(f"ExecStart={self.home}/bin/mcpproxyd\n")
        os.environ.update(HOME=self.user, PATH=self.bin + os.pathsep + saved["PATH"])
        os.environ["MCPGW_HOME"] = self.home
        for k in [k for k in os.environ if k.startswith("MCPGW_UPD_")]:
            del os.environ[k]
        os.environ.update(MCPGW_RESTART_CMD="true", MCPGW_UPD_IDLE_MAX="0")
        import platform_adapter, updater
        importlib.reload(platform_adapter)
        self.pa, self.u = platform_adapter, importlib.reload(updater)
        self.u.local_info = lambda timeout=3: {"busy": 0}

    def unit(self, name, active=None, enabled=None, fail=False):
        open(os.path.join(self.units, name), "w").write("[Service]\n")
        for suffix, v in (("active", active), ("enabled", enabled), ("fail", "1" if fail else None)):
            if v:
                open(os.path.join(self.bin, f"{name}.{suffix}"), "w").write(v + "\n")

    def calls(self):
        try:
            return open(os.path.join(self.bin, "calls")).read().splitlines()
        except OSError:
            return []

    def restarted(self):
        return [c.split(" ", 1)[1] for c in self.calls() if c.startswith("restart mcp-gateway-approver-")]

    def test_only_enabled_or_active_units_are_restarted(self):
        self.unit("mcp-gateway-approver-boxa.service", active="active", enabled="enabled")
        self.unit("mcp-gateway-approver-boxb.service", enabled="enabled")          # enabled, not running
        self.unit("mcp-gateway-approver-boxc.service")                            # disabled and stopped: left alone
        self.unit("mcp-gateway-approver-boxd.service", active="active")           # running, not enabled
        self.unit("mcp-gateway-approver.service", active="active", enabled="enabled")   # the main one: not "extra"
        res = {u: o for u, o, _ in self.pa.LinuxPlatform().restart_extra_approvers()}
        self.assertEqual(res, {"mcp-gateway-approver-boxa.service": "restarted",
                               "mcp-gateway-approver-boxb.service": "restarted",
                               "mcp-gateway-approver-boxc.service": "skipped",
                               "mcp-gateway-approver-boxd.service": "restarted"})
        self.assertEqual(self.restarted(), ["mcp-gateway-approver-boxa.service", "mcp-gateway-approver-boxb.service",
                                            "mcp-gateway-approver-boxd.service"])

    def test_none_present(self):
        self.assertEqual(self.pa.LinuxPlatform().restart_extra_approvers(), [])
        self.u.restart_extra_approvers("0.2.0")
        self.assertIn("extra-approvers found=0", open(self.u.LOGF).read())
        self.assertEqual(self.restarted(), [])

    def test_test_home_never_touches_services(self):
        self.unit("mcp-gateway-approver-boxa.service", active="active", enabled="enabled")
        os.environ["MCPGW_HOME"] = os.path.join(self.user, "elsewhere")
        pa = importlib.reload(self.pa)
        self.assertEqual(pa.LinuxPlatform().restart_extra_approvers(), [])
        self.assertEqual(self.calls(), [])

    def release(self, v):
        flat_install(self.home, "0.1.0")
        return Switch.release(self, make_tree(os.path.join(ROOT, f"ta{_n[0]}-{v}-{os.path.basename(os.path.dirname(self.user))}"), v))

    def test_update_restarts_them_and_a_failure_does_not_roll_back(self):
        u = self.u
        u.healthy = lambda v, timeout=None, legacy_ok=False: True
        self.unit("mcp-gateway-approver-boxa.service", active="active", enabled="enabled", fail=True)
        self.unit("mcp-gateway-approver-boxb.service", active="active", enabled="enabled")
        self.assertEqual(u.install(self.release("0.2.0")), "updated")
        self.assertEqual(open(os.path.join(self.home, "VERSION")).read().strip(), "0.2.0")
        self.assertEqual(self.restarted(), ["mcp-gateway-approver-boxa.service", "mcp-gateway-approver-boxb.service"])
        log = open(u.LOGF).read()
        self.assertRegex(log, r"extra-approver unit=mcp-gateway-approver-boxa\.service outcome=failed")
        self.assertRegex(log, r"extra-approver unit=mcp-gateway-approver-boxb\.service outcome=restarted")
        st = u.load_state()
        self.assertEqual(st["last_result"]["result"], "updated")
        self.assertNotIn("bad", st)
        u.settle_approvers()                        # the new updater's start must not do it a second time
        self.assertEqual(len(self.restarted()), 2)

    def test_an_exception_while_restarting_them_does_not_roll_back(self):
        u = self.u
        u.healthy = lambda v, timeout=None, legacy_ok=False: True

        def boom(self_):
            raise subprocess.TimeoutExpired("systemctl", 60)
        u.pa.LinuxPlatform.restart_extra_approvers = boom
        self.addCleanup(importlib.reload, self.pa)
        self.assertEqual(u.install(self.release("0.2.0")), "updated")
        self.assertIn("extra-approvers-error", open(u.LOGF).read())

    def test_rollback_restarts_them_on_the_old_version(self):
        u = self.u
        u.healthy = lambda v, timeout=None, legacy_ok=False: v == "0.1.0"
        self.unit("mcp-gateway-approver-boxa.service", active="active", enabled="enabled")
        self.assertEqual(u.install(self.release("0.2.0")), "rolled-back")
        self.assertEqual(self.restarted(), ["mcp-gateway-approver-boxa.service"])
        self.assertEqual(u.load_state()["approvers_for"], "0.1.0")

    def test_new_updater_restarts_them_after_an_old_updater_installed_it(self):
        """0.1.0's updater does the switch to 0.1.1 and knows nothing of these units. What it leaves behind is
        last_result=updated and no approvers_for; the new updater then starts (`updater.py run`)."""
        self.unit("mcp-gateway-approver-boxa.service", active="active", enabled="enabled")
        flat_install(self.home, "0.1.1")
        state = os.path.join(self.home, "update-state.json")
        json.dump({"last_result": {"time": "x", "result": "updated", "version": "0.1.1", "from": "0.1.0"}},
                  open(state, "w"))
        net = os.path.join(self.bin, "net")
        open(net, "w").write("down")                 # no release check: nothing leaves this computer

        def run_updater_until(cond):
            p = subprocess.Popen([sys.executable, "-I", os.path.join(self.home, "updater.py"), "run"],
                                 env=dict(os.environ, MCPGW_HOME=self.home, MCPGW_NET_STATE_FILE=net,
                                          MCPGW_UPD_TICK="0.05", MCPGW_PORT="9"),
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            try:
                deadline = time.monotonic() + 30
                while not cond():
                    self.assertLess(time.monotonic(), deadline, "timed out waiting for the updater")
                    time.sleep(0.02)
            finally:
                p.kill()
                p.wait()

        def logged(what):
            try:
                return open(os.path.join(self.home, "logs", "updater.log")).read().count(what)
            except OSError:
                return 0
        run_updater_until(lambda: logged(" offline trigger=startup") >= 1 and len(self.restarted()) >= 1)
        self.assertEqual(self.restarted(), ["mcp-gateway-approver-boxa.service"])
        self.assertEqual(json.load(open(state))["approvers_for"], "0.1.1")
        run_updater_until(lambda: logged(" offline trigger=startup") >= 2)     # a second start (reboot): not again
        self.assertEqual(len(self.restarted()), 1)


def load_cli(home):
    """bin/mcp-gateway as a module (it reads MCPGW_HOME when loaded)."""
    import importlib.machinery, importlib.util
    os.environ["MCPGW_HOME"] = home
    loader = importlib.machinery.SourceFileLoader("mcpgw_cli", os.path.join(REPO, "bin", "mcp-gateway"))
    mod = importlib.util.module_from_spec(importlib.util.spec_from_loader("mcpgw_cli", loader))
    loader.exec_module(mod)
    return mod


class StatusVersions(unittest.TestCase):
    """`mcp-gateway status`: an offline computer keeps its last known version, and old data is called old."""

    def lines(self, devices, role="hub", state=None):
        home, _ = fresh()
        flat_install(home, "0.1.1")
        if state:
            json.dump(state, open(os.path.join(home, "update-state.json"), "w"))
        cli = load_cli(home)
        info = {"version": "0.1.1", "protocol": 1, "devices": devices}
        sys.modules["mcpgw_commands.versions"].http_get = lambda url, timeout=5, headers=None, data=None, method=None: (200, json.dumps(info).encode())
        return cli, cli.version_lines({"role": role})

    def test_offline_keeps_version_and_never_seen_is_unknown(self):
        seen = "2026-12-05T03:04:05Z"
        cli, out = self.lines([
            {"name": "a", "label": "A", "state": "up", "version": "0.1.1", "protocol": 1, "last_seen": seen},
            {"name": "b", "label": "B", "state": "down", "version": "0.1.0", "protocol": 1, "stale": True, "last_seen": seen},
            {"name": "c", "label": "C", "state": "down"},
            {"name": "d", "label": "D", "state": "up", "protocol": 1, "last_seen": seen},
            {"name": "e", "label": "E", "state": "unknown", "version": "0.1.0", "protocol": 1, "stale": True, "last_seen": seen},
        ])
        when = cli.local_time(seen)
        self.assertRegex(when, r"^2026-12-0\d \d\d:\d\d$")
        self.assertIn("  A: 0.1.1", out)
        self.assertIn(f"  B: 0.1.0 (last seen {when}, offline)", out)
        self.assertIn("  C: unknown (not seen yet) (offline)", out)
        self.assertIn("  D: unknown (from before versioning)", out)
        self.assertIn(f"  E: 0.1.0 (last seen {when}, not checked yet)", out)
        mism = [l for l in out if l.startswith("version mismatch")]
        self.assertEqual(len(mism), 1, out)
        head, _, stale = mism[0].partition("stale, may be out of date:")
        self.assertIn("D runs unknown (from before versioning)", head)   # current data
        self.assertNotIn("B ", head)
        self.assertIn("B last reported 0.1.0", stale)
        self.assertNotIn("C ", mism[0])                                   # nothing is known about C

    def test_stale_data_alone_never_reads_as_a_current_mismatch(self):
        _, out = self.lines([{"name": "b", "label": "B", "state": "down", "version": "0.1.0", "protocol": 1,
                              "stale": True, "last_seen": "2026-12-05T03:04:05Z"}])
        self.assertEqual([l for l in out if l.startswith("version mismatch")], [])
        stale = [l for l in out if l.startswith("possible version mismatch")]
        self.assertEqual(len(stale), 1, out)
        self.assertIn("stale, may be out of date: B last reported 0.1.0", stale[0])

    def test_all_the_same_says_nothing(self):
        _, out = self.lines([{"name": "b", "label": "B", "state": "down", "version": "0.1.1", "protocol": 1,
                              "stale": True, "last_seen": "2026-12-05T03:04:05Z"}])
        self.assertEqual([l for l in out if "mismatch" in l], [])

    def test_a_node_says_when_its_news_from_the_hub_is_old(self):
        old = {"hub": {"version": "0.1.0", "seen": "2020-01-01T00:00:00Z"}}
        _, out = self.lines([], role="node", state=old)
        self.assertTrue(any(l.startswith("possible version mismatch") and "the hub ran 0.1.0 when last reached" in l for l in out), out)
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        _, out = self.lines([], role="node", state={"hub": {"version": "0.1.0", "seen": now}})
        self.assertTrue(any(l.startswith("version mismatch") and "the hub runs 0.1.0" in l for l in out), out)

    def test_render_turns_the_state_file_on(self):
        home, _ = fresh()
        flat_install(home, "0.1.1")
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "mcp-gateway"), "render", "--quiet"],
                           env=dict(os.environ, MCPGW_HOME=home), capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(f"  device_state_file: {home}/device-state.json\n", open(os.path.join(home, "config.yaml")).read())

    def test_updater_ignores_stale_peer_versions(self):
        src = open(os.path.join(REPO, "gateway", "updater.py")).read()
        self.assertRegex(src, r'if d\.get\("stale"\):\s+continue')


class ResilienceSettings(unittest.TestCase):
    """settings.json -> the hub's `resilience:` block (device heartbeats, reconnect, call timeout)."""

    def yaml(self, settings):
        home, _ = fresh()
        cli = load_cli(home)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            lines = cli.resilience_yaml(settings)
        return lines, err.getvalue()

    def test_nothing_set_writes_nothing(self):
        self.assertEqual(self.yaml({"role": "hub"}), ([], ""))

    def test_every_setting_is_passed_through(self):
        lines, err = self.yaml({"device_probe_interval": "5s", "device_probe_timeout": "4s", "device_down_after": 3,
                                "device_retry_for": "15s", "device_lost_after": "1m", "call_timeout": "1h30m"})
        self.assertEqual(lines, ["  device_probe_interval: 5s", "  device_probe_timeout: 4s", "  device_retry_for: 15s",
                                 "  device_lost_after: 1m", "  call_timeout: 1h30m", "  device_down_after: 3"])
        self.assertEqual(err, "")

    def test_bad_values_are_left_out_and_said(self):
        for key, bad in [("call_timeout", "15"), ("call_timeout", 900), ("device_probe_interval", "0s"),
                         ("device_retry_for", "15s\n  notify: false"), ("device_down_after", 0),
                         ("device_down_after", "3"), ("device_down_after", True)]:
            lines, err = self.yaml({key: bad})
            self.assertEqual(lines, [], (key, bad))
            self.assertIn(key, err)


class CheckFlow(unittest.TestCase):
    def test_no_downgrade_and_pin_from_settings(self):
        home, u = fresh(MCPGW_RESTART_CMD="true")
        flat_install(home, "0.3.0")
        rel = {"version": "0.2.0", "assets": {}}
        asked = []
        u.get_release = lambda src, version=None: (asked.append(version), dict(rel, version=version or "0.2.0"))[1]
        self.assertEqual(u.check("periodic"), "none")
        self.assertEqual(asked, [None])
        s = json.load(open(os.path.join(home, "settings.json")))
        s["update"] = {"pin": "0.2.0"}
        json.dump(s, open(os.path.join(home, "settings.json"), "w"))
        self.assertEqual(u.check("periodic"), "failed")      # pinned: it tries (no file for it in this fake)
        self.assertEqual(asked[-1], "0.2.0")
        self.assertIn("has no file for this computer", u.load_state()["last_result"]["reason"])

    def test_offline_check_fails_for_retry(self):
        home, u = fresh(MCPGW_UPDATE_SOURCE="http://127.0.0.1:9")    # nothing listens on port 9
        flat_install(home, "0.1.0")
        self.assertEqual(u.check("startup"), "failed")
        self.assertIn("cannot reach", u.load_state()["last_check"]["reason"])


class Texts(unittest.TestCase):
    def test_installer_and_release_tooling(self):
        sh = open(os.path.join(REPO, "install.sh")).read()
        self.assertIn('-ldflags "$GO_LDFLAGS"', sh)
        self.assertIn("mcp-gateway-updater.service", sh)
        self.assertIn('"$HOME_DIR/updater.py"', sh)
        self.assertEqual(open(os.path.join(REPO, "VERSION")).read().strip().count("."), 2)
        rel = open(os.path.join(REPO, "scripts", "release.sh")).read()
        self.assertIn("armv7) goarch=arm; goarm=7", rel)
        self.assertIn("Windows | not built yet", rel)
        wf = open(os.path.join(REPO, ".github", "workflows", "release.yml")).read()
        self.assertIn("Tag must match VERSION", wf)
        self.assertIn("attest-build-provenance", wf)
        self.assertIn("SHA256SUMS", wf)

    def test_docs_are_honest_about_systems(self):
        for f in ("README.md", os.path.join("docs", "UPDATES.md")):
            t = open(os.path.join(REPO, f)).read()
            for sysname in ("Windows", "macOS", "Android"):
                self.assertTrue(re.search(rf"\| {sysname}[^|\n]*\|[^\n]*experimental, not run yet", t),
                                f"{f}: no '| {sysname} | ... experimental, not run yet' row")

    def test_cli_renders_pin_for_devices(self):
        home, _ = fresh()
        flat_install(home, "0.1.0")
        s = json.load(open(os.path.join(home, "settings.json")))
        s["update"] = {"pin": "v0.1.0"}
        json.dump(s, open(os.path.join(home, "settings.json"), "w"))
        cli = os.path.join(REPO, "bin", "mcp-gateway")
        r = subprocess.run([sys.executable, "-I", cli, "render", "--quiet"], env=dict(os.environ, MCPGW_HOME=home),
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("MCPGW_UPDATE_PIN=0.1.0", open(os.path.join(home, "gateway.env")).read())
        r = subprocess.run([sys.executable, "-I", cli, "version"], env=dict(os.environ, MCPGW_HOME=home),
                           capture_output=True, text=True, timeout=60)
        self.assertIn("mcp-gateway 0.1.0", r.stdout)
        self.assertIn("Linux (supported)", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
