package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import dev.harshp.mcpgw.core.PasswordVault

/**
 * 0.7.4: every screen that needs a laptop's sudo password fills the one saved on this phone after a fingerprint
 * (Harsh, 26 Dec 13:45 IST: "my fingerprint is the sudo password"). Typing stays possible, and is the only way when
 * nothing is saved.
 *
 * The password never leaves the Keystore unencrypted except right before it is sent, and the laptop still checks it
 * with sudo each time. A password the laptop's broker holds never answers a crash log-in (it has to come with the
 * phone's signed answer).
 */
enum class SavedKind {
    /** Nothing saved: the password is typed. */
    NONE,
    /** The fingerprint copy: unlocking it shows the fingerprint (or screen lock) prompt. */
    FINGERPRINT,
    /** The bypass copy (only while bypass is on): read with no prompt while the phone is unlocked. */
    NO_PROMPT,
}

/** The saved password of one laptop, behind an interface so tests can fake the Keystore and its prompt. */
interface PasswordStore {
    /** How this computer's password is saved (fingerprint, without, or not at all). */
    fun kind(): SavedKind
    /** Hand the saved password to [onPassword]; [onFail] gets "Cancelled" when the prompt was dismissed. */
    fun unlock(title: String, onPassword: (String) -> Unit, onFail: (String) -> Unit)
    /** The laptop said the saved password is wrong (changed there): drop the copy [unlock] used. */
    fun dropUsed()
}

/** [PasswordStore] on [PasswordVault]. */
class VaultStore(private val act: Activity, private val device: String) : PasswordStore {
    private var used: SavedKind = SavedKind.NONE

    override fun kind(): SavedKind = when {
        PasswordVault.hasBypass(act, device) && !PasswordVault.isRejected(act, device) -> SavedKind.NO_PROMPT
        PasswordVault.hasLocked(act, device) -> SavedKind.FINGERPRINT
        else -> SavedKind.NONE
    }

    override fun unlock(title: String, onPassword: (String) -> Unit, onFail: (String) -> Unit) {
        if (kind() == SavedKind.NO_PROMPT) {
            val r = PasswordVault.readBypass(act, device)
            if (r is PasswordVault.Read.Ok) { used = SavedKind.NO_PROMPT; return onPassword(r.password) }
        }
        if (!PasswordVault.hasLocked(act, device)) return onFail("No saved password")
        PasswordVault.unlock(act, device, title = title,
            onPassword = { used = SavedKind.FINGERPRINT; onPassword(it) }, onFail = onFail)
    }

    override fun dropUsed() {
        when (used) {
            SavedKind.NO_PROMPT -> PasswordVault.forgetBypass(act, device)   // as Approver.approveWithSaved does
            SavedKind.FINGERPRINT -> PasswordVault.forgetLocked(act, device)
            SavedKind.NONE -> {}
        }
        used = SavedKind.NONE
    }
}

/** The shared rules for using a saved password. */
object SavedPassword {
    const val CANCELLED = "Cancelled"

    /** What a screen with a saved password says will happen. It must match what the screen does. */
    fun line(kind: SavedKind, laptop: String): String = when (kind) {
        SavedKind.FINGERPRINT -> "Your saved password for $laptop is filled in after your fingerprint (or screen lock)."
        SavedKind.NO_PROMPT -> "Your saved password for $laptop is filled in from this phone (bypass is on, so it needs no prompt)."
        SavedKind.NONE -> "Type the password for $laptop."
    }

    /** The approval screen and Home card with a saved password: what Approve does. */
    fun approveLine(kind: SavedKind, laptop: String): String = when (kind) {
        SavedKind.NO_PROMPT -> "Your saved password is sent to $laptop with no prompt (bypass is on)."
        else -> "Your saved password is unlocked with your fingerprint (or screen lock) and sent to $laptop."
    }

    /** Home card, short. */
    fun cardLine(kind: SavedKind): String =
        if (kind == SavedKind.NO_PROMPT) "Uses your saved password (no prompt: bypass is on)." else "Uses your saved password (fingerprint)."

    /** The field's supporting line once it holds the saved password. */
    const val FILLED = "Filled from this phone"

