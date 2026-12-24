package dev.harshp.mcpgw

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.assertIsEnabled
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

/** The three settings as drawn (0.7.0): the real composable, on the JVM under Robolectric. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w600dp-h1200dp")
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

    @Test fun showsTheThreeNamesWithTheirHelp() {
        show(off)
        for (s in listOf(SudoSettings.REMEMBER_TITLE, SudoSettings.REMEMBER_HELP, SudoSettings.NOASK_TITLE,
            SudoSettings.NOASK_HELP, SudoSettings.NOASK_EXAMPLE, SudoSettings.TRUST_TITLE, SudoSettings.TRUST_HELP)) {
            compose.onNodeWithText(s).assertExists()
        }
    }

    @Test fun marksTheCurrentChoices() {
        show(off)
        tag("remember:15").assertIsOn()
        tag("remember:0").assertIsOff()
        tag("noask:Off").assertIsOn()
        tag("noask:4 h").assertIsOff()
        tag("trust:12").assertIsOn()
        text("14 min left").assertExists()
        text("left, until").assertDoesNotExist()
    }

    @Test fun tapsReachTheActions() {
        show(off)
        tag("remember:720").performScrollTo().performClick()
        tag("remember:0").performScrollTo().performClick()
        text("Forget now").performScrollTo().performClick()
        tag("noask:4 h").performScrollTo().performClick()
        tag("noask:No limit").performScrollTo().performClick()
        tag("trust:0").performScrollTo().performClick()
        assertEquals(listOf("remember 720", "remember 0", "forget", "noask 4 h", "noask No limit", "trust 0"), calls)
    }

    @Test fun whileOnShowsTimeLeftAndHoldsThePassword() {
        show(on)
        tag("noask:4 h").assertIsOn()
        tag("noask:Off").assertIsOff()
        text("1 h left, until 14:05").assertExists()
        text("Password held for as long as bypass is on.").assertExists()
        text("Forget now").assertDoesNotExist()
        compose.onNodeWithText(SudoSettings.NOASK_EXAMPLE).assertExists()
    }

    @Test fun lostPasswordCanBeFixedByTapping() {
        show(info("""{"bypass":{"on":true,"ready":false,"until":4600},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":15}}"""))
        text("needs the password again (tap to fix)").performScrollTo().performClick()
        assertEquals(listOf("fix"), calls)
    }

    @Test fun theInfoButtonShowsTheSameText() {
        show(off)
        compose.onAllNodesWithText(SudoSettings.NOASK_HELP).fetchSemanticsNodes().let { assertEquals(1, it.size) }
        compose.onNodeWithContentDescription("About: ${SudoSettings.NOASK_TITLE}").performScrollTo().performClick()
        compose.waitForIdle()
        assertEquals(2, compose.onAllNodesWithText(SudoSettings.NOASK_HELP).fetchSemanticsNodes().size)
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
        tag("remember:5").assertIsOn()             // a value an older app set keeps its button
        tag("noask:No limit").assertIsEnabled()
        tag("noask:4 h").assertDoesNotExist()      // broker 0.1.0 has no time limit
    }

    @Test fun listsTrustedChatsAndRevokes() {
        show(off, Grants(listOf(ChatGrant("g1", "claude-ai #3f9a1c", 0.0, 8200.0)), 12))
        text("Allowed for another 2 h").assertExists()
        text("Revoke all chats").performScrollTo().performClick()
        compose.onNodeWithText("Revoke").performScrollTo().performClick()
        assertEquals(listOf("revokeAll", "revoke g1"), calls)
    }
}
