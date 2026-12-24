package dev.harshp.mcpgw.features.sudo

/**
 * The three sudo settings as the app names and explains them (0.7.0), and what a tap on a choice does. The broker's
 * keys are unchanged: `cache_minutes`, `bypass_hours` (plus the bypass switch) and `chat_grant_hours`. Pure, so the
 * unit tests can use it.
 */
object SudoSettings {
    const val REMEMBER_TITLE = "Remember my password for"
    const val REMEMBER_HELP = "How long the laptop keeps your sudo password in memory, so you only tap Approve " +
        "instead of typing it. It's never saved to disk, so a restart always forgets it."

    const val NOASK_TITLE = "Don't ask me for"
    const val NOASK_HELP = "Every admin command from every chat runs without asking. It turns itself off when the " +
        "time is up."
    const val NOASK_EXAMPLE = "Full bypass: Remember my password for \"Until restart\" and Don't ask me for " +
        "\"No limit\".\nPartial: \"Until restart\" and \"4 h\": nothing asks for 4 hours, then you approve with a tap, " +
        "no password typing."

    const val TRUST_TITLE = "Trust a chat after one approval for"
    const val TRUST_HELP = "After you approve one command from a chat, later commands from that chat run without " +
        "asking for this long, as long as the laptop still remembers your password. It never covers a reboot."

    // 0.7.1: an empty list says why it is empty, so it cannot read as data lost in an update.
    const val NO_CHATS = "No chat trusted yet on this computer."
    const val CHATS_FAILED = "Couldn't load the trusted chats. Trying again."

    /** Under [NO_CHATS]: how a chat gets there. With trust off, approving trusts nothing. */
    fun noChatsHow(hours: Int): String =
        if (hours > 0) "A chat is trusted after you approve one of its commands."
        else "Pick a time above; then approving a command trusts its chat."

    // ------------------------------------------------------------------ remember my password (cache_minutes)

    /** Minutes; 0 = until restart. The broker accepts 0..1440. */
    val REMEMBER_CHOICES = listOf(15, 60, 720, 0)

    /** A length set elsewhere (5 min from an older app) keeps its own chip; "Until restart" stays last. */
    fun rememberChoices(current: Int?): List<Int> =
        if (current == null || current in REMEMBER_CHOICES) REMEMBER_CHOICES
        else (REMEMBER_CHOICES - 0 + current).sorted() + 0

    fun rememberLabel(minutes: Int): String =
        if (minutes <= 0) "Until restart" else BypassLimit.label(minutes / 60.0)

    // ------------------------------------------------------------------ don't ask me (bypass + bypass_hours)

    /** One chip of "Don't ask me for". */
    sealed interface NoAsk {
        data object Off : NoAsk
        data class Hours(val hours: Double) : NoAsk
        data object NoLimit : NoAsk
    }

    val NOASK_HOURS = listOf(0.5, 1.0, 4.0, 24.0)

    /** Broker 0.1.0 has no time limit: it can only be off, or on until turned off. */
    fun hasTimeLimit(info: SudoInfo): Boolean = info.bypassHours != null || info.bypassNoLimit

    fun noAskChoices(info: SudoInfo): List<NoAsk> {
        if (!hasTimeLimit(info)) return listOf(NoAsk.Off, NoAsk.NoLimit)
        var hours = NOASK_HOURS
        // A running period of another length (2 h is the broker's default, and older apps offer it) gets its own chip.
        val running = info.bypassHours
        if (info.bypassOn && info.bypassUntil != null && running != null && running !in hours) {
            hours = (hours + running).sorted()
        }
        val noLimit = info.bypassNoLimitOk || (info.bypassOn && info.bypassUntil == null)
        return listOf<NoAsk>(NoAsk.Off) + hours.map { NoAsk.Hours(it) } + if (noLimit) listOf(NoAsk.NoLimit) else emptyList()
    }

    /** The chip to show as chosen. null = on with an end, but the setting no longer says which length. */
    fun noAskSelected(info: SudoInfo): NoAsk? = when {
        !info.bypassOn -> NoAsk.Off
        info.bypassUntil == null -> NoAsk.NoLimit
        else -> info.bypassHours?.let { NoAsk.Hours(it) }
    }

    fun noAskLabel(choice: NoAsk): String = when (choice) {
        NoAsk.Off -> "Off"
        is NoAsk.Hours -> BypassLimit.label(choice.hours)
        NoAsk.NoLimit -> "No limit"
    }

    /** What a tap on a chip does. */
    sealed interface NoAskStep {
        data object Nothing : NoAskStep
        data object TurnOff : NoAskStep
        /** Less time: applied at once (no password needed). The broker counts it from when bypass was turned on. */
        data class Shorten(val hours: Double) : NoAskStep
        /** More time, or turning it on: the warning, the countdown and the password; a new period starts then. */
        data class Confirm(val choice: NoAsk) : NoAskStep
    }

    fun noAskStep(info: SudoInfo, choice: NoAsk): NoAskStep {
        val on = info.bypassOn
        return when (choice) {
            NoAsk.Off -> if (on) NoAskStep.TurnOff else NoAskStep.Nothing
            NoAsk.NoLimit -> if (on && info.bypassUntil == null) NoAskStep.Nothing else NoAskStep.Confirm(choice)
            is NoAsk.Hours -> {
                val set = info.bypassHours
                when {
                    !on -> NoAskStep.Confirm(choice)
                    info.bypassUntil == null -> if (hasTimeLimit(info)) NoAskStep.Shorten(choice.hours) else NoAskStep.Nothing
                    set == choice.hours -> NoAskStep.Nothing
                    set != null && choice.hours < set -> NoAskStep.Shorten(choice.hours)
                    else -> NoAskStep.Confirm(choice)
                }
            }
        }
    }

    // ------------------------------------------------------------------ trust a chat (chat_grant_hours)

    /** Hours; 0 = off. The broker accepts 0..168, default 12. */
    val TRUST_CHOICES = listOf(0, 1, 4, 12, 24, 168)

    fun trustChoices(current: Int): List<Int> =
        if (current in TRUST_CHOICES) TRUST_CHOICES else (TRUST_CHOICES + current).sorted()

    fun trustLabel(hours: Int): String = when {
        hours <= 0 -> "Off"
        hours == 168 -> "7 days"
        else -> "$hours h"
    }

    // ------------------------------------------------------------------ history

    private val OLD_WORDS = listOf(
        "[approval window set to " to "[remember my password for: ",
        "[bypass length set to " to "[don't ask me for: ",
        "[per-chat approval set to " to "[trust a chat for: ",
    )

    private const val REVOKED = "[per-chat approval revoked ("

    /** The broker's log lines about these settings, in the app's words (old entries and old brokers included). */
    fun historyText(cmd: String): String {
        if (cmd.startsWith(REVOKED)) return "[chat trust revoked (" + cmd.removePrefix(REVOKED)
        val (old, new) = OLD_WORDS.firstOrNull { cmd.startsWith(it.first) && cmd.endsWith("]") } ?: return cmd
        var value = cmd.removePrefix(old).removeSuffix("]")
        if (value == "until off min") value = "until restart"      // the broker writes this for 0
        // the broker writes minutes: "720 min" reads as the chip does, "12 h"
        value.removeSuffix(" min").toIntOrNull()?.let { if (value.endsWith(" min")) value = rememberLabel(it) }
        return "$new$value]"
    }
}