    /** Shown when a saved password was refused by the laptop. */
    fun refused(laptop: String) = "$laptop did not take the saved password (changed there?). Type it again."

    /**
     * The password for one action: what was typed; else the saved one (after a fingerprint for the fingerprint
     * copy); else nothing ("Type the password first."). [onFail] gets null when the prompt was cancelled: nothing is
     * said and nothing is sent.
     */
    fun obtain(
        typed: String, store: PasswordStore, title: String,
        onPassword: (password: String, fromSaved: Boolean) -> Unit, onFail: (String?) -> Unit,
    ) {
        if (typed.isNotEmpty()) return onPassword(typed, false)
        if (store.kind() == SavedKind.NONE) return onFail("Type the password first.")
        store.unlock(title, onPassword = { onPassword(it, true) },
            onFail = { why -> onFail(if (why == CANCELLED) null else why) })
    }
}

/**
 * The crash log-in answer, without Android types (CrashAnswerTest runs it with fakes).
 * Order for a yes: the password first (typed, or the saved one after a fingerprint), then the fingerprint that signs
 * the answer with this phone's key, then one network call. A cancelled prompt at either step sends nothing.
 */
class CrashAnswer(
    private val store: PasswordStore,
    /** Sign [text] after a fingerprint ([CrashKey.sign]); onFail gets "Cancelled" when dismissed. */
    private val sign: (text: String, title: String, onSigned: (String) -> Unit, onFail: (String) -> Unit) -> Unit,
    /** POST /v1/crash-login/answer (off the main thread in the app). */
    private val send: (approve: Boolean, password: String?, signature: String, done: (AnswerResult) -> Unit) -> Unit,
) {
    /** What happened, for the screen. [sent] false = nothing went to the laptop. */
    data class Outcome(val sent: Boolean, val result: AnswerResult?, val fromSaved: Boolean, val message: String?)

    /** Sign and send a crash log-in approval, with the saved or a typed password. */
    fun approve(typed: String, laptop: String, text: String, onSending: () -> Unit, done: (Outcome) -> Unit) {
        SavedPassword.obtain(typed, store, "Fill the saved password for $laptop",
            onPassword = { pw, fromSaved ->
                sign(text, "Log $laptop back in", { sig ->
                    onSending()
                    send(true, pw, sig) { r ->
                        if (fromSaved && r.error == "wrong_password") {
                            store.dropUsed()
                            done(Outcome(true, r, true, SavedPassword.refused(laptop)))
                        } else done(Outcome(true, r, fromSaved, null))
                    }
                }, { why -> done(Outcome(false, null, fromSaved, if (why == SavedPassword.CANCELLED) null else why)) })
            },
            onFail = { why -> done(Outcome(false, null, false, why)) })
    }

    /** "Not now": signed, never with a password. */
    fun deny(laptop: String, text: String, onSending: () -> Unit, done: (Outcome) -> Unit) {
        sign(text, "Say no to $laptop", { sig ->
            onSending()
            send(false, null, sig) { r -> done(Outcome(true, r, false, null)) }
        }, { why -> done(Outcome(false, null, false, if (why == SavedPassword.CANCELLED) null else why)) })
    }
}

/**
 * "Set up this phone" for the crash log-in: the laptop checks the password once when it takes this phone's new public
 * key. The password is the typed one or the saved one (after a fingerprint). [register] makes the key and posts it.
 */
class CrashSetUp(
    private val store: PasswordStore,
    private val register: (password: String, done: (AnswerResult) -> Unit) -> Unit,
) {
    /** Send the password for a crash log-in that needs no signature. */
    fun run(typed: String, laptop: String, onSending: () -> Unit, done: (CrashAnswer.Outcome) -> Unit) {
        SavedPassword.obtain(typed, store, "Fill the saved password for $laptop",
            onPassword = { pw, fromSaved ->
                onSending()
                register(pw) { r ->
                    if (fromSaved && r.error == "wrong_password") {
                        store.dropUsed()
                        done(CrashAnswer.Outcome(true, r, true, SavedPassword.refused(laptop)))
                    } else done(CrashAnswer.Outcome(true, r, fromSaved, null))
                }
            },
            onFail = { why -> done(CrashAnswer.Outcome(false, null, false, why)) })
    }
}
