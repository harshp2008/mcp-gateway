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
    /** v0.4.1: when bypass turns itself off (epoch s). null = bypass off, or an older broker without the time limit. */
    val bypassUntil: Double? = null,
    /** v0.4.1: bypass length setting in hours (0.5..24). null = older broker without the time limit, or [bypassNoLimit]. */
    val bypassHours: Double? = null,
    /** 0.6.0: the broker accepts "No limit" (broker 0.1.2+). false = older broker: the choice is hidden. */
    val bypassNoLimitOk: Boolean = false,
    /** 0.6.0: the length setting is "No limit". */
    val bypassNoLimit: Boolean = false,
)

/** v0.4.1: bypass time limit (broker 0.1.1, docs/SUDO.md). Pure, so the unit tests can use it. */
object BypassLimit {
    /** 0.6.0: how "No limit" is written in `bypass_hours` (the choice itself is `null` in the app). */
    const val NO_LIMIT = "none"

    /** Shown in the turn-on pop-up when "No limit" is chosen. */
    fun noLimitWarning(computer: String): String =
        "Anything running as you on $computer gets sudo with no tap until you turn bypass off."

    /**
     * The bypass line on the computer screen and the home list: time left and end time while on, "no limit" when
     * there is none. An older broker says neither. [duration] and [clock] format seconds left and an epoch time.
     */
    fun status(info: SudoInfo?, now: Double, duration: (Int) -> String, clock: (Double) -> String): String {
        if (info?.bypassOn != true) return "Off"
        val until = info.bypassUntil
        val time = when {
            until != null -> "${duration(kotlin.math.ceil(until - now).toInt().coerceAtLeast(0))} left, until ${clock(until)}"
            info.bypassNoLimitOk -> "no limit"
            else -> null
        }
        return when {
            !info.bypassReady -> "Bypass on" + (time?.let { " ($it)" } ?: "") + ", needs the password again"
            time != null -> "Bypass on, $time"
            else -> "Bypass on: sudo runs without asking"
        }
    }

    /** The /v1/log entry the broker writes when the time limit turned bypass off. */
    const val TIMEOUT_CMD = "[bypass turned off: time limit]"

    /** 0.5 -> "30 min", 1 -> "1 h", 24 -> "24 h", 1.5 -> "1 h 30 min", null -> "No limit". */
    fun label(hours: Double?): String {
        if (hours == null) return "No limit"
        val min = Math.round(hours * 60).toInt()
        return when {
            min < 60 -> "$min min"
            min % 60 == 0 -> "${min / 60} h"
            else -> "${min / 60} h ${min % 60} min"
        }
    }

    fun isTimeout(e: LogEntry): Boolean = e.how == "timer" && e.cmd == TIMEOUT_CMD
}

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
    /** Broker 0.1.4, "log back in after a crash" only: what to sign and what happened. */
    val nonce: String? = null,
    val laptop: String? = null,
    val crash: CrashInfo? = null,
    val camera: Boolean = false,
    val mode: String? = null,
) {
    /** "Log back in after a crash": only a signed answer from the crash screen counts, never bypass or a tap. */
    val isCrash: Boolean get() = action == "crash-login"

    /** "Reboot and log in once": the app never answers it by itself (with bypass on, the broker runs it). */
    val isReboot: Boolean get() = action == "reboot-once" || cmd.startsWith(REBOOT_CMD)

    /** Approving would also allow this chat for [grantHours] (so "Approve once" makes sense). */
    val grants: Boolean get() = !isReboot && !isCrash && (grantHours ?: 0) > 0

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
            // Only while on: an off bypass has no end (the broker sends null then).
            bypassUntil = if (on) b.dbl("until") else null,
            bypassHours = (o.opt("bypass_hours") as? Number)?.toDouble(),
            bypassNoLimitOk = o.optBoolean("bypass_no_limit", false),
            bypassNoLimit = o.opt("bypass_hours") == BypassLimit.NO_LIMIT,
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
                nonce = r.strOrNull("nonce"),
                laptop = r.strOrNull("laptop"),
                crash = CrashLogin.parseCrash(r.optJSONObject("crash")),
                camera = r.optBoolean("camera", false),
                mode = r.strOrNull("mode"),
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

    /** POST /v1/settings body for the bypass length; null = No limit. */
    fun bypassHoursBody(hours: Double?): JSONObject = JSONObject().put("bypass_hours", hours ?: BypassLimit.NO_LIMIT)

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

    /** "Remember my password for", in minutes: 0..1440, 0 = until restart (`cache_minutes`). */
    fun setWindow(minutes: Int): AnswerResult = SudoJson.result(c.post("/v1/settings", JSONObject().put("cache_minutes", minutes)))

    /** v0.4: per-chat approval length, 0..168 h; 0 = off (revokes every grant). */
    fun setChatGrantHours(hours: Int): AnswerResult =
        SudoJson.result(c.post("/v1/settings", JSONObject().put("chat_grant_hours", hours)))

    /** v0.4.1: how long bypass stays on before it turns itself off, 0.5..24 h (broker 0.1.1+); null = No limit (0.1.2+). */
    fun setBypassHours(hours: Double?): AnswerResult =
        SudoJson.result(c.post("/v1/settings", SudoJson.bypassHoursBody(hours)))

    /** v0.4: live chat grants; null when the broker has no such endpoint (older broker). */
    fun grants(): Grants? = try {
        SudoJson.grants(c.get("/v1/grants"))
    } catch (e: GatewayClient.GatewayException) {
        if (e.http == 404 || e.http == 405) null else throw e
    }

    fun revokeGrant(id: String): AnswerResult = SudoJson.result(c.post("/v1/grants/revoke", JSONObject().put("id", id)))

    fun revokeAllGrants(): AnswerResult = SudoJson.result(c.post("/v1/grants/revoke", JSONObject().put("all", true)))

    /** Broker 0.1.4: GET /v1/crash-login; null = an older broker (no such endpoint). */
    fun crashStatus(): CrashStatus? = try {
        c.get("/v1/crash-login").let { if (it.has("error")) null else CrashLogin.status(it) }
    } catch (e: GatewayClient.GatewayException) {
        if (e.http == 404) null else throw e
    }

    /** Register (or rotate) this phone's public key; needs the token and the typed password. */
    fun crashRegister(publicKeyB64: String, password: String): AnswerResult =
        SudoJson.result(c.post("/v1/crash-login/key", CrashLogin.keyBody(publicKeyB64, password)))

    fun crashAnswer(id: String, approve: Boolean, password: String?, signatureB64: String, keyId: String): AnswerResult =
        SudoJson.result(c.post("/v1/crash-login/answer", CrashLogin.answerBody(id, approve, password, signatureB64, keyId),
            readTimeoutMs = 200_000))

    /** One camera picture (JPEG bytes) while a crash request waits, or the broker's error. Nothing is saved. */
    fun crashCamera(id: String): Pair<ByteArray?, String?> {
        val o = c.get("/v1/crash-login/camera?id=" + java.net.URLEncoder.encode(id, "UTF-8"), readTimeoutMs = 20_000)
        if (!o.optBoolean("ok", false)) return null to (o.optString("error").ifEmpty { "camera_failed" })
        return try { java.util.Base64.getDecoder().decode(o.optString("jpeg")) to null } catch (e: IllegalArgumentException) { null to "camera_failed" }
    }

    fun log(limit: Int = 50): List<LogEntry> = SudoJson.log(c.get("/v1/log?limit=$limit"))
}
