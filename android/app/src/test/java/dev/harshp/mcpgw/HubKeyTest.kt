package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.HubKey
import dev.harshp.mcpgw.core.TailscaleSetup.Stage
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.TimeZone

/** The hub's Tailscale key in the app (docs/TAILSCALE_HUB_KEY.md): reading the helper's answers, the step's offer. */
class HubKeyTest {
    private val utc = TimeZone.getTimeZone("UTC")
    private val now = 1_798_712_000L        // 31 Dec 2026 10:13:20 UTC

    private val cardJson = """
        {"ok": true, "enabled": true,
         "waiting": [{"id": "nW", "name": "gateway-pixel-9", "hostname": "gateway-pixel-9", "os": "android",
                      "created": "2026-12-31T10:11:20Z", "approved": false, "key_expiry_off": false, "online": true,
                      "old_copies": []}],
         "recent": [{"id": "nN", "name": "gateway-sm-x616b-1", "hostname": "gateway-sm-x616b", "os": "android",
                     "created": "2026-12-31T10:03:20Z", "approved": true, "key_expiry_off": false, "online": true,
                     "old_copies": [{"id": "nO", "name": "gateway-sm-x616b", "last_seen": "2026-12-30T10:13:20Z",
                                     "created": "2026-12-01T00:00:00Z"}]}],
         "log": [{"time": 1798711000, "action": "approve", "device": "gateway-pixel-8", "result": "ok",
                  "by": {"phone": "tablet", "computer": "laptop", "from": "100.64.0.9"}},
                 {"time": 1798711900, "action": "refused-caller", "result": "token_rejected", "from": "100.64.0.7"},
                 {"time": 1798711500, "action": "remove-old-copy", "device": null, "result": "refused: not_an_old_copy",
                  "by": {"phone": "tablet", "computer": "laptop"}}]}
    """.trimIndent()

    @Test fun readsTheCard() {
        val c = HubKey.parseCard(JSONObject(cardJson))
        assertNull(c.error)
        assertEquals(listOf("nW"), c.waiting.map { it.id })
        assertFalse(c.waiting[0].approved)
        assertEquals(listOf("nO"), c.recent[0].oldCopies.map { it.id })
        assertEquals(listOf(1798711900L, 1798711500L, 1798711000L), c.log.map { it.time })   // newest first
        assertEquals("", c.log[1].device)                                                       // null is no name
        assertTrue(c.actionable)
    }

    @Test fun nothingToDo() {
        val c = HubKey.parseCard(JSONObject("""{"ok": true, "waiting": [], "recent": [{"id": "a", "name": "gateway-a",
            "hostname": "gateway-a", "key_expiry_off": true, "old_copies": []}], "log": []}"""))
        assertFalse(c.actionable)
    }

    @Test fun aRefusalIsAnError() {
        val c = HubKey.parseCard(JSONObject("""{"ok": false, "error": "tailscale", "message": "HTTP 500: busy", "log": []}"""))
        assertEquals("Tailscale said no: HTTP 500: busy", c.error)
        assertTrue(c.waiting.isEmpty())
    }

    @Test fun errorWords() {
        assertEquals("That device is not one of your Gateway devices.", HubKey.errorText(JSONObject("""{"error":"not_yours"}""")))
        assertTrue(HubKey.errorText(JSONObject("""{"error":"broker_too_old"}""")).contains("0.1.9"))
        assertTrue(HubKey.errorText(JSONObject("""{"error":"computer_is_hub"}""")).contains("points at the hub itself"))
        assertEquals("The hub refused (weird).", HubKey.errorText(JSONObject("""{"error":"weird"}""")))
        assertEquals("The hub did not answer.", HubKey.errorText(JSONObject("{}")))
    }

    @Test fun logLines() {
        val c = HubKey.parseCard(JSONObject(cardJson))
        assertEquals("Approved gateway-pixel-8 · 31 Dec 09:56 · tablet via laptop", HubKey.actionLine(c.log[2], utc))
        assertEquals("Refused a request · 31 Dec 10:11", HubKey.actionLine(c.log[0], utc))
        assertEquals("Removed old copy: refused: not an old copy · 31 Dec 10:05 · tablet via laptop",
            HubKey.actionLine(c.log[1], utc))
    }

    @Test fun times() {
        assertEquals(1798711880L, HubKey.parseTime("2026-12-31T10:11:20Z"))
        assertEquals(1798711880L, HubKey.parseTime("2026-12-31T10:11:20.5Z"))
        assertNull(HubKey.parseTime("31 Dec"))
        assertEquals("2 min ago", HubKey.ago("2026-12-31T10:11:20Z", now))
        assertEquals("just now", HubKey.ago("2026-12-31T10:13:00Z", now))
        assertEquals("1 day ago", HubKey.ago("2026-12-30T10:13:20Z", now))
        assertEquals("3 days ago", HubKey.ago("2026-12-28T10:13:20Z", now))
        assertEquals("", HubKey.ago("", now))
    }

