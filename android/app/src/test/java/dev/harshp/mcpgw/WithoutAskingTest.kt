package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.AnswerResult
import dev.harshp.mcpgw.features.sudo.CrashBypass
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.features.sudo.WithoutAsking
import dev.harshp.mcpgw.features.sudo.WithoutAsking.Choice
import dev.harshp.mcpgw.features.sudo.WithoutAsking.Step
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.7.4, "Log back in without asking" (broker 0.1.6): the row's choices, what a tap does, the broker's JSON, the texts. */
class WithoutAskingTest {
    private val off = CrashBypass(false, null, null, 60)
    private val oneHour = CrashBypass(true, 1000.0, 4600.0, 60)
    private val noLimit = CrashBypass(true, 1000.0, null, null)
    private val clock: (Double) -> String = { "18:00" }

    @Test fun theRowHasFourChoicesAndNoLimitIsLast() {
        assertEquals(listOf("Off", "1 h", "4 h", "No limit"), WithoutAsking.CHOICES.map { WithoutAsking.label(it) })
        assertEquals(Choice.NoLimit, WithoutAsking.CHOICES.last())
        assertEquals("crashnoask:No limit", WithoutAsking.tag(Choice.NoLimit))
    }

    @Test fun theChosenOneIsTheRunningPeriod() {
        assertEquals(Choice.Off, WithoutAsking.selected(off))
        assertEquals(Choice.For(60), WithoutAsking.selected(oneHour))
        assertEquals(Choice.NoLimit, WithoutAsking.selected(noLimit))
        // the setting says 4 h but the running period was 1 h: the chip shows the 1 h that is in effect
        assertEquals(Choice.For(60), WithoutAsking.selected(oneHour.copy(minutes = 240)))
        assertEquals(Choice.For(150), WithoutAsking.selected(CrashBypass(true, 0.0, 9000.0, 150)))
    }

    @Test fun whatATapDoes() {
        assertEquals(Step.Nothing, WithoutAsking.step(off, Choice.Off))
        assertEquals(Step.Confirm(Choice.For(60)), WithoutAsking.step(off, Choice.For(60)))
        assertEquals(Step.Confirm(Choice.NoLimit), WithoutAsking.step(off, Choice.NoLimit))
        assertEquals(Step.TurnOff, WithoutAsking.step(oneHour, Choice.Off))
        assertEquals(Step.Nothing, WithoutAsking.step(oneHour, Choice.For(60)))
        assertEquals(Step.Confirm(Choice.For(240)), WithoutAsking.step(oneHour, Choice.For(240)))    // more time: password
        assertEquals(Step.Shorten(30), WithoutAsking.step(oneHour, Choice.For(30)))                   // less: no password
        assertEquals(Step.Confirm(Choice.NoLimit), WithoutAsking.step(oneHour, Choice.NoLimit))
        assertEquals(Step.Nothing, WithoutAsking.step(noLimit, Choice.NoLimit))
        assertEquals(Step.Shorten(240), WithoutAsking.step(noLimit, Choice.For(240)))
        assertEquals(Step.TurnOff, WithoutAsking.step(noLimit, Choice.Off))
    }

    @Test fun theBrokersJson() {
        val i = SudoJson.info(JSONObject("""{"version":"0.1.6","bypass":{"on":false},"features":{"crash_login":true},
            "crash_login":{"available":true,"bypass":{"on":true,"since":1000,"until":4600,"minutes":60}}}"""))
        assertTrue(i.crashLoginOn)
        assertEquals(oneHour, i.crashBypass)
        val nl = SudoJson.info(JSONObject("""{"crash_login":{"bypass":{"on":true,"since":1000,"until":null,"minutes":"none"}}}"""))
        assertEquals(CrashBypass(true, 1000.0, null, null), nl.crashBypass)
        assertFalse(nl.crashLoginOn)
        // off: no since or until, whatever the broker sends
        assertEquals(CrashBypass(false, null, null, 60),
            SudoJson.info(JSONObject("""{"crash_login":{"bypass":{"on":false,"since":5,"until":9,"minutes":60}}}""")).crashBypass)
        // an older broker: no row
        assertNull(SudoJson.info(JSONObject("""{"version":"0.1.5","crash_login":{"available":true}}""")).crashBypass)
    }

