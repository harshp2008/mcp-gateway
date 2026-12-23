#!/usr/bin/env python3
"""One version for gateway and app (gateway/appversion.py): the versionCode math, release vs dev builds in a real
throwaway git repository, the limits, and the release tooling that refuses disagreeing versions. No network.

  python3 -I tests/unit_appversion.py
"""
import json, os, shutil, subprocess, sys, tempfile, unittest, warnings
warnings.simplefilter("ignore", ResourceWarning)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.append(os.path.join(REPO, "gateway"))
import appversion as av  # noqa: E402


def git(d, *a):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
               GIT_COMMITTER_EMAIL="t@t", GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    r = subprocess.run(["git", "-C", d, *a], capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class Codes(unittest.TestCase):
    def test_examples(self):
        self.assertEqual(av.version_code("0.5.0"), 500900)
        self.assertEqual(av.version_code("v0.5.0"), 500900)
        self.assertEqual(av.version_code("0.5.0-alpha.0"), 500200)
        self.assertEqual(av.version_code("0.5.0-alpha.3"), 500203)
        self.assertEqual(av.version_code("0.5.0-beta.2"), 500402)
        self.assertEqual(av.version_code("0.5.0-rc.1"), 500601)
        self.assertEqual(av.version_code("0.5.1-dev.3+abc1234"), 501003)
        self.assertEqual(av.version_code("0.5.1-dev.3+abc1234.dirty"), 501003)
        self.assertEqual(av.version_code("1.2.3"), 10203900)

    def test_above_the_last_old_app(self):
        # 0.4.1 was versionCode 9; every 0.5.0 build, even the first dev build, must be above it.
        self.assertGreater(av.version_code("0.5.0-dev.1+x"), 9)
        self.assertGreater(av.version_code("0.5.0"), 9)

    def test_order_only_goes_up(self):
        seq = ["0.5.0-dev.1+a", "0.5.0-dev.199+a", "0.5.0-alpha.0", "0.5.0-alpha.199", "0.5.0-beta.0",
               "0.5.0-beta.199", "0.5.0-rc.0", "0.5.0-rc.199", "0.5.0", "0.5.1-dev.1+b", "0.5.1", "0.6.0-dev.1+c",
               "0.6.0", "0.99.99", "1.0.0-dev.1+d", "1.0.0", "209.99.99"]
        codes = [av.version_code(v) for v in seq]
        self.assertEqual(codes, sorted(codes))
        self.assertEqual(len(set(codes)), len(codes))

    def test_limits(self):
        self.assertLess(av.version_code("209.99.99"), 2_100_000_000)   # Android's versionCode ceiling
        for bad in ("210.0.0", "0.100.0", "0.0.100", "0.5.0-beta.200", "0.5.0-dev.0+a", "0.5.0-dev.200+a",
                    "0.5", "0.5.0-preview.1", "x", "0.5.0-beta2"):
            with self.assertRaises(av.VersionError, msg=bad):
                av.version_code(bad)

    def test_cli_code(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "appversion.py"), "--code", "0.5.0"],
                           capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "500900")
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "appversion.py"), "--code", "nope"],
                           capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)