    @Test fun theHubOfAComputer() {
        val ok = JSONObject("""{"ok": true, "service": "mcpgw-sudo", "phone": "tablet",
            "hub": {"host": "tvbox.tail1234.ts.net", "name": "tvbox", "device": "laptop"}}""")
        assertEquals(HubKey.JoinedHub("tvbox.tail1234.ts.net", "tvbox", "laptop"), HubKey.hubOf(ok))
        // found on the emulator run: an address as host gave "Your hub 100"; the hub's name is used, never the address
        val byIp = JSONObject("""{"ok": true, "service": "mcpgw-sudo", "hub": {"host": "100.64.77.78", "name": "tvbox", "device": "laptop"}}""")
        assertEquals("tvbox", HubKey.hubOf(byIp)?.name)
        val noName = JSONObject("""{"ok": true, "service": "mcpgw-sudo", "hub": {"host": "100.64.77.78", "device": "laptop"}}""")
        assertEquals("100.64.77.78", HubKey.hubOf(noName)?.name)
        assertNull(HubKey.hubOf(JSONObject("""{"ok": true, "service": "mcpgw-sudo", "hub": null}""")))
        assertNull(HubKey.hubOf(JSONObject("""{"ok": true, "service": "other", "hub": {"host": "a.ts.net", "device": "x"}}""")))
        // a broker never sends the app's token to a host outside the tailnet
        assertNull(HubKey.hubOf(JSONObject("""{"ok": true, "service": "mcpgw-sudo", "hub": {"host": "evil.example.com", "device": "x"}}""")))
        assertNull(HubKey.hubOf(JSONObject("""{"ok": true, "service": "mcpgw-sudo", "hub": {"host": "a.ts.net/x?", "device": "x"}}""")))
        assertTrue(HubKey.hostOk("100.101.102.103"))
        assertTrue(HubKey.hostOk("tvbox"))
        assertFalse(HubKey.hostOk("192.168.1.5"))
        assertFalse(HubKey.hostOk("100.200.1.1"))
        assertEquals("http://tvbox.tail1234.ts.net:8769", HubKey.baseUrl("tvbox.tail1234.ts.net"))
    }

    @Test fun theStepOffersOnlyThisDevice() {
        val c = HubKey.parseCard(JSONObject(cardJson))
        assertEquals(HubKey.Offer.Approve("nW"), HubKey.offer(Stage.APPROVAL, "gateway-pixel-9", "", c))
        assertNull(HubKey.offer(Stage.APPROVAL, "gateway-pixel-7", "", c))
        assertEquals(HubKey.Offer.KeyOff("nN"), HubKey.offer(Stage.KEY_EXPIRY, "gateway-sm-x616b", "gateway-sm-x616b-1", c))
        assertNull(HubKey.offer(Stage.KEY_EXPIRY, "gateway-sm-x616b", "gateway-sm-x616b-2", c))
        assertNull(HubKey.offer(Stage.READY, "gateway-pixel-9", "", c))
        assertNull(HubKey.offer(Stage.APPROVAL, "gateway-pixel-9", "", null))
    }

    @Test fun twoWaitingWithTheSameNameGetNoOffer() {
        val two = HubKey.parseCard(JSONObject("""{"ok": true, "recent": [], "log": [], "waiting": [
            {"id": "a", "name": "gateway-p", "hostname": "gateway-p", "approved": false},
            {"id": "b", "name": "gateway-p-1", "hostname": "gateway-p", "approved": false}]}"""))
        assertNull(HubKey.offer(Stage.APPROVAL, "gateway-p", "", two))
    }

    @Test fun theRemoveQuestionSaysItCannotBeUndone() {
        val c = HubKey.parseCard(JSONObject(cardJson))
        val q = HubKey.removeQuestion(c.recent[0].oldCopies[0], c.recent[0], now)
        assertEquals("Remove gateway-sm-x616b from your tailnet? It is an old copy of gateway-sm-x616b-1, last online " +
            "1 day ago. This can't be undone: Tailscale deletes it, and anything still using it would have to sign in again.", q)
        assertEquals("gateway-sm-x616b-1 (this device)", HubKey.label(c.recent[0], "gateway-sm-x616b-1"))
        assertEquals("gateway-pixel-9", HubKey.label(c.waiting[0], "gateway-sm-x616b-1"))
    }
}
