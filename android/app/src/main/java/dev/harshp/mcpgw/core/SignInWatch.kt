package dev.harshp.mcpgw.core

/**
 * 0.5.2: the "bring the app back after the Tailscale sign-in" decisions, with no Android types so
 * `app/src/test` runs them on the JVM. The Android side (opening the page, starting the activity,
 * the notification fallback) is ui/SignInReturn.kt.
 *
 * Why it exists: Tailscale's login page has no redirect back to the app. Before 0.5.2 the page
 * opened in the default browser and stayed there after "Connect"; the user had to find the app
 * again. The only reliable signal that the sign-in is done is the built-in node's own state, so
 * the app watches it while a sign-in is pending and comes back by itself.
 */
object SignInWatchLogic {

    /** What the node says, reduced to what the return path cares about. */
    enum class Outcome { WAITING, APPROVAL, CONNECTED }

    /** Node state string (tsbridge Status.state) to [Outcome]. */
    fun outcome(state: String?): Outcome = when (state) {
        "Running" -> Outcome.CONNECTED
        "NeedsMachineAuth" -> Outcome.APPROVAL
        else -> Outcome.WAITING
    }

    /**
     * [bringBack]: start the app's own screen now (it is behind the browser).
     * [advance]: onboarding may move on from the Tailscale step (signed in).
     * [done]: the watch is over.
     */
    data class Decision(val bringBack: Boolean = false, val advance: Boolean = false, val done: Boolean = false) {
        companion object { val NONE = Decision() }
    }

    /** Fifteen minutes: plenty for a password, a 2FA code and an admin's approval; then stop watching. */
    const val TIMEOUT_MS = 15 * 60_000L

    /**
     * The browser to open the sign-in page in as a Custom Tab (a tab on top of the app, in the
     * app's own task, sharing the browser's sign-ins), or null for a plain browser intent.
     * [defaultBrowser]: the package that handles https links by default (null, or "android" for
     * the chooser, when there is no default). [providers]: packages with a Custom Tabs service.
     * The default browser wins when it can do Custom Tabs (its cookies are the ones the user signs
     * in with); else a well-known one; else the first provider.
     */
    fun chooseCustomTabsBrowser(defaultBrowser: String?, providers: List<String>): String? {
        if (providers.isEmpty()) return null
        if (defaultBrowser != null && defaultBrowser in providers) return defaultBrowser
        return PREFERRED.firstOrNull { it in providers } ?: providers.first()
    }

    private val PREFERRED = listOf(
        "com.android.chrome", "com.sec.android.app.sbrowser", "com.microsoft.emmx",
        "org.mozilla.firefox", "com.brave.browser",
    )
}

/**
 * One pending sign-in at a time. Not thread-safe: call it from one thread (the main thread).
 * Times are a monotonic clock in ms (SystemClock.elapsedRealtime on the phone).
 */
class SignInWatch(private val timeoutMs: Long = SignInWatchLogic.TIMEOUT_MS) {
    private var since = -1L
    private var approvalShown = false

    val pending: Boolean get() = since >= 0

    /** The sign-in page was opened at [now]. */
    fun opened(now: Long) {
        since = now
        approvalShown = false
    }

    /** Stop waiting for the sign-in. */
    fun cancel() {
        since = -1L
        approvalShown = false
    }

    /**
     * The node reported [outcome] at [now]; [appInFront]: the app's main screen is showing (then
     * there is nothing to bring back). Rules:
     * - CONNECTED: bring the app back (if behind), let onboarding move on, stop watching.
     * - APPROVAL (the tailnet wants an admin to approve this device): bring the app back once, so
     *   the user sees "waiting for approval"; keep watching, because approving may happen in the
     *   browser on this same device, and then CONNECTED brings the app back again.
     * - WAITING: nothing. Past [timeoutMs]: stop watching.
     */
    fun onState(outcome: SignInWatchLogic.Outcome, appInFront: Boolean, now: Long): SignInWatchLogic.Decision {
        if (!pending) return SignInWatchLogic.Decision.NONE
        if (now - since > timeoutMs || now < since) {
            cancel()
            return SignInWatchLogic.Decision(done = true)
        }
        return when (outcome) {
            SignInWatchLogic.Outcome.CONNECTED -> {
                cancel()
                SignInWatchLogic.Decision(bringBack = !appInFront, advance = true, done = true)
            }
            SignInWatchLogic.Outcome.APPROVAL -> {
                if (approvalShown) SignInWatchLogic.Decision.NONE
                else {
                    approvalShown = true
                    SignInWatchLogic.Decision(bringBack = !appInFront)
                }
            }
            SignInWatchLogic.Outcome.WAITING -> SignInWatchLogic.Decision.NONE
        }
    }
}

/**
 * The "move onboarding on" hint left by a finished sign-in. Valid for [ttlMs] and taken once, so
 * a sign-in finished from Home's Tailscale dialog cannot make a later "Run setup again" skip the
 * Tailscale step.
 */
class AdvanceFlag(private val ttlMs: Long = 120_000L) {
    private var at = -1L
    /** Start a time-limited marker. */
    fun set(now: Long) { at = now }
    /** Use it once if it is still fresh. */
    fun take(now: Long): Boolean {
        val ok = at >= 0 && now >= at && now - at <= ttlMs
        at = -1L
        return ok
    }
    /** Is it still fresh? */
    fun peek(now: Long): Boolean = at >= 0 && now >= at && now - at <= ttlMs
}
