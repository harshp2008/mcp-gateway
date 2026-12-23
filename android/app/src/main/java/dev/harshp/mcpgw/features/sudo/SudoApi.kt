package dev.harshp.mcpgw.features.sudo

import dev.harshp.mcpgw.core.GatewayClient
import org.json.JSONObject

data class SudoInfo(
    val device: String,
    val version: String,
    val bypassOn: Boolean,
    val confirmAfter: Double?,
    val armExpires: Double?,
    val cacheMinutes: Int,
    val cached: Boolean,
    val cacheExpiresIn: Int,
)

data class PendingRequest(
    val id: String,
    val cmd: String,
    val cwd: String,
    val requestedAt: Double,
    val expiresAt: Double,
    val needsPassword: Boolean,
)

data class LogEntry(val time: Double, val cmd: String, val how: String, val exitCode: Int?)

data class AnswerResult(val ok: Boolean, val error: String?)

data class ArmResult(val confirmAfter: Double, val armExpires: Double)

private fun JSONObject.dbl(key: String): Double? = if (isNull(key)) null else optDouble(key).takeIf { !it.isNaN() }

/** Typed calls for the sudo broker API (/v1/...). All calls block: run them off the main thread. */
class SudoApi(private val c: GatewayClient) {

    fun info(): SudoInfo {
        val o = c.get("/v1/info")
        val b = o.optJSONObject("bypass") ?: JSONObject()
        val k = o.optJSONObject("cache") ?: JSONObject()
        return SudoInfo(
            device = o.optString("device"),
            version = o.optString("version"),
            bypassOn = b.optBoolean("on", false),
            confirmAfter = b.dbl("confirm_after"),
            armExpires = b.dbl("arm_expires"),
            cacheMinutes = k.optInt("minutes", 0),
            cached = k.optBoolean("cached", false),
            cacheExpiresIn = k.optInt("expires_in", 0),
        )
    }

    /** Long-poll: the broker holds the call up to [wait] s until a request shows up. */
    fun pending(wait: Int = 25): List<PendingRequest> {
        val o = c.get("/v1/pending?wait=$wait", readTimeoutMs = (wait + 15) * 1000)
        val arr = o.optJSONArray("requests") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val r = arr.optJSONObject(i) ?: return@mapNotNull null
            val id = r.optString("id").takeIf { it.isNotEmpty() } ?: return@mapNotNull null
            PendingRequest(
                id = id,
                cmd = r.optString("cmd"),
                cwd = r.optString("cwd"),
                requestedAt = r.dbl("requested_at") ?: 0.0,
                expiresAt = r.dbl("expires_at") ?: 0.0,
                needsPassword = r.optBoolean("needs_password", false),
            )
        }
    }

    /** [password] is sent only when non-null. The caller clears its own copy right after. */
    fun answer(id: String, approve: Boolean, password: String?): AnswerResult {
        val body = JSONObject().put("id", id).put("action", if (approve) "approve" else "deny")
        if (password != null) body.put("password", password)
        val o = c.post("/v1/answer", body)
        return AnswerResult(o.optBoolean("ok", false), o.optString("error").takeIf { it.isNotEmpty() })
    }

    fun arm(): ArmResult {
        val o = c.post("/v1/bypass", JSONObject().put("action", "arm"))
        val ca = o.dbl("confirm_after") ?: throw GatewayClient.GatewayException(o.optString("error", "arm failed"))
        val ae = o.dbl("arm_expires") ?: (ca + 60)
        return ArmResult(ca, ae)
    }

    fun confirm(): AnswerResult {
        val o = c.post("/v1/bypass", JSONObject().put("action", "confirm"))
        return AnswerResult(o.optBoolean("ok", false), o.optString("error").takeIf { it.isNotEmpty() })
    }

    fun off(): Boolean = c.post("/v1/bypass", JSONObject().put("action", "off")).optBoolean("ok", false)

    fun forget(): Boolean = c.post("/v1/forget").optBoolean("ok", false)

    /** Approval window in minutes: 0..1440, 0 = until turned off. */
    fun setWindow(minutes: Int): AnswerResult {
        val o = c.post("/v1/settings", JSONObject().put("cache_minutes", minutes))
        return AnswerResult(o.optBoolean("ok", false), o.optString("error").takeIf { it.isNotEmpty() })
    }

    fun log(limit: Int = 50): List<LogEntry> {
        val o = c.get("/v1/log?limit=$limit")
        val arr = o.optJSONArray("entries") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val e = arr.optJSONObject(i) ?: return@mapNotNull null
            LogEntry(
                time = e.dbl("time") ?: 0.0,
                cmd = e.optString("cmd"),
                how = e.optString("how"),
                exitCode = if (e.isNull("exit_code")) null else e.optInt("exit_code"),
            )
        }
    }
}
