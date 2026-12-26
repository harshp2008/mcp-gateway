package dev.harshp.mcpgw

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.text.TextLayoutResult
import androidx.compose.ui.test.assertHeightIsAtLeast
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertWidthIsAtLeast
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.features.sudo.ChatGrant
import dev.harshp.mcpgw.features.sudo.Grants
import dev.harshp.mcpgw.features.sudo.SudoInfo
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.features.sudo.SudoSettings
import dev.harshp.mcpgw.features.sudo.SudoSettings.NoAsk
import dev.harshp.mcpgw.features.sudo.SudoSettingsActions
import dev.harshp.mcpgw.features.sudo.SudoSettingsSection
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

/**
 * The three settings as drawn (0.7.2): the real composable, on the JVM under Robolectric. Native graphics: with the
 * legacy shadow, a touch on the connected group's first or last button (their asymmetric shapes) never lands.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w600dp-h1200dp")
@org.robolectric.annotation.GraphicsMode(org.robolectric.annotation.GraphicsMode.Mode.NATIVE)
class SudoSettingsUiTest {
    @get:Rule val compose = createComposeRule()

    private val calls = mutableListOf<String>()
    private val actions = SudoSettingsActions(
        remember = { calls.add("remember $it") },
        forgetPassword = { calls.add("forget") },
        noAsk = { calls.add("noask ${SudoSettings.noAskLabel(it)}") },
        fixBypass = { calls.add("fix") },
        trust = { calls.add("trust $it") },
        revoke = { calls.add("revoke ${it.id}") },
        revokeAll = { calls.add("revokeAll") },
        custom = { calls.add("custom ${it.key}") },
    )

    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private val off = info("""{"bypass":{"on":false},"bypass_hours":2,"bypass_no_limit":true,"cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"active":1}}""")
    private val on = info("""{"bypass":{"on":true,"ready":true,"until":4600},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":15,"cached":true,"expires_in":-1},"chat_grants":{"hours":12,"active":0}}""")

    private fun show(i: SudoInfo?, grants: Grants? = Grants(emptyList(), 12), failed: Boolean = false) = compose.setContent {
        Column(Modifier.verticalScroll(rememberScrollState())) {
            SudoSettingsSection(info = i, grants = grants, now = 1000.0, clock = { "14:05" }, actions = actions,
                grantsFailed = failed)
        }
    }

    /** Harsh read the empty list after an update as "my chats vanished": it now says nothing was trusted yet, and how. */
    @Test fun anEmptyTrustListDoesNotReadAsLost() {
        show(off)
        compose.onNodeWithText("No chat trusted yet on this computer.").assertExists()
        compose.onNodeWithText("A chat is trusted after you approve one of its commands.").assertExists()
        text("No chat is allowed right now").assertDoesNotExist()
    }

    @Test fun withTrustOffTheEmptyListSaysToPickATimeFirst() {
        show(info("""{"bypass":{"on":false},"cache":{"minutes":15},"chat_grants":{"hours":0,"active":0}}"""))
        compose.onNodeWithText("Pick a time above; then approving a command trusts its chat.").assertExists()
        text("after you approve one of its commands").assertDoesNotExist()
    }

    @Test fun aFailedReadOfTheTrustedChatsSaysSo() {
        show(off, grants = null, failed = true)
        compose.onNodeWithText(SudoSettings.CHATS_FAILED).assertExists()
        compose.onNodeWithText("Loading...").assertDoesNotExist()
        compose.onNodeWithText(SudoSettings.NO_CHATS).assertDoesNotExist()
    }

    private fun text(t: String) = compose.onNodeWithText(t, substring = true)
    private fun tag(t: String) = compose.onNodeWithTag(t)

    /** Q5: one line of help under each title; the full text only behind (i). */
    @Test fun showsTheThreeNamesWithOneLineOfHelp() {
        show(off)
        for (s in listOf(SudoSettings.REMEMBER_TITLE, SudoSettings.REMEMBER_LINE, SudoSettings.NOASK_TITLE,
            SudoSettings.NOASK_LINE, SudoSettings.TRUST_TITLE, SudoSettings.TRUST_LINE)) {
            compose.onNodeWithText(s).assertExists()
        }
        for (s in listOf(SudoSettings.REMEMBER_HELP, SudoSettings.TRUST_HELP)) compose.onNodeWithText(s).assertDoesNotExist()
        text(SudoSettings.NOASK_EXAMPLE).assertDoesNotExist()
    }

    @Test fun marksTheCurrentChoices() {
        show(off)
        tag("remember:15").assertIsOn()
        tag("remember:0").assertIsOff()
        tag("noask:Off").assertIsOn()
        tag("noask:4 h").assertIsOff()
        tag("trust:720").assertIsOn()
        text("14 min left").assertExists()
        text("Not asking").assertDoesNotExist()
    }

    @Test fun tapsReachTheActions() {
        show(off)
        tag("remember:720").performScrollTo().performClick()
        tag("remember:0").performScrollTo().performClick()
        text("Forget now").performScrollTo().performClick()
        tag("noask:4 h").performScrollTo().performClick()
        tag("noask:No limit").performScrollTo().performClick()
        tag("trust:0").performScrollTo().performClick()
        tag("trust:1440").performScrollTo().performClick()
        assertEquals(listOf("remember 720", "remember 0", "forget", "noask 4 h", "noask No limit", "trust 0", "trust 1440"), calls)
    }

    private fun showNew(json: String, friendly: String = "Main laptop") = compose.setContent {
        // the screen's own 16 dp margins, so the cards are as wide as in the app
        Column(Modifier.verticalScroll(rememberScrollState()).padding(horizontal = 16.dp)) {
            SudoSettingsSection(info = info(json), grants = Grants(emptyList(), 12), now = 1000.0, clock = { "14:05" },
                actions = actions, friendly = friendly)
        }
    }

    private val new015 = """{"version":"0.1.5","bypass":{"on":false},"bypass_hours":2,"bypass_minutes":120,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"minutes":720,"active":0}}"""
    /** 5 min of password, a 2 h 30 min period running, 2 days of trust: nothing here is a preset. */
    private val own015 = """{"version":"0.1.5","bypass":{"on":true,"ready":true,"until":4600,"since":-4400},"bypass_hours":2.5,"bypass_minutes":150,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":5},"chat_grants":{"hours":48,"minutes":2880,"active":0}}"""
    private val rows = listOf(
        listOf("remember:15", "remember:60", "remember:720", "remember:0", "custom:remember"),
        listOf("noask:Off", "noask:1 h", "noask:4 h", "noask:No limit", "custom:noask"),
        listOf("trust:0", "trust:60", "trust:720", "trust:1440", "custom:trust"),
    )

    private fun top(t: String) = tag(t).fetchSemanticsNode().positionInRoot.y

    /** Harsh's approved mockup: four presets and the pencil in one row, on his phone's width, 48 dp touch targets. */
    @Config(qualifiers = "w384dp-h832dp-450dpi")
    @Test fun oneRowOfFiveOnThePhone() {
        showNew(new015)
        for (row in rows) {
            for (t in row) tag(t).assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
            assertEquals(row.toString(), 1, row.map { top(it) }.toSet().size)
        }
        compose.onNodeWithText("Restart").assertExists()
        compose.onNodeWithText("15 m").assertExists()
        compose.onNodeWithContentDescription("Until restart").assertExists()     // what a screen reader says for it
    }

    /**
     * Two rows only as the large-font fallback: three presets, then the fourth and "Custom" spelled out. A row whose
     * labels still fit (Trust: Off, 1 h, 12 h, 24 h) stays one row; no label ever wraps.
     */
    @Config(qualifiers = "w384dp-h832dp-450dpi", fontScale = 2.0f)
    @Test fun twoRowsAtTheLargestFont() {
        showNew(new015)
        for (row in rows) {
            assertEquals(row.toString(), 1, row.take(3).map { top(it) }.toSet().size)
            assertEquals(row.toString(), 1, row.drop(3).map { top(it) }.toSet().size)
            for (t in row) tag(t).assertHeightIsAtLeast(48.dp).assertWidthIsAtLeast(48.dp)
        }
        val (remember, noask) = rows
        for (row in listOf(remember, noask)) assertTrue(row.toString(), top(row[3]) > top(row[0]))
        val words = compose.onAllNodesWithText("Custom", useUnmergedTree = true).fetchSemanticsNodes().size
        assertEquals("a spelled Custom per split row", rows.count { top(it[3]) > top(it[0]) }, words)
        for (label in listOf("15 m", "1 h", "12 h", "Restart", "Off", "4 h", "24 h", "No limit")) {
            for (node in compose.onAllNodesWithText(label, useUnmergedTree = true).fetchSemanticsNodes()) {
                val drawn = mutableListOf<TextLayoutResult>()
                node.config[SemanticsActions.GetTextLayoutResult].action?.invoke(drawn)
                assertEquals(label, 1, drawn.single().lineCount)
            }
        }
    }

    @Test fun thePencilOpensTheSheetAndIsNotChosenForAPreset() {
        showNew(new015)
        for (k in listOf("noask", "trust", "remember")) tag("custom:$k").performScrollTo().assertIsOff().performClick()
        assertEquals(listOf("custom noask", "custom trust", "custom remember"), calls)
        for (k in listOf("noask", "trust", "remember")) tag("own:$k").assertDoesNotExist()
        for (k in listOf("noask", "trust", "remember")) tag("oldhelper:$k").assertDoesNotExist()
    }

    @Test fun aValueOfOnesOwnShowsThePencilAsChosenAndSaysIt() {
        showNew(own015)
        for (k in listOf("noask", "trust", "remember")) tag("custom:$k").assertIsOn()
        compose.onNodeWithText("Custom: 2 h 30 min").assertExists()
        compose.onNodeWithText("Custom: 2 d").assertExists()
        compose.onNodeWithText("Custom: 5 min").assertExists()
        for (row in rows) for (t in row.dropLast(1)) tag(t).assertIsOff()
    }

    /** Harsh, app 0.7.2 on a 0.1.3 helper: "no option to add custom time for each?" Each row now says why. */
    @Test fun anOlderHelperSaysWhyThereIsNoCustomOnEachRow() {
        showNew("""{"version":"0.1.3","bypass":{"on":false},"bypass_hours":2,"bypass_no_limit":true,"cache":{"minutes":15},"chat_grants":{"hours":12,"active":0}}""")
        for (k in listOf("noask", "trust", "remember")) {
            tag("custom:$k").assertDoesNotExist()
            tag("oldhelper:$k").assertExists()
        }
        for (line in listOf("Custom needs the newer sudo helper. On Main laptop, run twice:", SudoSettings.SELF_UPDATE)) {
            assertEquals(line, 3, compose.onAllNodesWithText(line).fetchSemanticsNodes().size)
        }
    }

    /** Q1: while on, an amber "Not asking" row at the top of the card, and the chosen choice in amber. */
    @Test fun whileOnTheCardSaysNotAsking() {
        show(on)
        tag("noask:state").assertExists()
        text("Ends 14:05 (1 h left)").assertExists()
    }

    @Test fun whileOnShowsTimeLeftAndHoldsThePassword() {
        show(on)
        tag("noask:4 h").assertIsOn()
        tag("noask:Off").assertIsOff()
        text("1 h left").assertExists()
        text("Password held while not asking.").assertExists()
        text("Forget now").assertDoesNotExist()
    }

    @Test fun lostPasswordCanBeFixedByTapping() {
        show(info("""{"bypass":{"on":true,"ready":false,"until":4600},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":15}}"""))
        text("Needs the password again. Tap to fix.").performScrollTo().performClick()
        assertEquals(listOf("fix"), calls)
    }

    @Test fun theInfoButtonShowsTheFullText() {
        show(off)
        assertEquals(0, compose.onAllNodesWithText(SudoSettings.NOASK_HELP, substring = true).fetchSemanticsNodes().size)
        compose.onNodeWithContentDescription("About: ${SudoSettings.NOASK_TITLE}").performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(1, compose.onAllNodesWithText(SudoSettings.NOASK_HELP, substring = true).fetchSemanticsNodes().size)
        text(SudoSettings.NOASK_EXAMPLE).assertExists()
    }

    @Test fun noCustomOnAnOlderBroker() {
        show(off)
        tag("custom:noask").assertDoesNotExist()
        tag("custom:trust").assertDoesNotExist()
    }

    @Test fun chipsAreOffUntilTheComputerAnswers() {
        show(null)
        tag("remember:15").assertIsNotEnabled()
        tag("noask:Off").assertIsNotEnabled()
        compose.onNodeWithText(SudoSettings.TRUST_TITLE).assertDoesNotExist()
    }

    @Test fun olderBrokerWithoutPerChatApprovalHidesIt() {
        show(info("""{"bypass":{"on":false},"cache":{"minutes":5}}"""))
        compose.onNodeWithText(SudoSettings.TRUST_TITLE).assertDoesNotExist()
        compose.onNodeWithText("Set to 5 min").assertExists()     // a value an older app set is still shown
        tag("noask:No limit").assertIsEnabled()
        tag("noask:4 h").assertDoesNotExist()      // broker 0.1.0 has no time limit
    }

    @Test fun listsTrustedChatsAndRevokes() {
        show(off, Grants(listOf(ChatGrant("g1", "claude-ai #3f9a1c", 0.0, 8200.0)), 12))
        text("Trusted for another 2 h").assertExists()
        text("Revoke all chats").performScrollTo().performClick()
        compose.onNodeWithText("Revoke").performScrollTo().performClick()
        assertEquals(listOf("revokeAll", "revoke g1"), calls)
    }
}
