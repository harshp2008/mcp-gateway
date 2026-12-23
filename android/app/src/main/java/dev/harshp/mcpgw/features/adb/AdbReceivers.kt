package dev.harshp.mcpgw.features.adb

import android.app.Activity
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.os.Build
import dev.harshp.mcpgw.R
import dev.harshp.mcpgw.core.Migrations
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.features.sudo.PendingStore
import dev.harshp.mcpgw.ui.MainActivity

/**
 * 0.5.0: what a laptop asks the app over adb (`mcp-gateway app`, gateway/app_install.py). Both receivers are
 * exported for `adb shell am broadcast -n ...` but guarded by android.permission.DUMP in the manifest: only the
 * shell (adb) and the system hold it, so no other app on the phone can call them.
 */

/** Pure parts, unit-tested on the JVM. */
object AdbStatus {
    /** The answer of [StatusReceiver]: `pending=N;version=X;code=C;schema=S` (no secrets, no computer names). */
    fun format(pending: Int, version: String, code: Long, schema: Int): String =
        "pending=$pending;version=${version.filter { it.isLetterOrDigit() || it in ".+-" }};code=$code;schema=$schema"

    /** The identify notification's title and text, with the names from the broadcast cut and cleaned. */
    fun identifyText(phone: String?, computer: String?): Pair<String, String> {
        fun clean(s: String?, max: Int) = s.orEmpty().filter { !it.isISOControl() }.trim().take(max)
        val p = clean(phone, 60).ifEmpty { Build.MODEL ?: "this phone" }
        val c = clean(computer, 60)
        return "Gateway: $p" to (if (c.isEmpty()) "This is the phone your computer is talking to." else "$c is talking to this phone.")
    }
}

/**
 * "Identify": a heads-up notification naming this phone (`cmd notification post` cannot pop up, so the app posts
 * it on its own high-importance channel). Ordered broadcast result: `posted`, or `blocked` when notifications are off.
 */
class IdentifyReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val (title, text) = AdbStatus.identifyText(intent.getStringExtra("name"), intent.getStringExtra("computer"))
        val nm = context.getSystemService(NotificationManager::class.java)
        nm.createNotificationChannel(
            NotificationChannel(CHANNEL, "Identify this phone", NotificationManager.IMPORTANCE_HIGH).apply {
                description = "Shown when a computer runs mcp-gateway app identify"
                enableVibration(true)
            }
        )
        val open = PendingIntent.getActivity(context, 0, Intent(context, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE)
        val note = Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_stat_gateway)
            .setContentTitle(title)
            .setContentText(text)
            .setStyle(Notification.BigTextStyle().bigText(text))
            .setCategory(Notification.CATEGORY_STATUS)
            .setContentIntent(open)
            .setAutoCancel(true)
            .setTimeoutAfter(30_000)
            .build()
        val shown = nm.areNotificationsEnabled()
        if (shown) nm.notify(NOTIFICATION_ID, note)
        if (isOrderedBroadcast) {
            resultCode = if (shown) Activity.RESULT_OK else Activity.RESULT_CANCELED
            resultData = if (shown) "posted" else "blocked"
        }
    }

    companion object {
        private const val CHANNEL = "identify"
        private const val NOTIFICATION_ID = 7
    }
}

/**
 * "May I update you now?": the number of sudo requests waiting on this phone (from the watcher's in-memory list),
 * so a laptop never replaces the app while an approval is open. Also the app's version and data schema.
 */
class StatusReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (!isOrderedBroadcast) return
        resultCode = Activity.RESULT_OK
        resultData = AdbStatus.format(PendingStore.all().size, Updater.currentVersionName(context),
            Updater.currentVersionCode(context), Migrations.CURRENT)
    }
}

/**
 * 0.5.2: self-test of the "come back after the Tailscale sign-in" path (ui/SignInReturn.kt) without signing out:
 * opens a fixed Tailscale page (no sign-in token) like a sign-in page and, `delay` seconds later, acts as if the node
 * had reported the outcome. The real node is not touched. DUMP-guarded like the receivers above (adb shell only).
 *   adb shell am broadcast -n dev.harshp.mcpgw/.features.adb.SignInTestReceiver \
 *       [--es mode tab|browser|notify] [--ei delay 6] [--es outcome connected|approval]
 * mode notify: the browser opens, then only the fallback notification is posted (as when Android blocks the start).
 * Result: `started`, `app-not-in-front` (open the app first) or `no-browser`.
 */
class SignInTestReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val outcome = if (intent.getStringExtra("outcome") == "approval") dev.harshp.mcpgw.core.SignInWatchLogic.Outcome.APPROVAL
            else dev.harshp.mcpgw.core.SignInWatchLogic.Outcome.CONNECTED
        val delay = intent.getIntExtra("delay", 6).coerceIn(1, 120) * 1000L
        val mode = intent.getStringExtra("mode")
        val r = dev.harshp.mcpgw.ui.SignInReturn.selfTest(mode == "browser" || mode == "notify", delay, outcome, notifyOnly = mode == "notify")
        android.util.Log.i("mcpgw", "signin-return: self-test $r")
        if (isOrderedBroadcast) {
            resultCode = if (r == "started") Activity.RESULT_OK else Activity.RESULT_CANCELED
            resultData = r
        }
    }
}
