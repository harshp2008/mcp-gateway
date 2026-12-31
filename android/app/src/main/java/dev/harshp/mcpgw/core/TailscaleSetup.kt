package dev.harshp.mcpgw.core

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * 0.7.8: what the onboarding's built-in Tailscale step still needs before the device is usable,
 * with no Android types so `app/src/test` runs it on the JVM. The screen is TailscaleStep in
 * ui/OnboardingScreen.kt; the browser and the return to the app are ui/SignInReturn.kt.
 *
 * Why it exists (Harsh, 31 Dec 05:26): before 0.7.8 the step counted "signed in" as done. On a
 * tailnet with device approval the app came back from the browser at "Connect" and showed only a
 * line of text, with no way to the approval page, and nothing at all about key expiry. Now the step
 * goes sign in -> approval (when the tailnet asks for it) -> key expiry -> ready, and only "ready"
 * (or a phone that uses the Tailscale app instead) lets setup move on.
 */
object TailscaleSetup {

    /** Where the Tailscale step is. */
    enum class Stage {
        /** Built-in Tailscale switched off: the Tailscale app is used. Setup may go on. */
        OFF,
        /** No built-in Tailscale on this device (not arm64): the Tailscale app is used. Setup may go on. */
        UNAVAILABLE,
        STARTING,
        FAILED,
        SIGN_IN,
        /** Signed in; the tailnet wants an admin to approve this device. */
        APPROVAL,
        /** Connected, but the node key expires on a date: the device would be signed out then. */
        KEY_EXPIRY,
        /** Connected, and key expiry is off (or the user chose to keep it). */
        READY,
    }

    /**
     * The stage from the node's [phase], its key expiry [keyExpiry] (unix seconds, 0 = does not
     * expire) and whether the user chose to keep expiry on ([keepExpiry]).
     */
    fun stage(phase: EmbeddedTailnet.Phase, keyExpiry: Long, keepExpiry: Boolean): Stage = when (phase) {
        EmbeddedTailnet.Phase.OFF -> Stage.OFF
        EmbeddedTailnet.Phase.UNAVAILABLE -> Stage.UNAVAILABLE
        EmbeddedTailnet.Phase.STARTING -> Stage.STARTING
        EmbeddedTailnet.Phase.FAILED -> Stage.FAILED
        EmbeddedTailnet.Phase.NEEDS_SIGN_IN -> Stage.SIGN_IN
        EmbeddedTailnet.Phase.NEEDS_APPROVAL -> Stage.APPROVAL
        EmbeddedTailnet.Phase.CONNECTED -> if (keyExpiry > 0 && !keepExpiry) Stage.KEY_EXPIRY else Stage.READY
    }

    /** Setup may leave the step: the device is usable, or the Tailscale app is used instead. */
    fun canContinue(stage: Stage): Boolean = stage == Stage.READY || stage == Stage.OFF || stage == Stage.UNAVAILABLE

    /** Stages in which the user is doing something on this step (a change to READY then moves setup on). */
    fun isWork(stage: Stage): Boolean = stage == Stage.SIGN_IN || stage == Stage.APPROVAL || stage == Stage.KEY_EXPIRY

    /**
     * The admin console's Machines page. A new device waiting for approval is listed at the top
     * with a "Needs approval" badge; Approve and Disable key expiry are both in its menu
     * (tailscale.com/kb/1028/key-expiry, the device approval page). Tailscale documents no stable
     * per-machine page address, so this is the list. login.tailscale.com is the address the
     * Tailscale CLI prints for approval (ipn.Prefs.AdminPageURL) and the one the user just signed
     * in on, so the browser's sign-in carries over; it forwards to console.tailscale.com.
     */
    const val ADMIN_MACHINES = "https://login.tailscale.com/admin/machines"

    /** "29 Jun 2027" for a key expiry in unix seconds, in [zone]. */
    fun expiryDate(keyExpiry: Long, zone: TimeZone = TimeZone.getDefault()): String =
        SimpleDateFormat("d MMM yyyy", Locale.ENGLISH).apply { timeZone = zone }.format(Date(keyExpiry * 1000))

    /** One line about the key expiry date, or about one already past. */
    fun expiryLine(keyExpiry: Long, nowSec: Long, zone: TimeZone = TimeZone.getDefault()): String {
        if (keyExpiry <= 0) return "Key expiry is off: this device stays signed in."
        val days = (keyExpiry - nowSec) / 86_400
        val date = expiryDate(keyExpiry, zone)
        return when {
            keyExpiry <= nowSec -> "Key expired on $date: sign in again."
            days < 1 -> "Key expiry is on: this device is signed out today ($date)."
            else -> "Key expiry is on: this device is signed out on $date (in $days day${if (days == 1L) "" else "s"}), and requests stop reaching it."
        }
    }

    /**
     * Older copies of this device on the tailnet: same requested host name as this node, a
     * different tailnet name, offline. They are left over from an earlier setup whose keys are
     * gone (app data cleared or the app reinstalled): Tailscale then gives the new node a name like
     * "gateway-sm-x616b-1". [myName]: this node's MagicDNS name; [myHost]: the host name it asks
     * for (EmbeddedTailnet.nodeHostname).
     */
    fun staleCopies(myName: String, myHost: String, peers: List<TailPeer>): List<TailPeer> {
        if (myHost.isEmpty()) return emptyList()
        val me = myName.trimEnd('.').lowercase()
        val numbered = Regex("^" + Regex.escape(myHost.lowercase()) + "(-[0-9]+)?$")
        return peers.filter { p ->
            !p.online && p.name.trimEnd('.').lowercase() != me &&
                (p.host.equals(myHost, ignoreCase = true) || numbered.matches(p.name.substringBefore('.').lowercase()))
        }
    }

