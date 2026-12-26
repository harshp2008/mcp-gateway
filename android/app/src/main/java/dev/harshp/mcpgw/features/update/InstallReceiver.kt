package dev.harshp.mcpgw.features.update

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.os.Build
import android.util.Log
import dev.harshp.mcpgw.core.Updater

/**
 * v0.4: status of the self-update install session. Not exported: only the PendingIntent this app
 * handed to PackageInstaller reaches it. On STATUS_PENDING_USER_ACTION it opens Android's own
 * install confirmation (only if that screen belongs to a system app), which is the user's yes.
 */
class InstallReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != ACTION) return
        val status = intent.getIntExtra(PackageInstaller.EXTRA_STATUS, PackageInstaller.STATUS_FAILURE)
        val msg = intent.getStringExtra(PackageInstaller.EXTRA_STATUS_MESSAGE)
        val id = intent.getIntExtra(PackageInstaller.EXTRA_SESSION_ID, -1)
        // A session given up for a new attempt still reports: it must not end the new one, or open its dialog.
        if (!Updater.isCurrent(id)) return
        when (status) {
            PackageInstaller.STATUS_PENDING_USER_ACTION -> {
                val confirm = if (Build.VERSION.SDK_INT >= 33) intent.getParcelableExtra(Intent.EXTRA_INTENT, Intent::class.java)
                    else @Suppress("DEPRECATION") intent.getParcelableExtra(Intent.EXTRA_INTENT)
                if (confirm == null || !isSystemScreen(context, confirm)) {
                    Updater.onInstallResult(id, false, "Android's install screen could not be opened")
                    return
                }
                // CLEAR_TASK: a dialog left over from an earlier attempt stays in the installer's task, and
                // NEW_TASK alone only brings it forward. Its "Update" then approves a session that is gone.
                confirm.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK)
                // If Android blocks opening it from the background (the app was left during the
                // download), a quiet notification opens the same confirmation.
                UpdateNotices.confirm(context, confirm)
                try {
                    context.startActivity(confirm)
                } catch (e: Exception) {
                    Log.w("mcpgw.update", "confirm screen: ${e.javaClass.simpleName}")
                }
            }
            PackageInstaller.STATUS_SUCCESS -> { UpdateNotices.clearConfirm(context); Updater.onInstallResult(id, true, "Updated.") }
            PackageInstaller.STATUS_FAILURE_ABORTED -> { UpdateNotices.clearConfirm(context); Updater.onInstallResult(id, false, "Update cancelled.") }
            else -> { UpdateNotices.clearConfirm(context); Updater.onInstallResult(id, false, "Android didn't install it" + (msg?.let { ": $it" } ?: "") + ".") }
        }
    }

    private fun isSystemScreen(ctx: Context, i: Intent): Boolean {
        val ri = if (Build.VERSION.SDK_INT >= 33)
            ctx.packageManager.resolveActivity(i, PackageManager.ResolveInfoFlags.of(0))
        else @Suppress("DEPRECATION") ctx.packageManager.resolveActivity(i, 0)
        val ai = ri?.activityInfo?.applicationInfo ?: return false
        return (ai.flags and ApplicationInfo.FLAG_SYSTEM) != 0
    }

    companion object {
        const val ACTION = "dev.harshp.mcpgw.UPDATE_INSTALL_STATUS"
    }
}
