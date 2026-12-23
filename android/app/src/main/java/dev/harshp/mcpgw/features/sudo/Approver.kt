package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.os.Handler
import android.os.Looper
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.core.PasswordVault

/**
 * Answering a request, shared by the Approval screen and the Home cards.
 * The password (typed or unlocked from [PasswordVault]) is only passed through; never logged.
 */
object Approver {
    private val main = Handler(Looper.getMainLooper())

    /** Blocking network call wrapped in a thread; [done] runs on the main thread. */
    fun send(ctx: Context, device: String, id: String, approve: Boolean, password: String?, done: (AnswerResult) -> Unit) {
        val d = DeviceStore.get(ctx, device) ?: return done(AnswerResult(false, "This computer is no longer paired"))
        Thread {
            val r = try {
                SudoApi(d.client()).answer(id, approve, password)
            } catch (e: Exception) {
                AnswerResult(false, e.message ?: "network error")
            }
            if (r.ok) {
                ctx.getSystemService(NotificationManager::class.java).cancel(Notifications.requestNotifId(device, id))
                PendingStore.drop(device, id)
            }
            main.post { done(r) }
        }.start()
    }

    /**
     * Approve with the saved password: the bypass copy needs no prompt (phone already unlocked);
     * otherwise the fingerprint copy is unlocked with fingerprint / screen lock.
     */
    fun approveWithSaved(act: Activity, device: String, id: String, onStatus: (String) -> Unit, done: (AnswerResult) -> Unit) {
        val b = PasswordVault.readBypass(act, device)
        if (b is PasswordVault.Read.Ok) {
            onStatus("Approving...")
            send(act, device, id, true, b.password) { r ->
                if (r.error == "wrong_password") PasswordVault.forgetBypass(act, device)
                done(r)
            }
            return
        }
        if (!PasswordVault.hasLocked(act, device)) return done(AnswerResult(false, "No saved password"))
        PasswordVault.unlock(act, device,
            onPassword = { pw ->
                onStatus("Approving...")
                send(act, device, id, true, pw) { r ->
                    // The saved password no longer works (changed on the computer): drop it.
                    if (r.error == "wrong_password") PasswordVault.forgetLocked(act, device)
                    done(r)
                }
            },
            onFail = { why -> done(AnswerResult(false, if (why == "Cancelled") "cancelled" else why)) })
    }

    /**
     * Save a password that the broker just accepted. [bypassOn]: also keep the no-prompt bypass copy.
     * [remember]: keep (or create, with one fingerprint prompt) the fingerprint copy; off -> drop it.
     */
    fun savePassword(act: Activity, device: String, pw: String, remember: Boolean, bypassOn: Boolean, done: (String?) -> Unit) {
        PasswordVault.setWantsRemember(act, device, remember)
        PasswordVault.setRejected(act, device, false)
        val bypassSaved = if (bypassOn) PasswordVault.saveBypass(act, device, pw) else true
        if (!bypassOn) PasswordVault.forgetBypass(act, device)
        if (!remember) {
            PasswordVault.forgetLocked(act, device)
            return done(if (bypassSaved) null else "Keystore refused the bypass copy")
        }
        PasswordVault.save(act, device, pw) { ok, why ->
            done(when {
                !bypassSaved -> "Keystore refused the bypass copy"
                ok -> null
                why == "Cancelled" -> if (bypassOn) null else "Not saved (cancelled)"
                else -> "Not saved: $why"
            })
        }
    }

    fun errorText(e: String?, triesLeft: Int? = null): String = when (e) {
        null -> "unknown error"
        "wrong_password" -> "Wrong password." + (triesLeft?.let { " $it tries left before a 10 min lock." } ?: " Type it again.")
        "locked" -> "Too many wrong passwords: locked for a few minutes."
        "password_needed" -> "This one needs the password."
        "not_armed_or_too_early" -> "Too early, or the arm ran out. Start again."
        "expired", "not_found" -> "This request is gone (it expired or was answered elsewhere)."
        "cancelled" -> "Cancelled."
        else -> e
    }
}
