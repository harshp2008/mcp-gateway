package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.ApproveRule
import dev.harshp.mcpgw.features.sudo.BypassSummary
import dev.harshp.mcpgw.features.sudo.Lengths
import dev.harshp.mcpgw.features.sudo.LogEntry
import dev.harshp.mcpgw.features.sudo.OfflineRule
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.features.sudo.SudoSettings
import dev.harshp.mcpgw.features.sudo.SudoSettings.NoAsk
import dev.harshp.mcpgw.features.sudo.SudoSettings.NoAskStep
import dev.harshp.mcpgw.features.sudo.UndoInfo
import dev.harshp.mcpgw.features.sudo.UndoReply
import dev.harshp.mcpgw.features.sudo.UndoStep
import dev.harshp.mcpgw.features.sudo.UndoSteps
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.TimeZone

/** The app fix's pure rules (0.7.2): Q2 one-tap approve, Q3 lengths, Q6 summary, Q8 offline, rule 15 undo walk. */
class AppFixRulesTest {
    private val utc = TimeZone.getTimeZone("UTC")

    // ---------------------------------------------------------------- Q2: a cut-off command is never one tap

    @Test fun shortCommandIsOneTapEverywhere() {
        assertTrue(ApproveRule.oneTap("apt install ripgrep", measuredOverflow = false))
        assertTrue(ApproveRule.oneTap("apt install ripgrep", measuredOverflow = null))
    }

    @Test fun longOneLineCommand() {
        val cmd = "x".repeat(300)
        assertFalse(ApproveRule.oneTap(cmd, measuredOverflow = false))     // over 240 characters on the card
        assertFalse(ApproveRule.oneTap(cmd, measuredOverflow = null))      // over 120 in a notification
        assertFalse(ApproveRule.oneTap("x".repeat(121), null))
        assertTrue(ApproveRule.oneTap("x".repeat(120), null))
        assertTrue(ApproveRule.oneTap("x".repeat(240), false))
        assertFalse(ApproveRule.oneTap("x".repeat(241), false))
    }

    @Test fun multiLineCommands() {
        val three = "echo a\necho b\necho c"
        assertTrue(ApproveRule.oneTap(three, measuredOverflow = false))     // fits the card's three lines
        assertFalse(ApproveRule.oneTap(three, measuredOverflow = null))     // a notification: any line break
        assertFalse(ApproveRule.oneTap("echo a\necho b\necho c\necho d", false))
        for (br in listOf("\r", "\u2028", "\u2029", "\u0085", "\u000B")) {
            assertFalse(br, ApproveRule.oneTap("echo a${br}rm -rf /", null))
        }
    }

    @Test fun measuredOverflowWins() {
        assertFalse(ApproveRule.oneTap("short but the font is huge", measuredOverflow = true))
    }

    @Test fun veryLongCommand() {
        val cmd = "a".repeat(20_000)
        assertFalse(ApproveRule.oneTap(cmd, false))
        assertFalse(ApproveRule.oneTap(cmd, null))
    }

    @Test fun approveLabels() {
        assertEquals("Approve + trust 12\u00A0h", ApproveRule.approveLabel(720))
        assertEquals("Approve + trust 45\u00A0min", ApproveRule.approveLabel(45))
        assertEquals("Approve + trust 2\u00A0d", ApproveRule.approveLabel(2880))
        assertEquals("Approve", ApproveRule.approveLabel(0))
        assertEquals("Approve", ApproveRule.approveLabel(null))
    }

    @Test fun pendingTrustMinutesFromEitherBroker() {
        val new = SudoJson.pending(JSONObject("""{"requests":[{"id":"r","cmd":"x","chat":"c #1","grant_hours":1,"grant_minutes":45}]}"""))[0]
        assertEquals(45, new.trustMinutes)
        val old = SudoJson.pending(JSONObject("""{"requests":[{"id":"r","cmd":"x","chat":"c #1","grant_hours":12}]}"""))[0]
        assertEquals(720, old.trustMinutes)
        assertTrue(old.grants)
    }

