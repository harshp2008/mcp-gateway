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
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.compose.ui.text.TextLayoutResult
import dev.harshp.mcpgw.features.sudo.CrashInfo
import dev.harshp.mcpgw.features.sudo.CrashLoginContent
import dev.harshp.mcpgw.features.sudo.CrashScreenState
import dev.harshp.mcpgw.features.sudo.CrashSetUpDialog
import dev.harshp.mcpgw.features.sudo.CrashLogin
import dev.harshp.mcpgw.features.sudo.SavedKind
import dev.harshp.mcpgw.features.sudo.SavedPassword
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
                    onSetUp = { clicks.add("setup") }, onClose = { clicks.add("close") },
                    onTypeInstead = { clicks.add("type") }, onRemember = { clicks.add("remember:$it") })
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

    // ---- 0.7.4: the saved password is filled in after a fingerprint (Harsh, 26 Dec)
    @Test fun savedPasswordAfterAFingerprint() {
        show(state(hasKey = true).copy(saved = SavedKind.FINGERPRINT))
        compose.onNodeWithTag("password").assertDoesNotExist()            // nothing to type
        compose.onNodeWithText(SavedPassword.line(SavedKind.FINGERPRINT, "Main laptop")).performScrollTo().assertExists()
        compose.onNodeWithText("Two fingerprint prompts", substring = true).assertExists()
        compose.onNodeWithText("Log back in").performScrollTo().performClick()
        compose.onNodeWithTag("saved-password").performScrollTo()
        assertNoSmallText()
        shot("crash-answer-saved")
        compose.onNodeWithText("Type the password instead").performScrollTo().performClick()
        assertEquals(listOf("yes", "type"), clicks)
    }

    @Test fun typingInsteadShowsTheField() {
        show(state(hasKey = true).copy(saved = SavedKind.FINGERPRINT, typing = true))
        compose.onNodeWithTag("password").performScrollTo().assertExists()
        compose.onNodeWithText(CrashLogin.fieldHint(SavedKind.FINGERPRINT, true)).assertExists()
        compose.onNodeWithText("Remember for this computer").assertDoesNotExist()   // it is saved already
    }

    @Test fun nothingSavedTypesAndOffersRemember() {
        show(state(hasKey = true).copy(canRemember = true, remember = true))
        compose.onNodeWithTag("password").performScrollTo().assertExists()
        compose.onNodeWithText("Typed every time", substring = true).assertDoesNotExist()
        compose.onNodeWithText("Remember for this computer").performScrollTo().assertExists()
        compose.onNodeWithText("Your fingerprint then signs the answer.", substring = true).assertExists()
        compose.onNodeWithTag("password").performScrollTo()
        assertNoSmallText()
        shot("crash-answer-typed")
    }

    @Test fun setUpWithTheSavedPassword() {
        show(state(hasKey = false).copy(saved = SavedKind.FINGERPRINT))
        compose.onNodeWithTag("password").assertDoesNotExist()
        compose.onNodeWithText(CrashLogin.setUpText("Main laptop", SavedKind.FINGERPRINT, false)).performScrollTo().assertExists()
        compose.onNodeWithText("Set up this phone").performScrollTo().assertIsEnabled().performClick()
        assertEquals(listOf("setup"), clicks)
        shot("crash-setup-saved")
    }

    @Test fun noteIsNotAnError() {
        show(state(hasKey = true).copy(note = "This phone is set up. Now log back in."))
        compose.onNodeWithTag("note").performScrollTo().assertExists()
        compose.onNodeWithTag("status").assertDoesNotExist()
    }

    /** The computer page's "Set up this phone" dialog (the 16:49 report: it said fingerprint but asked to type). */
    private fun showDialog(saved: SavedKind, showsField: Boolean, password: String = "") = compose.setContent {
        GatewayTheme {
            Surface(color = MaterialTheme.colorScheme.surface) {
                CrashSetUpDialog(laptop = "Main laptop", saved = saved, showsField = showsField, password = password,
                    busy = false, error = null, remember = true, canRemember = true,
                    onPassword = {}, onRemember = {}, onTypeInstead = { clicks.add("type") },
                    onConfirm = { clicks.add("confirm") }, onCancel = { clicks.add("cancel") })
            }
        }
    }

    @Test fun setUpDialogWithASavedPassword() {
        showDialog(SavedKind.FINGERPRINT, showsField = false)
        compose.onNodeWithTag("setup-password").assertDoesNotExist()
        compose.onNodeWithTag("setup-saved").assertExists()
        compose.onNodeWithText("Set up with fingerprint").assertIsEnabled().performClick()
        compose.onNodeWithText("Type the password instead").performClick()
        assertEquals(listOf("confirm", "type"), clicks)
        assertNoSmallText()
        shotDialog("crash-setup-dialog-saved")
    }

    // The typed variant (a text field in a dialog window) never goes idle under Robolectric, with or without a manual
    // clock (0.7.3's dialog had the same field and works on the tablet): it is checked on the emulator instead.

    /** A dialog lives in its own window: draw the screen, then that window over it, centred. */
    private fun shotDialog(name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        compose.waitForIdle()
        val screen = compose.activity.window.decorView
        val dialog = org.robolectric.shadows.ShadowDialog.getLatestDialog().window!!.decorView
        val bitmap = Bitmap.createBitmap(screen.width, screen.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread {
            val c = Canvas(bitmap)
            screen.draw(c)
            c.drawColor(0x66000000)                                     // the scrim
            c.translate((screen.width - dialog.width) / 2f, (screen.height - dialog.height) / 2f)
            dialog.draw(c)
        }
        File(dir, "$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }
}
