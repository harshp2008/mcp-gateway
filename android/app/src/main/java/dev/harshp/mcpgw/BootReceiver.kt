package dev.harshp.mcpgw

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import dev.harshp.mcpgw.features.sudo.WatchService
import dev.harshp.mcpgw.features.sudo.Watchdog

/** Restarts the watcher (and its watchdog alarm) after a reboot or an app update. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        when (intent.action) {
            Intent.ACTION_BOOT_COMPLETED, Intent.ACTION_MY_PACKAGE_REPLACED -> {
                try {
                    WatchService.start(context)
                } catch (e: Exception) {
                    Log.w("mcpgw.watch", "boot start failed: ${e.javaClass.simpleName}")
                }
                Watchdog.schedule(context)
            }
        }
    }
}
