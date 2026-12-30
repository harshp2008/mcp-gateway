package dev.harshp.mcpgw.features.sudo

import dev.harshp.mcpgw.core.GatewayClient
import org.json.JSONObject

/** Everything GET /v1/info says about a computer, with defaults for older brokers. */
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
    /** Broker 0.1.5: any length in minutes, "until a time", undo/redo. false = older broker: no Custom…, no Undo. */
    val customLengths: Boolean = false,
    val undoOk: Boolean = false,
    /** Broker 0.1.5: the trust length in minutes (0 = off); null = older broker (use [chatGrantHours]). */
    val chatGrantMinutes: Int? = null,
    /** Broker 0.1.5: the bypass length setting in minutes; null = older broker or No limit. */
    val bypassMinutes: Int? = null,
    /** Broker 0.1.5, while on: when it was turned on, whether "until a time", and what ran without asking since. */
    val bypassSince: Double? = null,
    val bypassByEnd: Boolean = false,
    val bypassRan: Int = 0,
    val bypassRecent: List<String> = emptyList(),
    /** Broker 0.1.5: the bypass period that ended last (for "Bypass ended at 15:40 · 40 ran"). */
    val bypassLast: BypassPeriod? = null,
    /** Broker 0.1.4: "log back in after a crash" is on at the laptop (features.crash_login). */
    val crashLoginOn: Boolean = false,
    /** Broker 0.1.6: "Log back in without asking"; null = an older broker (the row is hidden). */
    val crashBypass: CrashBypass? = null,
) {
    /** The trust length in minutes, from whichever field the broker has (0 = off, null = no per-chat approval). */
    val trustMinutes: Int? get() = chatGrantMinutes ?: chatGrantHours?.let { it * 60 }
}

/**
 * Broker 0.1.6, "Log back in without asking" (docs/plans/safe-login.md 3.8): while [on], a crash log-in an AI agent asks
 * for through the gateway goes through without a tap. [minutes] is the length setting; null = No limit.
 */
data class CrashBypass(val on: Boolean, val since: Double?, val until: Double?, val minutes: Int?)

/** Broker 0.1.5: a bypass period that ended. */
data class BypassPeriod(val ended: Double, val ran: Int, val recent: List<String>)

/** Broker 0.1.5: how to undo what was just done (docs/SUDO.md "Undo and redo"). */
data class UndoInfo(val token: String, val expires: Double, val steps: List<UndoStep>, val cannotUndo: String? = null)

/** One step of an action: "auto" = the broker's own follow-up, "you" = what the user did. */
data class UndoStep(val step: Int, val by: String, val text: String)

/** The answer to POST /v1/undo or /v1/redo. */
data class UndoReply(val ok: Boolean, val error: String?, val text: String?, val nextUndo: Int?, val nextRedo: Int?)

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

    /** Is this history entry the time limit turning bypass off? */
    fun isTimeout(e: LogEntry): Boolean = e.how == "timer" && e.cmd == TIMEOUT_CMD
}

