package dev.harshp.mcpgw

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import dev.harshp.mcpgw.features.sudo.WatchService

/** Restarts the watcher after a reboot or an app update, if any computer is paired. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> WatchService.start(context)
        }
    }
}
