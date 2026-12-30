package dev.harshp.mcpgw.features.sudo

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.SystemClock
import android.util.Log

/**
 * v0.3 background safety net. The watcher is a START_STICKY foreground service, but phones in
 * Doze or with aggressive vendor battery managers can still stop it. Every ~15 min (and ~1 min
 * after the app is swiped away) an idle-allowed alarm pokes [WatchService.start], which restarts
 * dead poll loops and the built-in Tailscale node. No WorkManager: AlarmManager needs no library.
 * Starting a foreground service from this alarm is allowed once the app is exempt from battery
 * optimisation (onboarding asks); if Android refuses, the next alarm tries again.
 */
object Watchdog {
    private const val PERIOD_MS = 15 * 60_000L

    /** Set the alarm that restarts the watch service if Android stopped it. */
    fun schedule(ctx: Context, soonMs: Long = PERIOD_MS) {
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        val pi = PendingIntent.getBroadcast(
            ctx, 7, Intent(ctx, WatchdogReceiver::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        am.setAndAllowWhileIdle(AlarmManager.ELAPSED_REALTIME_WAKEUP, SystemClock.elapsedRealtime() + soonMs, pi)
    }
}

/** The alarm's target. */
class WatchdogReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        try {
            WatchService.start(context)
        } catch (e: Exception) {
            Log.w("mcpgw.watch", "watchdog could not start the watcher: ${e.javaClass.simpleName}")
        }
        Watchdog.schedule(context)
    }
}
