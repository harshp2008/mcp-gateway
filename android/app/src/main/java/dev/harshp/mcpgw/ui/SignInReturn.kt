package dev.harshp.mcpgw.ui

import android.app.Activity
import android.app.Notification
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.util.Log
import android.widget.Toast
import androidx.browser.customtabs.CustomTabsIntent
import androidx.browser.customtabs.CustomTabsService
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.AdminWatch
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.core.SignInWatch
import dev.harshp.mcpgw.core.SignInWatchLogic
import dev.harshp.mcpgw.core.SignInWatchLogic.Outcome
import dev.harshp.mcpgw.core.TailscaleSetup
import dev.harshp.mcpgw.core.TailscaleSetup.Return
import java.lang.ref.WeakReference

/**
 * 0.5.2: open the Tailscale sign-in page and come back to the app by itself when it is done.
 *
 * 1. The page opens in a Custom Tab when a browser offers them (the tab sits on top of the app in
 *    the app's own task and uses that browser's sign-ins); otherwise in the default browser, as
 *    before.
 * 2. While a sign-in is pending, the built-in node's state is watched (its own change callback,
 *    plus a refresh every [POKE_MS] as a safety net). On "Running" (or "NeedsMachineAuth", once)
 *    the app brings its main screen to the front: CLEAR_TOP + SINGLE_TOP closes the Custom Tab
 *    above it. Android lets an app start an activity while one of its activities is in the
 *    foreground task, which is the Custom Tab case.
 * 3. If the app is still not in front [CHECK_MS] after that (a plain browser in its own task:
 *    Android blocks background activity starts there), a high-priority notification
 *    "Signed in to Tailscale. Tap to go back" is posted instead. It goes away when the app shows.
 *
 * 0.7.8: the same return after the Tailscale admin page, opened from onboarding's Tailscale step to
 * approve this device or turn key expiry off ([openAdmin], rules in core/AdminWatch). The sign-in
 * still comes back at "waiting for approval": the step then has the one button to the approval
 * page (before 0.7.8 it had only a line of text, which left the user stuck: bug 1 of record
 * 2026-12-31_0608).
 *
 * Nothing here logs or shows the sign-in URL. Logs use the tag "mcpgw", prefix "signin-return:".
 */
object SignInReturn {
    private const val TAG = "mcpgw"
    const val POKE_MS = 3_000L
    const val CHECK_MS = 1_500L
    const val NOTIF_ID = 7_301
    const val EXTRA_RETURN = "signin_return"

    /** The fixed page the adb self-test opens (no sign-in token in it). */
    const val TEST_URL = "https://login.tailscale.com/start"

    private val main = Handler(Looper.getMainLooper())
    private val watch = SignInWatch()
    private val admin = AdminWatch()
    private lateinit var app: Context
    private var activity = WeakReference<Activity>(null)
    @Volatile private var inFront = false
    private var simulated = false
    private var openedAt = 0L

    /** App.onCreate. */
    fun init(ctx: Context) {
        app = ctx.applicationContext
        EmbeddedTailnet.addListener { main.post { if (!simulated) onNode() } }
    }

    /** MainActivity.onResume / onPause. */
    fun foreground(act: Activity, front: Boolean) {
        inFront = front
        if (front) {
            activity = WeakReference(act)
            app.getSystemService(NotificationManager::class.java).cancel(NOTIF_ID)
            if (watch.pending || openedAt > 0) Log.i(TAG, "signin-return: app in front")
        }
    }

    /** 0.7.8: the admin page is open from the Tailscale step and the app waits for it. */
    val waitingOnAdmin: Boolean get() = admin.pending

    /**
     * 0.7.8: open the Tailscale admin page (Machines) from the Tailscale step at [from]
     * (APPROVAL or KEY_EXPIRY) and come back by itself when the step is done.
     */
    fun openAdmin(act: Activity, from: TailscaleSetup.Stage) = act.runOnUiThread {
        simulated = false
        watch.cancel()
        if (openPage(act, TailscaleSetup.ADMIN_MACHINES, forceBrowser = false) { now -> admin.opened(now, from) }) {
            Log.i(TAG, "signin-return: admin page opened for $from")
            Live.bump()
        }
    }

