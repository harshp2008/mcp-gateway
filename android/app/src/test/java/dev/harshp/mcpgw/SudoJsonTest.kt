package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.BypassLimit
import dev.harshp.mcpgw.features.sudo.LogEntry
import dev.harshp.mcpgw.features.sudo.SudoJson
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** v0.4 per-chat fields (docs/SUDO.md), and that an older broker without them still parses. */
class SudoJsonTest {

    @Test fun pendingOldBrokerHasNoChatFields() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"a1","cmd":"apt update","cwd":"/","requested_at":1,"expires_at":61,"needs_password":true}]}"""))
        assertEquals(1, r.size)
        assertNull(r[0].chat)
        assertNull(r[0].grantHours)
        assertFalse(r[0].grants)
        assertTrue(r[0].needsPassword)
    }

    @Test fun pendingNewBrokerWithChat() {
        val r = SudoJson.pending(JSONObject("""{"requests":[
            {"id":"a1","cmd":"apt update","cwd":"/","requested_at":1,"expires_at":61,"needs_password":false,"chat":"claude-ai #3f9a1c","grant_hours":12},
            {"id":"a2","cmd":"ls","cwd":"/","needs_password":false,"chat":null,"grant_hours":0},
            {"id":"a3","cmd":"[reboot and log in once]","cwd":"/","action":"reboot-once","needs_password":true,"chat":"claude-ai #3f9a1c","grant_hours":0}
        ]}"""))
        assertEquals("claude-ai #3f9a1c", r[0].chat)
        assertEquals(12, r[0].grantHours)
        assertTrue(r[0].grants)
        assertNull(r[1].chat)
        assertFalse(r[1].grants)
        assertTrue(r[2].isReboot)
        assertFalse(r[2].grants)
    }

    @Test fun rebootNeverGrantsEvenIfBrokerSaysHours() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"r","cmd":"[reboot and log in once]","cwd":"/","chat":"x #1","grant_hours":12}]}"""))
        assertFalse(r[0].grants)
    }

    @Test fun infoOldAndNew() {
        val old = SudoJson.info(JSONObject("""{"device":"main-laptop","version":"0.3","bypass":{"on":false},"cache":{"minutes":15,"cached":false,"expires_in":0}}"""))
        assertNull(old.chatGrantHours)
        assertNull(old.chatGrantsActive)
        val new = SudoJson.info(JSONObject("""{"device":"main-laptop","version":"0.4","bypass":{"on":true,"ready":false},"cache":{"minutes":15},"chat_grants":{"hours":12,"active":2}}"""))
        assertEquals(12, new.chatGrantHours)
        assertEquals(2, new.chatGrantsActive)
        assertTrue(new.bypassOn)
        assertFalse(new.bypassReady)
    }

    // ---- v0.4.1 bypass time limit (broker 0.1.1)

    @Test fun infoOldBrokerHasNoBypassLimit() {
        // 0.1.0 broker: bypass on, no "until", no "bypass_hours" -> the app hides the length and the end
        val old = SudoJson.info(JSONObject("""{"device":"d","version":"0.1.0","bypass":{"on":true,"ready":true,"confirm_after":null,"arm_expires":null},"cache":{"minutes":15,"cached":true,"expires_in":-1},"chat_grants":{"hours":12,"active":0}}"""))
        assertTrue(old.bypassOn)
        assertNull(old.bypassUntil)
        assertNull(old.bypassHours)
    }

    @Test fun infoNewBrokerBypassOn() {
        val n = SudoJson.info(JSONObject("""{"device":"d","version":"0.1.1","bypass":{"on":true,"ready":true,"until":1766600000.5},"bypass_hours":2.0,"cache":{"minutes":15}}"""))
        assertEquals(1766600000.5, n.bypassUntil!!, 0.0)
        assertEquals(2.0, n.bypassHours!!, 0.0)
        // an integer from the broker parses too
        val i = SudoJson.info(JSONObject("""{"bypass":{"on":true,"until":1766600000},"bypass_hours":24}"""))
        assertEquals(24.0, i.bypassHours!!, 0.0)
        assertEquals(1766600000.0, i.bypassUntil!!, 0.0)
    }

    @Test fun infoNewBrokerBypassOffHasNoEnd() {
        val n = SudoJson.info(JSONObject("""{"bypass":{"on":false,"ready":false,"until":null},"bypass_hours":0.5}"""))
        assertFalse(n.bypassOn)
        assertNull(n.bypassUntil)
        assertEquals(0.5, n.bypassHours!!, 0.0)
        // a stale "until" with bypass off is ignored
        assertNull(SudoJson.info(JSONObject("""{"bypass":{"on":false,"until":5},"bypass_hours":2}""")).bypassUntil)
    }

    @Test fun bypassLengthChoicesAndLabels() {
        assertEquals(listOf(0.5, 1.0, 2.0, 4.0, 8.0, 24.0), BypassLimit.CHOICES)
        assertTrue(BypassLimit.DEFAULT_HOURS in BypassLimit.CHOICES)
        assertEquals(listOf("30 min", "1 h", "2 h", "4 h", "8 h", "24 h"), BypassLimit.CHOICES.map { BypassLimit.label(it) })
        assertEquals("1 h 30 min", BypassLimit.label(1.5))
        // every choice is inside the broker's range 0.5..24
        assertTrue(BypassLimit.CHOICES.all { it in 0.5..24.0 })
    }

    // ---- 0.6.0 "No limit" (broker 0.1.2)

    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private val newNoLimitOn = """{"bypass":{"on":true,"ready":true,"until":null},"bypass_hours":"none","bypass_no_limit":true}"""

    @Test fun infoNoLimit() {
        val n = info(newNoLimitOn)
        assertTrue(n.bypassNoLimit)
        assertTrue(n.bypassNoLimitOk)
        assertNull(n.bypassHours)
        assertNull(n.bypassUntil)
        val timed = info("""{"bypass":{"on":false},"bypass_hours":2.0,"bypass_no_limit":true}""")
        assertTrue(timed.bypassNoLimitOk)
        assertFalse(timed.bypassNoLimit)
        assertEquals(2.0, timed.bypassHours!!, 0.0)
    }

    @Test fun noLimitIsHiddenForOlderBrokers() {
        // broker 0.1.1: a time limit but no "No limit"
        val v011 = info("""{"bypass":{"on":false},"bypass_hours":2.0}""")
        assertFalse(v011.bypassNoLimitOk)
        assertEquals(BypassLimit.CHOICES, BypassLimit.choices(v011))
        // broker 0.1.0: no time limit at all, so no chooser
        assertTrue(BypassLimit.choices(info("""{"bypass":{"on":false}}""")).isEmpty())
    }

    @Test fun chooserWithNoLimit() {
        val two = info("""{"bypass_hours":2,"bypass_no_limit":true}""")
        assertEquals(BypassLimit.CHOICES + null, BypassLimit.choices(two))
        assertTrue(BypassLimit.selected(two, 2.0))
        assertFalse(BypassLimit.selected(two, null))
        val none = info(newNoLimitOn)
        assertEquals(BypassLimit.CHOICES + null, BypassLimit.choices(none))
        assertTrue(BypassLimit.selected(none, null))
        assertFalse(BypassLimit.selected(none, 2.0))
        // a length set through the API keeps its own chip, before No limit
        assertEquals(BypassLimit.CHOICES + 3.0 + null, BypassLimit.choices(info("""{"bypass_hours":3,"bypass_no_limit":true}""")))
        assertEquals("No limit", BypassLimit.label(null))
    }

    @Test fun noLimitSettingBody() {
        assertEquals("none", SudoJson.bypassHoursBody(null).get("bypass_hours"))
        assertEquals(4.0, SudoJson.bypassHoursBody(4.0).getDouble("bypass_hours"), 0.0)
        assertTrue(BypassLimit.noLimitWarning("Main").contains("with no tap until you turn bypass off"))
    }

    @Test fun bypassStatusLine() {
        val dur = { s: Int -> "${s}s" }
        val clock = { t: Double -> "@${t.toLong()}" }
        fun line(json: String, now: Double = 1000.0) = BypassLimit.status(info(json), now, dur, clock)
        assertEquals("Off", BypassLimit.status(null, 0.0, dur, clock))
        assertEquals("Off", line("""{"bypass":{"on":false},"bypass_hours":"none","bypass_no_limit":true}"""))
        assertEquals("Bypass on, no limit", line(newNoLimitOn))
        val timed = """{"bypass":{"on":true,"ready":true,"until":1600.5},"bypass_hours":2,"bypass_no_limit":true}"""
        assertEquals("Bypass on, 601s left, turns off at @1600", line(timed))
        assertEquals("Bypass on, 0s left, turns off at @1600", line(timed, 2000.0))
        // a running timed period while the setting is already No limit still shows its end
        assertEquals("Bypass on, 100s left, turns off at @1100",
            line("""{"bypass":{"on":true,"ready":true,"until":1100},"bypass_hours":"none","bypass_no_limit":true}"""))
        // password lost (broker restart)
        assertEquals("Bypass on (no limit), needs the password again",
            line("""{"bypass":{"on":true,"ready":false},"bypass_no_limit":true,"bypass_hours":"none"}"""))
        assertEquals("Bypass on (600s left, turns off at @1600), needs the password again",
            line("""{"bypass":{"on":true,"ready":false,"until":1600},"bypass_hours":2}"""))
        // broker 0.1.0: neither an end nor "no limit"
        assertEquals("Bypass on: sudo runs without asking", line("""{"bypass":{"on":true,"ready":true}}"""))
    }

    @Test fun bypassTimeoutLogEntry() {
        val l = SudoJson.log(JSONObject("""{"entries":[
            {"time":9,"cmd":"[bypass turned off: time limit]","how":"timer","exit_code":null},
            {"time":8,"cmd":"[bypass turned off]","how":"phone","exit_code":null},
            {"time":7,"cmd":"[bypass time limit added: turns off in 2 h]","how":"timer","exit_code":null}
        ]}"""))
        assertEquals(listOf(true, false, false), l.map { BypassLimit.isTimeout(it) })
        // a command that only looks like it, run under bypass, is not a timeout
        assertFalse(BypassLimit.isTimeout(LogEntry(1.0, "[bypass turned off: time limit]", "bypass", 0)))
    }

    @Test fun answerBodyOnlySendsGrantFalseForApproveOnce() {
        assertFalse(SudoJson.answerBody("a", true, null, null).has("grant"))
        assertFalse(SudoJson.answerBody("a", true, null, true).has("grant"))
        assertEquals(false, SudoJson.answerBody("a", true, null, false).get("grant"))
        // Never on a deny.
        assertFalse(SudoJson.answerBody("a", false, null, false).has("grant"))
        assertEquals("pw", SudoJson.answerBody("a", true, "pw", false).getString("password"))
        assertFalse(SudoJson.answerBody("a", true, null, false).has("password"))
    }

    @Test fun answerResultWithGrant() {
        val r = SudoJson.result(JSONObject("""{"ok":true,"chat_grant":{"id":"g1","chat":"claude-ai #3f9a1c","expires":1766600000}}"""))
        assertTrue(r.ok)
        assertEquals("g1", r.chatGrant?.id)
        assertEquals(1766600000.0, r.chatGrant!!.expires, 0.0)
        val e = SudoJson.result(JSONObject("""{"ok":false,"error":"wrong_password","tries_left":2}"""))
        assertEquals("wrong_password", e.error)
        assertEquals(2, e.triesLeft)
        assertNull(e.chatGrant)
    }

    @Test fun grantsList() {
        val g = SudoJson.grants(JSONObject("""{"grants":[{"id":"b","chat":"x #2","created":1,"expires":300},{"id":"a","chat":"x #1","created":1,"expires":200}],"hours":12}"""))!!
        assertEquals(12, g.hours)
        assertEquals(listOf("a", "b"), g.grants.map { it.id })
        // An older broker answers 404 {"ok":false,"error":"not_found"}: not a grants list.
        assertNull(SudoJson.grants(JSONObject("""{"ok":false,"error":"not_found"}""")))
    }

    @Test fun logChat() {
        val l = SudoJson.log(JSONObject("""{"entries":[{"time":5,"cmd":"ls","how":"chat","exit_code":0,"chat":"x #1"},{"time":4,"cmd":"ls","how":"phone","exit_code":null}]}"""))
        assertEquals("chat", l[0].how)
        assertEquals("x #1", l[0].chat)
        assertEquals(0, l[0].exitCode)
        assertNull(l[1].chat)
        assertNull(l[1].exitCode)
    }
}
