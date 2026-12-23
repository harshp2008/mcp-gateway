package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.app.NotificationManager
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
    fun send(act: Activity, device: String, id: String, approve: Boolean, password: String?, done: (AnswerResult) -> Unit) {
        val d = DeviceStore.get(act, device) ?: return done(AnswerResult(false, "This computer is no longer paired"))
        Thread {
            val r = try {
                SudoApi(d.client()).answer(id, approve, password)
            } catch (e: Exception) {
                AnswerResult(false, e.message ?: "network error")
            }
            if (r.ok) {
                act.getSystemService(NotificationManager::class.java).cancel(Notifications.requestNotifId(device, id))
                PendingStore.drop(device, id)
            }
            main.post { done(r) }
        }.start()
    }

    /** Unlock the saved password with fingerprint / screen lock, then approve with it. */
    fun approveWithSaved(act: Activity, device: String, id: String, onStatus: (String) -> Unit, done: (AnswerResult) -> Unit) {
        PasswordVault.unlock(act, device,
            onPassword = { pw ->
                onStatus("Approving...")
                send(act, device, id, true, pw) { r ->
                    // The saved password no longer works (changed on the computer): drop it.
                    if (r.error == "wrong_password") PasswordVault.forget(act, device)
                    done(r)
                }
            },
            onFail = { why -> done(AnswerResult(false, if (why == "Cancelled") "cancelled" else why)) })
    }

    fun errorText(e: String?): String = when (e) {
        null -> "unknown error"
        "wrong_password" -> "Wrong password. Type it again."
        "password_needed" -> "This one needs the password."
        "expired", "not_found" -> "This request is gone (it expired or was answered elsewhere)."
        "cancelled" -> "Cancelled."
        else -> e
    }
}
