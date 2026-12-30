package dev.harshp.mcpgw.features.sudo

import kotlin.math.roundToInt

/**
 * "Log back in without asking" (broker 0.1.6, app 0.7.4; docs/plans/safe-login.md 3.8). Harsh, 26 Dec 13:49 IST: "have a
 * timer setup in the same way we have timer setup for everything, and have a for last option as a dangerous option with
 * a red color... Only when an AI agent asks to be logged into the device does it work."
 *
 * The fourth duration row of the laptop page: Off, 1 h, 4 h, No limit (red: the dangerous one) and the pencil for
 * Custom. While on, a crash log-in that an AI agent asks for through the gateway goes through without a tap: with the
 * password the laptop still holds, else with the one saved on this phone, sent with no fingerprint. With nobody asking,
 * the laptop still waits for Log back in on the phone. Pure, so the unit tests can use it.
 */
object WithoutAsking {
    const val TITLE = "Log back in without asking"
    const val LINE = "After a crash, a chat that asks can log this laptop back in without your tap."
    const val HELP = "Only when an AI agent asks through the gateway (Claude on your phone or tablet, Duet), and only " +
        "after a crash the laptop noticed itself. With no chat asking, the laptop still waits for your Log back in on " +
        "this phone: it never logs in just because it crashed. While this is on, this phone sends your saved password " +
        "for such an ask with no fingerprint, and shows a notification when it does. It turns itself off when the " +
        "time is up."

    /** The one-line plain warning under the row (always shown, in the error colour, like the No limit button). */
    fun danger(friendly: String) = "No limit: any trusted chat can log $friendly in after a crash until you turn this off."

    /** Shown instead of the choices while the crash log-in itself is off at the laptop. */
    const val NEEDS_CRASH_LOGIN = "Turn on Log back in after a crash at the laptop first:"
    const val CRASH_LOGIN_ON = "mcp-gateway-sudo features crash_login on"

    /** The lengths offered for logging back in without asking. */
    sealed interface Choice {
        data object Off : Choice
        data class For(val minutes: Int) : Choice
        data object NoLimit : Choice
    }

    /** The connected group: always these four; any other length through the pencil. */
    val CHOICES: List<Choice> = listOf(Choice.Off, Choice.For(60), Choice.For(240), Choice.NoLimit)

    /** The chip's text. */
    fun label(c: Choice): String = when (c) {
        Choice.Off -> "Off"
        is Choice.For -> Lengths.label(c.minutes)
        Choice.NoLimit -> "No limit"
    }

    /** The chip's test tag. */
    fun tag(c: Choice): String = "crashnoask:" + label(c)

    /** The chip to show as chosen: the length of the period that is running, not a newer setting. */
    fun selected(b: CrashBypass): Choice = when {
        !b.on -> Choice.Off
        b.until == null -> Choice.NoLimit
        b.since != null -> Choice.For(((b.until - b.since) / 60.0).roundToInt())
        else -> b.minutes?.let { Choice.For(it) } ?: Choice.NoLimit
    }

    /** What picking a chip has to do. */
    sealed interface Step {
        data object Nothing : Step
        data object TurnOff : Step
        /** Less time for the running period: applied at once, no password (the laptop counts from the turn-on). */
        data class Shorten(val minutes: Int) : Step
        /** Turning it on, or more time: the dialog with the warning and the password. */
        data class Confirm(val choice: Choice) : Step
    }

    /** That step, from the running period and the chip. */
    fun step(b: CrashBypass, c: Choice): Step = when (c) {
        Choice.Off -> if (b.on) Step.TurnOff else Step.Nothing
        Choice.NoLimit -> if (b.on && b.until == null) Step.Nothing else Step.Confirm(c)
        is Choice.For -> when {
            !b.on -> Step.Confirm(c)
            selected(b) == c -> Step.Nothing
            b.until == null -> Step.Shorten(c.minutes)
            b.since != null && b.since + c.minutes * 60.0 < b.until -> Step.Shorten(c.minutes)
            else -> Step.Confirm(c)
        }
    }

    /** The minutes of a timed choice. */
    fun minutesOf(c: Choice): Int? = (c as? Choice.For)?.minutes

    /** The state line at the top of the card while it is on. */
    fun state(b: CrashBypass, now: Double, duration: (Int) -> String, clock: (Double) -> String): String = when {
        b.until != null -> "On until ${clock(b.until)} (${duration(kotlin.math.ceil(b.until - now).toInt().coerceAtLeast(0))} left)"
        else -> "On with no limit" + (b.since?.let { " · since ${clock(it)}" } ?: "")
    }

    // ---------------------------------------------------------------- the turn-on dialog

    /** The confirmation dialog's title. */
    fun dialogTitle(c: Choice): String = if (c == Choice.NoLimit) "Log back in without asking, with no limit?"
        else "Log back in without asking for ${label(c)}?"

    /** What turning it on means, said before the password is used. */
    fun dialogText(friendly: String, c: Choice): String =
        "If $friendly crashes to the login screen and a chat asks to log it back in, it logs in without your tap. " +
            "This phone sends your saved password for that with no fingerprint while this is on. " +
            "With no chat asking, $friendly still waits for you." +
            if (c == Choice.NoLimit) "" else " It turns itself off after ${label(c)}."

    /** The dialog's confirm button. */
    fun confirmLabel(c: Choice): String = if (c == Choice.NoLimit) "Turn on with no limit" else "Turn on"

    /** The message after turning it on. */
    fun turnedOn(c: Choice, until: Double?, clock: (Double) -> String): String =
        if (c == Choice.NoLimit || until == null) "Logs back in without asking, with no limit, until you turn it off."
        else "Logs back in without asking until ${clock(until)}."

    // ---------------------------------------------------------------- the crash screen and the notification

    /** Who asked for this crash log-in, and what this phone does about it. null = the laptop's own crash watch. */
    fun askedLine(r: PendingRequest, clock: (Double) -> String): String? {
        val who = r.askedBy ?: return null
        val filling = if (r.fillNonce == null) "" else " Log back in without asking is on" +
            (r.bypassUntil?.let { " until ${clock(it)}" } ?: " (no limit)") + ", so this phone sends the saved password by itself."
        return "Asked by $who.$filling"
    }

    /** The notification while this phone fills the password for an agent's ask. */
    fun fillingTitle(laptop: String) = "Logging $laptop back in"

    /** Shown while a chat's ask is being answered without a tap. */
    fun fillingText(r: PendingRequest, clock: (Double) -> String): String =
        "${r.askedBy ?: "A chat"} asked. Log back in without asking is on" +
            (r.bypassUntil?.let { " until ${clock(it)}" } ?: " with no limit") + "."

    /** What happened after sending the saved password. */
    fun fillResult(laptop: String, r: AnswerResult): String = when {
        r.ok -> "$laptop is logging back in."
        r.error == "wrong_password" -> "$laptop did not take the saved password. Turn Log back in without asking on again."
        r.error == "already_logged_in" -> "Someone is already logged in to $laptop, so nothing was done."
        else -> "$laptop was not logged in: ${CrashLogin.errorText(r.error)}"
    }

    /** The broker's error codes in words. */
    fun errorText(e: String?): String = when (e) {
        "feature_off" -> "Log back in after a crash is turned off on this laptop."
        "timer_off" -> "Log back in without asking is off."
        "bad_fill" -> "This request was asked for again; the newer one is answered."
        "not_asked" -> "No chat asked for this log-in."
        else -> CrashLogin.errorText(e)
    }
}
