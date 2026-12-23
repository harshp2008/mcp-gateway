package dev.harshp.mcpgw.core

/**
 * 0.5.1: the onboarding decisions with no Android types, so `app/src/test` can run them on the JVM.
 * The screens are in ui/OnboardingScreen.kt.
 */
object SetupLogic {

    /** What the Notifications step's button does. */
    enum class NotifyAction { NONE, ASK, OPEN_SETTINGS }

    /**
     * [granted]: notifications can be shown now. [askedBefore]: the app already asked once
     * (saved in prefs). [showRationale]: Activity.shouldShowRequestPermissionRationale.
     *
     * Android shows its "Allow notifications?" dialog only while the user has not refused it twice
     * ("don't ask again"); after that a request returns "denied" at once with no dialog, which
     * looked like a dead button. Then the app's notification settings are the only way.
     * Before Android 13 there is no runtime permission: notifications turned off in Settings can
     * only be turned on there.
     */
    fun notifyAction(granted: Boolean, sdk: Int, askedBefore: Boolean, showRationale: Boolean): NotifyAction = when {
        granted -> NotifyAction.NONE
        sdk < 33 -> NotifyAction.OPEN_SETTINGS
        !askedBefore -> NotifyAction.ASK
        showRationale -> NotifyAction.ASK
        else -> NotifyAction.OPEN_SETTINGS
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
