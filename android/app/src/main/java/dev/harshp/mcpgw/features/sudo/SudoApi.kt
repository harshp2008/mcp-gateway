package dev.harshp.mcpgw.features.sudo

import dev.harshp.mcpgw.core.GatewayClient
import org.json.JSONObject

data class SudoInfo(
    val device: String,
    val version: String,
    val bypassOn: Boolean,
    /** v0.3.1: bypass is on AND the broker holds a working password. Off after a broker restart. */
    val bypassReady: Boolean,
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
    val action: String = "run",
) {
    /** "Reboot and log in once": ALWAYS answered by a person on the phone, never automatically. */
    val isReboot: Boolean get() = action == "reboot-once" || cmd.startsWith(REBOOT_CMD)

    companion object { const val REBOOT_CMD = "[reboot and log in once]" }
}

data class LogEntry(val time: Double, val cmd: String, val how: String, val exitCode: Int?)

data class AnswerResult(val ok: Boolean, val error: String?, val triesLeft: Int? = null)

data class ArmResult(val confirmAfter: Double, val armExpires: Double)

private fun JSONObject.dbl(key: String): Double? = if (isNull(key)) null else optDouble(key).takeIf { !it.isNaN() }

private fun JSONObject.result() = AnswerResult(
    optBoolean("ok", false),
    optString("error").takeIf { it.isNotEmpty() },
    if (has("tries_left") && !isNull("tries_left")) optInt("tries_left") else null,
)

/** Typed calls for the sudo broker API (/v1/...). All calls block: run them off the main thread. */
class SudoApi(private val c: GatewayClient) {

    fun info(): SudoInfo {
        val o = c.get("/v1/info")
        val b = o.optJSONObject("bypass") ?: JSONObject()
        val k = o.optJSONObject("cache") ?: JSONObject()
        val on = b.optBoolean("on", false)
        return SudoInfo(
            device = o.optString("device"),
            version = o.optString("version"),
            bypassOn = on,
            // An older broker without "ready": treat bypass as ready (it never needed a password).
            bypassReady = if (b.has("ready")) b.optBoolean("ready", false) else on,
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
                action = r.optString("action").takeIf { it.isNotEmpty() } ?: "run",
            )
        }
    }

    /** [password] is sent only when non-null. The caller clears its own copy right after. */
    fun answer(id: String, approve: Boolean, password: String?): AnswerResult {
        val body = JSONObject().put("id", id).put("action", if (approve) "approve" else "deny")
        if (password != null) body.put("password", password)
        return c.post("/v1/answer", body).result()
    }

    fun arm(): ArmResult {
        val o = c.post("/v1/bypass", JSONObject().put("action", "arm"))
        val ca = o.dbl("confirm_after") ?: throw GatewayClient.GatewayException(o.optString("error", "arm failed"))
        val ae = o.dbl("arm_expires") ?: (ca + 60)
        return ArmResult(ca, ae)
    }

    /** v0.3.1: confirm needs the sudo password; the broker keeps it while bypass is on. */
    fun confirm(password: String): AnswerResult =
        c.post("/v1/bypass", JSONObject().put("action", "confirm").put("password", password)).result()

    fun off(): Boolean = c.post("/v1/bypass", JSONObject().put("action", "off")).optBoolean("ok", false)

    /** Checks a password (shares the pairing lockout: errors wrong_password + tries_left, locked). */
    fun check(password: String): AnswerResult = c.post("/v1/check", JSONObject().put("password", password)).result()

    /** After a broker restart with bypass on: hand the password back so bypass works again. */
    fun resupply(password: String): AnswerResult = c.post("/v1/resupply", JSONObject().put("password", password)).result()

    fun forget(): Boolean = c.post("/v1/forget").optBoolean("ok", false)

    /** Approval window in minutes: 0..1440, 0 = until turned off. */
    fun setWindow(minutes: Int): AnswerResult = c.post("/v1/settings", JSONObject().put("cache_minutes", minutes)).result()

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
