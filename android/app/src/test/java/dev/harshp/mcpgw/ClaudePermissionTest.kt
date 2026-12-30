package dev.harshp.mcpgw

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertTextEquals
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import dev.harshp.mcpgw.features.sudo.ClaudePermission
import dev.harshp.mcpgw.features.sudo.ClaudePermissionScreen
import dev.harshp.mcpgw.features.sudo.ClaudeText
import dev.harshp.mcpgw.features.sudo.PermissionField
import dev.harshp.mcpgw.features.sudo.RequestActions
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.RequestCardLayout
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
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
 * Claude Code permission prompts (docs/PERMISSIONS.md) in the app: the broker's JSON, the rules (never one tap, never
 * trust, never bypass), and the screen at a phone's size. Renders go to build/outputs/shots/claude-*.png.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class ClaudePermissionTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    // what broker 0.1.7 with claude_permissions sends (copied from a scratch session, 31 Dec)
    private val json = """{"requests":[{"id":"7f33516b7264455e","cmd":"[Claude Code] Bash: touch /tmp/p/allowed.txt",
        "cwd":"/tmp/p","action":"claude-permission","requested_at":1000,"expires_at":1300,"needs_password":false,
        "chat":null,"grant_hours":0,"grant_minutes":0,"permission":{"tool":"Bash","fields":[
        {"label":"Command","text":"touch /tmp/p/allowed.txt"},{"label":"Claude's description","text":"Create allowed.txt"}],
        "summary":"Bash: touch /tmp/p/allowed.txt","session_id":"61a331e9-96ce-4dda-adee-dc0ae977c660",
        "session_name":"tmux wq-gateway-permission-hook","agent":null,"mode":"default","asked_by":"pid 1 (x)"}}]}"""

    private fun req() = SudoJson.pending(JSONObject(json)).single()

    @Test fun parsesThePrompt() {
        val r = req()
        assertTrue(r.isClaude)
        assertFalse(r.isReboot || r.isCrash)
        assertFalse(r.needsPassword)
        val p = r.permission!!
        assertEquals("Bash", p.tool)
        assertEquals(listOf("Command", "Claude's description"), p.fields.map { it.label })
        assertEquals("touch /tmp/p/allowed.txt", p.fields[0].text)
        assertEquals("tmux wq-gateway-permission-hook · session 61a331e9 · mode default", ClaudeText.session(p))
        assertEquals(p, ClaudePermission.parse(p.toJson()))        // through the Intent and back
    }

    @Test fun neverOneTapNeverTrust() {
        val r = req()
        assertFalse(r.grants)
        assertEquals(listOf(RequestActions.Kind.REVIEW, RequestActions.Kind.DENY), RequestActions.plan(r))
        // even if a broker said otherwise, a Claude prompt never makes a chat trust
        val odd = r.copy(grantMinutes = 720, chat = "x")
        assertFalse(odd.grants)
        assertEquals(listOf(RequestActions.Kind.REVIEW, RequestActions.Kind.DENY), RequestActions.plan(odd))
    }

    @Test fun olderBrokerWithoutPermissionObject() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"a","cmd":"ls","cwd":"/","needs_password":true}]}""")).single()
        assertFalse(r.isClaude)
        assertNull(r.permission)
    }

    private fun show(dark: Boolean = false, content: @Composable () -> Unit) = compose.setContent {
        GatewayTheme(dark) { Surface(color = MaterialTheme.colorScheme.surface) { content() } }
    }

    private fun shot(name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        compose.waitForIdle()
        val view = compose.activity.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread { view.draw(Canvas(bitmap)) }
        File(dir, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private val answers = mutableListOf<String>()

    private fun screen(p: ClaudePermission, dark: Boolean = false) = show(dark) {
        ClaudePermissionScreen("Main laptop", p, "/tmp/p", 1000.0, 0.0, busy = false, gone = false, status = null,
            onAllow = { answers.add("allow") }, onDeny = { answers.add("deny") }, onClose = {})
    }

    @Test fun showsEverythingAndAllows() {
        screen(req().permission!!)
        compose.onNodeWithTag("claude-question").assertTextEquals("May Claude Code use Bash?")
        compose.onNodeWithTag("field:Command", useUnmergedTree = true).assertTextEquals("touch /tmp/p/allowed.txt")
        compose.onNodeWithTag("claude-cwd").assertTextEquals("/tmp/p")
        compose.onNodeWithTag("claude-session").assertIsDisplayed()
        shot("claude-prompt-light")
        compose.onNodeWithTag("btn:allow").assertIsEnabled().performClick()
        compose.onNodeWithTag("btn:deny").performClick()
        assertEquals(listOf("allow", "deny"), answers)
    }

    @Test fun darkRender() {
        screen(req().permission!!, dark = true)
        shot("claude-prompt-dark")
    }

    @Test fun longPromptAllowsOnlyOnceTheEndWasOnScreen() {
        val long = (1..200).joinToString("\n") { "line $it of the new file" }
        screen(ClaudePermission("Write", listOf(
            PermissionField("File", "/tmp/p/big.txt"), PermissionField("New content", long)), "Write: /tmp/p/big.txt"))
        compose.onNodeWithTag("btn:allow").assertIsNotEnabled()
        compose.onNodeWithTag("scroll-hint").assertIsDisplayed()
        shot("claude-prompt-long-top")
        compose.onNodeWithTag("claude-session").performScrollTo()
        compose.waitForIdle()
        compose.onNodeWithTag("btn:allow").assertIsEnabled().performClick()
        assertEquals(listOf("allow"), answers)
    }

    @Test fun homeCardOffersReviewAndDenyOnly() {
        val r = req()
        var reviewed = 0
        show {
            RequestCardLayout("Main laptop", r, 120, busy = false, saved = false, onOpen = {}, crash = {},
                review = { reviewed++ }, approve = { answers.add("approve") }, deny = { answers.add("deny") })
        }
        shot("claude-home-card")
        compose.onNodeWithTag("btn:review").performClick()
        compose.onNodeWithTag("btn:approve").assertDoesNotExist()
        assertEquals(1, reviewed)
        assertTrue(answers.isEmpty())
    }
}