    // ---------------------------------------------------------------- Q3: lengths, custom values

    @Test fun lengthLabels() {
        assertEquals("5 min", Lengths.label(5)); assertEquals("1 h", Lengths.label(60)); assertEquals("2 h 30 min", Lengths.label(150))
        assertEquals("24 h", Lengths.label(1440)); assertEquals("1 d 1 h", Lengths.label(1500)); assertEquals("3 d", Lengths.label(4320))
        assertEquals("7 d", Lengths.label(10080))
    }

    @Test fun rangeChecks() {
        assertNull(Lengths.check(Lengths.Kind.NOASK, 5)); assertNull(Lengths.check(Lengths.Kind.NOASK, 10080))
        assertEquals("Pick 5 minutes to 7 days", Lengths.check(Lengths.Kind.NOASK, 4))
        assertEquals("Pick 5 minutes to 7 days", Lengths.check(Lengths.Kind.NOASK, 10081))
        assertEquals("Pick 5 minutes to 7 days", Lengths.check(Lengths.Kind.NOASK, null))
        assertEquals("Pick 1 minute to 24 hours", Lengths.check(Lengths.Kind.REMEMBER, 1441))
        assertNull(Lengths.check(Lengths.Kind.TRUST, 1))
        assertEquals("Pick 1 minute to 7 days", Lengths.check(Lengths.Kind.TRUST, 0))
    }

    @Test fun parseFields() {
        assertEquals(150, Lengths.parse("", "2", "30"))
        assertEquals(4320, Lengths.parse("3", "", ""))
        assertEquals(0, Lengths.parse("", "", ""))
        assertNull(Lengths.parse("1.5", "", ""))
        assertNull(Lengths.parse("-1", "", ""))
        assertNull(Lengths.parse("", "x", ""))
    }

    @Test fun untilAcrossMidnight() {
        // 23:00 UTC on some day; "Until 07:00" is tomorrow, "Until 23:30" is today
        val now = 1_766_703_600.0      // 2025-12-25 23:00:00 UTC
        assertEquals(now + 8 * 3600, Lengths.untilEnd(now, 7 * 60, utc), 0.001)
        assertEquals(now + 1800, Lengths.untilEnd(now, 23 * 60 + 30, utc), 0.001)
        assertEquals(now + 24 * 3600, Lengths.untilEnd(now, 23 * 60, utc), 0.001)     // the same minute: tomorrow
        assertEquals("Pick a time at least 6 minutes from now", Lengths.checkUntil(now, now + 300))
        assertNull(Lengths.checkUntil(now, now + 360))
        assertEquals(23 * 60, Lengths.minuteOfDay(now, utc))
    }

    @Test fun clockLabels() {
        assertEquals("18:00", Lengths.clockOf(18 * 60, true)); assertEquals("6:00 PM", Lengths.clockOf(18 * 60, false))
        assertEquals("12:05 AM", Lengths.clockOf(5, false)); assertEquals("07:30", Lengths.clockOf(450, true))
    }

    @Test fun rememberedValueRoundTrips() {
        for (c in listOf(Lengths.Custom.For(150), Lengths.Custom.Until(18 * 60))) assertEquals(c, Lengths.decode(Lengths.encode(c)))
        for (bad in listOf(null, "", "m:", "m:0", "u:1440", "x:5", "m5")) assertNull(bad, Lengths.decode(bad))
        assertEquals("custom.Main laptop.noask", Lengths.prefKey("Main laptop", Lengths.Kind.NOASK))
        assertEquals("Until 18:00", Lengths.customLabel(Lengths.Custom.Until(1080), true))
        assertEquals("2 h 30 min", Lengths.customLabel(Lengths.Custom.For(150), true))
    }

