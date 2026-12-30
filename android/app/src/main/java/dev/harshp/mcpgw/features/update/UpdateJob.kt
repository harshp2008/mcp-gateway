package dev.harshp.mcpgw.features.update

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.job.JobParameters
import android.app.job.JobService
import android.content.Context
import android.content.Intent
import android.util.Log
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.ui.MainActivity

/**
 * v0.4 daily update check (JobScheduler, any network: Wi-Fi or mobile data). It only reads the
 * release list (a few KB); the APK is downloaded only when the user taps Download. One quiet
 * notification per new version.
 */
class UpdateJob : JobService() {
    @Volatile private var worker: Thread? = null

    override fun onStartJob(params: JobParameters): Boolean {
        val ctx = applicationContext
        if (params.extras.getString("mode") == "wifi") {
            // 0.5.0 "On Wi-Fi": the phone is on an unmetered network now; remind, the download starts on a tap.
            params.extras.getString("version")?.let { UpdateNotices.onWifi(ctx, it) }
            return false
        }
        worker = Thread {
            try {
                val r = Updater.checkBlocking(ctx)
                if (r != null && Updater.notifiedVersion(ctx) != r.version) {
                    UpdateNotices.available(ctx, r.version)
                    Updater.setNotifiedVersion(ctx, r.version)
                }
            } catch (e: Exception) {
                Log.w("mcpgw.update", "daily check: ${e.javaClass.simpleName}: ${e.message}")
            }
            jobFinished(params, false)
        }.also { it.start() }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        worker?.interrupt()
        return true // try again later
    }
}

/** The two update notifications (channel [Notifications.CH_UPDATES], low importance, no sound). */
object UpdateNotices {
    private const val ID_AVAILABLE = 4109
    private const val ID_CONFIRM = 4110

    /** Notify that a new version is out. */
    fun available(ctx: Context, version: String) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        Notifications.createUpdateChannel(nm)
        val open = PendingIntent.getActivity(
            ctx, ID_AVAILABLE, MainActivity.updatesIntent(ctx),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        nm.notify(ID_AVAILABLE, Notification.Builder(ctx, Notifications.CH_UPDATES)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle("Gateway $version is available")
            .setContentText("Tap to see what's new and update")
            .setContentIntent(open).setAutoCancel(true).setOnlyAlertOnce(true)
            .build())
    }

    /** 0.5.0: "On Wi-Fi" was chosen and the phone is on Wi-Fi now. */
    fun onWifi(ctx: Context, version: String) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        Notifications.createUpdateChannel(nm)
        val open = PendingIntent.getActivity(
            ctx, ID_AVAILABLE, MainActivity.updatesIntent(ctx),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        nm.notify(ID_AVAILABLE, Notification.Builder(ctx, Notifications.CH_UPDATES)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle("On Wi-Fi now: update Gateway to $version")
            .setContentText("Tap to download and install")
            .setContentIntent(open).setAutoCancel(true).setOnlyAlertOnce(true)
            .build())
    }

    /** Fallback for Android's install confirmation when it can't be opened from the background. */
    fun confirm(ctx: Context, confirm: Intent) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        Notifications.createUpdateChannel(nm)
        val pi = PendingIntent.getActivity(ctx, ID_CONFIRM, confirm, PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
        nm.notify(ID_CONFIRM, Notification.Builder(ctx, Notifications.CH_UPDATES)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle("Confirm the Gateway update")
            .setContentText("Tap to open Android's install screen")
            .setContentIntent(pi).setAutoCancel(true).setOnlyAlertOnce(true)
            .build())
    }

    /** Remove the update notifications. */
    fun clearConfirm(ctx: Context) {
        ctx.getSystemService(NotificationManager::class.java).cancel(ID_CONFIRM)
        ctx.getSystemService(NotificationManager::class.java).cancel(ID_AVAILABLE)
    }
}
