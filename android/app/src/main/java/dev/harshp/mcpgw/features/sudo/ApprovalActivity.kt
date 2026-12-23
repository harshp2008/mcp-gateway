package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.text.InputType
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.ui.button
import dev.harshp.mcpgw.ui.column
import dev.harshp.mcpgw.ui.dp
import dev.harshp.mcpgw.ui.label
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.scroll

/**
 * Shows one sudo request: computer, exact command, cwd, countdown; Approve / Deny.
 * FLAG_SECURE: no screenshots or recents thumbnail of this screen.
 * The password field is cleared the moment the answer is sent, and when the screen goes away.
 */
class ApprovalActivity : Activity() {

    private lateinit var deviceName: String
    private lateinit var reqId: String
    private var expiresAt = 0.0
    private var needsPassword = false

    private var password: EditText? = null
    private lateinit var countdown: TextView
    private lateinit var status: TextView
    private lateinit var approve: Button
    private lateinit var deny: Button
    private var busy = false
    private var done = false
    private val ui = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() { updateCountdown(); if (!done) ui.postDelayed(this, 1000) }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)

        deviceName = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        reqId = intent.getStringExtra(EXTRA_ID) ?: return finish()
        val cmd = intent.getStringExtra(EXTRA_CMD) ?: ""
        val cwd = intent.getStringExtra(EXTRA_CWD) ?: ""
        expiresAt = intent.getDoubleExtra(EXTRA_EXPIRES, 0.0)
        needsPassword = intent.getBooleanExtra(EXTRA_NEEDS_PW, false)

        val col = column()
        col.addView(label("sudo on $deviceName", 20f, bold = true))
        col.addView(label("Command", 13f))
        col.addView(label(cmd, 16f, mono = true).apply {
            setBackgroundColor(0x22888888)
            setPadding(dp(8), dp(8), dp(8), dp(8))
            setTextIsSelectable(true)
        })
        col.addView(label("in $cwd", 13f, mono = true))
        countdown = label("", 14f)
        col.addView(countdown)

        if (needsPassword) {
            password = EditText(this).apply {
                hint = "Password for $deviceName"
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
                isSaveEnabled = false // never kept in saved instance state
                importantForAutofill = View.IMPORTANT_FOR_AUTOFILL_NO
                setSingleLine()
            }
            col.addView(password)
        }

        status = label("", 14f)
        col.addView(status)

        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL }
        deny = button("Deny") { send(false) }
        approve = button("Approve") { send(true) }
        val lp = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        row.addView(deny, lp)
        row.addView(approve, LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f))
        col.addView(row)

        setContentView(scroll(col))
        ui.post(tick)
    }

    private fun updateCountdown() {
        if (expiresAt <= 0) { countdown.text = ""; return }
        val left = (expiresAt - nowSec()).toInt()
        if (left > 0) {
            countdown.text = "Expires in ${left}s"
        } else {
            countdown.text = "Expired"
            countdown.setTextColor(Color.RED)
            setButtons(false)
            done = true
            clearPassword()
        }
    }

    private fun setButtons(on: Boolean) {
        approve.isEnabled = on; deny.isEnabled = on; password?.isEnabled = on
    }

    private fun clearPassword() {
        password?.text?.clear()
    }

    private fun send(approveIt: Boolean) {
        if (busy || done) return
        val d = DeviceStore.get(this, deviceName)
        if (d == null) { status.text = "This computer is no longer paired."; return }
        var pw: String? = null
        if (approveIt && needsPassword) {
            val field = password!!
            if (field.text.isEmpty()) { status.text = "Type the password first."; return }
            pw = field.text.toString()
        }
        clearPassword() // cleared from the UI before the network call even starts
        busy = true
        setButtons(false)
        status.setTextColor(countdown.currentTextColor)
        status.text = if (approveIt) "Approving..." else "Denying..."
        Thread {
            val result = try {
                SudoApi(d.client()).answer(reqId, approveIt, pw)
            } catch (e: Exception) {
                AnswerResult(false, e.message ?: "network error")
            }
            pw = null
            runOnUiThread { onAnswered(approveIt, result) }
        }.start()
    }

    private fun onAnswered(approveIt: Boolean, r: AnswerResult) {
        busy = false
        if (r.ok) {
            done = true
            getSystemService(NotificationManager::class.java).cancel(Notifications.requestNotifId(deviceName, reqId))
            PendingStore.drop(deviceName, reqId)
            Toast.makeText(this, if (approveIt) "Approved" else "Denied", Toast.LENGTH_SHORT).show()
            finish()
            return
        }
        status.setTextColor(Color.RED)
        when (r.error) {
            "wrong_password" -> {
                status.text = "Wrong password. Try again."
                setButtons(true)
                password?.requestFocus()
            }
            "expired", "not_found" -> {
                status.text = "This request is gone (${r.error})."
                done = true
            }
            else -> {
                status.text = "Failed: ${r.error ?: "unknown error"}"
                setButtons(true)
            }
        }
    }

    override fun onStop() {
        super.onStop()
        clearPassword()
    }

    override fun onDestroy() {
        ui.removeCallbacksAndMessages(null)
        clearPassword()
        super.onDestroy()
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        private const val EXTRA_ID = "id"
        private const val EXTRA_CMD = "cmd"
        private const val EXTRA_CWD = "cwd"
        private const val EXTRA_EXPIRES = "expires_at"
        private const val EXTRA_NEEDS_PW = "needs_password"

        fun intent(ctx: Context, device: String, r: PendingRequest): Intent =
            Intent(ctx, ApprovalActivity::class.java)
                .setAction("dev.harshp.mcpgw.APPROVE:$device:${r.id}") // unique per request
                .putExtra(EXTRA_DEVICE, device)
                .putExtra(EXTRA_ID, r.id)
                .putExtra(EXTRA_CMD, r.cmd)
                .putExtra(EXTRA_CWD, r.cwd)
                .putExtra(EXTRA_EXPIRES, r.expiresAt)
                .putExtra(EXTRA_NEEDS_PW, r.needsPassword)
    }
}
