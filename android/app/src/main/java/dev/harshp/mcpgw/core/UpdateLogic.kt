package dev.harshp.mcpgw.core

import org.json.JSONArray
import org.json.JSONObject
import java.net.URL

/**
 * v0.4 self-update: the parts with no Android types, so `app/src/test` can run them on the JVM.
 * The Android side (download, signature check, PackageInstaller) is in [Updater].
 */
object UpdateLogic {
    const val LATEST_URL = "https://api.github.com/repos/harshp2008/mcp-gateway/releases/latest"
    const val LIST_URL = "https://api.github.com/repos/harshp2008/mcp-gateway/releases?per_page=15"
    const val SUMS_NAME = "SHA256SUMS"
    /** The APK is ~45 MB; anything far bigger is not ours. */
    const val MAX_APK_BYTES = 200L * 1024 * 1024
    const val MAX_NOTES_CHARS = 4000

    private val APK_RE = Regex("""^mcp-gateway-android-([0-9][0-9A-Za-z.\-]*)\.apk$""")
    private val HEX64 = Regex("^[0-9a-fA-F]{64}$")

    data class Release(
        val tag: String,
        val title: String,
        /** Release notes as plain text (never rendered as Markdown or HTML). */
        val notes: String,
        val version: String,
        val apkName: String,
        val apkUrl: String,
        val apkSize: Long,
        val sumsUrl: String?,
    )

    /** Version of an asset named `mcp-gateway-android-<version>.apk`, else null. */
    fun apkVersion(assetName: String): String? = APK_RE.matchEntire(assetName)?.groupValues?.get(1)

    /**
     * Download hosts this app accepts, after every redirect: GitHub's API, github.com (release
     * download links) and GitHub's asset CDN. https only. The SHA-256 and the signing-certificate
     * checks are the real guard; this only keeps the app from fetching from anywhere else.
     */
    fun hostAllowed(host: String): Boolean {
        val h = host.lowercase()
        return h == "api.github.com" || h == "github.com" || h.endsWith(".githubusercontent.com")
    }

    fun urlAllowed(url: String): Boolean = try {
        val u = URL(url)
        u.protocol == "https" && u.userInfo == null && hostAllowed(u.host)
    } catch (e: Exception) {
        false
    }

    /** One release object from the GitHub API, or null if it has no app APK (or is a draft / prerelease). */
    fun parseRelease(o: JSONObject): Release? {
        if (o.optBoolean("draft", false) || o.optBoolean("prerelease", false)) return null
        val assets = o.optJSONArray("assets") ?: return null
        var apk: JSONObject? = null
        var version: String? = null
        var sums: String? = null
        for (i in 0 until assets.length()) {
            val a = assets.optJSONObject(i) ?: continue
            val name = a.optString("name")
            val url = a.optString("browser_download_url")
            if (!urlAllowed(url)) continue
            if (name == SUMS_NAME) sums = url
            val v = apkVersion(name)
            if (v != null && (version == null || compareVersions(v, version) > 0)) { apk = a; version = v }
        }
        if (apk == null || version == null) return null
        val tag = o.optString("tag_name")
        return Release(
            tag = tag,
            title = o.optString("name").ifBlank { tag },
            notes = o.optString("body").let { if (it == "null") "" else it }.replace("\r\n", "\n").trim().take(MAX_NOTES_CHARS),
            version = version,
            apkName = apk.optString("name"),
            apkUrl = apk.optString("browser_download_url"),
            apkSize = apk.optLong("size", -1),
            sumsUrl = sums,
        )
    }

    /** The newest release that carries an app APK, from a `/releases` list. */
    fun pickNewest(arr: JSONArray): Release? {
        var best: Release? = null
        for (i in 0 until arr.length()) {
            val r = parseRelease(arr.optJSONObject(i) ?: continue) ?: continue
            if (best == null || compareVersions(r.version, best.version) > 0) best = r
        }
        return best
    }

    /**
     * The SHA-256 for [fileName] in a `sha256sum` style file (`<hex>  <name>` or `<hex> *<name>`),
     * lower case, or null when the file is not listed or listed twice with different sums.
     */
    fun sumFor(sums: String, fileName: String): String? {
        var found: String? = null
        for (raw in sums.lineSequence()) {
            val line = raw.trim()
            if (line.isEmpty() || line.startsWith("#")) continue
            val parts = line.split(Regex("\\s+"), limit = 2)
            if (parts.size != 2) continue
            val hex = parts[0]
            val name = parts[1].removePrefix("*").trim().removePrefix("./")
            if (name != fileName || !HEX64.matches(hex)) continue
            val h = hex.lowercase()
            if (found != null && found != h) return null
            found = h
        }
        return found
    }

    /**
     * Compares dotted versions ("0.4.0", "0.10.1", "0.4.0-beta2"). Numbers compare as numbers;
     * missing parts count as 0; a pre-release suffix sorts before the plain version.
     */
    fun compareVersions(a: String, b: String): Int {
        fun split(v: String): Pair<List<Int>, String?> {
            val s = v.trim().removePrefix("v").removePrefix("V")
            val dash = s.indexOf('-')
            val core = if (dash >= 0) s.substring(0, dash) else s
            val pre = if (dash >= 0) s.substring(dash + 1) else null
            return core.split('.').map { p -> p.takeWhile { it.isDigit() }.toIntOrNull() ?: 0 } to pre
        }
        val (ca, pa) = split(a)
        val (cb, pb) = split(b)
        for (i in 0 until maxOf(ca.size, cb.size)) {
            val x = ca.getOrElse(i) { 0 }
            val y = cb.getOrElse(i) { 0 }
            if (x != y) return x.compareTo(y)
        }
        return when {
            pa == null && pb == null -> 0
            pa == null -> 1
            pb == null -> -1
            else -> pa.compareTo(pb)
        }
    }

    fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it) }

    /**
     * The APK may install only if its signing certificates are exactly the app's own (SHA-256 of
     * each certificate, as sets). Empty sets never match.
     */
    fun signersMatch(own: Set<String>, apk: Set<String>): Boolean =
        own.isNotEmpty() && apk.isNotEmpty() && own.map { it.lowercase() }.toSet() == apk.map { it.lowercase() }.toSet()

    /**
     * Security audit 2026-12-23: also accept a planned signing-key rotation (APK Signature Scheme
     * v3). Exactly one signer on each side, the APK's signing history (proof-of-rotation lineage,
     * oldest first, verified by PackageManager when it parsed the archive, and checked again by
     * Android at install) contains the installed app's signer, and ends with the APK's own signer.
     * Without this the in-app updater would refuse the first APK signed with the new key, although
     * Android itself accepts it. Anything else falls back to the exact match.
     */
    fun signersMatch(own: Set<String>, apk: Set<String>, apkHistory: List<String>): Boolean {
        if (signersMatch(own, apk)) return true
        if (own.size != 1 || apk.size != 1 || apkHistory.size < 2) return false
        val o = own.first().lowercase()
        val a = apk.first().lowercase()
        val h = apkHistory.map { it.lowercase() }
        return h.last() == a && o in h.dropLast(1)
    }
}
