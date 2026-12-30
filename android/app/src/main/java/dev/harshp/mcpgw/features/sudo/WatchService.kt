package dev.harshp.mcpgw.features.sudo

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.graphics.drawable.Icon
import android.os.Build
import android.os.IBinder
import android.util.Log
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.Device
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.ui.MainActivity
import dev.harshp.mcpgw.ui.nowSec

/** 0.7.4: what [WatchService] could do with an agent's ask (see autoFill). */
private enum class Fill { SENT, LOCKED, NO_COPY }

/**
 * Foreground service (type dataSync) that watches every paired computer:
 * - one long-poll loop on /v1/pending per computer -> heads-up notification per new request
 * - one /v1/log poll every 30 s per computer -> silent notification for each new "bypass" entry,
 *   and (v0.4.1) a quiet "Bypass turned off on <computer>" when the broker's time limit ended it
 * - v0.3.1: with bypass on, if the broker lost the password (restart: info.bypass.ready false) or a
 *   non-reboot request still needs it, the saved bypass copy is re-sent without asking (only while
 *   the phone is unlocked; retried on unlock). Reboot requests are never answered automatically.
 * - 0.7.4: with "Log back in without asking" on, a crash request an AI agent asked for is answered with the
 *   no-prompt crash copy of the password (no fingerprint), with a notification while it runs.
 * Call [start] again after pairing/removing a computer; it re-syncs the loops.
 */
class WatchService : Service() {

    private val workers = HashMap<String, Worker>()