/** A command (or restart, or crash log-in) waiting for this phone's answer. */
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
    /** Broker 0.1.5: the same in minutes (exact); null = older broker. */
    val grantMinutes: Int? = null,
    /** Broker 0.1.4, "log back in after a crash" only: what to sign and what happened. */
    val nonce: String? = null,
    /** Broker 0.1.6: who asked for this crash log-in ("claude-code #c12c3e"); null = the laptop's own crash watch. */
    val askedBy: String? = null,
    /** Broker 0.1.6: set while an agent's ask waits for this phone to fill the password ("Log back in without asking"). */
    val fillNonce: String? = null,
    /** Broker 0.1.6: when "Log back in without asking" ends (epoch s), while it is on; null = off or no limit. */
    val bypassUntil: Double? = null,
    val laptop: String? = null,
    val crash: CrashInfo? = null,
    val camera: Boolean = false,
    val mode: String? = null,
    /** Broker with claude_permissions: a Claude Code permission prompt (action "claude-permission"); null otherwise. */
    val permission: ClaudePermission? = null,
) {
    /** A Claude Code permission prompt: Allow or Deny only, on its own screen; no password, no trust, no bypass. */
    val isClaude: Boolean get() = action == ClaudePermission.ACTION

    /** "Log back in after a crash": only a signed answer from the crash screen counts, never bypass or a tap. */
    val isCrash: Boolean get() = action == "crash-login"

    /** "Reboot and log in once": the app never answers it by itself (with bypass on, the broker runs it). */
    val isReboot: Boolean get() = action == "reboot-once" || cmd.startsWith(REBOOT_CMD)

    /** Approving would also allow this chat for [grantHours] (so "Approve once" makes sense). */
    val grants: Boolean get() = !isReboot && !isCrash && !isClaude && (trustMinutes ?: 0) > 0

    /** The trust a yes makes, in minutes (0 = none). */
    val trustMinutes: Int? get() = grantMinutes ?: grantHours?.let { it * 60 }

    companion object { const val REBOOT_CMD = "[reboot and log in once]" }
}

/** One labelled part of a Claude Code permission prompt ("Command", "File", ...), shown in full. */
data class PermissionField(val label: String, val text: String)

/**
 * What a Claude Code permission prompt asks (docs/PERMISSIONS.md): the tool, every field of its input, and which session
 * asks. The broker has already made hidden or direction-changing characters visible.
 */
data class ClaudePermission(
    val tool: String,
    val fields: List<PermissionField>,
    val summary: String,
    val sessionId: String? = null,
    val sessionName: String? = null,
    val agent: String? = null,
    val mode: String? = null,
) {
    /** For an Intent extra (the approval screen gets the request this way). */
    fun toJson(): JSONObject = JSONObject().put("tool", tool).put("summary", summary)
        .put("fields", org.json.JSONArray().also { a -> fields.forEach { a.put(JSONObject().put("label", it.label).put("text", it.text)) } })
        .put("session_id", sessionId).put("session_name", sessionName).put("agent", agent).put("mode", mode)

    companion object {
        const val ACTION = "claude-permission"

        /** The broker's "permission" object, or null when it is missing or has no tool. */
        fun parse(o: JSONObject?): ClaudePermission? {
            if (o == null) return null
            val tool = o.strOrNull("tool") ?: return null
            val arr = o.optJSONArray("fields")
            val fields = (0 until (arr?.length() ?: 0)).mapNotNull { i ->
                val f = arr!!.optJSONObject(i) ?: return@mapNotNull null
                PermissionField(f.optString("label"), f.optString("text"))
            }
            return ClaudePermission(tool, fields, o.strOrNull("summary") ?: tool, o.strOrNull("session_id"),
                o.strOrNull("session_name"), o.strOrNull("agent"), o.strOrNull("mode"))
        }
    }
}

/** One line of the computer's history. */
data class LogEntry(val time: Double, val cmd: String, val how: String, val exitCode: Int?, val chat: String? = null)

/** v0.4: one live per-chat grant from GET /v1/grants. [paused]: put back by an Undo while trust is off (0.1.5). */
data class ChatGrant(val id: String, val chat: String, val created: Double, val expires: Double, val paused: Boolean = false)

/** v0.4: GET /v1/grants. */
data class Grants(val grants: List<ChatGrant>, val hours: Int)

/** The broker's reply to an approve, deny or settings change. */
data class AnswerResult(
    val ok: Boolean,
    val error: String?,
    val triesLeft: Int? = null,
    /** v0.4: set when an approve created a chat grant. */
    val chatGrant: ChatGrant? = null,
    /** Broker 0.1.5: how to undo it (null = nothing to undo, or an older broker). */
    val undo: UndoInfo? = null,
)

