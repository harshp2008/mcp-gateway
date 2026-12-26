package dev.harshp.mcpgw

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.util.Log
import dev.harshp.mcpgw.features.sudo.WatchService
import dev.harshp.mcpgw.features.sudo.Watchdog

/**
 * Restarts the watcher (and its watchdog alarm) after a reboot or an app update. The watcher
 * brings up the built-in Tailscale node. Both broadcasts may start a foreground service from the
 * background (Android's exemption list), and the app is NOT directBootAware on purpose: its
 * pairings, Tailscale keys and passwords live in credential-encrypted storage, so
 * LOCKED_BOOT_COMPLETED could do nothing useful before the first unlock. BOOT_COMPLETED arrives
 * right after that first unlock; a re-send of the bypass password still waits for an unlocked
 * screen (WatchService listens for USER_PRESENT / USER_UNLOCKED).
 */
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
                dev.harshp.mcpgw.core.Updater.schedule(context)
                // the APK kept for a retry has done its job once the update is in
                if (intent.action == Intent.ACTION_MY_PACKAGE_REPLACED) dev.harshp.mcpgw.core.Updater.cleanup(context)
            }
        }
    }
}