    @Test fun brokerErrorWordForWord() {
        assertEquals("Main laptop said: bypass_minutes must be 5..10080 or \"none\"",
            Lengths.brokerError("Main laptop", "bypass_minutes must be 5..10080 or \"none\""))
        assertEquals("Couldn't reach Main laptop. Nothing changed.", Lengths.brokerError("Main laptop", null))
    }

    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private val new015Off = info("""{"bypass":{"on":false},"bypass_hours":2.0,"bypass_minutes":120,"bypass_no_limit":true,"custom_lengths":true,"undo":true}""")

    @Test fun quickChoicesAreTheFourHarshPicked() {
        assertEquals(listOf(NoAsk.Off, NoAsk.Hours(1.0), NoAsk.Hours(4.0), NoAsk.NoLimit), SudoSettings.noAskChoices(new015Off))
        assertEquals(listOf(15, 60, 720, 0), SudoSettings.REMEMBER_CHOICES)
        assertEquals(listOf(0, 60, 720, 1440), SudoSettings.TRUST_CHOICES)
        assertTrue(new015Off.customLengths); assertTrue(new015Off.undoOk)
    }

    @Test fun cardsOfATotal() {
        assertEquals(Triple(0, 2, 30), Lengths.parts(Lengths.Kind.NOASK, 150))
        assertEquals(Triple(2, 0, 0), Lengths.parts(Lengths.Kind.TRUST, 2880))
        // no days card where the range ends at a day: the hours say 24
        assertEquals(Triple(0, 24, 0), Lengths.parts(Lengths.Kind.REMEMBER, 1440))
        assertTrue(Lengths.Kind.NOASK.hasDays); assertTrue(Lengths.Kind.TRUST.hasDays); assertFalse(Lengths.Kind.REMEMBER.hasDays)
        assertEquals(listOf("days", "hours", "minutes"), Lengths.Part.entries.map { it.word })
    }

    @Test fun steppersMoveByOneAndByFiveMinutes() {
        fun step(total: Int, part: Lengths.Part, up: Boolean, kind: Lengths.Kind = Lengths.Kind.NOASK) = Lengths.step(kind, total, part, up)
        assertEquals(120, step(60, Lengths.Part.HOURS, true))
        assertEquals(1500, step(60, Lengths.Part.DAYS, true))
        assertEquals(65, step(60, Lengths.Part.MINUTES, true))
        assertEquals(55, step(60, Lengths.Part.MINUTES, false))
        // a typed minute snaps to the next multiple of five
        assertEquals(10, step(7, Lengths.Part.MINUTES, true))
        assertEquals(5, step(7, Lengths.Part.MINUTES, false))
    }

    @Test fun steppersStayInTheRange() {
        val t = Lengths.Kind.TRUST
        assertEquals(5, Lengths.step(Lengths.Kind.NOASK, 5, Lengths.Part.MINUTES, false))
        assertEquals(1, Lengths.step(t, 5, Lengths.Part.MINUTES, false))
        assertEquals(5, Lengths.step(t, 1, Lengths.Part.MINUTES, true))
        assertEquals(10080, Lengths.step(t, 10080, Lengths.Part.DAYS, true))
        assertEquals(10080, Lengths.step(t, 9000, Lengths.Part.DAYS, true))
        assertEquals(1440, Lengths.step(Lengths.Kind.REMEMBER, 1440, Lengths.Part.HOURS, true))
        // − on an empty card must not wipe the others: 30 minutes, "less hours" and "less days" change nothing
        assertEquals(30, Lengths.step(t, 30, Lengths.Part.HOURS, false))
        assertEquals(90, Lengths.step(t, 90, Lengths.Part.DAYS, false))
        assertEquals(30, Lengths.step(t, 90, Lengths.Part.HOURS, false))
        // every step from every edge stays inside
        for (kind in Lengths.Kind.entries) for (from in listOf(0, kind.min, kind.max, kind.max + 500)) {
            for (part in Lengths.Part.entries) for (up in listOf(true, false)) {
                val to = Lengths.step(kind, from, part, up)
                assertTrue("$kind $from $part $up -> $to", to == from || to in kind.min..kind.max)
            }
        }
    }

