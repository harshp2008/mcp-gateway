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
import dev.harshp.mcpgw.core.AdvanceFlag
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.core.SignInWatch
import dev.harshp.mcpgw.core.SignInWatchLogic
import dev.harshp.mcpgw.core.SignInWatchLogic.Outcome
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
    private val advance = AdvanceFlag()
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

    /** Onboarding: true once after a finished sign-in (moves on from the Tailscale step). */
    fun takeAdvance(): Boolean = advance.take(SystemClock.elapsedRealtime())

    /** Called with the one-time sign-in page (any thread). */
    fun open(act: Activity, url: String) = act.runOnUiThread {
        simulated = false
        openPage(act, url, forceBrowser = false)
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
        if (!openPage(act, TEST_URL, forceBrowser)) { simulated = false; return "no-browser" }
        if (notifyOnly) {
            // The fallback alone, as when Android blocks the start: only the notification.
            main.postDelayed({
                Log.i(TAG, "signin-return: self-test posts the notification only")
                watch.cancel(); simulated = false; main.removeCallbacks(poke)
                notifyBack(outcome)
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

    private fun openPage(act: Activity, url: String, forceBrowser: Boolean): Boolean {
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
        watch.opened(openedAt)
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
            if (!watch.pending || simulated) return
            EmbeddedTailnet.poke()
            main.postDelayed(this, POKE_MS)
        }
    }

    private fun onNode() {
        if (!watch.pending) return
        handle(SignInWatchLogic.outcome(EmbeddedTailnet.status?.state))
    }

    private fun handle(outcome: Outcome) {
        val now = SystemClock.elapsedRealtime()
        val d = watch.onState(outcome, inFront, now)
        if (d.advance) advance.set(now)
        if (d.done) main.removeCallbacks(poke)
        if (d.bringBack) bringBack(outcome, now - openedAt)
        if (d.advance || d.bringBack) Live.bump()
    }

    private fun bringBack(outcome: Outcome, afterMs: Long) {
        Log.i(TAG, "signin-return: $outcome after $afterMs ms, bringing the app back")
        val act = activity.get()
        val ctx: Context = act ?: app
        val intent = backIntent(ctx, outcome).apply { if (act == null) addFlags(Intent.FLAG_ACTIVITY_NEW_TASK) }
        try {
            ctx.startActivity(intent)
        } catch (e: Exception) {
            Log.w(TAG, "signin-return: start failed (${e.javaClass.simpleName})")
        }
        main.postDelayed({
            if (!inFront) {
                Log.i(TAG, "signin-return: still behind the browser after $CHECK_MS ms, posting the notification")
                notifyBack(outcome)
            } else {
                Log.i(TAG, "signin-return: back in front")
            }
        }, CHECK_MS)
    }

    private fun backIntent(ctx: Context, outcome: Outcome): Intent =
        Intent(ctx, MainActivity::class.java)
            .setAction("dev.harshp.mcpgw.SIGNIN_RETURN")
            .addFlags(Intent.FLAG_ACTIVITY_CLEAR_TOP or Intent.FLAG_ACTIVITY_SINGLE_TOP)
            .putExtra(EXTRA_RETURN, outcome.name)

    private fun notifyBack(outcome: Outcome) {
        val nm = app.getSystemService(NotificationManager::class.java)
        if (!nm.areNotificationsEnabled()) { Log.w(TAG, "signin-return: notifications are off, cannot post"); return }
        Notifications.createSignInChannel(nm)
        val open = PendingIntent.getActivity(
            app, NOTIF_ID, backIntent(app, outcome).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT,
        )
        val (title, text) = notificationText(outcome)
        val n = Notification.Builder(app, Notifications.CH_SIGNIN)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle(title)
            .setContentText(text)
            .setCategory(Notification.CATEGORY_STATUS)
            .setContentIntent(open)
            .setAutoCancel(true)
            .build()
        nm.notify(NOTIF_ID, n)
    }

    /** The title and text of the sign-in notification. */
    fun notificationText(outcome: Outcome): Pair<String, String> = when (outcome) {
        Outcome.APPROVAL -> "Tailscale: waiting for approval" to "Tap to go back to Gateway."
        else -> "Signed in to Tailscale" to "Tap to go back to Gateway and pair your computers."
    }

    /** MainActivity.onNewIntent / onCreate: a short line about how the sign-in ended. */
    fun toastFor(intent: Intent?, act: Activity) {
        val o = intent?.getStringExtra(EXTRA_RETURN) ?: return
        intent.removeExtra(EXTRA_RETURN)
        val text = when (o) {
            Outcome.APPROVAL.name -> "Signed in. Your tailnet needs to approve this device."
            else -> "Signed in to Tailscale" + (EmbeddedTailnet.status?.machine?.takeIf { it.isNotEmpty() }?.let { " as $it" } ?: "")
        }
        Toast.makeText(act, text, Toast.LENGTH_LONG).show()
    }
}
