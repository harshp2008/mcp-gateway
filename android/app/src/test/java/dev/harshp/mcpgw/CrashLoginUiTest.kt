package dev.harshp.mcpgw

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.test.SemanticsMatcher
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import dev.harshp.mcpgw.features.sudo.CrashInfo
import dev.harshp.mcpgw.features.sudo.CrashLoginContent
import dev.harshp.mcpgw.features.sudo.CrashScreenState
import dev.harshp.mcpgw.ui.GatewayTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/** The crash log-in screen at a phone's size (384 dp wide); renders go to build/outputs/shots/. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CrashLoginUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()
    private val clicks = mutableListOf<String>()
    private val crash = CrashInfo("session", 90.0,
        "org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP")

    private fun show(s: CrashScreenState, dark: Boolean = false, password: String = "") = compose.setContent {
        GatewayTheme(dark) {
            Surface(color = MaterialTheme.colorScheme.surface) {
                CrashLoginContent(s, password, onPassword = {}, onApprove = { clicks.add("yes") }, onDeny = { clicks.add("no") },
                    onSetUp = { clicks.add("setup") }, onClose = { clicks.add("close") })
            }
        }
    }

    private fun state(hasKey: Boolean, now: Double = 200.0, camera: Boolean = true) =
        CrashScreenState("Main laptop", crash, "relogin", 100.0, 700.0, now, camera, hasKey)

    private fun shot(name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        compose.waitForIdle()
        val view = compose.activity.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread { view.draw(Canvas(bitmap)) }
        File(dir, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun assertNoSmallText() {
        val texts = compose.onAllNodes(SemanticsMatcher.keyIsDefined(SemanticsProperties.Text), useUnmergedTree = true).fetchSemanticsNodes()
        assertTrue(texts.size > 3)
        for (n in texts) {
            val out = mutableListOf<TextLayoutResult>()
            n.config[SemanticsActions.GetTextLayoutResult].action!!.invoke(out)
            val size = out.first().layoutInput.style.fontSize
            assertTrue("$size: ${out.first().layoutInput.text}", size.isSp && size.value >= 14f)
        }
    }

    @Test fun setUpFirst() {
        show(state(hasKey = false))
        compose.onNodeWithText("Main laptop is at the login screen").assertExists()
        compose.onNodeWithText("Log back in").assertDoesNotExist()
        compose.onNodeWithText("Set up this phone").performScrollTo().assertIsEnabled().performClick()
        assertEquals(listOf("setup"), clicks)
        assertNoSmallText()
        shot("crash-setup")
    }

    @Test fun answer() {
        show(state(hasKey = true), password = "secret")
        compose.onNodeWithText("Laptop camera").assertExists()
        compose.onNodeWithText("Answer within 8 min 20 s").assertExists()
        compose.onNodeWithText("Log back in").performScrollTo().performClick()
        compose.onNodeWithText("Not now (stay at the login screen)").performScrollTo().performClick()
        assertEquals(listOf("yes", "no"), clicks)
        assertNoSmallText()
        shot("crash-answer")
    }

    @Test fun answerDark() {
        show(state(hasKey = true, camera = false), dark = true)
        compose.onNodeWithText("Laptop camera").assertDoesNotExist()
        shot("crash-answer-dark")
    }

    @Test fun expired() {
        show(state(hasKey = true, now = 800.0))
        compose.onNodeWithText("Log back in").performScrollTo().assertIsNotEnabled()
        compose.onNodeWithText("Close").performScrollTo().performClick()
        assertEquals(listOf("close"), clicks)
    }
}
