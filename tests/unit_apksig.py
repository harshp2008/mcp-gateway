#!/usr/bin/env python3
"""Who signed an APK (gateway/apksig.py) and the signer pin (old key alone, or new key with lineage old -> new).

The fixtures in tests/fixtures/apk/ are tiny APKs signed with THROWAWAY test keys made for these tests only (never the
project's keys): old-only (v2 old), rotated (v2 old + v3 new with lineage, --rotation-min-sdk-version 28, as the
project's build signs), rotated-v31 (apksigner's default: v3 old for Android 9-12, v3.1 new for 13+), other-key,
new-no-lineage, unsigned. No network, no Android SDK.

  python3 -I tests/unit_apksig.py
"""
import os, shutil, struct, subprocess, sys, tempfile, unittest, warnings
warnings.simplefilter("ignore", ResourceWarning)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(REPO, "gateway"))
import apksig  # noqa: E402

FX = os.path.join(REPO, "tests", "fixtures", "apk")
OLD = "6b8383b998ec3ddd07e969ce1283ed0c18d077be5bdf5b352d778146bd8301de"     # test key "old"
NEW = "c8ca1cc0fb92477f7da35dd05319c51da506720e5ebcf3156eb5068048c46554"     # test key "new"
OTHER = "b0fc342385e83fa47fe32c85d6de1ebf460380722f369db7e526000e35cc52e7"   # test key "other"


def fx(name):
    return os.path.join(FX, name)


class Read(unittest.TestCase):
    def test_old_only(self):
        info = apksig.read(fx("old-only.apk"))
        self.assertEqual(list(info), ["v2"])
        self.assertEqual(info["v2"][0]["cert"], OLD)
        self.assertEqual(info["v2"][0]["lineage"], [])

    def test_rotated(self):
        info = apksig.read(fx("rotated.apk"))
        self.assertEqual(info["v2"][0]["cert"], OLD)
        self.assertEqual(info["v3"][0]["cert"], NEW)
        self.assertEqual(info["v3"][0]["lineage"], [OLD, NEW])
        self.assertEqual(info["v3"][0]["min_sdk"], 28)
        self.assertNotIn("v3.1", info)

    def test_rotated_v31(self):
        info = apksig.read(fx("rotated-v31.apk"))
        self.assertEqual(info["v3"][0]["cert"], OLD)
        self.assertEqual(info["v3.1"][0]["cert"], NEW)
        self.assertEqual(info["v3.1"][0]["lineage"], [OLD, NEW])

    def test_unsigned_and_garbage(self):
        with self.assertRaises(apksig.ApkSigError):
            apksig.read(fx("unsigned.apk"))
        d = tempfile.mkdtemp(prefix="w11c-sandbox.apksig.", dir="/tmp")
        try:
            p = os.path.join(d, "x.apk")
            open(p, "wb").write(b"not a zip at all" * 10)
            with self.assertRaises(apksig.ApkSigError):
                apksig.read(p)
            # a signing block whose size field lies
            data = bytearray(open(fx("rotated.apk"), "rb").read())
            i = data.rfind(apksig.BLOCK_MAGIC)
            struct.pack_into("<Q", data, i - 8, 10 ** 9)
            open(p, "wb").write(bytes(data))
            with self.assertRaises(apksig.ApkSigError):
                apksig.read(p)
            # a truncated file
            open(p, "wb").write(open(fx("rotated.apk"), "rb").read()[:4000])
            with self.assertRaises(apksig.ApkSigError):
                apksig.read(p)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class Pin(unittest.TestCase):
    def pin(self, name, old=OLD, new=NEW):
        return apksig.check_pin(apksig.read(fx(name)), old, new)

    def test_accepts_old_alone(self):
        ok, eff, lin, _ = self.pin("old-only.apk")
        self.assertTrue(ok)
        self.assertEqual((eff, lin), (OLD, [OLD]))

    def test_accepts_rotated(self):
        for name in ("rotated.apk", "rotated-v31.apk"):
            ok, eff, lin, why = self.pin(name)
            self.assertTrue(ok, f"{name}: {why}")
            self.assertEqual((eff, lin), (NEW, [OLD, NEW]))

    def test_refuses_other_key(self):
        ok, _, _, why = self.pin("other-key.apk")
        self.assertFalse(ok)
        self.assertIn("not this project's key", why)

    def test_refuses_new_without_lineage(self):
        ok, _, _, why = self.pin("new-no-lineage.apk")
        self.assertFalse(ok)
        self.assertIn("without the lineage", why)

    def test_refuses_when_pins_swapped_or_wrong(self):
        self.assertFalse(self.pin("rotated.apk", old=NEW, new=OLD)[0])    # lineage must go old -> new
        self.assertFalse(self.pin("rotated.apk", old=OTHER, new=NEW)[0])  # v2 by a key that is not pinned
        self.assertFalse(self.pin("old-only.apk", old=OTHER, new=NEW)[0])

    def test_cli(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "apksig.py"), "--pin", OLD, NEW,
                            fx("rotated.apk")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.split(), ["ok", NEW, OLD, NEW])
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "apksig.py"), "--pin", OLD, NEW,
                            fx("other-key.apk")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 1)
        self.assertIn("not this project's key", r.stderr)


class ProjectPins(unittest.TestCase):
    """The real certs are the same everywhere they are pinned."""
    REAL_OLD = "61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa"
    REAL_NEW = "ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0"

    def test_release_script(self):
        rel = open(os.path.join(REPO, "scripts", "release.sh")).read()
        self.assertIn(f"OLD_APK_CERT={self.REAL_OLD}", rel)
        self.assertIn(f"NEW_APK_CERT={self.REAL_NEW}", rel)
        self.assertIn('gateway/apksig.py" --pin "$OLD_APK_CERT" "$NEW_APK_CERT"', rel)
        self.assertIn("apksigner\" lineage --in", rel)

    def test_no_password_in_the_repo(self):
        g = open(os.path.join(REPO, "android", "app", "build.gradle.kts")).read()
        self.assertNotIn('storePassword = "', g)
        self.assertNotIn('keyPassword = "', g)
        self.assertIn("MCPGW_SIGNING_PROPERTIES", g)
        self.assertIn("mcpgwSigningProperties", g)
        self.assertIn("--lineage", g)
        self.assertIn('"--rotation-min-sdk-version", "28"', g)
        self.assertIn("env:MCPGW_NEW_STORE_PASS", g)
        readme = open(os.path.join(REPO, "android", "README.md")).read()
        self.assertNotIn("password `android`", readme)


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")