    /**
     * Phone unlocked: the bypass key can decrypt again, so retry any re-supply that waited.
     * v0.4: also ACTION_USER_UNLOCKED (first unlock after a boot, when the watcher was started by
     * BOOT_COMPLETED / the watchdog before anyone unlocked the keyguard).
     */
    private val unlocked = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            synchronized(workers) { workers.values.forEach { it.kick() } }
        }
    }

    override fun onCreate() {
        super.onCreate()
        val f = IntentFilter(Intent.ACTION_USER_PRESENT).apply { addAction(Intent.ACTION_USER_UNLOCKED) }
        if (Build.VERSION.SDK_INT >= 33) registerReceiver(unlocked, f, Context.RECEIVER_NOT_EXPORTED)
        else registerReceiver(unlocked, f)
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        goForeground(DeviceStore.all(this).size)
        // Keep the built-in Tailscale node up while the watcher runs (no-op if it already runs).
        EmbeddedTailnet.start()
        sync()
        Watchdog.schedule(this)
        // Started at boot or after an update while the phone is already unlocked: USER_PRESENT may
        // have fired before this receiver existed, so try the waiting re-supply once now.
        if (getSystemService(KeyguardManager::class.java)?.isDeviceLocked == false) {
            synchronized(workers) { workers.values.forEach { it.kick() } }
        }
        return START_STICKY
    }

    /** Swiped away from recents: some phones then kill the process; come back within a minute. */
    override fun onTaskRemoved(rootIntent: Intent?) {
        Watchdog.schedule(this, soonMs = 60_000L)
        super.onTaskRemoved(rootIntent)
    }

    override fun onDestroy() {
        runCatching { unregisterReceiver(unlocked) }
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
            .setContentText(notAskingLine(this))
            .setContentIntent(open)
            .setOngoing(true)
            .setShowWhen(false)
            .setOnlyAlertOnce(true)
            .build()
    }

    /** "Ready for sudo requests", or "Main laptop not asking (until 18:00)" while bypass is on somewhere (0.7.2). */
    private fun notAskingLine(ctx: Context): String {
        val off = DeviceStore.all(ctx).mapNotNull { d ->
            Infos.map[d.name]?.getOrNull()?.takeIf { it.bypassOn }?.let { Discovery.friendly(d.name) to it }
        }
        if (off.isEmpty()) return "Ready for sudo requests"
        return BypassSummary.watching(0, off) { t -> clockText(ctx, t) }.substringAfter(" · ")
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

        private val resupplyLock = Any()
        private val tally = RanTally()
        @Volatile private var wasOn: Boolean? = null
        private val friendly get() = Discovery.friendly(device.name)

        /** Re-check now (phone just unlocked). */
        fun kick() {
            if (!running || !PasswordVault.hasBypass(ctx, device.name)) return
            Thread({ runCatching { checkBypass(api.info()) } }, "kick-${device.name}").start()
        }

        /** Bypass on but the broker has no password: hand the saved bypass copy back. */
        private fun checkBypass(info: SudoInfo) {
            val name = device.name
            if (!info.bypassOn) {
                // Bypass went off elsewhere: drop the no-prompt copy if a fingerprint copy exists, or if
                // the user doesn't want the password remembered. (v0.4: with "remember" and no
                // fingerprint copy yet, it stays until the Computer screen turns it into one, one prompt.)
                if (PasswordVault.hasBypass(ctx, name) &&
                    (PasswordVault.hasLocked(ctx, name) || !PasswordVault.wantsRemember(ctx, name))) PasswordVault.forgetBypass(ctx, name)
                return
            }
            if (!info.bypassReady) resupply()
        }

        /** 0.7.4: "Log back in without asking" is off (or the broker is older): the no-prompt crash copy goes. */
        private fun checkCrashCopy(info: SudoInfo) {
            if (info.crashBypass?.on != true && PasswordVault.hasCrash(ctx, device.name)) PasswordVault.forgetCrash(ctx, device.name)
        }

        private fun clockOf(t: Double): String =
            java.text.DateFormat.getTimeInstance(java.text.DateFormat.SHORT).format(java.util.Date((t * 1000).toLong()))

        /**
         * 0.7.4 (broker 0.1.6): an AI agent asked the laptop to log back in after a crash and "Log back in without
         * asking" is on, so the laptop marked the request with a fill nonce: send the no-prompt copy, with no
         * fingerprint, and say so in a notification. LOCKED: the phone is locked (tried again at the next poll, the
         * crash notification is up meanwhile); NO_COPY: nothing to send, his tap is needed. The call runs off the poll
         * thread (the log-in takes up to a few minutes).
         */
        private fun autoFill(r: PendingRequest): Fill {
            val name = device.name
            val nonce = r.fillNonce ?: return Fill.NO_COPY
            val pw = when (val read = PasswordVault.readCrash(ctx, name)) {
                is PasswordVault.Read.Ok -> read.password
                PasswordVault.Read.Locked -> return Fill.LOCKED
                else -> return Fill.NO_COPY
            }
            val laptop = Discovery.friendly(name)
            val nid = Notifications.requestNotifId(name, r.id)
            nm.notify(nid, Notification.Builder(ctx, Notifications.CH_QUIET)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle(WithoutAsking.fillingTitle(laptop))
                .setContentText(WithoutAsking.fillingText(r, ::clockOf))
                .setStyle(Notification.BigTextStyle().bigText(WithoutAsking.fillingText(r, ::clockOf)))
                .setOngoing(true).setOnlyAlertOnce(true)
                .build())
            Thread({
                val a = try { api.crashFill(r.id, nonce, pw) } catch (e: Exception) { AnswerResult(false, "network error") }
                if (a.error == "wrong_password") PasswordVault.forgetCrash(ctx, name)
                nm.cancel(nid)
                quiet(WithoutAsking.fillingTitle(laptop), WithoutAsking.fillResult(laptop, a))
            }, "crash-fill").start()
            return Fill.SENT
        }

        /** true = the broker took the password. Never retries a rejected password (shared lockout). */
        private fun resupply(): Boolean = synchronized(resupplyLock) {
            val name = device.name
            if (!PasswordVault.hasBypass(ctx, name) || PasswordVault.isRejected(ctx, name)) return false
            val pw = (PasswordVault.readBypass(ctx, name) as? PasswordVault.Read.Ok)?.password ?: return false
            val r = try { api.resupply(pw) } catch (e: Exception) {
                Log.w(TAG, "resupply $name: ${e.javaClass.simpleName}: ${e.message}"); return false
            }
            when {
                r.ok -> { quiet("Password re-sent to $name", "Bypass works again on $name."); true }
                r.error == "wrong_password" || r.error == "locked" -> {
                    PasswordVault.setRejected(ctx, name, true)
                    quiet("$name didn't take the saved password", "Open the app and set the password again.")
                    false
                }
                else -> { Log.w(TAG, "resupply $name: ${r.error}"); false }
            }
        }

        /** A non-reboot request that needs the password while bypass is on: answer it with the bypass copy. */
        private fun autoAnswer(r: PendingRequest): Boolean {
            val name = device.name
            if (r.isReboot || r.isCrash || r.isClaude || !r.needsPassword) return false
            if (!PasswordVault.hasBypass(ctx, name) || PasswordVault.isRejected(ctx, name)) return false
            val info = try { api.info() } catch (e: Exception) { return false }
            if (!info.bypassOn) return false
            if (!info.bypassReady) resupply()
            val pw = (PasswordVault.readBypass(ctx, name) as? PasswordVault.Read.Ok)?.password ?: return false
            // v0.4: never create a per-chat grant without a person: bypass approves, the chat gets nothing.
            val a = try { api.answer(r.id, true, pw, grant = if (r.grants) false else null) } catch (e: Exception) { return false }
            if (a.error == "wrong_password") {
                PasswordVault.setRejected(ctx, name, true)
                return false
            }
            return a.ok || a.error == "expired" || a.error == "not_found"
        }

        private fun quiet(title: String, text: String) {
            val nid = ("quiet:${device.name}:$title").hashCode()
            val open = PendingIntent.getActivity(
                ctx, nid, MainActivity.computerIntent(ctx, device.name),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            nm.notify(nid, Notification.Builder(ctx, Notifications.CH_QUIET)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle(title).setContentText(text)
                .setContentIntent(open).setAutoCancel(true).setOnlyAlertOnce(true)
                .build())
        }

        private fun pendingLoop() {
            var backoff = 1_000L
            val seen = HashSet<String>()
            val auto = HashSet<String>()
            val filled = HashSet<String>()      // fill nonces this phone already answered (one per agent's ask)
            val shown = HashSet<String>()       // fill nonces whose crash notification is up while the phone is locked
            while (running) {
                try {
                    // With something on screen, ask without waiting: another phone's answer (or an older
                    // broker's long poll) must not leave a notification up for half a minute.
                    val reqs = api.pending(if (seen.isEmpty()) 25 else 0)
                    if (!running) break
                    PendingStore.setStatus(device.name, true); LastOnline.mark(ctx, device.name)
                    backoff = 1_000L
                    val ids = reqs.map { it.id }.toSet()
                    reqs.filter { it.id !in seen }.forEach { r ->
                        if (r.isCrash && r.fillNonce != null) return@forEach      // below
                        if (r.id !in auto && autoAnswer(r)) auto.add(r.id) else notifyRequest(r)
                    }
                    // an agent's ask can come to a request already on screen: each new fill nonce once
                    reqs.filter { it.isCrash && it.fillNonce != null && it.fillNonce !in filled }.forEach { r ->
                        val n = r.fillNonce!!
                        when (autoFill(r)) {
                            Fill.SENT -> filled.add(n)
                            Fill.LOCKED -> if (shown.add(n)) notifyRequest(r)
                            Fill.NO_COPY -> { filled.add(n); notifyRequest(r) }
                        }
                    }
                    auto.retainAll(ids)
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
                        // 0.7.2 (Q6): one summary per computer that updates, not one notification per command
                        val added = tally.add(entries.filter { it.time > mark }.sortedBy { it.time })
                        val info = runCatching { api.info() }.getOrNull()
                        info?.let { tally.period(it.bypassSince) }
                        if (added) notifySummary(info, ended = null)
                        // v0.4.1: the broker's time limit turned bypass off (an older broker never writes this).
                        entries.filter { it.time > mark && BypassLimit.isTimeout(it) }
                            .maxByOrNull { it.time }
                            ?.let { if (tally.isEmpty) quiet("$friendly asks again", "The time limit ran out. sudo asks this phone again.")
                                else notifySummary(info, ended = it.time) }
                        if (info != null) {
                            if (wasOn == true && !info.bypassOn && !tally.isEmpty) notifySummary(info, ended = nowSec())
                            if (info.bypassOn && wasOn == false) tally.clear()
                            wasOn = info.bypassOn
                            checkBypass(info)
                            checkCrashCopy(info)
                        }
                    } else api.info().let { checkBypass(it); checkCrashCopy(it) }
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
            if (r.isCrash) return notifyCrash(r)
            val nid = Notifications.requestNotifId(device.name, r.id)
            val open = PendingIntent.getActivity(
                ctx, nid, if (r.isClaude) ClaudePermissionActivity.intent(ctx, device.name, r)
                else ApprovalActivity.intent(ctx, device.name, r),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val deny = PendingIntent.getBroadcast(
                ctx, nid, DenyReceiver.intent(ctx, device.name, r.id),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val laptop = Discovery.friendly(device.name)
            val public = Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle(if (r.isClaude) ClaudeText.title(laptop) else "sudo request on $laptop")
                .build()
            val plan = RequestActions.plan(r)
            val whole = RequestActions.Kind.REVIEW !in plan || r.isReboot
            val claude = r.permission
            val b = Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle(when { r.isClaude -> ClaudeText.title(laptop); r.isReboot -> "Reboot $laptop and log in once?"
                    else -> "sudo on $laptop" })
                .setContentText(if (claude != null) claude.summary else if (whole) r.cmd else BypassSummary.one(r.cmd))
                .setStyle(Notification.BigTextStyle().bigText(buildString {
                    if (claude != null) append(claude.summary).append("\nTap Review to read all of it and answer.")
                    else if (whole) append(r.cmd) else append(BypassSummary.one(r.cmd)).append("\nCut off here: tap Review to read all of it.")
                    append("\nin ").append(r.cwd)
                    if (claude != null) append("\n").append(ClaudeText.session(claude))
                    if (r.chat != null) append("\nAsked by ").append(r.chat)
                }))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_REMINDER)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
                .setPublicVersion(public)
            // SECURITY (Q2): the approve PendingIntents are built only for a command shown whole. An activity, not a
            // broadcast, because Android 12+ blocks starting screens from a receiver; it opens in "answer now" mode
            // (one tap, the bypass copy, or straight into the fingerprint prompt), and checks the rule again itself.
            for (k in plan) {
                val pi = when (k) {
                    RequestActions.Kind.DENY -> deny
                    RequestActions.Kind.REVIEW -> open
                    RequestActions.Kind.APPROVE -> PendingIntent.getActivity(
                        ctx, nid, ApprovalActivity.intent(ctx, device.name, r, answerNow = true),
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
                    RequestActions.Kind.ONLY_THIS -> PendingIntent.getActivity(
                        ctx, nid, ApprovalActivity.intent(ctx, device.name, r, answerNow = true, grant = false),
                        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
                }
                val action = Notification.Action.Builder(null as Icon?, RequestActions.label(r, k), pi)
                if (Build.VERSION.SDK_INT >= 31 && (k == RequestActions.Kind.APPROVE || k == RequestActions.Kind.ONLY_THIS)) {
                    action.setAuthenticationRequired(true)
                }
                b.addAction(action.build())
            }
            val left = (r.expiresAt * 1000).toLong() - System.currentTimeMillis()
            if (r.expiresAt > 0 && left > 0) b.setTimeoutAfter(left)
            r.chat?.let { b.setSubText(it) }
            nm.notify(nid, b.build())
        }

        /** Crash log-in: no quick actions (only the screen can sign); it always opens the crash screen. */
        private fun notifyCrash(r: PendingRequest) {
            val nid = Notifications.requestNotifId(device.name, r.id)
            val open = PendingIntent.getActivity(
                ctx, nid, CrashLoginActivity.intent(ctx, device.name, r, WithoutAsking.askedLine(r, ::clockOf)),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val laptop = Discovery.friendly(device.name)
            val b = Notification.Builder(ctx, Notifications.CH_REQUESTS)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle("$laptop is at the login screen")
                .setContentText(r.askedBy?.let { "$it asks to log it back in. Tap to answer." } ?: "Log it back in? Tap to answer.")
                .setStyle(Notification.BigTextStyle().bigText(CrashLogin.whatHappened(r.crash, laptop) +
                    (WithoutAsking.askedLine(r.copy(fillNonce = null), ::clockOf)?.let { "\n$it" } ?: "") + "\nTap to answer."))
                .setContentIntent(open)
                .setAutoCancel(true)
                .setCategory(Notification.CATEGORY_REMINDER)
                .setVisibility(Notification.VISIBILITY_PRIVATE)
            val left = (r.expiresAt * 1000).toLong() - System.currentTimeMillis()
            if (r.expiresAt > 0 && left > 0) b.setTimeoutAfter(left)
            nm.notify(nid, b.build())
        }

        /**
         * Q6: "Main laptop: 40 ran without asking", the last five commands, opening the history. One per computer
         * (stable id), silent after the first. [ended]: bypass has just turned off at that time.
         */
        private fun notifySummary(info: SudoInfo?, ended: Double?) {
            val nid = summaryId(device.name)
            val open = PendingIntent.getActivity(
                ctx, nid, MainActivity.logIntent(ctx, device.name),
                PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
            )
            val ran = tally.count(info)
            val clock = { t: Double -> clockText(ctx, t) }
            val text = when {
                ended != null -> BypassSummary.ended(clock(ended), ran)
                info?.bypassOn == true -> BypassSummary.summary(info, clock)
                else -> "Trusted chats ran these"
            }
            val style = Notification.InboxStyle().setSummaryText(text)
            tally.lines(info).forEach { style.addLine(it) }
            nm.notify(nid, Notification.Builder(ctx, Notifications.CH_QUIET)
                .setSmallIcon(R.drawable.ic_stat_gateway)
                .setContentTitle(BypassSummary.title(friendly, ran))
                .setContentText(text)
                .setStyle(style)
                .setContentIntent(open)
                .setAutoCancel(true)
                .setOnlyAlertOnce(true)
                .setShowWhen(true)
                .build())
            if (ended != null) tally.clear()
        }
    }

    companion object {
        private const val TAG = "mcpgw.watch"

        /** The one summary notification of a computer (Q6). */
        fun summaryId(device: String) = ("ran:$device").hashCode()

        fun clockText(ctx: Context, t: Double): String =
            android.text.format.DateFormat.getTimeFormat(ctx).format(java.util.Date((t * 1000).toLong()))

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
