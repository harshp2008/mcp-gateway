#!/usr/bin/env python3
"""`mcp-gateway app` (gateway/app_install.py) against a fake adb (tests/fake_adb.py) and a fake release server on
127.0.0.1: list, identify, install / update (always `install -r`, never -d, never uninstall), the release checks
(SHA256SUMS, app.json, signer pin), resumable download, sudo-waiting guard, pair, forget, and the plug-in watcher.
The release APK is a tiny fixture signed with throwaway test keys; the pins are pointed at those keys in-process.

  python3 -I tests/unit_app_install.py
"""
import contextlib, hashlib, http.server, io, json, os, shutil, sys, tempfile, threading, time, unittest, warnings
warnings.simplefilter("ignore", ResourceWarning)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(REPO, "gateway"))
FAKE = os.path.join(REPO, "tests", "fake_adb.py")
FX = os.path.join(REPO, "tests", "fixtures", "apk")
T_OLD = "6b8383b998ec3ddd07e969ce1283ed0c18d077be5bdf5b352d778146bd8301de"
T_NEW = "c8ca1cc0fb92477f7da35dd05319c51da506720e5ebcf3156eb5068048c46554"
ROOT = tempfile.mkdtemp(prefix="w11c-sandbox.appinst.", dir="/tmp")


