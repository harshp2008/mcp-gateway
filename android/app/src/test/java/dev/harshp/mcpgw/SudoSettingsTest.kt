package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.features.sudo.SudoSettings
import dev.harshp.mcpgw.features.sudo.SudoSettings.NoAsk
import dev.harshp.mcpgw.features.sudo.SudoSettings.NoAskStep
import dev.harshp.mcpgw.ui.windowLabel
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The three sudo settings (0.7.0): names, choices, what is chosen, and what a tap does, against old and new brokers. */
class SudoSettingsTest {
    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private fun h(x: Double) = NoAsk.Hours(x)
    private val standard = listOf(NoAsk.Off, h(1.0), h(4.0), NoAsk.NoLimit)

    // broker 0.1.2+
    private val off = info("""{"bypass":{"on":false},"bypass_hours":2.0,"bypass_no_limit":true}""")
    private val onFourHours = info("""{"bypass":{"on":true,"ready":true,"until":5000},"bypass_hours":4,"bypass_no_limit":true}""")
    private val onTwoHours = info("""{"bypass":{"on":true,"ready":true,"until":5000},"bypass_hours":2,"bypass_no_limit":true}""")
    private val onNoLimit = info("""{"bypass":{"on":true,"ready":true,"until":null},"bypass_hours":"none","bypass_no_limit":true}""")
    // broker 0.1.1 (a time limit, no "No limit") and 0.1.0 (no time limit)
    private val old011Off = info("""{"bypass":{"on":false},"bypass_hours":2.0}""")
    private val old010Off = info("""{"bypass":{"on":false}}""")
    private val old010On = info("""{"bypass":{"on":true,"ready":true}}""")

    @Test fun namesAndHelpAreTheAgreedOnes() {
        assertEquals("Remember my password for", SudoSettings.REMEMBER_TITLE)
        assertEquals("Don't ask me for", SudoSettings.NOASK_TITLE)
        assertEquals("Trust a chat after one approval for", SudoSettings.TRUST_TITLE)
        assertEquals(
            "How long the laptop keeps your sudo password in memory, so you only tap Approve instead of typing it. " +
                "It's never saved to disk, so a restart always forgets it.", SudoSettings.REMEMBER_HELP)
        assertEquals(
            "Every admin command from every chat runs without asking. It turns itself off when the time is up.",
            SudoSettings.NOASK_HELP)
        assertTrue(SudoSettings.TRUST_HELP.startsWith(
            "After you approve one command from a chat, later commands from that chat run without asking for this long"))
        assertTrue(SudoSettings.NOASK_EXAMPLE.contains("Full bypass"))
        assertTrue(SudoSettings.NOASK_EXAMPLE.contains("Partial"))
    }

    @Test fun rememberChoicesAndLabels() {
        assertEquals(listOf("15 min", "1 h", "12 h", "Until restart"), SudoSettings.REMEMBER_CHOICES.map { SudoSettings.rememberLabel(it) })
        assertEquals(SudoSettings.REMEMBER_CHOICES, SudoSettings.rememberChoices(null))
        assertEquals(SudoSettings.REMEMBER_CHOICES, SudoSettings.rememberChoices(0))
        // 0.7.2: the quick four stay; 5 min (an older app) and 90 min (the API) get an extra chip under them
        assertEquals(SudoSettings.REMEMBER_CHOICES, SudoSettings.rememberChoices(5))
        assertEquals(listOf(5), SudoSettings.extraMinutes(SudoSettings.REMEMBER_CHOICES, 5, null))
        assertEquals(listOf(90), SudoSettings.extraMinutes(SudoSettings.REMEMBER_CHOICES, 90, null))
        assertEquals("1 h 30 min", SudoSettings.rememberLabel(90))
        // every choice is inside the broker's range 0..1440
        assertTrue(SudoSettings.REMEMBER_CHOICES.all { it in 0..1440 })
        assertEquals("until restart", windowLabel(0))
        assertEquals("for 12 h", windowLabel(720))
        assertEquals("for 15 min", windowLabel(15))
    }

    @Test fun noAskChoicesPerBroker() {
        assertEquals(standard, SudoSettings.noAskChoices(off))
        assertEquals(standard, SudoSettings.noAskChoices(onFourHours))
        assertEquals(standard, SudoSettings.noAskChoices(onNoLimit))
        assertEquals(listOf("Off", "1 h", "4 h", "No limit"), standard.map { SudoSettings.noAskLabel(it) })
        assertEquals(standard - NoAsk.NoLimit, SudoSettings.noAskChoices(old011Off))
        assertEquals(listOf(NoAsk.Off, NoAsk.NoLimit), SudoSettings.noAskChoices(old010Off))
        // a running 2 h period (an older app) gets an extra chip; when off it does not
        assertEquals(standard, SudoSettings.noAskChoices(onTwoHours))
        assertEquals(listOf(h(2.0)), SudoSettings.noAskExtra(onTwoHours, null))
        assertEquals(emptyList<NoAsk>(), SudoSettings.noAskExtra(off, null))
        // every quick choice is inside every broker's range 0.5..24
        assertTrue(SudoSettings.NOASK_HOURS.all { it in 0.5..24.0 })
    }

