package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.UpdateLogic
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The app's self-update rules: versions, allowed addresses, checksums and the signer check. */
class UpdateLogicTest {
    private val sha = "a".repeat(64)
    private val sha2 = "b".repeat(64)

    @Test fun versions() {
        assertTrue(UpdateLogic.compareVersions("0.4.0", "0.3.1") > 0)
        assertTrue(UpdateLogic.compareVersions("0.10.0", "0.9.9") > 0)
        assertEquals(0, UpdateLogic.compareVersions("0.4", "0.4.0"))
        assertEquals(0, UpdateLogic.compareVersions("v0.4.0", "0.4.0"))
        assertTrue(UpdateLogic.compareVersions("0.4.0-beta1", "0.4.0") < 0)
        assertTrue(UpdateLogic.compareVersions("0.4.0", "0.4.0-beta1") > 0)
        assertTrue(UpdateLogic.compareVersions("0.4.0-beta2", "0.4.0-beta1") > 0)
        assertTrue(UpdateLogic.compareVersions("0.3.1", "0.4.0") < 0)
    }

    @Test fun apkName() {
        assertEquals("0.4.0", UpdateLogic.apkVersion("mcp-gateway-android-0.4.0.apk"))
        assertEquals("0.4.1-beta1", UpdateLogic.apkVersion("mcp-gateway-android-0.4.1-beta1.apk"))
        assertNull(UpdateLogic.apkVersion("mcp-gateway-0.4.0.tar.gz"))
        assertNull(UpdateLogic.apkVersion("mcp-gateway-android-.apk"))
        assertNull(UpdateLogic.apkVersion("mcp-gateway-android-0.4.0.apk.sig"))
        assertNull(UpdateLogic.apkVersion("../mcp-gateway-android-0.4.0.apk"))
    }

    @Test fun sums() {
        val s = "$sha  mcp-gateway-0.4.0.tar.gz\n${sha2.uppercase()} *mcp-gateway-android-0.4.0.apk\n# comment\n"
        assertEquals(sha2, UpdateLogic.sumFor(s, "mcp-gateway-android-0.4.0.apk"))
        assertEquals(sha, UpdateLogic.sumFor(s, "mcp-gateway-0.4.0.tar.gz"))
        assertNull(UpdateLogic.sumFor(s, "mcp-gateway-android-0.4.1.apk"))
        // Two different sums for one file: refuse.
        assertNull(UpdateLogic.sumFor("$sha  x.apk\n$sha2  x.apk\n", "x.apk"))
        // Same sum twice is fine; ./ prefix is accepted.
        assertEquals(sha, UpdateLogic.sumFor("$sha  ./x.apk\n$sha  x.apk\n", "x.apk"))
        // Not 64 hex: ignored.
        assertNull(UpdateLogic.sumFor("abc  x.apk\n", "x.apk"))
    }

    @Test fun hosts() {
        assertTrue(UpdateLogic.urlAllowed("https://api.github.com/repos/x/y/releases/latest"))
        assertTrue(UpdateLogic.urlAllowed("https://github.com/x/y/releases/download/v1/a.apk"))
        assertTrue(UpdateLogic.urlAllowed("https://release-assets.githubusercontent.com/abc"))
        assertTrue(UpdateLogic.urlAllowed("https://objects.githubusercontent.com/abc"))
        assertFalse(UpdateLogic.urlAllowed("http://github.com/x/y/releases/download/v1/a.apk"))
        assertFalse(UpdateLogic.urlAllowed("https://github.com.evil.example/a.apk"))
        assertFalse(UpdateLogic.urlAllowed("https://evilgithubusercontent.com/a.apk"))
        assertFalse(UpdateLogic.urlAllowed("https://user@github.com/a.apk"))
        assertFalse(UpdateLogic.urlAllowed("ftp://github.com/a.apk"))
        assertFalse(UpdateLogic.urlAllowed("not a url"))
    }