class Server:
    """GitHub-like release API: /releases/latest, /releases, /dl/<name>. Range requests; `cut` = the first APK
    answer stops half way."""

    def __init__(self):
        self.files, self.latest, self.listing, self.cut, self.ranges = {}, {}, [], False, []
        srv = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                p = self.path.split("?")[0]
                if p == "/repo/releases/latest":
                    return self.send(json.dumps(srv.latest).encode())
                if p == "/repo/releases":
                    return self.send(json.dumps(srv.listing).encode())
                if p.startswith("/dl/") and p[4:] in srv.files:
                    data = srv.files[p[4:]]
                    rng = self.headers.get("Range")
                    if rng:
                        srv.ranges.append(rng)
                        start = int(rng.split("=")[1].split("-")[0])
                        self.send_response(206)
                        self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
                        self.send_header("Content-Length", str(len(data) - start))
                        self.end_headers()
                        self.wfile.write(data[start:])
                        return
                    if srv.cut and p.endswith(".apk"):
                        srv.cut = False
                        self.send_response(200)
                        self.send_header("Content-Length", str(len(data)))
                        self.end_headers()
                        self.wfile.write(data[: len(data) // 2])
                        self.wfile.flush()
                        self.close_connection = True
                        return
                    return self.send(data)
                self.send_response(404)
                self.end_headers()

            def send(self, data):
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.httpd.server_port}"

    def release(self, version="0.5.0", code=500900, apk=None, tamper_json=False, with_app_json=True, tag=None):
        apk = apk if apk is not None else open(os.path.join(FX, "rotated.apk"), "rb").read()
        name = f"mcp-gateway-android-{version}.apk"
        meta = {"format": 1, "app_id": "dev.harshp.mcpgw", "version": version, "version_code": code, "asset": name,
                "size": len(apk), "sha256": hashlib.sha256(apk).hexdigest(), "signer_sha256": T_NEW,
                "lineage_sha256": [T_OLD, T_NEW], "data_schema": 3, "min_sdk": 29, "broker_api": 1}
        aj = json.dumps(meta).encode()
        sums = f"{hashlib.sha256(apk).hexdigest()}  {name}\n{hashlib.sha256(aj).hexdigest()}  app.json\n"
        if tamper_json:
            aj = aj.replace(b'"data_schema": 3', b'"data_schema": 4')
        self.files = {name: apk, "app.json": aj, "SHA256SUMS": sums.encode()}
        assets = [{"name": n, "browser_download_url": f"{self.base}/dl/{n}", "size": len(b)} for n, b in self.files.items()
                  if with_app_json or n != "app.json"]
        self.latest = {"tag_name": tag or f"v{version}", "draft": False, "prerelease": False, "assets": assets}
        self.listing = [self.latest]
        return meta


SERVER = Server()


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(dir=ROOT)
        os.environ.update({"MCPGW_HOME": self.home, "MCPGW_ADB": FAKE, "MCPGW_APP_SOURCE": SERVER.base + "/repo",
                           "MCPGW_FAKE_ADB_STATE": os.path.join(self.home, "adb.json"), "MCPGW_APP_RETRY_WAIT": "0.05",
                           "MCPGW_APP_RELEASE_CACHE": "0", "MCPGW_APP_SETTLE": "0", "MCPGW_APP_NO_SCOPE": "1",
                           "HOME": self.home})
        import importlib, app_install
        importlib.reload(app_install)
        app_install.OLD_CERT, app_install.NEW_CERT = T_OLD, T_NEW     # the fixture's throwaway keys
        self.ai = app_install
        SERVER.release()
        SERVER.ranges.clear()
        self.phones([])

    def phones(self, devs, **extra):
        st = {"devices": devs, **extra}
        json.dump(st, open(os.environ["MCPGW_FAKE_ADB_STATE"], "w"))

    def state(self):
        return json.load(open(os.environ["MCPGW_FAKE_ADB_STATE"]))

    def calls(self):
        try:
            return [json.loads(l) for l in open(os.environ["MCPGW_FAKE_ADB_STATE"] + ".log")]
        except OSError:
            return []

    def cli(self, *a):
        out, err = io.StringIO(), io.StringIO()
        old_in, sys.stdin = sys.stdin, io.StringIO("")      # never a terminal here: no question can wait
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                rc = self.ai.cli(list(a), print_qr=lambda t: print("QR:" + t))
        finally:
            sys.stdin = old_in
        self.stdout = out.getvalue()
        return rc, out.getvalue() + err.getvalue()

    def tearDown(self):
        for c in self.calls():
            self.assertNotIn("uninstall", c, "an uninstall was run")
            self.assertNotIn("tcpip", c, "adb tcpip was run")
            if "install" in c:
                self.assertIn("-r", c)
                self.assertNotIn("-d", c)


def phone(serial="R58N1", hw="R58N1", model="SM-S911B", app=None, **kw):
    d = {"serial": serial, "hw": hw, "model": model, "maker": "samsung", "release": "14", "sdk": 34, "app": app}
    d.update(kw)
    return d


class Listing(Base):
    def test_parse_and_group(self):
        devs = self.ai.parse_devices("List of devices attached\nR58N1\tdevice usb:1-2 model:SM_S911B\n"
                                     "192.168.1.5:37011\tdevice product:x model:SM_S911B\nZZ\tunauthorized usb:1-1\n")
        self.assertEqual([(d["serial"], d["link"], d["state"]) for d in devs],
                         [("R58N1", "USB", "device"), ("192.168.1.5:37011", "Wi-Fi", "device"), ("ZZ", "USB", "unauthorized")])
        self.phones([phone(serial="192.168.1.5:37011", usb=False), phone(), phone(serial="ZZ", hw="", state="unauthorized")])
        ps = self.ai.phones(self.ai.Adb())
        self.assertEqual(len(ps), 2)                                # USB + Wi-Fi of one phone are ONE phone
        self.assertEqual(ps[0]["serial"], "R58N1")                  # USB first
        self.assertEqual(ps[0]["link"], "USB+Wi-Fi")
        self.assertIn("Allow USB debugging", self.ai.state_message(ps[1]))

    def test_same_model_is_never_merged(self):
        self.phones([phone(), phone(serial="R58N2", hw="R58N2")])
        ps = self.ai.phones(self.ai.Adb())
        self.assertEqual(len(ps), 2)
        with self.assertRaises(self.ai.AppError) as e:
            self.ai.pick(ps, "sm-s911b")
        self.assertIn("2 phones are a", str(e.exception))
        self.assertEqual(self.ai.pick(ps, "2")["hw"], "R58N2")
        self.assertEqual(self.ai.pick(ps, "R58N2")["hw"], "R58N2")
        with self.assertRaises(self.ai.AppError):
            self.ai.pick(ps, None)

    def test_list_output(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"}), phone(serial="B", hw="B", model="Pixel 8")])
        rc, out = self.cli("list")
        self.assertEqual(rc, 0, out)
        self.assertIn("Gateway app: 0.4.1  ->  update to 0.5.0: mcp-gateway app update 1", out)
        self.assertIn("2. Pixel 8  serial B  USB  Android 14 (API 34)", out)
        self.assertIn("not installed: mcp-gateway app install 2", out)
        rc, out = self.cli("list", "--json")
        d = json.loads(self.stdout)
        self.assertEqual(d["release"]["code"], 500900)
        self.assertEqual(d["phones"][0]["serial"], "R58N1")
        self.assertIn("R58N1", json.load(open(os.path.join(self.home, "app", "phones.json"))))

    def test_no_phone(self):
        rc, out = self.cli("list", "--offline")
        self.assertIn("No phone found", out)


class Release(Base):
    def test_good_release(self):
        app = self.ai.latest_app()
        self.assertEqual((app["version"], app["code"], app["signer"]), ("0.5.0", 500900, T_NEW))

    def test_tampered_app_json(self):
        SERVER.release(tamper_json=True)
        with self.assertRaisesRegex(self.ai.AppError, "app.json does not match SHA256SUMS"):
            self.ai.latest_app()

    def test_release_without_app_json(self):
        SERVER.release(with_app_json=False)
        with self.assertRaisesRegex(self.ai.AppError, "0.5.0 is the first"):
            self.ai.latest_app()

    def test_download_resumes_after_a_cut(self):
        SERVER.cut = True
        app = self.ai.latest_app()
        msgs = []
        p = self.ai.download(app, progress=lambda m, live=False: msgs.append(m))
        self.assertEqual(self.ai.sha256_file(p), app["sha256"])
        self.assertTrue(SERVER.ranges and SERVER.ranges[0].startswith("bytes="), SERVER.ranges)
        self.assertTrue(any("retry 1/" in m for m in msgs), msgs)
        # a second call reuses the verified copy
        self.assertEqual(self.ai.download(app, progress=lambda *a: None), p)

    def test_wrong_signer_refused(self):
        SERVER.release(apk=open(os.path.join(FX, "other-key.apk"), "rb").read())
        app = self.ai.latest_app()
        with self.assertRaisesRegex(self.ai.AppError, "not signed by this project's key"):
            self.ai.download(app, progress=lambda *a: None)

    def test_real_pins_refuse_test_keys(self):
        import importlib
        importlib.reload(self.ai)                   # the project's real pins: the test-key APK must be refused
        with self.assertRaises(self.ai.AppError):
            self.ai.verify_apk(os.path.join(FX, "rotated.apk"), {})
        self.assertEqual(self.ai.NEW_CERT, "ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0")
        rel = open(os.path.join(REPO, "scripts", "release.sh")).read()
        self.assertIn(f"OLD_APK_CERT={self.ai.OLD_CERT}", rel)
        self.assertIn(f"NEW_APK_CERT={self.ai.NEW_CERT}", rel)


class Install(Base):
    def test_first_install_needs_yes(self):
        self.phones([phone()])
        rc, out = self.cli("install")
        self.assertEqual(rc, 1)
        self.assertIn("add --yes", out)
        self.assertFalse([c for c in self.calls() if "install" in c])

    def test_first_install(self):
        self.phones([phone()])
        rc, out = self.cli("install", "--yes")
        self.assertEqual(rc, 0, out)
        self.assertIn("installed (opening it on the phone)", out)
        did = self.state()["devices"][0]["did"]
        self.assertIn("appops set dev.harshp.mcpgw REQUEST_INSTALL_PACKAGES allow", did)
        self.assertIn("am start -n dev.harshp.mcpgw/.ui.MainActivity", did)
        self.assertEqual(json.load(open(os.path.join(self.home, "app", "phones.json")))["R58N1"]["last_install"]["version"], "0.5.0")

    def test_update_and_up_to_date(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"})])
        rc, out = self.cli("update")
        self.assertEqual(rc, 0, out)
        self.assertIn("updated", out)
        rc, out = self.cli("update", "1")
        self.assertIn("up to date", out)

    def test_update_never_first_installs(self):
        self.phones([phone()])
        rc, out = self.cli("update", "1")
        self.assertIn("not installed; skipped", out)
        self.assertFalse([c for c in self.calls() if "install" in c])

    def test_never_downgrades(self):
        self.phones([phone(app={"code": 600900, "name": "0.6.0"})])
        rc, out = self.cli("install", "1")
        self.assertEqual(rc, 1)
        self.assertIn("no downgrades", out)
        self.assertFalse([c for c in self.calls() if "install" in c])

    def test_signature_clash(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"},
                           install_result="Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: signatures do not match]")])
        rc, out = self.cli("update")
        self.assertEqual(rc, 1)
        self.assertIn("Do NOT uninstall", out)
        self.assertEqual(self.state()["devices"][0]["app"]["code"], 9)

    def test_sudo_waiting_blocks_update(self):
        self.phones([phone(app={"code": 500100, "name": "0.5.0-dev"}, status_data="pending=1;approving=0")])
        rc, out = self.cli("update")
        self.assertIn("a sudo approval is waiting", out)
        self.assertFalse([c for c in self.calls() if "install" in c])
        rc, out = self.cli("update", "--now")
        self.assertIn("updated", out)

    def test_old_app_approval_screen_blocks_update(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"},
                           resumed="  mResumedActivity: ActivityRecord{2 u0 dev.harshp.mcpgw/.features.sudo.ApprovalActivity t9}")])
        rc, out = self.cli("update")
        self.assertIn("a sudo approval is waiting", out)

    def test_old_android(self):
        self.phones([phone(sdk=28, release="9")])
        rc, out = self.cli("install", "--yes")
        self.assertIn("needs Android 10", out)


