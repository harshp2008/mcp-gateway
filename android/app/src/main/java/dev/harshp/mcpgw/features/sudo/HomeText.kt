package dev.harshp.mcpgw.features.sudo

/**
 * The words on the Home screen's cards (0.7.0). Every line is short: nothing there may wrap past three lines on a
 * phone; the rest is on the computer's own screen. Pure, so the unit tests can use it.
 */
object HomeText {
    /** 0.7.1: an empty list says why it is empty, so it cannot read as data lost in an update. */
    const val NO_COMPUTERS = "No computer paired yet on this phone. Add one below."

    /** The connection line of a computer's card. */
    fun connection(online: Boolean?): String = when (online) {
        true -> "Connected"
        false -> "Offline"
        null -> "Checking..."
    }

    /** Whether the computer holds the sudo password now, and for how long. */
    fun password(info: SudoInfo, duration: (Int) -> String): String = when {
        !info.cached -> "No password held"
        info.bypassOn -> "Password held while not asking"
        info.cacheExpiresIn >= 0 -> "Password held, ${duration(info.cacheExpiresIn)} left"
        else -> "Password held until restart"
    }

    /** null when no chat is allowed. */
    fun chats(info: SudoInfo): String? = info.chatGrantsActive?.takeIf { it > 0 }?.let {
        "$it chat" + (if (it == 1) "" else "s") + " allowed without asking"
    }

    /** Under "<computer>: not asking" (0.7.2): "Ends 15:40 (2 h 10 min left)", "Until 18:00 (…)", "No limit · since 09:12". */
    fun bypass(info: SudoInfo, now: Double, duration: (Int) -> String, clock: (Double) -> String): String {
        val until = info.bypassUntil
        return when {
            !info.bypassReady -> "Needs the password again. Tap to fix."
            until != null && info.bypassByEnd -> "Until ${clock(until)} (" +
                duration(kotlin.math.ceil(until - now).toInt().coerceAtLeast(0)) + " left)"
            until != null -> "Ends ${clock(until)} (" + duration(kotlin.math.ceil(until - now).toInt().coerceAtLeast(0)) + " left)"
            info.bypassNoLimitOk -> "No limit" + (info.bypassSince?.let { " · since ${clock(it)}" } ?: "")
            else -> "Until you turn it off"
        }
    }
}
