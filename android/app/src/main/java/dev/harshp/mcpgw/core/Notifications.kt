package dev.harshp.mcpgw.core

import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context

object Notifications {
    const val CH_WATCH = "watch"
    const val CH_REQUESTS = "sudo_requests"
    const val CH_QUIET = "sudo_quiet"
    /** v0.4: "a new app version is available" and the install confirmation fallback. */
    const val CH_UPDATES = "app_updates"
    const val WATCH_ID = 1

    fun createChannels(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CH_WATCH, "Watching computers", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Persistent notice while the app listens for sudo requests"
                setShowBadge(false)
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CH_REQUESTS, "sudo requests", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "A computer asks you to approve a sudo command"
                enableVibration(true)
            }
        )
        nm.createNotificationChannel(
            NotificationChannel(CH_QUIET, "sudo ran without asking", NotificationManager.IMPORTANCE_LOW).apply {
                description = "Silent record of sudo commands that ran under bypass or an allowed chat"
                setSound(null, null)
                enableVibration(false)
                setShowBadge(false)
            }
        )
        createUpdateChannel(nm)
    }

    fun createUpdateChannel(nm: NotificationManager) {
        nm.createNotificationChannel(
            NotificationChannel(CH_UPDATES, "App updates", NotificationManager.IMPORTANCE_LOW).apply {
                description = "A new version of the app is on GitHub"
                setSound(null, null)
                enableVibration(false)
                setShowBadge(false)
            }
        )
    }

    fun requestNotifId(device: String, id: String) = ("req:$device:$id").hashCode()
}