    @Test fun pendingCarriesWhoAskedAndTheFill() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"c1","action":"crash-login","cmd":"[log back in after a crash]",
            "requested_at":1,"expires_at":601,"needs_password":true,"nonce":"ab","asked_by":"claude-code #c12c3e",
            "fill_nonce":"ff","bypass_until":4600}]}"""))[0]
        assertEquals("claude-code #c12c3e", r.askedBy)
        assertEquals("ff", r.fillNonce)
        assertEquals(4600.0, r.bypassUntil!!, 0.0)
        val watch = SudoJson.pending(JSONObject("""{"requests":[{"id":"c2","action":"crash-login","asked_by":null,"fill_nonce":null}]}"""))[0]
        assertNull(watch.askedBy); assertNull(watch.fillNonce)
        assertNull(WithoutAsking.askedLine(watch, clock))           // the crash watch asked: no line
        assertEquals("Asked by claude-code #c12c3e. Log back in without asking is on until 18:00, so this phone sends the " +
            "saved password by itself.", WithoutAsking.askedLine(r, clock))
        assertEquals("Asked by claude-code #c12c3e.", WithoutAsking.askedLine(r.copy(fillNonce = null), clock))
    }

    @Test fun bodies() {
        assertEquals("""{"action":"on","minutes":60,"password":"pw"}""".let { JSONObject(it).toMap() },
            SudoJson.crashBypassOnBody(60, "pw").toMap())
        assertEquals(mapOf("action" to "on", "minutes" to "none"), SudoJson.crashBypassOnBody(null, null).toMap())
        assertEquals(mapOf("id" to "c1", "fill_nonce" to "ff", "password" to "pw"), SudoJson.crashFillBody("c1", "ff", "pw").toMap())
    }

    @Test fun thePlainWarningAndTheDialog() {
        assertEquals("No limit: any trusted chat can log Main laptop in after a crash until you turn this off.",
            WithoutAsking.danger("Main laptop"))
        assertEquals("Log back in without asking, with no limit?", WithoutAsking.dialogTitle(Choice.NoLimit))
        assertEquals("Log back in without asking for 4 h?", WithoutAsking.dialogTitle(Choice.For(240)))
        assertTrue(WithoutAsking.dialogText("Main laptop", Choice.For(60)).endsWith("It turns itself off after 1 h."))
        assertTrue(WithoutAsking.dialogText("Main laptop", Choice.NoLimit).contains("still waits for you"))
        assertEquals("Turn on with no limit", WithoutAsking.confirmLabel(Choice.NoLimit))
        assertEquals("Logs back in without asking until 18:00.", WithoutAsking.turnedOn(Choice.For(60), 4600.0, clock))
        assertEquals("On until 18:00 (1 h left)", WithoutAsking.state(oneHour, 1000.0, { "1 h" }, clock))
        assertEquals("On with no limit · since 18:00", WithoutAsking.state(noLimit, 1000.0, { "" }, clock))
    }

    @Test fun fillResults() {
        assertEquals("Main laptop is logging back in.", WithoutAsking.fillResult("Main laptop", AnswerResult(true, null)))
        assertTrue(WithoutAsking.fillResult("Main laptop", AnswerResult(false, "wrong_password")).contains("did not take"))
        for (e in listOf("already_answered", "not_found", "expired", "already_logged_in", "timer_off", "not_asked"))
            assertTrue(e, WithoutAsking.fillDone(AnswerResult(false, e)))
        assertFalse(WithoutAsking.fillDone(AnswerResult(false, "network error")))
    }

    private fun JSONObject.toMap(): Map<String, Any?> = keys().asSequence().associateWith { get(it) }
}
