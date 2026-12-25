package dev.harshp.mcpgw

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsOff
import androidx.compose.ui.test.assertIsOn
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.assertIsNotSelected
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onAllNodesWithText
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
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

    /** Q3: Custom… only on a broker that takes any length (0.1.5); the remembered value is an extra chip. */
    @Test fun customChipsAndTheRememberedValue() {
        compose.setContent {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                SudoSettingsSection(info = new015, grants = Grants(emptyList(), 12), now = 1000.0, clock = { "14:05" },
                    actions = actions, remembered = mapOf(
                        dev.harshp.mcpgw.features.sudo.Lengths.Kind.NOASK to dev.harshp.mcpgw.features.sudo.Lengths.Custom.For(150),
                        dev.harshp.mcpgw.features.sudo.Lengths.Kind.TRUST to dev.harshp.mcpgw.features.sudo.Lengths.Custom.For(2880)))
            }
        }
        tag("noask:2 h 30 min").performScrollTo().assertIsNotSelected().performClick()
        tag("trust:2880").performScrollTo().assertIsNotSelected()
        compose.onNodeWithText(SudoSettings.trustLabel(2880)).assertExists()
        assertEquals("2 d", SudoSettings.trustLabel(2880))
        tag("custom:noask").performScrollTo().performClick()
        tag("custom:trust").performScrollTo().performClick()
        tag("custom:remember").performScrollTo().performClick()
        assertEquals(listOf("noask 2 h 30 min", "custom noask", "custom trust", "custom remember"), calls)
    }

    private val new015 = info("""{"bypass":{"on":false},"bypass_hours":2,"bypass_minutes":120,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"minutes":720,"active":0}}""")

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
        tag("remember:5").assertIsSelected()       // a value an older app set keeps a chip of its own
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
