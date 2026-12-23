package dev.harshp.mcpgw.features.sudo

import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.os.Build
import android.os.IBinder
import android.util.Log
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.Device
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.ui.MainActivity

/**
 * Foreground service (type dataSync) that watches every paired computer:
 * - one long-poll loop on /v1/pending per computer -> heads-up notification per new request
 * - one /v1/log poll every 30 s per computer -> silent notification for each new "bypass" entry
 * Call [start] again after pairing/removing a computer; it re-syncs the loops.
 */
class WatchService : Service() {

    private val workers = HashMap<String, Worker>()

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        goForeground(DeviceStore.all(this).size)
        // Keep the built-in Tailscale node up while the watcher runs (no-op if it already runs).
        EmbeddedTailnet.start()
        sync()
        Watchdog.schedule(this)
        return START_STICKY
    }

    /** Swiped away from recents: some phones then kill the process; come back within a minute. */
    override fun onTaskRemoved(rootIntent: Intent?) {
        Watchdog.schedule(this, soonMs = 60_000L)
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        synchronized(workers) {
            workers.values.forEach { it.stop() }
            workers.clear()
        }
        super.onDestroy()
    }

    private fun goForeground(count: Int) {
        val n = watchNotification(count)
        if (Build.VERSION.SDK_INT >= 29) {
            startForeground(Notifications.WATCH_ID, n, ServiceInfo.FOREGROUND_SERVICE_TYPE_DATA_SYNC)
        } else {
            startForeground(Notifications.WATCH_ID, n)
        }
    }

    private fun watchNotification(count: Int): Notification {
        val open = PendingIntent.getActivity(
            this, 0, Intent(this, MainActivity::class.java),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        return Notification.Builder(this, Notifications.CH_WATCH)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle("Watching $count computer" + if (count == 1) "" else "s")
            .setContentText("Ready for sudo requests")
            .setContentIntent(open)
            .setOngoing(true)
            .setShowWhen(false)
            .build()
    }

    private fun sync() {
        val devices = DeviceStore.all(this)
        synchronized(workers) {
            val names = devices.map { it.name }.toSet()
            workers.keys.filter { it !in names }.forEach { name ->
                workers.remove(name)?.stop()
                PendingStore.remove(name)
            }
            for (d in devices) {
                val w = workers[d.name]
                if (w != null && w.device == d && w.alive()) continue
                w?.stop()
                workers[d.name] = Worker(applicationContext, d).also { it.start() }
            }
        }
        if (devices.isEmpty()) {
            stopForeground(STOP_FOREGROUND_REMOVE)
            stopSelf()
        } else {
            getSystemService(NotificationManager::class.java)
                .notify(Notifications.WATCH_ID, watchNotification(devices.size))
        }
    }

    /** Two background threads for one computer. */
    class Worker(private val ctx: Context, val device: Device) {
        @Volatile private var running = true
        private val api = SudoApi(device.client())
        private val nm = ctx.getSystemService(NotificationManager::class.java)
        private val pendingThread = Thread({ pendingLoop() }, "pending-${device.name}")
        private val logThread = Thread({ logLoop() }, "log-${device.name}")

        fun start() { pendingThread.start(); logThread.start() }

        fun alive() = running && pendingThread.isAlive && logThread.isAlive

        fun stop() {
            running = false
            pendingThread.interrupt(); logThread.interrupt()
        }

        private fun pause(ms: Long): Boolean = try {
            Thread.sleep(ms); true
        } catch (e: InterruptedException) {
            false
        }

        private fun pendingLoop() {
            var backoff = 1_000L
            val seen = HashSet<String>()
            while (running) {
                try {
                    val reqs = api.pending(25)
                    if (!running) break
                    PendingStore.setStatus(device.name, true)
                    backoff = 1_000L
                    val ids = reqs.map { it.id }.toSet()
                    reqs.filter { it.id !in seen }.forEach { notifyRequest(it) }
                    (seen - ids).forEach { nm.cancel(Notifications.requestNotifId(device.name, it)) }
                    seen.clear(); seen.addAll(ids)
                    PendingStore.set(device.name, reqs)
                    // If the broker answers at once while something is pending, don't spin.
                    if (reqs.isNotEmpty() && !pause(2_000)) break
                } catch (e: Exception) {
                    if (!running) break
                    Log.w(TAG, "pending ${device.name}: ${e.javaClass.simpleName}: ${e.message}")
                    PendingStore.setStatus(device.name, false, e.message)
                    if (!pause(backoff)) break
                    backoff = (backoff * 2).coerceAtMost(60_000L)
                }
            }
        }

        private fun logLoop() {
            while (running) {
                try {
                    val entries = api.log(50)
                    val mark = DeviceStore.logMark(ctx, device.name)
                    val newest = entries.maxOfOrNull { it.time } ?: mark
                    if (mark >= 0) {
                        entries.filter { it.time > mark && it.how == "bypass" }
                            .sortedBy { it.time }
                            .forEach { notifyBypass(it) }
                    }
                    // First poll ever (mark < 0) only sets the baseline: no flood of old entries.
                    if (newest > mark) DeviceStore.setLogMark(ctx, device.name, newest)
                    else if (mark < 0) DeviceStore.setLogMark(ctx, device.name, 0.0)
                } catch (e: Exception) {
                    if (!running) break
                    Log.w(TAG, "log ${device.name}: ${e.javaClass.simpleName}: ${e.message}")
                }
                if (!pause(30_000)) break
            }
        }

        private fun notifyRequest(r: PendingRequest) {
            val nid = Notifications.requestNotifId(device.name, r.id)
            val open = PendingIntent.getActivity(
                ctx, nid, ApprovalActivity.intent(ctx, device.name, r),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val deny = PendingIntent.getBroadcast(
                ctx, nid, DenyReceiver.intent(ctx, device.name, r.id),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val public = Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle("sudo request on ${device.name}")
                .build()
            val b = Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle("sudo on ${device.name}: ${r.cmd}")
                .setContentText(r.cmd)
                .setStyle(Notification.BigTextStyle().bigText("${r.cmd}\nin ${r.cwd}"))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_REMINDER)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setPublicVersion(public)
                .addAction(Notification.Action.Builder(null as Icon?, "Deny", deny).build())
                .addAction(Notification.Action.Builder(null as Icon?, "Open", open).build())
            val left = (r.expiresAt * 1000).toLong() - System.currentTimeMillis()
            if (r.expiresAt > 0 && left > 0) b.setTimeoutAfter(left)
            nm.notify(nid, b.build())
        }

        private fun notifyBypass(e: LogEntry) {
            val nid = ("bypass:${device.name}:${e.time}:${e.cmd}").hashCode()
            val open = PendingIntent.getActivity(
                ctx, nid, MainActivity.logIntent(ctx, device.name),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val n = Notification.Builder(ctx, Notifications.CH_QUIET)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle("sudo used on ${device.name} (bypass)")
                .setContentText(e.cmd)
                .setStyle(Notification.BigTextStyle().bigText(e.cmd))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .setWhen((e.time * 1000).toLong())
                .setShowWhen(true)
                .build()
            nm.notify(nid, n)
        }
    }

    companion object {
        private const val TAG = "mcpgw.watch"

        /** Starts (or re-syncs) the watcher. Does nothing if no computer is paired. */
        fun start(ctx: Context) {
            if (DeviceStore.all(ctx).isEmpty()) {
                ctx.stopService(Intent(ctx, WatchService::class.java))
                return
            }
            ctx.startForegroundService(Intent(ctx, WatchService::class.java))
        }
    }
}