    @Test fun theOldHelperNoteGivesTheExactStep() {
        assertEquals("Custom needs the newer sudo helper. On Main laptop, run twice:",
            SudoSettings.oldHelperNote("Main laptop", "0.1.3"))
        assertEquals("Custom needs the newer sudo helper. On Main laptop, run:",
            SudoSettings.oldHelperNote("Main laptop", "0.1.4"))
        assertTrue(SudoSettings.oldHelperNote("x", "").contains("run twice"))
        assertEquals("mcp-gateway-sudo self-update main", SudoSettings.SELF_UPDATE)
    }

    @Test fun untilSelectedAndTapped() {
        val until = 1_766_703_600.0 + 3600     // 00:00 UTC
        val onUntil = info("""{"bypass":{"on":true,"ready":true,"until":$until,"since":1766703600,"by_end":true},"bypass_hours":2,"bypass_no_limit":true,"custom_lengths":true}""")
        assertEquals(NoAsk.Until(0), SudoSettings.noAskSelected(onUntil, utc))
        assertEquals(NoAskStep.Confirm(NoAsk.Until(18 * 60)), SudoSettings.noAskStep(new015Off, NoAsk.Until(18 * 60)))
        assertEquals(NoAskStep.Confirm(NoAsk.Until(60)), SudoSettings.noAskStep(onUntil, NoAsk.Until(60)))
        // a length that ends the "until" period sooner applies at once; a later one needs the gate
        assertEquals(NoAskStep.Shorten(0.5), SudoSettings.noAskStep(onUntil, NoAsk.Hours(0.5)))
        assertEquals(NoAskStep.Confirm(NoAsk.Hours(4.0)), SudoSettings.noAskStep(onUntil, NoAsk.Hours(4.0)))
        assertEquals("Until 6:00 PM", SudoSettings.noAskLabel(NoAsk.Until(1080), is24h = false))
    }

    // ---------------------------------------------------------------- Q8: offline at the top only if recent

    @Test fun offlineAtTop() {
        val now = 100_000.0
        assertTrue(OfflineRule.atTop(now, now))
        assertTrue(OfflineRule.atTop(now, now - 59 * 60))
        assertFalse(OfflineRule.atTop(now, now - 60 * 60))
        assertFalse(OfflineRule.atTop(now, now - 61 * 60))
        assertFalse(OfflineRule.atTop(now, null))
        assertFalse(OfflineRule.atTop(now, 0.0))
        assertTrue(OfflineRule.atTop(now, now + 10 * 60))      // clock set back 10 min: still recent
        assertFalse(OfflineRule.atTop(now, now + 2 * 3600))    // set back 2 h: not recent
        assertEquals("Old laptop can't reach you", OfflineRule.headline("Old laptop"))
        assertEquals("Offline since 10:58. Its requests wait there.", OfflineRule.supporting("10:58"))
        assertEquals("Offline since yesterday 21:10", OfflineRule.greyLine("yesterday 21:10"))
    }

    // ---------------------------------------------------------------- Q6: one summary per computer

    @Test fun summaryText() {
        assertEquals("Main laptop: 40 ran without asking", BypassSummary.title("Main laptop", 40))
        val clock = { _: Double -> "15:40" }
        val noLimit = info("""{"bypass":{"on":true,"ready":true,"until":null}}""")
        val timed = info("""{"bypass":{"on":true,"ready":true,"until":5000}}""")
        val untilT = info("""{"bypass":{"on":true,"ready":true,"until":5000,"by_end":true}}""")
        assertEquals("Not asking · no limit", BypassSummary.summary(noLimit, clock))
        assertEquals("Not asking · ends 15:40", BypassSummary.summary(timed, clock))
        assertEquals("Not asking · until 15:40", BypassSummary.summary(untilT, clock))
        val recent = (1..7).map { "echo $it" }
        assertEquals(listOf("echo 7", "echo 6", "echo 5", "echo 4", "echo 3"), BypassSummary.lines(recent))
        val long = BypassSummary.one("a".repeat(100) + "\nb")
        assertEquals(60, long.length); assertTrue(long.endsWith("…")); assertFalse(long.contains("\n"))
        assertEquals("Bypass ended at 15:40 · 40 ran", BypassSummary.ended("15:40", 40))
        assertEquals("Watching 2 computers · Main laptop not asking (no limit)",
            BypassSummary.watching(2, listOf("Main laptop" to noLimit), clock))
        assertEquals("Watching 1 computer", BypassSummary.watching(1, emptyList(), clock))
    }

