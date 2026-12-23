package dev.harshp.mcpgw.features.sudo

import android.app.Notification
import android.app.NotificationManager
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Notifications

/** The "Deny" button on a request notification: denies without opening the app. */
class DenyReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val device = intent.getStringExtra(EXTRA_DEVICE) ?: return
        val id = intent.getStringExtra(EXTRA_ID) ?: return
        val nm = context.getSystemService(NotificationManager::class.java)
        val nid = Notifications.requestNotifId(device, id)
        val result = goAsync()
        Thread {
            try {
                val d = DeviceStore.get(context, device) ?: return@Thread
                val r = SudoApi(d.client()).answer(id, approve = false, password = null)
                nm.cancel(nid)
                PendingStore.drop(device, id)
                if (!r.ok && r.error != null && r.error != "expired" && r.error != "not_found") {
                    failNote(context, nm, nid, device, r.error)
                }
            } catch (e: Exception) {
                failNote(context, nm, nid, device, e.message ?: "network error")
            } finally {
                result.finish()
            }
        }.start()
    }

    private fun failNote(ctx: Context, nm: NotificationManager, nid: Int, device: String, why: String) {
        nm.notify(
            nid,
            Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle("Deny on $device failed")
                .setContentText(why)
                .setAutoCancel(true)
                .build()
        )
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        private const val EXTRA_ID = "id"

        fun intent(ctx: Context, device: String, id: String): Intent =
            Intent(ctx, DenyReceiver::class.java)
                .setAction("dev.harshp.mcpgw.DENY:$device:$id")
                .putExtra(EXTRA_DEVICE, device)
                .putExtra(EXTRA_ID, id)
    }
}
