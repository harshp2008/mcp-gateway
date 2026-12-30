package dev.harshp.mcpgw.features.sudo

/**
 * The app fix's rules (0.7.2, spec docs/design/2026-12-25_app-fix-spec.md), each one pure so the unit tests can use
 * it without a UI: when one tap may approve, when an offline computer goes to the top of Home, the walk through
 * Undo and Redo, and the words of the one summary notification per computer during bypass.
 */

/**
 * Q2, security: **a command that is not shown whole cannot be approved in one tap.** "Shown whole" is decided where it
 * is shown. The Home card measures its text ([measuredOverflow] true/false); a notification cannot be measured
 * ([measuredOverflow] null), so there the rule is by size.
 */
object ApproveRule {
    /** The Home card shows the command in at most this many lines. */
    const val CARD_MAX_LINES = 3
    const val CARD_MAX_CHARS = 240
    /** A notification: about what its collapsed and expanded text show on a phone. */
    const val NOTIFICATION_MAX_CHARS = 120

    private val LINE_BREAK = Regex("[\r\n\u000B\u000C\u0085\u2028\u2029]")

    /** How many lines a command has. */
    fun lines(command: String): Int = command.split(LINE_BREAK).size

    /** May this command be approved without opening it? Only if all of it can be seen. */
    fun oneTap(command: String, measuredOverflow: Boolean?): Boolean = when (measuredOverflow) {
        null -> command.length <= NOTIFICATION_MAX_CHARS && !LINE_BREAK.containsMatchIn(command)
        else -> !measuredOverflow && lines(command) <= CARD_MAX_LINES && command.length <= CARD_MAX_CHARS
    }

    /** The approve-and-trust button: "Approve + trust 12 h" (the length never split over two lines); trust off: "Approve". */
    fun approveLabel(trustMinutes: Int?): String =
        if ((trustMinutes ?: 0) > 0) "Approve + trust ${Lengths.label(trustMinutes!!).replace(' ', '\u00A0')}" else "Approve"

    const val ONLY_THIS = "Only this"
    const val REVIEW = "Review"
}

/**
 * Q8: an offline computer is at the top of Home only if it was online in the last hour; otherwise its card shows a
 * grey line. A phone clock set backwards (the last time online is "in the future") counts the same way, by distance.
 */
object OfflineRule {
    const val RECENT_SECONDS = 3600.0

    /** Is an offline computer's card still shown first (it was online a moment ago)? */
    fun atTop(now: Double, lastOnlineAt: Double?): Boolean =
        lastOnlineAt != null && lastOnlineAt > 0 && kotlin.math.abs(now - lastOnlineAt) < RECENT_SECONDS

    /** The offline card's headline. */
    fun headline(friendly: String) = "$friendly can't reach you"

    /** Its second line. */
    fun supporting(since: String?) = (since?.let { "Offline since $it. " } ?: "Offline. ") + "Its requests wait there."

    /** The one grey line for a computer that has been offline for a while. */
    fun greyLine(since: String?) = since?.let { "Offline since $it" } ?: "Offline"
}

/**
 * Rule 15: undo follows who did what. One action = the steps the broker returned, in undo order (its own follow-up
 * first, the user's action last). Each snackbar offers the next step: Undo until all are undone, then Redo, which
 * goes back the other way, then nothing. Any new action on the screen starts a new walk.
 */
data class UndoSteps(val info: UndoInfo, val undone: Int = 0, val redoing: Boolean = false) {
    val total: Int get() = info.steps.size
    val nextUndo: Int? get() = if (!redoing && undone < total) undone + 1 else null
    val nextRedo: Int? get() = if (undone > 0 && (redoing || undone == total)) undone else null

    /** The snackbar's action now: "Undo", "Redo" or null (nothing left). */
    val action: String? get() = when {
        nextUndo != null -> "Undo"
        nextRedo != null -> "Redo"
        else -> null
    }

    /** The step the action sends, and whether it is a redo. */
    fun next(): Pair<Int, Boolean>? = nextUndo?.let { it to false } ?: nextRedo?.let { it to true }

    /** The state after one undo. */
    fun afterUndo() = copy(undone = undone + 1)
    /** The state after one redo. */
    fun afterRedo() = copy(undone = undone - 1, redoing = true)

    companion object {
        /** What a refused undo says: the broker's text when it has one (a time that has passed says so). */
        fun refusal(r: UndoReply): String = r.text ?: when (r.error) {
            "undo_expired" -> "Too late to undo."
            "undo_unknown" -> "Nothing to undo."
            "needs_password" -> "Needs your password."
            else -> "Couldn't undo: ${r.error ?: "network error"}"
        }
    }
}