    @Test fun counterParsed() {
        val i = info("""{"bypass":{"on":true,"ready":true,"until":null,"since":10,"ran":40,"recent":["a","b"],"last":{"ended":5,"ran":3,"recent":["z"]}}}""")
        assertEquals(40, i.bypassRan); assertEquals(listOf("a", "b"), i.bypassRecent); assertEquals(3, i.bypassLast?.ran)
        assertEquals(10.0, i.bypassSince!!, 0.0)
    }

    // ---------------------------------------------------------------- rule 15: the undo walk

    private fun undo(vararg by: String) = UndoInfo("t", 0.0, by.mapIndexed { i, b -> UndoStep(i + 1, b, "step ${i + 1}") })

    @Test fun twoStepWalk() {
        // Turn off: the follow-up first, then the user's own action; redo the other way; then nothing
        var u = UndoSteps(undo("auto", "you"))
        assertEquals("Undo", u.action); assertEquals(1 to false, u.next())
        u = u.afterUndo(); assertEquals("Undo", u.action); assertEquals(2 to false, u.next())
        u = u.afterUndo(); assertEquals("Redo", u.action); assertEquals(2 to true, u.next())
        u = u.afterRedo(); assertEquals("Redo", u.action); assertEquals(1 to true, u.next())
        u = u.afterRedo(); assertNull(u.action); assertNull(u.next())
    }

    @Test fun oneStepWalk() {
        var u = UndoSteps(undo("you"))
        assertEquals(1 to false, u.next())
        u = u.afterUndo(); assertEquals(1 to true, u.next()); assertEquals("Redo", u.action)
        u = u.afterRedo(); assertNull(u.action)
    }

    @Test fun undoParsedFromAnAnswer() {
        val r = SudoJson.result(JSONObject("""{"ok":true,"undo":{"token":"ab","expires":9,"steps":[{"step":1,"by":"auto","text":"Password back"},{"step":2,"by":"you","text":"Turned off"}],"cannot_undo":"The command already ran and can't be undone."}}"""))
        val u = r.undo!!
        assertEquals("ab", u.token); assertEquals(listOf("auto", "you"), u.steps.map { it.by })
        assertEquals("The command already ran and can't be undone.", u.cannotUndo)
        assertNull(SudoJson.result(JSONObject("""{"ok":true}""")).undo)            // an older broker: no Undo
        assertNull(SudoJson.result(JSONObject("""{"ok":true,"undo":{"token":"x","steps":[]}}""")).undo)
    }

    @Test fun refusalSaysWhyPlainly() {
        assertEquals("Bypass would have ended at 15:40: can't be undone.",
            UndoSteps.refusal(UndoReply(false, "undo_past", "Bypass would have ended at 15:40: can't be undone.", null, null)))
        assertEquals("Too late to undo.", UndoSteps.refusal(UndoReply(false, "undo_expired", null, null, null)))
    }

    // ---------------------------------------------------------------- bug B2: History's words for own changes

    @Test fun historySaysYouForYourOwnChanges() {
        assertEquals("You", SudoSettings.howLabel(LogEntry(0.0, "[bypass turned off]", "phone", null)))
        assertEquals("You", SudoSettings.howLabel(LogEntry(0.0, "[you undid: turned off not asking]", "phone", null)))
        assertEquals("Asked you", SudoSettings.howLabel(LogEntry(0.0, "apt update", "phone", 0)))
        assertEquals("Ran without asking", SudoSettings.howLabel(LogEntry(0.0, "apt update", "bypass", 0)))
    }
}
