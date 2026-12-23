package dev.harshp.mcpgw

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
