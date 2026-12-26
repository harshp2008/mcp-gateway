package dev.harshp.mcpgw

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import dev.harshp.mcpgw.features.sudo.ComputerContent
import dev.harshp.mcpgw.features.sudo.ComputerState
import dev.harshp.mcpgw.features.sudo.Grants
import dev.harshp.mcpgw.features.sudo.ChatGrant
import dev.harshp.mcpgw.features.sudo.HistoryText
import dev.harshp.mcpgw.features.sudo.HomeText
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.HomeActions
import dev.harshp.mcpgw.ui.HomeComputer
import dev.harshp.mcpgw.ui.HomeContent
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * The card screens (0.7.0) at a phone's size (Samsung SM-A556E: 384 dp wide), with real text measuring: nothing
 * on them may wrap past three lines. Each case also leaves a render in build/outputs/shots/.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CardsUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private val asking = info("""{"version":"0.1.3","bypass":{"on":false},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":0,"cached":true,"expires_in":-1},"chat_grants":{"hours":12,"active":2}}""")
    private val notAsking = info("""{"version":"0.1.3","bypass":{"on":true,"ready":true,"until":7720},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":0,"cached":true,"expires_in":-1},"chat_grants":{"hours":12,"active":0}}""")
    private val unreachable = "failed to connect to /100.101.102.103 (port 8768) from /100.64.0.7 (port 51234) after 5000ms: isConnected failed: ECONNREFUSED (Connection refused)"

    private val laptops = listOf(
        HomeComputer("main", "Main laptop", true, null, notAsking),
        // seen 10 min ago: it goes to the top of Home (Q8)
        HomeComputer("old", "OLD-LAPTOP", false, unreachable, null, lastOnlineAt = 400.0),
    )
    private val opened = mutableListOf<String>()
    private val turnedOff = mutableListOf<String>()

    private fun show(dark: Boolean, content: @Composable () -> Unit) = compose.setContent {
        GatewayTheme(dark) { Surface(color = MaterialTheme.colorScheme.surface) { content() } }
    }

    private fun home(computers: List<HomeComputer>, setup: List<String> = emptyList()): @Composable () -> Unit = {
        HomeContent(computers, setup, update = null, now = 1000.0, clock = { "tomorrow 01:01" },
            actions = HomeActions(open = { opened.add(it) }, turnOff = { turnedOff.add(it) }))
    }

    private fun shot(name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        compose.waitForIdle()
        // The window drawn into a bitmap (captureToImage times out under Robolectric).
        val view = compose.activity.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread { view.draw(Canvas(bitmap)) }
        File(dir, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** The layout of every text on screen. */
    private fun layouts(): List<TextLayoutResult> {
        val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true)
            .fetchSemanticsNodes()
        assertTrue("no text found", texts.size > 3)
        return texts.map { n ->
            val out = mutableListOf<TextLayoutResult>()
            n.config[SemanticsActions.GetTextLayoutResult].action!!.invoke(out)
            out.first()
        }
    }

    /** No text under 14 sp as drawn (0.7.1), and fails on any that needs more than three lines. */
    private fun assertAtMostThreeLines(except: List<String> = emptyList()) {
        for (t in layouts()) {
            val s = t.layoutInput.text.text
            val size = t.layoutInput.style.fontSize
            assertTrue("$size: $s", size.isSp && size.value >= 14f)
            if (except.none { s.startsWith(it) }) assertTrue("${t.lineCount} lines: $s", t.lineCount <= 3)
        }
    }

    @Test fun homeWithBypassOnAndOneOffline() {
        show(dark = true, home(laptops))
        // Q1: amber caution row with Turn off right there; Q8: the offline one at the top, its raw error not on Home
        compose.onNodeWithText("Main laptop: not asking").assertExists()
        compose.onNodeWithText("Ends tomorrow 01:01 (1 h 52 min left)").assertExists()
        compose.onNodeWithText("OLD-LAPTOP can't reach you").assertExists()
        compose.onNodeWithText(unreachable, substring = true).assertDoesNotExist()
        compose.onNodeWithText("Nothing waiting", substring = true).assertDoesNotExist()
        assertAtMostThreeLines()
        shot("phone-home-bypass-dark")
        compose.onNodeWithTag("bypass:main").performClick()
        compose.onNodeWithTag("computer:old").performClick()
        compose.onNodeWithTag("turnoff:main").performClick()
        assertEquals(listOf("main", "old"), opened)
        assertEquals(listOf("main"), turnedOff)
    }

    /** Q8: offline for more than an hour: no row at the top, a grey line in its card. */
    @Test fun longOfflineIsAGreyLineOnly() {
        show(dark = false, home(listOf(HomeComputer("main", "Main laptop", true, null, asking),
            HomeComputer("old", "OLD-LAPTOP", false, unreachable, null, lastOnlineAt = 1000.0 - 7200))))
        compose.onNodeWithText("OLD-LAPTOP can't reach you").assertDoesNotExist()
        compose.onNodeWithText("Offline since tomorrow 01:01").assertExists()
        compose.onNodeWithText("Nothing waiting from Main laptop").assertExists()
        assertAtMostThreeLines()
    }

    @Test fun homeWhenEveryComputerAsks() {
        show(dark = false, home(listOf(HomeComputer("main", "Main laptop", true, null, asking)),
            setup = listOf("Notifications are off", "Battery optimisation is on", "Tailscale is not signed in")))
        compose.onNodeWithText("Nothing waiting").assertExists()
        compose.onNodeWithText("not asking", substring = true).assertDoesNotExist()
        compose.onNodeWithText("2 chats allowed without asking").assertExists()
        compose.onNodeWithText("Password held until restart").assertExists()
        assertAtMostThreeLines()
        shot("phone-home-off-light")
    }

    @Test fun aWaitingRequestLeavesNoEmptyApprovalsCard() {
        // one computer offline, so there is nothing to say about bypass either
        show(dark = true) {
            HomeContent(listOf(HomeComputer("old", "OLD-LAPTOP", false, "timeout", null)), emptyList(), update = null,
                now = 1000.0, clock = { "" }, actions = HomeActions(), waiting = {})
        }
        compose.onNodeWithText("Approvals").assertDoesNotExist()
    }

    @Test fun computerScreen() {
        show(dark = true) {
            ComputerContent(
                ComputerState("Main laptop", true, info = notAsking, grants = Grants(listOf(ChatGrant("a", "claude-ai #3f9a1c", 500.0, 8200.0)), 12),
                    passwordSaved = true),
                now = 1000.0, clock = { "01:01" },
            )
        }
        compose.onNodeWithText("Saved, encrypted").assertExists()
        assertAtMostThreeLinesExceptHelp()
        shot("phone-computer-dark")
    }

    /** 0.7.4: a 0.3.0 save while bypass is on is fixed with a fingerprint ("Fix"), not by typing it again. */
    @Test fun fixTheBypassCopyWithAFingerprint() {
        var fixed = 0
        show(dark = false) {
            ComputerContent(
                ComputerState("Main laptop", true, info = notAsking, grants = Grants(emptyList(), 12),
                    passwordSaved = true, needsBypassCopy = true),
                now = 1000.0, clock = { "01:01" }, fixBypassCopy = { fixed++ },
            )
        }
        compose.onNodeWithText("Saved. Tap Fix once (your fingerprint), so a broker restart is fixed without asking you.")
            .performScrollTo().assertExists()
        compose.onNodeWithTag("btn:fix").performScrollTo().performClick()
        assertEquals(1, fixed)
        shot("phone-computer-fix-light")
    }

    @Test fun computerScreenLight() {
        show(dark = false) {
            ComputerContent(ComputerState("Main laptop", true, info = asking, grants = Grants(emptyList(), 12)),
                now = 1000.0, clock = { "01:01" })
        }
        shot("phone-computer-light")
        assertAtMostThreeLinesExceptHelp()
    }

    /** The settings' own explanations are paragraphs by design; every other line follows the three-line rule. */
    private fun assertAtMostThreeLinesExceptHelp() = assertAtMostThreeLines(
        except = listOf("How long the laptop", "Every admin command", "Full bypass:", "After you approve one"))

    // ------------------------------------------------------------------ Android's largest font size (2.0)

    @Test @Config(fontScale = 2.0f) fun homeAtTheLargestFontSize() {
        show(dark = false, home(listOf(
            HomeComputer("main", "Main laptop", true, null, asking), HomeComputer("old", "OLD-LAPTOP", false, unreachable, null),
        ), setup = listOf("Notifications are off")))
        shot("phone-home-off-light-2x")
        assertAtMostThreeLines()
    }

    @Test @Config(fontScale = 2.0f) fun computerWithBypassAtTheLargestFontSize() {
        show(dark = false) {
            ComputerContent(
                ComputerState("Main laptop", true, info = notAsking, grants = Grants(listOf(ChatGrant("a", "claude-ai #3f9a1c", 500.0, 8200.0)), 12)),
                now = 1000.0, clock = { "01:01" },
            )
        }
        assertAtMostThreeLinesExceptHelp()
    }

    @Test @Config(fontScale = 2.0f) fun computerWithoutTrustedChatsAtTheLargestFontSize() {
        show(dark = true) {
            ComputerContent(ComputerState("OLD-LAPTOP", true, info = asking, grants = Grants(emptyList(), 12)),
                now = 1000.0, clock = { "01:01" })
        }
        assertAtMostThreeLinesExceptHelp()
    }

    @Test @Config(fontScale = 2.0f) fun homeWithBypassAtTheLargestFontSize() {
        show(dark = true, home(laptops))
        shot("phone-home-bypass-dark-2x")
        assertAtMostThreeLines()
    }

    @Test fun noComputerYetSaysHowToAddOne() {
        show(dark = false, home(emptyList()))
        compose.onNodeWithText(HomeText.NO_COMPUTERS).assertExists()
        assertAtMostThreeLines()
    }

    @Test fun emptyHistoryWords() {
        assertNull(HistoryText.empty(listOf("Main laptop"), failed = 0, rows = 3))
        assertNull(HistoryText.empty(listOf("Main laptop"), failed = 1, rows = 0))       // the error line says it
        assertNull(HistoryText.empty(listOf("a", "b"), failed = 2, rows = 0))
        assertEquals("No sudo use recorded on Main laptop yet. Commands run through the gateway appear here.",
            HistoryText.empty(listOf("Main laptop"), failed = 0, rows = 0))
        assertEquals("No sudo use recorded yet. Commands run through the gateway appear here.",
            HistoryText.empty(listOf("a", "b"), failed = 1, rows = 0))
        assertEquals("No computer paired yet, so there is no history.", HistoryText.empty(emptyList(), 0, 0))
    }

    @Test fun homeWords() {
        assertEquals("Password held, 90 left", HomeText.password(info("""{"bypass":{"on":false},"cache":{"cached":true,"expires_in":90}}""")) { "$it" })
        assertEquals("No password held", HomeText.password(info("""{"bypass":{"on":false},"cache":{"cached":false}}""")) { "$it" })
        assertEquals("Password held while not asking", HomeText.password(notAsking) { "$it" })
        assertNull(HomeText.chats(notAsking))
        assertEquals("1 chat allowed without asking", HomeText.chats(info("""{"bypass":{"on":false},"chat_grants":{"hours":12,"active":1}}""")))
        assertEquals("No limit", HomeText.bypass(
            info("""{"bypass":{"on":true,"ready":true,"until":null},"bypass_hours":"none","bypass_no_limit":true}"""), 0.0, { "$it" }, { "c" }))
        assertEquals("Needs the password again. Tap to fix.", HomeText.bypass(
            info("""{"bypass":{"on":true,"ready":false,"until":50}}"""), 0.0, { "$it" }, { "c" }))
        assertEquals("Connected", HomeText.connection(true))
    }
}
