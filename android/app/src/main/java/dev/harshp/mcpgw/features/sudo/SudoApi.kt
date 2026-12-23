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
    /** v0.4: per-chat approval length in hours (0 = off). null = older broker without per-chat approval. */
    val chatGrantHours: Int? = null,
    /** v0.4: live chat grants on this computer. null = older broker. */
    val chatGrantsActive: Int? = null,
)

data class PendingRequest(
    val id: String,
    val cmd: String,
    val cwd: String,
    val requestedAt: Double,
    val expiresAt: Double,
    val needsPassword: Boolean,
    val action: String = "run",
    /** v0.4: label of the chat that asked ("claude-ai #3f9a1c"); null = no tag or older broker. */
    val chat: String? = null,
    /** v0.4: hours a yes allows this chat for (0 = no grant would be made); null = older broker. */
    val grantHours: Int? = null,
) {
    /** "Reboot and log in once": ALWAYS answered by a person on the phone, never automatically. */
    val isReboot: Boolean get() = action == "reboot-once" || cmd.startsWith(REBOOT_CMD)

    /** Approving would also allow this chat for [grantHours] (so "Approve once" makes sense). */
    val grants: Boolean get() = !isReboot && (grantHours ?: 0) > 0

    companion object { const val REBOOT_CMD = "[reboot and log in once]" }
}

data class LogEntry(val time: Double, val cmd: String, val how: String, val exitCode: Int?, val chat: String? = null)

/** v0.4: one live per-chat grant from GET /v1/grants. */
data class ChatGrant(val id: String, val chat: String, val created: Double, val expires: Double)

/** v0.4: GET /v1/grants. */
data class Grants(val grants: List<ChatGrant>, val hours: Int)

data class AnswerResult(
    val ok: Boolean,
    val error: String?,
    val triesLeft: Int? = null,
    /** v0.4: set when an approve created a chat grant. */
    val chatGrant: ChatGrant? = null,
)

data class ArmResult(val confirmAfter: Double, val armExpires: Double)

private fun JSONObject.dbl(key: String): Double? = if (!has(key) || isNull(key)) null else optDouble(key).takeIf { !it.isNaN() }
private fun JSONObject.intOrNull(key: String): Int? = if (!has(key) || isNull(key)) null else (opt(key) as? Number)?.toInt()
private fun JSONObject.strOrNull(key: String): String? = if (!has(key) || isNull(key)) null else optString(key).takeIf { it.isNotEmpty() }

/**
 * Parsers for the broker's JSON, kept free of Android types so the unit tests can run them
 * (`app/src/test`). Every v0.4 field is optional: an older broker simply lacks it, and the screens
 * hide what is missing.
 */
object SudoJson {
    fun grant(o: JSONObject?): ChatGrant? {
        if (o == null) return null
        val id = o.strOrNull("id") ?: return null
        return ChatGrant(id, o.strOrNull("chat") ?: "a chat", o.dbl("created") ?: 0.0, o.dbl("expires") ?: 0.0)
    }

    fun result(o: JSONObject) = AnswerResult(
        o.optBoolean("ok", false),
        o.optString("error").takeIf { it.isNotEmpty() },
        o.intOrNull("tries_left"),
        grant(o.optJSONObject("chat_grant")),
    )

    fun info(o: JSONObject): SudoInfo {
        val b = o.optJSONObject("bypass") ?: JSONObject()
        val k = o.optJSONObject("cache") ?: JSONObject()
        val g = o.optJSONObject("chat_grants")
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
            chatGrantHours = g?.intOrNull("hours"),
            chatGrantsActive = g?.intOrNull("active"),
        )
    }

    fun pending(o: JSONObject): List<PendingRequest> {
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
                chat = r.strOrNull("chat"),
                grantHours = r.intOrNull("grant_hours"),
            )
        }
    }

    fun log(o: JSONObject): List<LogEntry> {
        val arr = o.optJSONArray("entries") ?: return emptyList()
        return (0 until arr.length()).mapNotNull { i ->
            val e = arr.optJSONObject(i) ?: return@mapNotNull null
            LogEntry(
                time = e.dbl("time") ?: 0.0,
                cmd = e.optString("cmd"),
                how = e.optString("how"),
                exitCode = e.intOrNull("exit_code"),
                chat = e.strOrNull("chat"),
            )
        }
    }

    /** null = the reply is not a grants list (older broker). */
    fun grants(o: JSONObject): Grants? {
        val arr = o.optJSONArray("grants") ?: return null
        val list = (0 until arr.length()).mapNotNull { grant(arr.optJSONObject(it)) }
        return Grants(list.sortedBy { it.expires }, o.intOrNull("hours") ?: 0)
    }

    /** POST /v1/answer body. `grant: false` is sent only for "Approve once"; never the default. */
    fun answerBody(id: String, approve: Boolean, password: String?, grant: Boolean?): JSONObject {
        val body = JSONObject().put("id", id).put("action", if (approve) "approve" else "deny")
        if (password != null) body.put("password", password)
        if (approve && grant == false) body.put("grant", false)
        return body
    }
}

