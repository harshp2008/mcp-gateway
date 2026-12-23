package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.graphics.Color
import android.os.Bundle
import android.widget.LinearLayout
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.ui.button
import dev.harshp.mcpgw.ui.column
import dev.harshp.mcpgw.ui.dp
import dev.harshp.mcpgw.ui.fmtTime
import dev.harshp.mcpgw.ui.label
import dev.harshp.mcpgw.ui.scroll

/** Last 50 sudo events of one computer (from /v1/log), newest first. */
class LogActivity : Activity() {

    private lateinit var deviceName: String
    private lateinit var list: LinearLayout

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        deviceName = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        title = "sudo log: $deviceName"
        val col = column()
        col.addView(button("Refresh") { load() })
        list = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(list)
        setContentView(scroll(col))
        load()
    }

    private fun load() {
        list.removeAllViews()
        list.addView(label("Loading...", 14f))
        val d = DeviceStore.get(this, deviceName) ?: return finish()
        Thread {
            val res = try {
                Result.success(SudoApi(d.client()).log(50))
            } catch (e: Exception) {
                Result.failure(e)
            }
            runOnUiThread { show(res) }
        }.start()
    }

    private fun show(res: Result<List<LogEntry>>) {
        list.removeAllViews()
        res.onFailure {
            list.addView(label("Couldn't load: ${it.message}", 14f).apply { setTextColor(Color.RED) })
            return
        }
        val entries = res.getOrDefault(emptyList()).sortedByDescending { it.time }
        if (entries.isEmpty()) list.addView(label("No entries yet.", 14f))
        for (e in entries) {
            val exit = e.exitCode?.let { " · exit $it" } ?: ""
            val head = label("${fmtTime(e.time)} · ${e.how}$exit", 13f, bold = true)
            when (e.how) {
                "denied", "expired" -> head.setTextColor(Color.GRAY)
                "bypass" -> head.setTextColor(Color.rgb(0xC0, 0x39, 0x2B))
            }
            list.addView(head)
            list.addView(label(e.cmd, 14f, mono = true).apply { setPadding(0, 0, 0, dp(10)) })
        }
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        fun intent(ctx: Context, device: String): Intent =
            Intent(ctx, LogActivity::class.java).setAction("dev.harshp.mcpgw.LOG:$device").putExtra(EXTRA_DEVICE, device)
    }
}