    /** 0.7.8: stop waiting for the admin page (the user tapped Cancel on the step). */
    fun cancelAdmin() { admin.cancel(); Live.bump() }

    /** Called with the one-time sign-in page (any thread). */
    fun open(act: Activity, url: String) = act.runOnUiThread {
        simulated = false
        admin.cancel()
        openPage(act, url, forceBrowser = false) { now -> watch.opened(now) }
    }

    /**
     * adb self-test (SignInTestReceiver): opens [TEST_URL] like a sign-in page and, [delayMs]
     * later, acts as if the node had reported [outcome]. The real node is not touched and its
     * events are ignored meanwhile.
     */
    fun selfTest(forceBrowser: Boolean, delayMs: Long, outcome: Outcome, notifyOnly: Boolean = false): String {
        val act = activity.get()
        if (act == null || !inFront) return "app-not-in-front"
        simulated = true
        if (!openPage(act, TEST_URL, forceBrowser) { now -> watch.opened(now) }) { simulated = false; return "no-browser" }
        if (notifyOnly) {
            // The fallback alone, as when Android blocks the start: only the notification.
            main.postDelayed({
                Log.i(TAG, "signin-return: self-test posts the notification only")
                watch.cancel(); simulated = false; main.removeCallbacks(poke)
                notifyBack(signInReturn(outcome))
            }, delayMs)
            return "started"
        }
        main.postDelayed({
            if (simulated) {
                Log.i(TAG, "signin-return: self-test reports $outcome")
                handle(outcome)
                if (!watch.pending) simulated = false
            }
        }, delayMs)
        if (outcome == Outcome.APPROVAL) {
            // Then finish the test as a real approval would: CONNECTED a little later.
            main.postDelayed({ if (simulated) { Log.i(TAG, "signin-return: self-test reports CONNECTED"); handle(Outcome.CONNECTED); simulated = false } }, delayMs * 2)
        }
        return "started"
    }

    private fun openPage(act: Activity, url: String, forceBrowser: Boolean, onOpened: (Long) -> Unit): Boolean {
        val uri = Uri.parse(url)
        val pkg = if (forceBrowser) null else customTabsBrowser(act)
        var ok = false
        if (pkg != null) {
            try {
                val tab = CustomTabsIntent.Builder()
                    .setShareState(CustomTabsIntent.SHARE_STATE_OFF)
                    .setShowTitle(true)
                    .build()
                tab.intent.setPackage(pkg)
                tab.launchUrl(act, uri)
                Log.i(TAG, "signin-return: opened the sign-in page in a custom tab ($pkg)")
                ok = true
            } catch (e: Exception) {
                Log.w(TAG, "signin-return: custom tab failed (${e.javaClass.simpleName}), using the browser")
            }
        }
        if (!ok) {
            try {
                act.startActivity(Intent(Intent.ACTION_VIEW, uri))
                Log.i(TAG, "signin-return: opened the sign-in page in the browser")
                ok = true
            } catch (e: Exception) {
                Toast.makeText(act, "No browser found to open the sign-in page", Toast.LENGTH_LONG).show()
                return false
            }
        }
        openedAt = SystemClock.elapsedRealtime()
        onOpened(openedAt)
        schedulePoke()
        return true
    }

    /** Package of the browser for a Custom Tab, or null. Needs the <queries> in the manifest. */
    private fun customTabsBrowser(ctx: Context): String? = try {
        val pm = ctx.packageManager
        val providers = pm.queryIntentServices(Intent(CustomTabsService.ACTION_CUSTOM_TABS_CONNECTION), 0)
            .mapNotNull { it.serviceInfo?.packageName }.distinct()
        val def = pm.resolveActivity(Intent(Intent.ACTION_VIEW, Uri.parse("https://login.tailscale.com")), PackageManager.MATCH_DEFAULT_ONLY)
            ?.activityInfo?.packageName
        SignInWatchLogic.chooseCustomTabsBrowser(def, providers)
    } catch (e: Exception) {
        null
    }