/** Q6: one updating summary notification per computer while bypass is on, not one per command. */
object BypassSummary {
    const val LINE_MAX = 60

    /** The title of the notification that counts commands run without asking. */
    fun title(friendly: String, ran: Int) = "$friendly: $ran ran without asking"

    /** "Not asking · no limit", "Not asking · ends 15:40", "Not asking · until 18:00". */
    fun summary(info: SudoInfo, clock: (Double) -> String): String {
        val until = info.bypassUntil
        return "Not asking · " + when {
            until == null -> "no limit"
            info.bypassByEnd -> "until ${clock(until)}"
            else -> "ends ${clock(until)}"
        }
    }

    /** The last five commands, newest first, each cut to [LINE_MAX] characters on one line. */
    fun lines(recent: List<String>): List<String> = recent.takeLast(5).reversed().map { one(it) }

    /** A command squeezed onto one line. */
    fun one(cmd: String): String {
        val flat = cmd.replace(Regex("\\s+"), " ").trim()
        return if (flat.length <= LINE_MAX) flat else flat.take(LINE_MAX - 1) + "…"
    }

    /** The line for a bypass that has ended. */
    fun ended(clock: String, ran: Int) = "Bypass ended at $clock · $ran ran"

    /** The watch notification's line: "Watching 2 computers · Main laptop not asking (no limit)". */
    fun watching(count: Int, notAsking: List<Pair<String, SudoInfo>>, clock: (Double) -> String): String {
        val base = "Watching $count computer" + if (count == 1) "" else "s"
        if (notAsking.isEmpty()) return base
        return base + " · " + notAsking.joinToString(", ") { (name, info) ->
            "$name not asking (" + (info.bypassUntil?.let { "until ${clock(it)}" } ?: "no limit") + ")"
        }
    }
}

/**
 * Q2 on the notification: which buttons a request's notification gets. A command that the notification cannot show
 * whole gets **no approve action at all** (the PendingIntent is not even built): Review opens the full request.
 * Android shows at most three actions.
 */
object RequestActions {
    /** The buttons a request's notification can have. */
    enum class Kind { DENY, ONLY_THIS, APPROVE, REVIEW }

    /** Which of them this request gets. */
    fun plan(r: PendingRequest): List<Kind> = when {
        r.isCrash -> emptyList()
        r.isClaude -> listOf(Kind.REVIEW, Kind.DENY)       // Allow only on its screen, with everything it asks on it
        r.isReboot || !ApproveRule.oneTap(r.cmd, measuredOverflow = null) -> listOf(Kind.REVIEW, Kind.DENY)
        r.grants -> listOf(Kind.DENY, Kind.ONLY_THIS, Kind.APPROVE)
        else -> listOf(Kind.DENY, Kind.APPROVE)
    }

    /** What each button says. */
    fun label(r: PendingRequest, k: Kind): String = when (k) {
        Kind.DENY -> "Deny"
        Kind.ONLY_THIS -> ApproveRule.ONLY_THIS
        Kind.APPROVE -> ApproveRule.approveLabel(if (r.grants) r.trustMinutes else 0)
        Kind.REVIEW -> ApproveRule.REVIEW
    }
}

/**
 * Q6, kept by the watcher: what ran without asking on one computer since the summary began. Bypass runs come from
 * the broker's counter (0.1.5) when it has one, otherwise from the log; runs of trusted chats always from the log.
 * A new bypass period (a new start time) starts a new summary.
 */
class RanTally {
    private val entries = ArrayList<LogEntry>()
    var since: Double? = null; private set

    /** New log entries (oldest first); returns true when something was added. */
    fun add(new: List<LogEntry>): Boolean {
        val ran = new.filter { it.how == "bypass" || it.how == "chat" }
        entries.addAll(ran)
        while (entries.size > 50) entries.removeAt(0)
        return ran.isNotEmpty()
    }

    /** A bypass period with another start: forget the old one's runs. */
    fun period(start: Double?) {
        if (start != null && start != since) { since = start; entries.removeAll { it.how == "bypass" && it.time < start } }
    }

    /** Start counting afresh. */
    fun clear() { entries.clear(); since = null }

    /** How many commands ran without asking. */
    fun count(info: SudoInfo?): Int {
        val chats = entries.count { it.how == "chat" }
        val bypass = info?.bypassRan ?: entries.count { it.how == "bypass" }
        return bypass + chats
    }

    /** Newest first, five at most, one line each. */
    fun lines(info: SudoInfo?): List<String> {
        val local = entries.map { it.cmd }
        val recent = if (local.isEmpty()) info?.bypassRecent ?: emptyList() else local
        return BypassSummary.lines(recent)
    }

    val isEmpty: Boolean get() = entries.isEmpty()
}