    /** The line that tells the user what happened when a stale copy is found. */
    fun staleLine(myMachine: String, stale: List<TailPeer>): String? {
        if (stale.isEmpty()) return null
        val names = stale.joinToString(", ") { p -> p.name.substringBefore('.').ifEmpty { p.label } + (p.ip.takeIf { it.isNotEmpty() }?.let { " ($it)" } ?: "") }
        val one = stale.size == 1
        return "This device joined your tailnet again as a new device, $myMachine, because its earlier sign-in was " +
            "removed with the app's data. The old ${if (one) "entry" else "entries"} $names ${if (one) "is" else "are"} offline " +
            "and no longer used: remove ${if (one) "it" else "them"} on the Machines page (menu, Remove)."
    }

    /** Why the app came back to the front, and what the toast and the fallback notification say. */
    enum class Return(val toast: String, val title: String, val text: String) {
        SIGNED_IN("Signed in to Tailscale", "Signed in to Tailscale", "Tap to go back to Gateway."),
        APPROVAL("Signed in. Now approve this device.", "Tailscale: approve this device", "Tap to go back to Gateway: one button opens the approval page."),
        KEY_EXPIRY("Approved. Key expiry is still on.", "Tailscale: key expiry is on", "Tap to go back to Gateway to turn it off."),
        READY("Tailscale is ready on this device", "Tailscale is ready", "Tap to go back to Gateway and pair your computers."),
        SIGNED_OUT("This device was signed out of Tailscale", "Signed out of Tailscale", "Tap to go back to Gateway and sign in again."),
    }
}

/**
 * 0.7.8: waiting while the user is on the Tailscale admin page (opened from the Tailscale step to
 * approve this device or to turn key expiry off). One at a time; call it from one thread. Times
 * are a monotonic clock in ms.
 */
class AdminWatch(
    private val timeoutMs: Long = SignInWatchLogic.TIMEOUT_MS,
    /** After an approval with key expiry still on, this long for the user to turn it off on the same page. */
    private val graceMs: Long = 30_000L,
) {
    private var since = -1L
    private var goal = TailscaleSetup.Stage.APPROVAL
    private var expirySeen = -1L

    val pending: Boolean get() = since >= 0

    /** The admin page was opened at [now] from [from] (APPROVAL or KEY_EXPIRY). */
    fun opened(now: Long, from: TailscaleSetup.Stage) {
        since = now
        goal = from
        expirySeen = -1L
    }

    /** Stop waiting. */
    fun cancel() {
        since = -1L
        expirySeen = -1L
    }

    /** [bringBack] with [why]: the app's screen comes to the front. [done]: the wait is over. */
    data class Decision(val bringBack: Boolean = false, val why: TailscaleSetup.Return? = null, val done: Boolean = false) {
        companion object { val NONE = Decision() }
    }

    /**
     * The step is now at [stage]. Rules:
     * - READY: back to the app (when it is behind), done.
     * - KEY_EXPIRY after opening for an approval: the user is still on the Machines page, where
     *   Disable key expiry is in the same menu; wait [graceMs] for it, then come back and show the
     *   key expiry part. KEY_EXPIRY after opening for key expiry: keep waiting.
     * - SIGN_IN (the device was removed or its key expired meanwhile): back, done.
     * - anything else: keep waiting. Past [timeoutMs] or a clock going back: done, nothing shown.
     * - With the app in front nothing is brought back, and the wait ends on the first change.
     */
    fun onStage(stage: TailscaleSetup.Stage, appInFront: Boolean, now: Long): Decision {
        if (!pending) return Decision.NONE
        if (now - since > timeoutMs || now < since) {
            cancel()
            return Decision(done = true)
        }
        return when (stage) {
            TailscaleSetup.Stage.READY -> { cancel(); Decision(!appInFront, TailscaleSetup.Return.READY, true) }
            TailscaleSetup.Stage.SIGN_IN -> { cancel(); Decision(!appInFront, TailscaleSetup.Return.SIGNED_OUT, true) }
            TailscaleSetup.Stage.KEY_EXPIRY -> when {
                goal == TailscaleSetup.Stage.KEY_EXPIRY -> if (appInFront) { cancel(); Decision(done = true) } else Decision.NONE
                appInFront -> { cancel(); Decision(done = true) }
                expirySeen < 0 -> { expirySeen = now; Decision.NONE }
                now - expirySeen >= graceMs -> { cancel(); Decision(true, TailscaleSetup.Return.KEY_EXPIRY, true) }
                else -> Decision.NONE
            }
            else -> Decision.NONE
        }
    }
}

/**
 * 0.7.8: moves onboarding on from the Tailscale step once, when the step turns READY while the
 * user was working on it there (signing in, approving, key expiry). Arriving on the step when it
 * is already ready does not move on: the user sees it green and taps Next. Replaces the 0.5.2
 * one-shot "signed in" flag, which moved on at sign-in, before approval and key expiry.
 */
class AutoAdvance {
    private var working = false
    private var fired = false

    /** The step shows [stage]; true once when it should move on now. */
    fun observe(stage: TailscaleSetup.Stage): Boolean {
        if (TailscaleSetup.isWork(stage)) { working = true; fired = false; return false }
        if (stage == TailscaleSetup.Stage.READY && working && !fired) { fired = true; working = false; return true }
        // STARTING sits between "approved" and "connected" for a moment: still the same work.
        if (stage == TailscaleSetup.Stage.OFF || stage == TailscaleSetup.Stage.UNAVAILABLE || stage == TailscaleSetup.Stage.FAILED) working = false
        return false
    }
}
