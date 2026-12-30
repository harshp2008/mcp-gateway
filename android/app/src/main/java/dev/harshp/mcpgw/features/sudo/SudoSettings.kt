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

    // 0.7.2 (Q5): one line under each title; the full text above is behind the (i).
    const val REMEMBER_LINE = "So approving is one tap. Never saved to disk."
    const val NOASK_LINE = "Every chat's sudo runs at once until the time is up."
    const val TRUST_LINE = "Later commands from a chat you approved run without asking."

    const val TRUST_TITLE = "Trust a chat after one approval for"
    const val TRUST_HELP = "After you approve one command from a chat, later commands from that chat run without " +
        "asking for this long, as long as the laptop still remembers your password. It never covers a reboot."

    // 0.7.1: an empty list says why it is empty, so it cannot read as data lost in an update.
    const val NO_CHATS = "No chat trusted yet on this computer."
    const val CHATS_FAILED = "Couldn't load the trusted chats. Trying again."

    /** Under [NO_CHATS]: how a chat gets there. With trust off, approving trusts nothing. */
    fun noChatsHow(minutes: Int): String =
        if (minutes > 0) "A chat is trusted after you approve one of its commands."
        else "Pick a time above; then approving a command trusts its chat."

    // ------------------------------------------------------------------ remember my password (cache_minutes)

    /** Minutes; 0 = until restart. The broker accepts 0..1440. */
    val REMEMBER_CHOICES = listOf(15, 60, 720, 0)

    /** The text for a "remember my password for" length. */
    fun rememberLabel(minutes: Int): String =
        if (minutes <= 0) "Until restart" else Lengths.label(minutes)

    /** The label inside the button group, short enough for five in one row (Harsh, 26 Dec: "Restart"). */
    fun rememberShort(minutes: Int): String = when {
        minutes <= 0 -> "Restart"
        minutes == 15 -> "15 m"
        else -> Lengths.label(minutes)
    }

    // ------------------------------------------------------------------ a sudo helper too old for Custom

    /** The exact update step, shown on its own line under [oldHelperNote]. */
    const val SELF_UPDATE = "mcp-gateway-sudo self-update main"

    /** Said on each duration row where the broker cannot take any length (older than 0.1.5), above [SELF_UPDATE]. */
    fun oldHelperNote(friendly: String, version: String): String {
        val parts = version.split('.').map { it.toIntOrNull() ?: 0 }
        val v = parts.getOrElse(0) { 0 } * 1_000_000 + parts.getOrElse(1) { 0 } * 1000 + parts.getOrElse(2) { 0 }
        // brokers before 0.1.4 update only one of their two files on the first run
        val twice = if (v < 1004) " twice" else ""
        return "Custom needs the newer sudo helper. On $friendly, run$twice:"
    }

    // ------------------------------------------------------------------ don't ask me (bypass + bypass_hours)

    /** One chip of "Don't ask me for". */
    sealed interface NoAsk {
        data object Off : NoAsk
        data class Hours(val hours: Double) : NoAsk
        data object NoLimit : NoAsk
        /** 0.7.2 (broker 0.1.5): until the next time the clock shows this minute of the day. */
        data class Until(val minuteOfDay: Int) : NoAsk
    }

    /** 0.7.2 (Harsh, Q3): Off, 1 h, 4 h, No limit; any other length through the pencil (Custom time). */
    val NOASK_HOURS = listOf(1.0, 4.0)

    /** Broker 0.1.0 has no time limit: it can only be off, or on until turned off. */
    fun hasTimeLimit(info: SudoInfo): Boolean = info.bypassHours != null || info.bypassNoLimit

    /** The connected button group: always these (No limit only when the broker offers it). */
    fun noAskChoices(info: SudoInfo): List<NoAsk> {
        if (!hasTimeLimit(info)) return listOf(NoAsk.Off, NoAsk.NoLimit)
        val noLimit = info.bypassNoLimitOk || (info.bypassOn && info.bypassUntil == null)
        return listOf<NoAsk>(NoAsk.Off) + NOASK_HOURS.map { NoAsk.Hours(it) } + if (noLimit) listOf(NoAsk.NoLimit) else emptyList()
    }

    /** A custom length as a "without asking" choice. */
    fun toNoAsk(c: Lengths.Custom): NoAsk = when (c) {
        is Lengths.Custom.For -> NoAsk.Hours(c.minutes / 60.0)
        is Lengths.Custom.Until -> NoAsk.Until(c.minuteOfDay)
    }

    /** The chip to show as chosen. null = on with an end, but the setting no longer says which length. */
    fun noAskSelected(info: SudoInfo, zone: java.util.TimeZone = java.util.TimeZone.getDefault()): NoAsk? = when {
        !info.bypassOn -> NoAsk.Off
        info.bypassUntil == null -> NoAsk.NoLimit
        info.bypassByEnd -> NoAsk.Until(Lengths.minuteOfDay(info.bypassUntil, zone))
        else -> info.bypassHours?.let { NoAsk.Hours(it) }
    }

    /** The text for a "without asking" choice. */
    fun noAskLabel(choice: NoAsk, is24h: Boolean = true): String = when (choice) {
        NoAsk.Off -> "Off"
        is NoAsk.Hours -> BypassLimit.label(choice.hours)
        NoAsk.NoLimit -> "No limit"
        is NoAsk.Until -> "Until " + Lengths.clockOf(choice.minuteOfDay, is24h)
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

    /** What picking that choice has to do now. */
    fun noAskStep(info: SudoInfo, choice: NoAsk): NoAskStep {
        val on = info.bypassOn
        return when (choice) {
            NoAsk.Off -> if (on) NoAskStep.TurnOff else NoAskStep.Nothing
            NoAsk.NoLimit -> if (on && info.bypassUntil == null) NoAskStep.Nothing else NoAskStep.Confirm(choice)
            // "until a time" always starts a new period, so it goes through the warning and the password
            is NoAsk.Until -> if (on && noAskSelected(info) == choice) NoAskStep.Nothing else NoAskStep.Confirm(choice)
            is NoAsk.Hours -> {
                val set = info.bypassHours
                when {
                    !on -> NoAskStep.Confirm(choice)
                    info.bypassUntil == null -> if (hasTimeLimit(info)) NoAskStep.Shorten(choice.hours) else NoAskStep.Nothing
                    // an "until a time" period: a length that ends it sooner is applied at once, a later one confirms
                    info.bypassByEnd -> if ((info.bypassSince ?: 0.0) + choice.hours * 3600 < info.bypassUntil)
                        NoAskStep.Shorten(choice.hours) else NoAskStep.Confirm(choice)
                    set == choice.hours -> NoAskStep.Nothing
                    set != null && choice.hours < set -> NoAskStep.Shorten(choice.hours)
                    else -> NoAskStep.Confirm(choice)
                }
            }
        }
    }

    // ------------------------------------------------------------------ trust a chat (chat_grant_hours)

    /** 0.7.2: minutes; 0 = off. Off, 1 h, 12 h, 24 h; any other length through the pencil (broker 0.1.5). */
    val TRUST_CHOICES = listOf(0, 60, 720, 1440)

    /** The text for a "trust this chat for" length. */
    fun trustLabel(minutes: Int): String = if (minutes <= 0) "Off" else Lengths.label(minutes)

    // ------------------------------------------------------------------ history

    private val OLD_WORDS = listOf(
        "[approval window set to " to "[remember my password for: ",
        "[bypass length set to " to "[don't ask me for: ",
        "[per-chat approval set to " to "[trust a chat for: ",
    )

    private const val REVOKED = "[per-chat approval revoked ("

    /**
     * History's "how" words. Bug B2 (design review): a change the user made on the phone ("[bypass turned off]",
     * "[you undid: ...]") said "Asked you"; only a command the phone approved was asked.
     */
    fun howLabel(e: LogEntry): String = when (e.how) {
        "phone" -> if (e.cmd.startsWith("[") && e.cmd.endsWith("]") && e.exitCode == null) "You" else "Asked you"
        "cached" -> "One tap"
        "bypass" -> "Ran without asking"
        "denied" -> "Denied"
        "expired" -> "Expired"
        "chat" -> "Chat allowed"
        "timer" -> "Time limit"     // v0.4.1: bypass turned itself off (or got its limit after an update)
        "blocked" -> "Blocked"
        // Claude Code permission prompts (docs/PERMISSIONS.md)
        "allowed" -> "You allowed"
        "withdrawn" -> "Withdrawn"
        "settled" -> "Answered on the computer"
        else -> e.how
    }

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