class Identify(Base):
    def test_with_app(self):
        self.phones([phone(app={"code": 500900, "name": "0.5.0"})])
        rc, out = self.cli("identify")
        self.assertEqual(rc, 0, out)
        self.assertIn("shows a notification and buzzed", out)
        self.assertIn("pm grant dev.harshp.mcpgw android.permission.POST_NOTIFICATIONS", self.state()["devices"][0]["did"])
        self.assertTrue(any("IdentifyReceiver" in " ".join(c) for c in self.calls()))

    def test_without_app_falls_back(self):
        self.phones([phone()])
        rc, out = self.cli("identify", "R58N1")
        self.assertIn("shows a notification", out)
        self.assertTrue(self.state()["devices"][0]["notifications"])


class PairForget(Base):
    def test_pair_code(self):
        self.phones([], pair_code="123456", mdns=[{"name": "adb-R58N1-x", "type": "_adb-tls-connect._tcp", "addr": "192.168.1.5:41000"}])
        rc, out = self.cli("pair", "--code", "192.168.1.5:37123", "654321")
        self.assertEqual(rc, 1)
        self.assertIn("pairing failed", out)
        rc, out = self.cli("pair", "--code", "192.168.1.5:37123", "123456")
        self.assertEqual(rc, 0, out)
        self.assertIn("connected: 192.168.1.5:41000", out)
        rc, out = self.cli("pair", "--code", "not-an-address", "123456")
        self.assertIn("not HOST:PORT", out)

    def test_pair_qr(self):
        shown = []

        def fake_mdns(adb):
            if not shown:
                return []
            name = shown[0].split("S:")[1].split(";")[0]
            return [{"name": name, "type": "_adb-tls-pairing._tcp", "addr": "192.168.1.5:37123"},
                    {"name": "adb-R58N1-x", "type": "_adb-tls-connect._tcp", "addr": "192.168.1.5:41000"}]
        self.ai.mdns_services = fake_mdns
        code = {}

        def fake_pair(adb, addr, pw, out=print):
            code["pw"] = pw
            return addr
        self.ai.pair_and_connect = fake_pair
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.ai.pair_qr(self.ai.Adb(), lambda t: shown.append(t))
        self.assertRegex(shown[0], r"^WIFI:T:ADB;S:mcpgw-[0-9a-f]{6};P:\d{10};;$")
        self.assertEqual(shown[0].split("P:")[1].rstrip(";"), code["pw"])

    def test_pair_qr_without_mdns(self):
        self.phones([], mdns_broken=True)
        rc, out = self.cli("pair")
        self.assertIn("pair with a code", out)

    def test_forget(self):
        os.makedirs(os.path.join(self.home, ".android"))
        def entry(name):
            b = name.encode()
            inner = b"\x0a" + bytes([len(b)]) + b
            return b"\x0a" + bytes([len(inner)]) + inner
        pb = entry("adb-R58N1-AbCd12") + entry("adb-OTHER-zz99") + entry("adb-R58N1-second")
        open(os.path.join(self.home, ".android", "adb_known_hosts.pb"), "wb").write(pb)
        self.phones([phone(serial="adb-R58N1-AbCd12._adb-tls-connect._tcp", usb=False, app={"code": 9, "name": "0.4.1"})])
        self.cli("list", "--offline")
        rc, out = self.cli("forget", "SM-S911B")
        self.assertEqual(rc, 0, out)
        self.assertIn("removed 2 pairing record(s)", out)
        self.assertEqual(open(os.path.join(self.home, ".android", "adb_known_hosts.pb"), "rb").read(), entry("adb-OTHER-zz99"))
        self.assertTrue(any(c[:1] == ["disconnect"] for c in self.calls()))
        self.assertNotIn("R58N1", json.load(open(os.path.join(self.home, "app", "phones.json"))))
        self.assertIn("The Gateway app stays on the phone", out)
        # remembered but not connected any more
        self.phones([])
        rc, out = self.cli("forget", "SM-S911B")
        self.assertIn("no phone matches", out)

    def test_known_hosts_unknown_layout_untouched(self):
        os.makedirs(os.path.join(self.home, ".android"))
        p = os.path.join(self.home, ".android", "adb_known_hosts.pb")
        open(p, "wb").write(b"\x12\x03abc")
        self.assertEqual(self.ai.forget_known_host("R58N1"), 0)
        self.assertEqual(open(p, "rb").read(), b"\x12\x03abc")


