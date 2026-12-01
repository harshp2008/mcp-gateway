#!/usr/bin/env python3
"""The Windows node (install.ps1, Scheduled Tasks, PowerShell popup) is written but NOT tested on a real Windows
machine. These tests check what can be checked on Linux: the installer's text (node role only, no Funnel, no
certificate store, checksums, rollback, same pinned versions as install.sh) and the generated runner scripts and
task XML (quoting, restart-forever, no secrets).

  python3 -I tests/unit_windows.py
"""
import atexit, importlib.machinery, importlib.util, os, re, shutil, subprocess, sys, tempfile, unittest
import xml.etree.ElementTree as ET

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PS1 = open(os.path.join(REPO, "install.ps1")).read()
SH = open(os.path.join(REPO, "install.sh")).read()
_dirs = []


def tmpdir():
    d = tempfile.mkdtemp(prefix="w11c-sandbox.", dir="/tmp")
    _dirs.append(d)
    return d


@atexit.register
def _cleanup():
    for d in _dirs:
        if subprocess.run(["findmnt", d], capture_output=True).returncode != 0:   # never rm a mount point
            shutil.rmtree(d, ignore_errors=True)


def cli_module():
    os.environ["MCPGW_HOME"] = tmpdir()
    loader = importlib.machinery.SourceFileLoader("mcpgw_cli", os.path.join(REPO, "bin", "mcp-gateway"))
    spec = importlib.util.spec_from_loader("mcpgw_cli", loader)
    m = importlib.util.module_from_spec(spec)
    loader.exec_module(m)
    return m


cli = cli_module()


class InstallPs1(unittest.TestCase):
    def test_says_untested(self):
        self.assertIn("WRITTEN BUT NOT TESTED ON A REAL WINDOWS MACHINE", PS1)
        self.assertIn("NOT tested on a real Windows machine", PS1.split("# ------------------------------------------------------------------ steps")[1])

    def test_node_role_only_no_funnel_no_cert_store(self):
        body = PS1.split("#>", 1)[1]           # drop the help block comment at the top
        code = "\n".join(l for l in body.splitlines() if not l.strip().startswith("#") and "Write-Host" not in l)
        self.assertNotRegex(code.lower(), r"tailscale\s+funnel")
        self.assertNotIn("-Role", PS1)
        for bad in ("Import-Certificate", "certutil", "Cert:\\", "X509Store", "-addstore"):
            self.assertNotIn(bad, PS1)

    def test_pinned_versions_match_install_sh(self):
        up = re.search(r"UPSTREAM_COMMIT=(\w+)", SH).group(1)
        dcg = re.search(r"DCG_VERSION=(\S+)", SH).group(1)
        self.assertIn(f"$UpstreamCommit = '{up}'", PS1)
        self.assertIn(f"$DcgVersion = '{dcg}'", PS1)

    def test_downloads_are_checksum_verified(self):
        self.assertEqual(PS1.count("Test-Sha256 "), 2)       # Go + dcg (the definition is "Test-Sha256(")
        self.assertIn("Get-FileHash -Algorithm SHA256", PS1)

    def test_backup_and_rollback(self):
        self.assertIn("function Restore-Backup", PS1)
        self.assertIn("Restore-Backup\n", PS1)
        for f in ("trusted.json", "oauth-signing-key.pem", "gateway.env"):
            self.assertIn(f, PS1)

    def test_fails_closed_without_dcg(self):
        self.assertIn("$script:NoTerminal = $true", PS1)
        self.assertIn("-not $script:NoTerminal", PS1)

    def test_joins_with_the_normal_pairing_flow(self):
        self.assertIn("& $Py -I $Cli join $Hub $Code", PS1)
        self.assertIn("Invoke-Cli win-setup", PS1)

    def test_balanced_braces(self):
        code = re.sub(r"'[^'\n]*'", "''", re.sub(r'"[^"\n]*"', '""', PS1))
        self.assertEqual(code.count("{"), code.count("}"))
        self.assertEqual(code.count("("), code.count(")"))


class Generated(unittest.TestCase):
    HOME = "C:\\Users\\O'Brien\\.mcp-gateway"
    PY = "C:\\Program Files\\Python312\\python.exe"

    def test_ps_quote(self):
        self.assertEqual(cli.win_ps_quote("a'b"), "'a''b'")
        self.assertEqual(cli.win_ps_quote("$(evil)"), "'$(evil)'")

    def test_gateway_runner(self):
        t = cli.win_runner_gateway(self.HOME, self.PY)
        self.assertIn("while ($true) {", t)
        self.assertIn("'C:\\Users\\O''Brien\\.mcp-gateway\\bin\\mcpproxyd.exe'", t)
        self.assertIn("render --quiet", t)
        self.assertIn("Start-Sleep -Seconds 3", t)
        self.assertIn("\r\n", t)
        self.assertNotRegex(t, r"TOKEN|Bearer")

    def test_approver_runner(self):
        t = cli.win_runner_approver(self.HOME, self.PY)
        self.assertIn("approver.py", t)
        self.assertIn("'C:\\Program Files\\Python312\\python.exe'", t)

    def test_task_xml(self):
        x = cli.win_task_xml("MCP <gateway> & co", self.HOME + "\\run-gateway.ps1", "PC\\o'brien")
        root = ET.fromstring(x.split("?>", 1)[1])
        ns = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
        self.assertEqual(root.find("t:RegistrationInfo/t:Description", ns).text, "MCP <gateway> & co")
        self.assertIsNotNone(root.find("t:Triggers/t:LogonTrigger", ns))
        self.assertEqual(root.find("t:Settings/t:ExecutionTimeLimit", ns).text, "PT0S")
        self.assertEqual(root.find("t:Settings/t:RestartOnFailure/t:Count", ns).text, "999")
        self.assertEqual(root.find("t:Principals/t:Principal/t:RunLevel", ns).text, "LeastPrivilege")
        args = root.find("t:Actions/t:Exec/t:Arguments", ns).text
        self.assertIn('-File "C:\\Users\\O\'Brien\\.mcp-gateway\\run-gateway.ps1"', args)

    def test_win_setup_prints_only_off_windows(self):
        env = dict(os.environ, MCPGW_HOME=tmpdir())
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "mcp-gateway"), "win-setup"], env=env,
                           capture_output=True, text=True)
        self.assertIn("printed only, nothing registered", r.stdout)
        self.assertFalse(os.listdir(env["MCPGW_HOME"]))

    def test_gateway_cross_compiles_for_windows(self):
        go = os.path.expanduser("~/.mcp-gateway/go/bin/go")
        src = os.path.join(REPO, ".work", "src")
        if not (os.path.exists(go) and os.path.isdir(src)):
            self.skipTest("no Go toolchain / dev source")
        out = os.path.join(tmpdir(), "mcpproxyd.exe")
        r = subprocess.run([go, "build", "-o", out, "./cmd/mcpproxyd"], cwd=src, capture_output=True, text=True,
                           env=dict(os.environ, GOOS="windows", GOARCH="amd64"))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(open(out, "rb").read(2), b"MZ")
        os.remove(out)


if __name__ == "__main__":
    unittest.main(verbosity=2)