/** When an armed bypass may be confirmed, and when the arming lapses. */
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
    /** One chat grant from JSON, or null. */
    fun grant(o: JSONObject?): ChatGrant? {
        if (o == null) return null
        val id = o.strOrNull("id") ?: return null
        return ChatGrant(id, o.strOrNull("chat") ?: "a chat", o.dbl("created") ?: 0.0, o.dbl("expires") ?: 0.0,
            o.optBoolean("paused", false))
    }

    private fun strings(o: JSONObject?, key: String): List<String> {
        val a = o?.optJSONArray(key) ?: return emptyList()
        return (0 until a.length()).map { a.optString(it) }
    }

    /** The undo offered with a settings change, or null. */
    fun undo(o: JSONObject?): UndoInfo? {
        if (o == null) return null
        val token = o.strOrNull("token") ?: return null
        val arr = o.optJSONArray("steps") ?: return null
        val steps = (0 until arr.length()).mapNotNull { i ->
            val s = arr.optJSONObject(i) ?: return@mapNotNull null
            UndoStep(s.optInt("step", i + 1), s.optString("by", "you"), s.optString("text"))
        }
        if (steps.isEmpty()) return null
        return UndoInfo(token, o.dbl("expires") ?: 0.0, steps, o.strOrNull("cannot_undo"))
    }

    /** The reply to an undo or redo. */
    fun undoReply(o: JSONObject) = UndoReply(
        o.optBoolean("ok", false), o.strOrNull("error"), o.strOrNull("text"), o.intOrNull("next_undo"), o.intOrNull("next_redo"),
    )

    /** The reply to an answer or settings change. */
    fun result(o: JSONObject) = AnswerResult(
        o.optBoolean("ok", false),
        o.optString("error").takeIf { it.isNotEmpty() },
        o.intOrNull("tries_left"),
        grant(o.optJSONObject("chat_grant")),
        undo(o.optJSONObject("undo")),
    )

    /** Parse /v1/info, filling what older brokers do not send. */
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
            customLengths = o.optBoolean("custom_lengths", false),
            undoOk = o.optBoolean("undo", false),
            chatGrantMinutes = g?.intOrNull("minutes"),
            bypassMinutes = (o.opt("bypass_minutes") as? Number)?.toInt(),
            bypassSince = if (on) b.dbl("since") else null,
            bypassByEnd = on && b.optBoolean("by_end", false),
            bypassRan = if (on) b.optInt("ran", 0) else 0,
            bypassRecent = if (on) strings(b, "recent") else emptyList(),
            bypassLast = b.optJSONObject("last")?.let { BypassPeriod(it.dbl("ended") ?: 0.0, it.optInt("ran", 0), strings(it, "recent")) },
            crashLoginOn = o.optJSONObject("features")?.optBoolean("crash_login", false) == true,
            crashBypass = o.optJSONObject("crash_login")?.optJSONObject("bypass")?.let { crashBypass(it) },
        )
    }

    /** Broker 0.1.6: `crash_login.bypass` of /v1/info (and /v1/crash-login). */
    fun crashBypass(o: JSONObject): CrashBypass {
        val on = o.optBoolean("on", false)
        return CrashBypass(
            on = on, since = if (on) o.dbl("since") else null, until = if (on) o.dbl("until") else null,
            minutes = (o.opt("minutes") as? Number)?.toInt(),
        )
    }

    /** POST /v1/crash-login/bypass "on": [minutes] null = No limit; the password goes only when the step needs it. */
    fun crashBypassOnBody(minutes: Int?, password: String?): JSONObject =
        JSONObject().put("action", "on").put("minutes", minutes ?: BypassLimit.NO_LIMIT)
            .also { if (password != null) it.put("password", password) }

    /** The body that fills a crash log-in with the saved password while the timer runs. */
    fun crashFillBody(id: String, fillNonce: String, password: String): JSONObject =
        JSONObject().put("id", id).put("fill_nonce", fillNonce).put("password", password)

    /** The waiting requests. */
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
                grantMinutes = r.intOrNull("grant_minutes"),
                nonce = r.strOrNull("nonce"),
                laptop = r.strOrNull("laptop"),
                crash = CrashLogin.parseCrash(r.optJSONObject("crash")),
                camera = r.optBoolean("camera", false),
                mode = r.strOrNull("mode"),
                askedBy = r.strOrNull("asked_by"),
                fillNonce = r.strOrNull("fill_nonce"),
                bypassUntil = r.dbl("bypass_until"),
                permission = ClaudePermission.parse(r.optJSONObject("permission")),
            )
        }
    }

    /** The history entries. */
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

    /** Broker 0.1.5: POST /v1/settings body for the bypass length in minutes; null = No limit. */
    fun bypassMinutesBody(minutes: Int?): JSONObject = JSONObject().put("bypass_minutes", minutes ?: BypassLimit.NO_LIMIT)

    /** POST /v1/bypass confirm; [end] (broker 0.1.5) = "until a time", epoch s. */
    fun confirmBody(password: String, end: Double?): JSONObject =
        JSONObject().put("action", "confirm").put("password", password).also { if (end != null) it.put("bypass_end", end) }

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

    /** GET /v1/info. */
    fun info(): SudoInfo = SudoJson.info(c.get("/v1/info"))

    /** Long-poll: the broker holds the call up to [wait] s until a request shows up. */
    fun pending(wait: Int = 25): List<PendingRequest> =
        // kinds: this app shows Claude Code permission prompts; a broker hides them from apps that don't say so
        SudoJson.pending(c.get("/v1/pending?wait=$wait&kinds=${ClaudePermission.ACTION}", readTimeoutMs = (wait + 15) * 1000))

    /**
     * [password] is sent only when non-null. The caller clears its own copy right after.
     * [grant] false = "Approve once" (no chat grant); null = the broker's default.
     */
    fun answer(id: String, approve: Boolean, password: String?, grant: Boolean? = null): AnswerResult =
        SudoJson.result(c.post("/v1/answer", SudoJson.answerBody(id, approve, password, grant)))

    /** First step of turning bypass on. */
    fun arm(): ArmResult {
        val o = c.post("/v1/bypass", JSONObject().put("action", "arm"))
        val ca = (if (o.has("confirm_after") && !o.isNull("confirm_after")) o.optDouble("confirm_after") else Double.NaN)
            .takeIf { !it.isNaN() } ?: throw GatewayClient.GatewayException(o.optString("error", "arm failed"))
        val ae = (if (o.has("arm_expires") && !o.isNull("arm_expires")) o.optDouble("arm_expires") else Double.NaN)
            .takeIf { !it.isNaN() } ?: (ca + 60)
        return ArmResult(ca, ae)
    }

    /** v0.3.1: confirm needs the sudo password; the broker keeps it while bypass is on. */
    fun confirm(password: String, end: Double? = null): AnswerResult =
        SudoJson.result(c.post("/v1/bypass", SudoJson.confirmBody(password, end)))

    /** Turn bypass off. */
    fun off(): Boolean = offResult().ok

    /** Turn bypass off; broker 0.1.5 answers with how to undo it. */
    fun offResult(): AnswerResult = SudoJson.result(c.post("/v1/bypass", JSONObject().put("action", "off")))

    /** Broker 0.1.5: undo or redo one step of an action this phone made. */
    fun undo(token: String, step: Int, redo: Boolean = false): UndoReply =
        SudoJson.undoReply(c.post(if (redo) "/v1/redo" else "/v1/undo", JSONObject().put("token", token).put("step", step)))

    /** Checks a password (shares the pairing lockout: errors wrong_password + tries_left, locked). */
    fun check(password: String): AnswerResult = SudoJson.result(c.post("/v1/check", JSONObject().put("password", password)))

    /** After a broker restart with bypass on: hand the password back so bypass works again. */
    fun resupply(password: String): AnswerResult = SudoJson.result(c.post("/v1/resupply", JSONObject().put("password", password)))

    /** Make the computer forget the remembered password. */
    fun forget(): Boolean = c.post("/v1/forget").optBoolean("ok", false)

    /** "Remember my password for", in minutes: 0..1440, 0 = until restart (`cache_minutes`). */
    fun setWindow(minutes: Int): AnswerResult = SudoJson.result(c.post("/v1/settings", JSONObject().put("cache_minutes", minutes)))

    /** v0.4: per-chat approval length, 0..168 h; 0 = off (revokes every grant). */
    fun setChatGrantHours(hours: Int): AnswerResult =
        SudoJson.result(c.post("/v1/settings", JSONObject().put("chat_grant_hours", hours)))

    /** v0.4.1: how long bypass stays on before it turns itself off, 0.5..24 h (broker 0.1.1+); null = No limit (0.1.2+). */
    fun setBypassHours(hours: Double?): AnswerResult =
        SudoJson.result(c.post("/v1/settings", SudoJson.bypassHoursBody(hours)))

    /** Broker 0.1.5: any bypass length, 5..10080 min; null = No limit. */
    fun setBypassMinutes(minutes: Int?): AnswerResult =
        SudoJson.result(c.post("/v1/settings", SudoJson.bypassMinutesBody(minutes)))

    /** Broker 0.1.5: any trust length, 0..10080 min (0 = off; answers with how to undo it). */
    fun setChatGrantMinutes(minutes: Int): AnswerResult =
        SudoJson.result(c.post("/v1/settings", JSONObject().put("chat_grant_minutes", minutes)))

    /** v0.4: live chat grants; null when the broker has no such endpoint (older broker). */
    fun grants(): Grants? = try {
        SudoJson.grants(c.get("/v1/grants"))
    } catch (e: GatewayClient.GatewayException) {
        if (e.http == 404 || e.http == 405) null else throw e
    }

    /** End one chat's grant. */
    fun revokeGrant(id: String): AnswerResult = SudoJson.result(c.post("/v1/grants/revoke", JSONObject().put("id", id)))

    /** End every chat grant. */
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

    /** Answer a crash log-in request, signed with this phone's key. */
    fun crashAnswer(id: String, approve: Boolean, password: String?, signatureB64: String, keyId: String): AnswerResult =
        SudoJson.result(c.post("/v1/crash-login/answer", CrashLogin.answerBody(id, approve, password, signatureB64, keyId),
            readTimeoutMs = 200_000))

    /** Broker 0.1.6: "Log back in without asking" on for [minutes] (null = No limit); more time needs [password]. */
    fun crashBypassOn(minutes: Int?, password: String?): AnswerResult =
        SudoJson.result(c.post("/v1/crash-login/bypass", SudoJson.crashBypassOnBody(minutes, password)))

    /** Turn "log back in without asking" off. */
    fun crashBypassOff(): AnswerResult = SudoJson.result(c.post("/v1/crash-login/bypass", JSONObject().put("action", "off")))

    /** Broker 0.1.6: the saved password for an agent's ask, with no fingerprint, while that timer runs. */
    fun crashFill(id: String, fillNonce: String, password: String): AnswerResult =
        SudoJson.result(c.post("/v1/crash-login/fill", SudoJson.crashFillBody(id, fillNonce, password), readTimeoutMs = 200_000))

    /** One camera picture (JPEG bytes) while a crash request waits, or the broker's error. Nothing is saved. */
    fun crashCamera(id: String): Pair<ByteArray?, String?> {
        val o = c.get("/v1/crash-login/camera?id=" + java.net.URLEncoder.encode(id, "UTF-8"), readTimeoutMs = 20_000)
        if (!o.optBoolean("ok", false)) return null to (o.optString("error").ifEmpty { "camera_failed" })
        return try { java.util.Base64.getDecoder().decode(o.optString("jpeg")) to null } catch (e: IllegalArgumentException) { null to "camera_failed" }
    }

    /** GET /v1/log. */
    fun log(limit: Int = 50): List<LogEntry> = SudoJson.log(c.get("/v1/log?limit=$limit"))
}