/** Typed calls for the sudo broker API (/v1/...). All calls block: run them off the main thread. */
class SudoApi(private val c: GatewayClient) {

    fun info(): SudoInfo = SudoJson.info(c.get("/v1/info"))

    /** Long-poll: the broker holds the call up to [wait] s until a request shows up. */
    fun pending(wait: Int = 25): List<PendingRequest> =
        SudoJson.pending(c.get("/v1/pending?wait=$wait", readTimeoutMs = (wait + 15) * 1000))

    /**
     * [password] is sent only when non-null. The caller clears its own copy right after.
     * [grant] false = "Approve once" (no chat grant); null = the broker's default.
     */
    fun answer(id: String, approve: Boolean, password: String?, grant: Boolean? = null): AnswerResult =
        SudoJson.result(c.post("/v1/answer", SudoJson.answerBody(id, approve, password, grant)))

    fun arm(): ArmResult {
        val o = c.post("/v1/bypass", JSONObject().put("action", "arm"))
        val ca = (if (o.has("confirm_after") && !o.isNull("confirm_after")) o.optDouble("confirm_after") else Double.NaN)
            .takeIf { !it.isNaN() } ?: throw GatewayClient.GatewayException(o.optString("error", "arm failed"))
        val ae = (if (o.has("arm_expires") && !o.isNull("arm_expires")) o.optDouble("arm_expires") else Double.NaN)
            .takeIf { !it.isNaN() } ?: (ca + 60)
        return ArmResult(ca, ae)
    }

    /** v0.3.1: confirm needs the sudo password; the broker keeps it while bypass is on. */
    fun confirm(password: String): AnswerResult =
        SudoJson.result(c.post("/v1/bypass", JSONObject().put("action", "confirm").put("password", password)))

    fun off(): Boolean = c.post("/v1/bypass", JSONObject().put("action", "off")).optBoolean("ok", false)

    /** Checks a password (shares the pairing lockout: errors wrong_password + tries_left, locked). */
    fun check(password: String): AnswerResult = SudoJson.result(c.post("/v1/check", JSONObject().put("password", password)))

    /** After a broker restart with bypass on: hand the password back so bypass works again. */
    fun resupply(password: String): AnswerResult = SudoJson.result(c.post("/v1/resupply", JSONObject().put("password", password)))

    fun forget(): Boolean = c.post("/v1/forget").optBoolean("ok", false)

    /** Approval window in minutes: 0..1440, 0 = until turned off. */
    fun setWindow(minutes: Int): AnswerResult = SudoJson.result(c.post("/v1/settings", JSONObject().put("cache_minutes", minutes)))

    /** v0.4: per-chat approval length, 0..168 h; 0 = off (revokes every grant). */
    fun setChatGrantHours(hours: Int): AnswerResult =
        SudoJson.result(c.post("/v1/settings", JSONObject().put("chat_grant_hours", hours)))

    /** v0.4: live chat grants; null when the broker has no such endpoint (older broker). */
    fun grants(): Grants? = try {
        SudoJson.grants(c.get("/v1/grants"))
    } catch (e: GatewayClient.GatewayException) {
        if (e.http == 404 || e.http == 405) null else throw e
    }

    fun revokeGrant(id: String): AnswerResult = SudoJson.result(c.post("/v1/grants/revoke", JSONObject().put("id", id)))

    fun revokeAllGrants(): AnswerResult = SudoJson.result(c.post("/v1/grants/revoke", JSONObject().put("all", true)))

    fun log(limit: Int = 50): List<LogEntry> = SudoJson.log(c.get("/v1/log?limit=$limit"))
}
