package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.UpdateLogic
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.5.0: the release's app.json, versionCode-based "is it newer", and the mobile-data question. */
class AppJsonTest {
    private val sha = "674a0cc426bc53f09819e773c7bcc44687b2a0e1429134ab7f7bac0e88a6aedd"

    private fun release(withAppJson: Boolean = true): UpdateLogic.Release {
        val dl = "https://github.com/harshp2008/mcp-gateway/releases/download/v0.5.0"
        val items = mutableListOf(
            "{\"name\":\"mcp-gateway-android-0.5.0.apk\",\"browser_download_url\":\"$dl/mcp-gateway-android-0.5.0.apk\",\"size\":39810409}",
            "{\"name\":\"SHA256SUMS\",\"browser_download_url\":\"$dl/SHA256SUMS\"}",
        )
        if (withAppJson) items += "{\"name\":\"app.json\",\"browser_download_url\":\"$dl/app.json\"}"
        val assets = items.joinToString(",", "[", "]")
        return UpdateLogic.parseRelease(JSONObject("""{"tag_name":"v0.5.0","name":"mcp-gateway v0.5.0","body":"","assets":$assets}"""))!!
    }

    private fun appJson(version: String = "0.5.0", code: Long = 500900, appId: String = "dev.harshp.mcpgw",
                        asset: String = "mcp-gateway-android-0.5.0.apk", hash: String = sha) = """{
      "app_id": "$appId", "asset": "$asset", "broker_api": 1, "data_schema": 3, "format": 1,
      "lineage_sha256": ["61C2D6F57E8DA73418ED6F11B1C79591677A83FE93810511B50C96FABC2B63FA",
                         "ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0"],
      "min_sdk": 29, "sha256": "$hash", "signer_sha256": "ea386e85c519346d5b2746bb4a100994a86ecc314a8924ff355457efd37cf5e0",
      "size": 39810409, "version": "$version", "version_code": $code }"""

    @Test
    fun releaseFindsAppJson() {
        assertEquals("https://github.com/harshp2008/mcp-gateway/releases/download/v0.5.0/app.json", release().appJsonUrl)
        assertNull(release(withAppJson = false).appJsonUrl)
    }

    @Test
    fun parsesAppJson() {
        val m = UpdateLogic.parseAppJson(appJson(), release())
        assertNotNull(m)
        assertEquals(500900L, m!!.versionCode)
        assertEquals(sha, m.sha256)
        assertEquals(3, m.schema)
        assertEquals("61c2d6f57e8da73418ed6f11b1c79591677a83fe93810511b50c96fabc2b63fa", m.lineage[0])
    }

    @Test
    fun refusesAppJsonForAnotherApk() {
        val r = release()
        assertNull(UpdateLogic.parseAppJson(appJson(appId = "evil.app"), r))
        assertNull(UpdateLogic.parseAppJson(appJson(asset = "mcp-gateway-android-0.4.1.apk"), r))
        assertNull(UpdateLogic.parseAppJson(appJson(version = "0.5.1"), r))
        assertNull(UpdateLogic.parseAppJson(appJson(code = 0), r))
        assertNull(UpdateLogic.parseAppJson(appJson(hash = "nothex"), r))
        assertNull(UpdateLogic.parseAppJson("not json", r))
    }

    @Test
    fun newerByVersionCodeWhenAppJsonIsThere() {
        val r = release()
        val m = UpdateLogic.parseAppJson(appJson(), r)
        assertTrue(UpdateLogic.isNewer(m, r, 9, "0.4.1"))                       // 0.4.1 (code 9) -> 0.5.0
        assertFalse(UpdateLogic.isNewer(m, r, 500900, "0.5.0"))                 // same
        assertTrue(UpdateLogic.isNewer(m, r, 500002, "0.5.0-dev.2+5ec9152"))    // dev build -> release
        assertFalse(UpdateLogic.isNewer(m, r, 501003, "0.5.1-dev.3+abc"))       // a newer dev build stays
        assertTrue(UpdateLogic.isNewer(null, r, 9, "0.4.1"))                    // no app.json: versionName
    }

    @Test
    fun meteredQuestion() {
        assertEquals("Gateway 0.5.0 is ready (40 MB). You are on mobile data.", UpdateLogic.meteredQuestion("0.5.0", 39_810_409))
        assertEquals("Gateway 0.5.0 is ready. You are on mobile data.", UpdateLogic.meteredQuestion("0.5.0", -1))
    }
}