class Builds(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="w11c-sandbox.appver.", dir="/tmp")
        git(self.d, "init", "-q", "-b", "main")
        self.commit("0.5.0")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def commit(self, version=None, msg="c"):
        if version is not None:
            open(os.path.join(self.d, "VERSION"), "w").write(version + "\n")
        open(os.path.join(self.d, "f"), "a").write(msg + "\n")
        git(self.d, "add", "-A")
        git(self.d, "commit", "-q", "-m", msg)

    def test_untagged_is_dev(self):
        d = av.describe(self.d)
        self.assertEqual(d["kind"], "dev")
        self.assertTrue(d["name"].startswith("0.5.0-dev.1+"), d)
        self.assertEqual(d["code"], 500001)

    def test_tag_is_release_and_next_commits_are_newer(self):
        git(self.d, "tag", "v0.5.0")
        d = av.describe(self.d)
        self.assertEqual((d["kind"], d["name"], d["code"]), ("release", "0.5.0", 500900))
        self.commit(msg="after")
        d2 = av.describe(self.d)
        self.assertEqual(d2["kind"], "dev")
        self.assertTrue(d2["name"].startswith("0.5.1-dev.1+"), d2)   # VERSION not bumped: counts as the next patch
        self.assertGreater(d2["code"], d["code"])
        self.assertTrue(any("already released" in w for w in d2["warnings"]))
        self.commit("0.5.1", msg="bump")
        d3 = av.describe(self.d)
        self.assertTrue(d3["name"].startswith("0.5.1-dev.2+"), d3)
        self.assertGreater(d3["code"], d2["code"])
        git(self.d, "tag", "v0.5.1")
        self.assertEqual(av.describe(self.d)["code"], 501900)

    def test_dirty_is_marked(self):
        git(self.d, "tag", "v0.5.0")
        open(os.path.join(self.d, "f"), "a").write("change\n")
        d = av.describe(self.d)
        self.assertEqual(d["kind"], "dev")
        self.assertTrue(d["dirty"])
        self.assertTrue(d["name"].endswith(".dirty"), d)
        self.assertGreater(d["code"], 500900)   # never below the release it was built on
        self.assertTrue(any("never publish" in w for w in d["warnings"]))

    def test_prerelease_tag(self):
        self.commit("0.6.0-beta.2")
        git(self.d, "tag", "v0.6.0-beta.2")
        d = av.describe(self.d)
        self.assertEqual((d["kind"], d["name"], d["code"]), ("release", "0.6.0-beta.2", 600402))

    def test_dev_number_caps(self):
        git(self.d, "tag", "v0.4.9")
        self.commit("0.5.0")
        for i in range(3):
            self.commit(msg=f"n{i}")
        self.assertTrue(av.describe(self.d)["name"].startswith("0.5.0-dev.4+"))

    def test_gradle_output(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "appversion.py"), "--repo", self.d,
                            "--gradle"], capture_output=True, text=True)
        kv = dict(l.split("=", 1) for l in r.stdout.splitlines() if "=" in l and not l.startswith("warning="))
        self.assertEqual(kv["code"], "500001")
        self.assertEqual(kv["kind"], "dev")
        self.assertEqual(kv["dirty"], "false")
        r = subprocess.run([sys.executable, "-I", os.path.join(REPO, "gateway", "appversion.py"), "--repo", self.d,
                            "--json"], capture_output=True, text=True)
        self.assertEqual(json.loads(r.stdout)["code"], 500001)

    def test_bad_version_file(self):
        self.commit("0.5.0-dev.3")
        with self.assertRaises(av.VersionError):
            av.describe(self.d)


class Tooling(unittest.TestCase):
    def test_repo_version_is_unified(self):
        v = open(os.path.join(REPO, "VERSION")).read().strip()
        av.version_code(v)                                   # a valid scheme version
        self.assertGreater(av.version_code(v), 9)            # above the 0.4.1 app
        g = open(os.path.join(REPO, "android", "app", "build.gradle.kts")).read()
        self.assertIn('appVersion.getValue("code")', g)
        self.assertIn('appVersion.getValue("name")', g)
        self.assertNotIn("versionCode = 9", g)

    def test_release_refuses_disagreeing_versions(self):
        rel = open(os.path.join(REPO, "scripts", "release.sh")).read()
        self.assertIn('versions disagree: the tag is $APK_TAG but the APK says $APK_VER', rel)
        self.assertIn("does not match its versionName", rel)
        self.assertIn("was built from uncommitted changes", rel)
        self.assertIn('for up in "$NAME" app.json; do', rel)
        self.assertIn('APP_VERSION="$VERSION"', rel)
        # the 0.4.x in-app updater looks for this asset name
        self.assertIn('NAME="mcp-gateway-android-$APK_VER.apk"', rel)


if __name__ == "__main__":
    unittest.main(verbosity=2, warnings="ignore")
