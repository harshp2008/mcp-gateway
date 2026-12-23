package dev.harshp.mcpgw.core

/**
 * 0.5.1: the onboarding decisions with no Android types, so `app/src/test` can run them on the JVM.
 * The screens are in ui/OnboardingScreen.kt.
 */
object SetupLogic {

    /** What the Notifications step's button does. */
    enum class NotifyAction { NONE, ASK, OPEN_SETTINGS }

    /**
     * What a tap on "Allow notifications" does. [granted]: notifications can be shown now.
     * Before Android 13 there is no runtime permission: notifications turned off in Settings can
     * only be turned on there. From 13 on, the app always asks Android first (its dialog is the
     * one-tap way); [afterRequest] decides whether settings must open after that.
     */
    fun notifyAction(granted: Boolean, sdk: Int): NotifyAction = when {
        granted -> NotifyAction.NONE
        sdk < 33 -> NotifyAction.OPEN_SETTINGS
        else -> NotifyAction.ASK
    }

    /** A person cannot answer Android's dialog faster than this. */
    const val NO_DIALOG_MS = 500L

    /**
     * After the permission request came back. Android shows its dialog only while the user has
     * not refused it twice ("don't ask again"); after that the request comes back "denied" at once
     * with no dialog, which looked like a dead button. Then (denied, answered in under
     * [NO_DIALOG_MS], and Android would not show a rationale) the app's notification settings are
     * the only way, so they open.
     */
    fun afterRequest(granted: Boolean, answeredInMs: Long, showRationale: Boolean): NotifyAction = when {
        granted -> NotifyAction.NONE
        answeredInMs in 0 until NO_DIALOG_MS && !showRationale -> NotifyAction.OPEN_SETTINGS
        else -> NotifyAction.NONE
    }

    /** Whether a tap on "Sign in" starts a sign-in. */
    enum class SignInGate { GO, OFFLINE, BUSY, ALREADY }

    /**
     * [online]: the phone has a network with internet that is not a VPN (the one the built-in node
     * uses). [busy]: a sign-in is already waiting for its page (a second tap used to queue a second
     * 20-second wait behind the first). [connected]: already signed in.
     */
    fun signInGate(online: Boolean, busy: Boolean, connected: Boolean): SignInGate = when {
        connected -> SignInGate.ALREADY
        busy -> SignInGate.BUSY
        !online -> SignInGate.OFFLINE
        else -> SignInGate.GO
    }

    const val OFFLINE_TEXT = "This device is offline. Turn on Wi-Fi or mobile data, then tap Sign in again."

    /** Text of the top-right button of onboarding step [step] of [steps]; null hides it (the last step has Done). */
    fun skipLabel(step: Int, steps: Int): String? = if (step >= steps - 1) null else "Skip"
}
