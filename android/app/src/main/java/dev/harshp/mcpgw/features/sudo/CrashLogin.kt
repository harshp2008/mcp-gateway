package dev.harshp.mcpgw.features.sudo

import org.json.JSONObject

/**
 * "Log back in after a crash" (sudo broker 0.1.4, docs/REBOOT.md): the pieces with no Android types, so
 * `app/src/test` can run them.
 *
 * The laptop's broker starts the request; the phone answers it with an ECDSA P-256 signature from its
 * Keystore key ([CrashKey]) over [signedText], plus the password for an approve (typed, or since 0.7.4 the one saved
 * on this phone, filled in after a fingerprint: [CrashAnswer]). The text must match
 * `gateway/crash_login.py signed_text` byte for byte (pinned by CrashLoginTest).
 */
object CrashLogin {
    const val TAG_V1 = "mcpgw-crash-login-v1"
    const val CMD = "[log back in after a crash]"

    /** The exact bytes the phone signs. [expiresAt] is sent as an integer (Python's int(): toward zero). */
    fun signedText(laptop: String, id: String, nonce: String, decision: String, expiresAt: Double): String =
        "$TAG_V1\n$laptop\n$id\n$nonce\n$decision\n${expiresAt.toLong()}"

    /** The laptop's name for a key: the first 16 hex digits of SHA-256 over its X.509 SubjectPublicKeyInfo. */
    fun keyId(spki: ByteArray): String =
        java.security.MessageDigest.getInstance("SHA-256").digest(spki).joinToString("") { "%02x".format(it) }.take(16)

    /** POST /v1/crash-login/answer body. The password goes only with an approve. */
    fun answerBody(id: String, approve: Boolean, password: String?, signatureB64: String, keyId: String): JSONObject {
        val b = JSONObject().put("id", id).put("decision", if (approve) "approve" else "deny")
            .put("signature", signatureB64).put("key_id", keyId)
        if (approve && password != null) b.put("password", password)
        return b
    }

    /** The body that registers this phone's crash log-in key. */
    fun keyBody(publicKeyB64: String, password: String): JSONObject =
        JSONObject().put("public_key", publicKeyB64).put("password", password)

    /** One line for what happened, shown on the screen and in the notification. */
    fun whatHappened(c: CrashInfo?, laptop: String): String = when (c?.kind) {
        "session" -> "The desktop on $laptop crashed and it is back at the login screen. " +
            "Programs that run in the background (tmux, the gateway) are still running."
        "boot" -> "$laptop restarted without shutting down properly (a crash, a freeze or a power cut) " +
            "and is waiting at the login screen."
        else -> "$laptop is waiting at the login screen."
    }

    /** What a yes does, by mode. */
    fun whatYesDoes(mode: String?, laptop: String): String =
        if (mode == "reboot") "Log back in restarts $laptop and logs you in once, with your keyring unlocked."
        else "Log back in restarts only the login screen and logs you in once, with your keyring unlocked. " +
            "Nothing that is still running is stopped."

    /** 0.7.4: the password field's supporting line. */
    fun fieldHint(saved: SavedKind, hasKey: Boolean): String =
        if (saved == SavedKind.NONE) "The laptop checks it with sudo" + (if (hasKey) " before it logs you in." else " once.")
        else "Typed for this time only; the saved password stays on this phone."

    /** 0.7.4: which prompts a yes shows, so the text matches what happens. */
    fun promptsForYes(saved: SavedKind, showsField: Boolean): String = when {
        showsField -> "Your fingerprint then signs the answer."
        saved == SavedKind.FINGERPRINT -> "Two fingerprint prompts: the first fills the saved password, the second signs the answer."
        else -> "Your fingerprint signs the answer."
    }