    private fun schedulePoke() {
        main.removeCallbacks(poke)
        main.postDelayed(poke, POKE_MS)
    }

    private val poke = object : Runnable {
        override fun run() {
            if ((!watch.pending && !admin.pending) || simulated) return
            EmbeddedTailnet.poke()
            main.postDelayed(this, POKE_MS)
        }
    }

    private fun onNode() {
        if (watch.pending) handle(SignInWatchLogic.outcome(EmbeddedTailnet.status?.state))
        if (admin.pending) {
            val d = admin.onStage(EmbeddedTailnet.setupStage, inFront, SystemClock.elapsedRealtime())
            if (d.done && !watch.pending) main.removeCallbacks(poke)
            if (d.bringBack && d.why != null) bringBack(d.why, SystemClock.elapsedRealtime() - openedAt)
            if (d.done) Live.bump()
        }
    }

    private fun handle(outcome: Outcome) {
        val now = SystemClock.elapsedRealtime()
        val d = watch.onState(outcome, inFront, now)
        if (d.done && !admin.pending) main.removeCallbacks(poke)
        if (d.bringBack) bringBack(signInReturn(outcome), now - openedAt)
        if (d.advance || d.bringBack) Live.bump()
    }

    /** Why the sign-in brought the app back: approval needed, ready, or signed in with key expiry still to do. */
    private fun signInReturn(outcome: Outcome): Return = when (outcome) {
        Outcome.APPROVAL -> Return.APPROVAL
        else -> if (simulated || EmbeddedTailnet.setupStage == TailscaleSetup.Stage.READY) Return.READY else Return.SIGNED_IN
    }

    private fun bringBack(why: Return, afterMs: Long) {
        Log.i(TAG, "signin-return: $why after $afterMs ms, bringing the app back")
        val act = activity.get()
        val ctx: Context = act ?: app
        val intent = backIntent(ctx, why).apply { if (act == null) addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
        try {
            ctx.startActivity(intent)
        } catch (e: Exception) {
            Log.w(TAG, "signin-return: start failed (${e.javaClass.simpleName})")
        }
        main.postDelayed({
            if (!inFront) {
                Log.i(TAG, "signin-return: still behind the browser after $CHECK_MS ms, posting the notification")
                notifyBack(why)
            } else {
                Log.i(TAG, "signin-return: back in front")
            }
        }, CHECK_MS)
    }

    private fun backIntent(ctx: Context, why: Return): Intent =
        Intent(ctx, MainActivity::class.java)
            .setAction("dev.harshp.mcpgw.SIGNIN_RETURN")
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(EXTRA_RETURN, why.name)

    private fun notifyBack(why: Return) {
        val nm = app.getSystemService(NotificationManager::class.java)
        if (!nm.areNotificationsEnabled()) { Log.w(TAG, "signin-return: notifications are off, cannot post"); return }
        Notifications.createSignInChannel(nm)
        val open = PendingIntent.getActivity(
            app, NOTIF_ID, backIntent(app, why).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val n = Notification.Builder(app, Notifications.CH_SIGNIN)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle(why.title)
            .setContentText(why.text)
            .setCategory(Notification.CATEGORY_STATUS)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        nm.notify(NOTIF_ID, n)
    }

    /** MainActivity.onNewIntent / onCreate: a short line about how the sign-in ended. */
    fun toastFor(intent: Intent?, act: Activity) {
        val o = intent?.getStringExtra(EXTRA_RETURN) ?: return
        intent.removeExtra(EXTRA_RETURN)
        val why = Return.entries.firstOrNull { it.name == o } ?: Return.SIGNED_IN
        val text = if (why == Return.SIGNED_IN) why.toast + (EmbeddedTailnet.status?.machine?.takeIf { it.isNotEmpty() }?.let { " as $it" } ?: "") else why.toast
        Toast.makeText(act, text, Toast.LENGTH_LONG).show()
    }
}
