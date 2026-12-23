package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.app.AlertDialog
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.View
import android.widget.Button
import android.widget.CompoundButton
import android.widget.Switch
import android.widget.TextView
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.ui.button
import dev.harshp.mcpgw.ui.column
import dev.harshp.mcpgw.ui.dp
import dev.harshp.mcpgw.ui.label
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.scroll

/**
 * Per-computer settings: Bypass all permissions (two-step: arm, wait out the server's
 * countdown, confirm), Forget cached password, Log, Remove.
 */
class ComputerSettingsActivity : Activity() {

    private lateinit var deviceName: String
    private lateinit var info: TextView
    private lateinit var bypass: Switch
    private lateinit var warning: TextView
    private lateinit var confirmBtn: Button
    private lateinit var status: TextView
    private var suppress = false
    private var confirmAfter = 0.0
    private var armExpires = 0.0
    private var armed = false
    private val ui = Handler(Looper.getMainLooper())
    private val tick = object : Runnable {
        override fun run() {
            updateArm()
            if (armed) ui.postDelayed(this, 500)
        }
    }

    private val red = Color.rgb(0xC0, 0x39, 0x2B)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        deviceName = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        title = deviceName

        val col = column()
        info = label("Loading...", 14f)
        col.addView(info)

        bypass = Switch(this).apply {
            text = "Bypass all permissions"
            textSize = 16f
            setPadding(0, dp(12), 0, dp(12))
        }
        bypass.setOnCheckedChangeListener { _: CompoundButton, on: Boolean -> if (!suppress) onSwitch(on) }
        col.addView(bypass)

        warning = label(
            "Bypass lets EVERY sudo command on $deviceName run without asking you, until you turn it off. " +
                "Anything (or anyone) with a shell on that computer gets root. You only get a silent notification afterwards.",
            14f, bold = true
        ).apply { setTextColor(red); visibility = View.GONE }
        col.addView(warning)

        confirmBtn = button("Turn on bypass") { confirm() }.apply { isEnabled = false; visibility = View.GONE }
        col.addView(confirmBtn)

        status = label("", 14f)
        col.addView(status)

        col.addView(button("Forget cached password") { forget() })
        col.addView(button("Log") { startActivity(LogActivity.intent(this, deviceName)) })
        col.addView(button("Remove this computer") { removeComputer() })

        setContentView(scroll(col))
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    override fun onDestroy() {
        ui.removeCallbacksAndMessages(null)
        super.onDestroy()
    }

    private fun api(): SudoApi? = DeviceStore.get(this, deviceName)?.let { SudoApi(it.client()) }

    private fun bg(work: (SudoApi) -> Unit) {
        val a = api() ?: return finish()
        Thread {
            try {
                work(a)
            } catch (e: Exception) {
                runOnUiThread { showError(e.message ?: "network error") }
            }
        }.start()
    }

    private fun showError(msg: String) {
        status.setTextColor(red)
        status.text = msg
    }

    private fun setSwitch(on: Boolean) {
        suppress = true; bypass.isChecked = on; suppress = false
    }

    private fun refresh() = bg { a ->
        val i = a.info()
        runOnUiThread {
            val cache = when {
                i.cached -> "password cached (${i.cacheExpiresIn / 60} min ${i.cacheExpiresIn % 60} s left)"
                i.cacheMinutes > 0 -> "no cached password (cache: ${i.cacheMinutes} min)"
                else -> "password caching off"
            }
            info.text = "${i.device.ifEmpty { deviceName }} · broker ${i.version}\n$cache"
            status.text = ""
            setSwitch(i.bypassOn)
            val now = nowSec()
            if (i.bypassOn) {
                disarmUi(); showOn()
            } else if (i.confirmAfter != null && i.armExpires != null && i.armExpires > now) {
                // Armed earlier and not confirmed yet: pick the countdown up again.
                setSwitch(true); startArm(i.confirmAfter, i.armExpires)
            } else {
                disarmUi()
            }
        }
    }

    private fun onSwitch(on: Boolean) {
        if (on) {
            bypass.isEnabled = false
            status.setTextColor(info.currentTextColor)
            status.text = "Arming..."
            bg { a ->
                val r = try { a.arm() } catch (e: Exception) { runOnUiThread { bypass.isEnabled = true; setSwitch(false); showError("Arm failed: ${e.message}") }; return@bg }
                runOnUiThread { bypass.isEnabled = true; status.text = ""; startArm(r.confirmAfter, r.armExpires) }
            }
        } else {
            disarmUi()
            bg { a ->
                val ok = a.off()
                runOnUiThread {
                    if (ok) { status.setTextColor(info.currentTextColor); status.text = "Bypass is off." }
                    else showError("Server didn't confirm bypass off; refresh to check.")
                }
            }
        }
    }

    private fun startArm(ca: Double, ae: Double) {
        confirmAfter = ca; armExpires = ae; armed = true
        warning.visibility = View.VISIBLE
        confirmBtn.visibility = View.VISIBLE
        confirmBtn.isEnabled = false
        ui.removeCallbacks(tick)
        ui.post(tick)
    }

    private fun updateArm() {
        if (!armed) return
        val now = nowSec()
        if (now > armExpires) {
            disarmUi(); setSwitch(false)
            showError("Arm timed out. Turn the switch on again to retry.")
            return
        }
        val left = confirmAfter - now
        if (left > 0) {
            confirmBtn.isEnabled = false
            confirmBtn.text = "Turn on bypass (wait ${Math.ceil(left).toInt()} s)"
        } else {
            confirmBtn.isEnabled = true
            confirmBtn.text = "Turn on bypass (${(armExpires - now).toInt()} s to confirm)"
        }
    }

    private fun confirm() {
        confirmBtn.isEnabled = false
        bg { a ->
            val r = a.confirm()
            runOnUiThread {
                if (r.ok) { disarmUi(); setSwitch(true); showOn() }
                else { confirmBtn.isEnabled = true; showError("Not accepted: ${r.error ?: "try again in a moment"}") }
            }
        }
    }

    private fun showOn() {
        status.setTextColor(red)
        status.text = "BYPASS IS ON for $deviceName. sudo runs without asking."
    }

    private fun disarmUi() {
        armed = false
        ui.removeCallbacks(tick)
        warning.visibility = View.GONE
        confirmBtn.visibility = View.GONE
    }

    private fun forget() = bg { a ->
        val ok = a.forget()
        runOnUiThread {
            status.setTextColor(info.currentTextColor)
            status.text = if (ok) "Cached password dropped." else "Server didn't confirm."
            refresh()
        }
    }

    private fun removeComputer() {
        AlertDialog.Builder(this)
            .setTitle("Remove $deviceName?")
            .setMessage("The phone forgets this computer and its token. Pair again to add it back.")
            .setPositiveButton("Remove") { _, _ ->
                DeviceStore.remove(this, deviceName)
                PendingStore.remove(deviceName)
                WatchService.start(this)
                finish()
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        fun intent(ctx: Context, device: String): Intent =
            Intent(ctx, ComputerSettingsActivity::class.java).putExtra(EXTRA_DEVICE, device)
    }
}