    private fun asset(name: String, url: String = "https://github.com/harshp2008/mcp-gateway/releases/download/v/$name") =
        JSONObject().put("name", name).put("browser_download_url", url).put("size", 46_000_000)

    private fun release(tag: String, vararg assets: JSONObject, prerelease: Boolean = false) = JSONObject()
        .put("tag_name", tag).put("name", "Gateway $tag").put("body", "What's new\r\n- one\r\n").put("draft", false)
        .put("prerelease", prerelease).put("assets", JSONArray(assets.toList()))

    @Test fun parseRelease() {
        val r = UpdateLogic.parseRelease(release("v0.4.0", asset("mcp-gateway-0.4.0.tar.gz"),
            asset("mcp-gateway-android-0.4.0.apk"), asset("SHA256SUMS")))!!
        assertEquals("0.4.0", r.version)
        assertEquals("mcp-gateway-android-0.4.0.apk", r.apkName)
        assertTrue(r.sumsUrl!!.endsWith("/SHA256SUMS"))
        assertEquals("What's new\n- one", r.notes)
        assertEquals(46_000_000L, r.apkSize)
    }

    @Test fun releaseWithoutApkOrWithBadUrlIsIgnored() {
        assertNull(UpdateLogic.parseRelease(release("v0.1.3", asset("mcp-gateway-0.1.3.tar.gz"), asset("SHA256SUMS"))))
        assertNull(UpdateLogic.parseRelease(release("v0.4.0", asset("mcp-gateway-android-0.4.0.apk", "http://github.com/a.apk"))))
        assertNull(UpdateLogic.parseRelease(release("v0.5.0", asset("mcp-gateway-android-0.5.0.apk"), prerelease = true)))
    }

    @Test fun releaseWithoutSumsHasNullSumsUrl() {
        val r = UpdateLogic.parseRelease(release("v0.4.0", asset("mcp-gateway-android-0.4.0.apk")))!!
        assertNull(r.sumsUrl)
    }

    @Test fun pickNewestSkipsGatewayOnlyReleases() {
        val arr = JSONArray(listOf(
            release("v0.2.0", asset("mcp-gateway-0.2.0.tar.gz")),
            release("v0.1.9", asset("mcp-gateway-android-0.3.9.apk"), asset("SHA256SUMS")),
            release("v0.1.8", asset("mcp-gateway-android-0.4.0.apk"), asset("SHA256SUMS")),
        ))
        assertEquals("0.4.0", UpdateLogic.pickNewest(arr)!!.version)
        assertNull(UpdateLogic.pickNewest(JSONArray()))
    }

    @Test fun signers() {
        assertTrue(UpdateLogic.signersMatch(setOf(sha), setOf(sha.uppercase())))
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha2)))
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha, sha2)))
        assertFalse(UpdateLogic.signersMatch(emptySet(), emptySet()))
    }

    @Test fun signersRotation() {
        // same key: history does not matter
        assertTrue(UpdateLogic.signersMatch(setOf(sha), setOf(sha), emptyList()))
        // v3 rotation old (sha) -> new (sha2): accepted only with a lineage that ends in the new key
        assertTrue(UpdateLogic.signersMatch(setOf(sha), setOf(sha2), listOf(sha, sha2)))
        assertTrue(UpdateLogic.signersMatch(setOf(sha.uppercase()), setOf(sha2), listOf(sha, sha2.uppercase())))
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha2), emptyList()))
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha2), listOf(sha2)))
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha2), listOf(sha2, sha)))   // wrong direction
        val other = "c".repeat(64)
        assertFalse(UpdateLogic.signersMatch(setOf(other), setOf(sha2), listOf(sha, sha2))) // lineage not from our key
        assertFalse(UpdateLogic.signersMatch(setOf(sha), setOf(sha, sha2), listOf(sha, sha2))) // several signers
    }

    @Test fun hex() = assertEquals("00ff10", UpdateLogic.hex(byteArrayOf(0, -1, 16)))
}