    /** 0.7.4: what "Set up this phone" does, and where its one password comes from. */
    fun setUpText(laptop: String, saved: SavedKind, showsField: Boolean): String =
        "This phone is not set up for $laptop yet. Setting up makes a key that only your fingerprint can use and " +
            "gives the laptop its public half. The laptop checks the password once: " + when {
                showsField -> "type it above."
                saved == SavedKind.FINGERPRINT -> "your saved one, filled in after your fingerprint."
                else -> "your saved one, filled in from this phone."
            }

    /** 0.7.4: the computer page's "Set up this phone" dialog. */
    fun setUpDialogText(laptop: String): String =
        "This phone makes a key that only your fingerprint can use, and $laptop keeps its public half. " +
            "$laptop checks the password once and does not keep it."

    /** The set-up button's text. */
    fun setUpButton(saved: SavedKind, showsField: Boolean): String =
        if (!showsField && saved == SavedKind.FINGERPRINT) "Set up with fingerprint" else "Set up"

    /** The computer page's card: on or off, the support level, and whether this phone can answer. */
    fun cardText(s: CrashStatus, phoneKeyId: String?): String {
        if (!s.supported) return "Not available on this laptop: ${s.reason.ifEmpty { "no supported login screen" }}."
        val on = if (s.on) "On." else "Off. Turn it on at the laptop: mcp-gateway-sudo features crash_login on."
        val phone = when {
            phoneKeyId == null -> "This phone is not set up to answer yet."
            phoneKeyId == s.keyId -> "This phone can answer (fingerprint)."
            else -> "This phone's key does not match the laptop's: set it up again."
        }
        val cam = if (s.on && s.camera) " Camera peek is on." else ""
        return "$on $phone$cam Support: ${s.levelText}."
    }

    /** The broker's error codes in words. */
    fun errorText(e: String?): String = when (e) {
        "feature_off" -> "Log back in after a crash is turned off on this laptop."
        "bad_signature" -> "The laptop did not accept this phone's signature. Set this phone up again on the computer's page."
        "no_key" -> "This phone is not set up for this laptop yet. Set it up on the computer's page."
        "already_answered" -> "This request was already answered."
        "already_logged_in" -> "Someone is already logged in, so nothing was done."
        "helper_not_installed" -> "The laptop's log-in helper is not installed (sudo scripts/linux/reboot-once/install.sh)."
        "crash_login_unavailable" -> "This laptop's gateway helper is too old for this."
        "bad_key" -> "The laptop refused this phone's key."
        "needs_signed_answer" -> "This request needs the crash log-in screen."
        else -> Approver.errorText(e)
    }

    /** The crash behind a request, or null. */
    fun parseCrash(o: JSONObject?): CrashInfo? {
        if (o == null) return null
        val kind = o.optString("kind").takeIf { it.isNotEmpty() } ?: return null
        return CrashInfo(kind, o.optDouble("at").takeIf { !it.isNaN() }, o.optString("text"))
    }

    /** Parse GET /v1/crash-login. */
    fun status(o: JSONObject): CrashStatus {
        val b = o.optJSONObject("backend") ?: JSONObject()
        return CrashStatus(
            on = o.optBoolean("on", false),
            camera = o.optBoolean("camera", false),
            mode = o.optString("mode").ifEmpty { "relogin" },
            keyId = if (o.isNull("key_id")) null else o.optString("key_id").takeIf { it.isNotEmpty() },
            laptop = o.optString("laptop"),
            supported = b.optBoolean("supported", false),
            levelText = b.optString("level_text").ifEmpty { b.optString("level") },
            reason = b.optString("reason"),
        )
    }
}

/** What happened on the computer and when. */
data class CrashInfo(val kind: String, val at: Double?, val text: String)

/** GET /v1/crash-login. */
data class CrashStatus(
    val on: Boolean,
    val camera: Boolean,
    val mode: String,
    /** This phone's key on the laptop; null = not set up. */
    val keyId: String?,
    val laptop: String,
    val supported: Boolean,
    val levelText: String,
    val reason: String,
)