    @Test fun noAskSelection() {
        assertEquals(NoAsk.Off, SudoSettings.noAskSelected(off))
        assertEquals(h(4.0), SudoSettings.noAskSelected(onFourHours))
        assertEquals(h(2.0), SudoSettings.noAskSelected(onTwoHours))
        assertEquals(NoAsk.NoLimit, SudoSettings.noAskSelected(onNoLimit))
        assertEquals(NoAsk.NoLimit, SudoSettings.noAskSelected(old010On))
        // a timed period still running while the setting already says No limit: nothing to mark
        assertNull(SudoSettings.noAskSelected(info("""{"bypass":{"on":true,"until":5000},"bypass_hours":"none","bypass_no_limit":true}""")))
    }

    @Test fun tapWhileOff() {
        assertEquals(NoAskStep.Nothing, SudoSettings.noAskStep(off, NoAsk.Off))
        // turning it on always goes through the warning, countdown and password
        for (c in standard - NoAsk.Off) assertEquals(NoAskStep.Confirm(c), SudoSettings.noAskStep(off, c))
    }

    @Test fun tapWhileOn() {
        assertEquals(NoAskStep.TurnOff, SudoSettings.noAskStep(onFourHours, NoAsk.Off))
        assertEquals(NoAskStep.Nothing, SudoSettings.noAskStep(onFourHours, h(4.0)))
        // less time: at once, no password
        assertEquals(NoAskStep.Shorten(1.0), SudoSettings.noAskStep(onFourHours, h(1.0)))
        // more time: asks again
        assertEquals(NoAskStep.Confirm(h(24.0)), SudoSettings.noAskStep(onFourHours, h(24.0)))
        assertEquals(NoAskStep.Confirm(NoAsk.NoLimit), SudoSettings.noAskStep(onFourHours, NoAsk.NoLimit))
        // from No limit every length is less
        assertEquals(NoAskStep.Shorten(24.0), SudoSettings.noAskStep(onNoLimit, h(24.0)))
        assertEquals(NoAskStep.Nothing, SudoSettings.noAskStep(onNoLimit, NoAsk.NoLimit))
        assertEquals(NoAskStep.TurnOff, SudoSettings.noAskStep(onNoLimit, NoAsk.Off))
        // broker 0.1.0: nothing to shorten or extend
        assertEquals(NoAskStep.Nothing, SudoSettings.noAskStep(old010On, NoAsk.NoLimit))
        assertEquals(NoAskStep.TurnOff, SudoSettings.noAskStep(old010On, NoAsk.Off))
    }

    @Test fun trustChoicesAndLabels() {
        // 0.7.2 (Q3): four quick choices in minutes; any other value is an extra chip (AppFixRulesTest)
        assertEquals(listOf("Off", "1 h", "12 h", "24 h"), SudoSettings.TRUST_CHOICES.map { SudoSettings.trustLabel(it) })
        assertEquals(listOf(2880), SudoSettings.extraMinutes(SudoSettings.TRUST_CHOICES, 2880, null))
        assertTrue(SudoSettings.TRUST_CHOICES.all { it in 0..10080 })
    }

    @Test fun historyUsesTheNewNames() {
        assertEquals("[remember my password for: 15 min]", SudoSettings.historyText("[approval window set to 15 min]"))
        assertEquals("[remember my password for: until restart]", SudoSettings.historyText("[approval window set to until off min]"))
        assertEquals("[don't ask me for: no limit]", SudoSettings.historyText("[bypass length set to no limit]"))
        assertEquals("[trust a chat for: off]", SudoSettings.historyText("[per-chat approval set to off]"))
        assertEquals("[trust a chat for: 12 h]", SudoSettings.historyText("[per-chat approval set to 12 h]"))
        assertEquals("[bypass turned on for 4 h]", SudoSettings.historyText("[bypass turned on for 4 h]"))
        assertEquals("echo [approval window set to 5 min]", SudoSettings.historyText("echo [approval window set to 5 min]"))
    }

    @Test fun historyShowsLengthsAsTheChipsDo() {
        assertEquals("[remember my password for: 12 h]", SudoSettings.historyText("[approval window set to 720 min]"))
        assertEquals("[remember my password for: 15 min]", SudoSettings.historyText("[approval window set to 15 min]"))
        assertEquals("[chat trust revoked (2)]", SudoSettings.historyText("[per-chat approval revoked (2)]"))
    }
}