class Watch(Base):
    def setUp(self):
        super().setUp()
        self.logs = []
        self.w = self.ai.Watcher(lambda step, **kv: self.logs.append((step, kv)), self.ai.Adb())

    def scan(self):
        for p in self.ai.phones(self.w.adb):
            self.w.handle(p)

    def test_frames(self):
        self.phones([phone(), phone(serial="X", hw="X", state="unauthorized")])
        self.assertEqual(list(self.w.frames()), [{"R58N1"}])

    def test_updates_an_older_app_by_itself(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"})])
        self.scan()
        self.assertEqual(self.state()["devices"][0]["app"]["code"], 500900)
        self.assertIn(("app-watch", {"phone": "SM-S911B", "result": "updated", "version": "0.5.0"}), self.logs)

    def test_offers_a_first_install_and_acts_on_the_answer(self):
        self.phones([phone()])
        self.scan()
        offers = json.load(open(os.path.join(self.home, "app", "offers.json")))
        self.assertEqual(offers["R58N1"]["state"], "waiting")
        self.assertIsNone(self.state()["devices"][0]["app"])           # an offer only
        oid = offers["R58N1"]["id"]
        os.makedirs(os.path.join(self.home, "app", "answers"))
        json.dump({"answer": "install"}, open(os.path.join(self.home, "app", "answers", f"{oid}.json"), "w"))
        self.w.answers()
        for _ in range(100):
            if self.state()["devices"][0]["app"]:
                break
            time.sleep(0.05)
        self.assertEqual(self.state()["devices"][0]["app"]["code"], 500900)
        self.assertNotIn("R58N1", json.load(open(os.path.join(self.home, "app", "offers.json"))))

    def test_not_now_snoozes(self):
        self.phones([phone()])
        self.scan()
        oid = json.load(open(os.path.join(self.home, "app", "offers.json")))["R58N1"]["id"]
        os.makedirs(os.path.join(self.home, "app", "answers"))
        json.dump({"answer": "later"}, open(os.path.join(self.home, "app", "answers", f"{oid}.json"), "w"))
        self.w.answers()
        self.scan()
        self.assertNotIn("R58N1", json.load(open(os.path.join(self.home, "app", "offers.json"))))
        self.assertGreater(json.load(open(os.path.join(self.home, "app", "phones.json")))["R58N1"]["snooze_until"], time.time())

    def test_identify_answer_reoffers(self):
        self.phones([phone()])
        self.scan()
        oid = json.load(open(os.path.join(self.home, "app", "offers.json")))["R58N1"]["id"]
        os.makedirs(os.path.join(self.home, "app", "answers"))
        json.dump({"answer": "identify"}, open(os.path.join(self.home, "app", "answers", f"{oid}.json"), "w"))
        self.w.answers()
        self.assertTrue(self.state()["devices"][0]["notifications"])
        o2 = json.load(open(os.path.join(self.home, "app", "offers.json")))["R58N1"]
        self.assertNotEqual(o2["id"], oid)

    def test_unplug_drops_the_offer(self):
        self.phones([phone()])
        self.scan()
        self.w.unplugged({"R58N1"})
        self.assertNotIn("R58N1", json.load(open(os.path.join(self.home, "app", "offers.json"))))

    def test_failure_cools_down(self):
        self.phones([phone(app={"code": 9, "name": "0.4.1"}, install_result="Failure [INSTALL_FAILED_INSUFFICIENT_STORAGE]")])
        self.scan()
        n = len([c for c in self.calls() if "install" in c])
        self.scan()
        self.assertEqual(len([c for c in self.calls() if "install" in c]), n)      # no retry within the cooldown
        self.assertTrue(any(s == "app-watch-failed" for s, _ in self.logs))

    def test_waits_while_sudo_pending(self):
        self.phones([phone(app={"code": 500100, "name": "0.5.0-dev"}, status_data="pending=2;approving=0")])
        self.scan()
        self.assertEqual(self.state()["devices"][0]["app"]["code"], 500100)

    def test_settings_switches(self):
        json.dump({"app": {"auto_update": False, "offer": False}}, open(os.path.join(self.home, "settings.json"), "w"))
        self.phones([phone(app={"code": 9, "name": "0.4.1"}), phone(serial="B", hw="B")])
        self.scan()
        self.assertEqual(self.state()["devices"][0]["app"]["code"], 9)
        self.assertFalse(os.path.exists(os.path.join(self.home, "app", "offers.json")))
        json.dump({"app": {"watch": False}}, open(os.path.join(self.home, "settings.json"), "w"))
        self.assertIsNone(self.ai.start_watcher(lambda *a, **k: None))

    def test_never_watches_from_a_test_home(self):
        # watch on, adb present, but MCPGW_HOME is not ~/.mcp-gateway: no watcher (live tests run real updaters)
        self.assertTrue(self.ai.app_settings()["watch"])
        self.assertIsNone(self.ai.start_watcher(lambda *a, **k: None))


class Popups(Base):
    """The approver shows the watcher's offers (gateway/approver.py app_offers_once) and the updater starts the
    watcher (gateway/updater.py start_app_watch)."""

    class Pop:
        def __init__(self, res):
            self.res, self.asked = res, []

        def ask(self, title, text, ok, cancel, extra=None, timeout=0, still_pending=None):
            self.asked.append((title, text, ok, cancel, extra, still_pending()))
            return self.res

    def approver(self):
        import importlib, approver
        importlib.reload(approver)          # it reads MCPGW_HOME when loaded
        return approver

    def test_offer_popup_writes_the_answer(self):
        self.phones([phone()])
        w = self.ai.Watcher(lambda *a, **k: None, self.ai.Adb())
        w.handle(self.ai.phones(w.adb)[0])
        ap = self.approver()
        for res, want in (("extra", "identify"), ("ok", "install"), ("cancel", "later"), ("timeout", "timeout")):
            oid = json.load(open(os.path.join(self.home, "app", "offers.json")))["R58N1"]["id"]
            pop = self.Pop(res)
            self.assertEqual(ap.app_offers_once(set(), pop), [(oid, want)])
            title, text, ok, cancel, extra, still = pop.asked[0]
            self.assertEqual((title, ok, cancel, extra, still), ("Install Gateway on SM-S911B?", "Install", "Not now", "Identify", True))
            self.assertIn("serial R58N1", text)
            self.assertIn("0.5.0 (about 0 MB)", text)
            self.assertEqual(json.load(open(os.path.join(self.home, "app", "answers", f"{oid}.json"))), {"answer": want})
        shown = set()
        ap.app_offers_once(shown, self.Pop("ok"))
        self.assertEqual(ap.app_offers_once(shown, self.Pop("ok")), [])     # once per offer

    def test_offer_text_is_made_visible(self):
        os.makedirs(os.path.join(self.home, "app"))
        json.dump({"k": {"id": "abc123", "state": "waiting", "model": "Evil\u202eenohp", "hw": "x"},
                   "bad": {"id": "../../x", "state": "waiting", "model": "m"}},
                  open(os.path.join(self.home, "app", "offers.json"), "w"))
        pop = self.Pop("cancel")
        self.assertEqual(self.approver().app_offers_once(set(), pop), [("abc123", "later")])   # a bad id is skipped
        self.assertIn("\\u202e", pop.asked[0][0])

    def test_updater_starts_the_watcher(self):
        import importlib, updater
        importlib.reload(updater)
        started = []
        self.ai.start_watcher = lambda log: started.append(log) or "thread"
        sys.modules["app_install"] = self.ai
        self.assertEqual(updater.start_app_watch(), "thread")
        self.ai.start_watcher = lambda log: (_ for _ in ()).throw(RuntimeError("boom"))
        self.assertIsNone(updater.start_app_watch())        # never stops the updater
        self.assertIn("app-watch-error", open(os.path.join(self.home, "logs", "updater.log")).read())


@unittest.skipIf(not os.access(FAKE, os.X_OK), "fake adb not executable")
class Cli(Base):
    def test_cli_wiring(self):
        import subprocess
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "mcp-gateway"), "app", "list", "--offline"],
                           capture_output=True, text=True, env=dict(os.environ))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No phone found", r.stdout)
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "bin", "mcp-gateway"), "help"], capture_output=True, text=True)
        self.assertIn("mcp-gateway app install [PHONE] [--yes]", r.stdout)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2, warnings="ignore")
    finally:
        shutil.rmtree(ROOT, ignore_errors=True)
