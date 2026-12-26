package dev.harshp.mcpgw

import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asAndroidBitmap
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.captureToImage
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import dev.harshp.mcpgw.features.sudo.CrashInfo
import dev.harshp.mcpgw.features.sudo.CrashLoginContent
import dev.harshp.mcpgw.features.sudo.CrashScreenState
import dev.harshp.mcpgw.features.sudo.SavedKind
import dev.harshp.mcpgw.features.sudo.SudoInfo
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.features.sudo.SudoSettingsActions
import dev.harshp.mcpgw.features.sudo.SudoSettingsSection
import dev.harshp.mcpgw.features.sudo.WithoutAsking
import dev.harshp.mcpgw.features.sudo.WithoutAskingDialog
import dev.harshp.mcpgw.ui.GatewayTheme
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * 0.7.4 (broker 0.1.6): the "Log back in without asking" row as drawn, its turn-on dialog, and "Asked by" on the crash
 * screen, at a phone's size. No limit must be red (the error role), chosen or not (Harsh, 26 Dec 13:49 IST).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CrashNoAskUiTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()
    private val calls = mutableListOf<String>()
    private val actions = SudoSettingsActions(
        crashNoAsk = { calls.add("crash ${WithoutAsking.label(it)}") },
        custom = { calls.add("custom ${it.key}") },
    )

    private fun info(crash: String, crashOn: Boolean = true) = SudoJson.info(JSONObject("""{"version":"0.1.6",
        "bypass":{"on":false},"bypass_hours":4,"bypass_minutes":240,"bypass_no_limit":true,"custom_lengths":true,
        "cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"minutes":720,"active":0},
        "features":{"crash_login":$crashOn},"crash_login":{"available":true,"bypass":$crash}}"""))
    private val off = """{"on":false,"minutes":60}"""
    private val noLimit = """{"on":true,"since":100,"until":null,"minutes":"none"}"""
    private val fourHours = """{"on":true,"since":100,"until":14500,"minutes":240}"""
    private var errorArgb = 0

    private fun show(i: SudoInfo, dark: Boolean = false) = compose.setContent {
        GatewayTheme(dark) {
            errorArgb = MaterialTheme.colorScheme.error.toArgb()
            Surface(color = MaterialTheme.colorScheme.surface) {
                Column(Modifier.verticalScroll(rememberScrollState())) {
                    SudoSettingsSection(info = i, grants = null, now = 1000.0, clock = { "18:00" }, actions = actions,
                        friendly = "Main laptop")
                }
            }
        }
    }

    private fun shot(name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        compose.waitForIdle()
        val v = compose.activity.window.decorView
        val b = Bitmap.createBitmap(v.width, v.height, Bitmap.Config.ARGB_8888)
        compose.runOnUiThread { v.draw(Canvas(b)) }
        File(dir, "crashnoask-$name.png").outputStream().use { b.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    /** How many pixels of a node have exactly the theme's error colour. */
    private fun redPixels(tag: String, scroll: Boolean = true): Int {
        val node = compose.onNodeWithTag(tag)
        val bmp = (if (scroll) node.performScrollTo() else node).captureToImage().asAndroidBitmap()
        var n = 0
        for (x in 0 until bmp.width) for (y in 0 until bmp.height) if (bmp.getPixel(x, y) == errorArgb) n++
        return n
    }

    @Test fun theRowHasTheSamePatternAndNoLimitIsRed() {
        show(info(off))
        for (c in WithoutAsking.CHOICES) compose.onNodeWithTag(WithoutAsking.tag(c)).performScrollTo().assertIsEnabled()
        compose.onNodeWithTag("custom:crash").performScrollTo().assertIsEnabled()        // the pencil
        compose.onNodeWithContentDescription("No limit, dangerous").assertExists()
        compose.onNodeWithTag("crashnoask:danger").performScrollTo()
        compose.onNodeWithText(WithoutAsking.danger("Main laptop")).assertExists()
        assertTrue("No limit's label is red", redPixels("crashnoask:No limit") > 20)
        assertEquals(0, redPixels("crashnoask:4 h"))                                    // the others are not
        assertTrue("the warning line is red", redPixels("crashnoask:danger") > 20)
        shot("off-light")
    }

    @Test fun noLimitChosenIsFilledRed() {
        show(info(noLimit), dark = true)
        compose.onNodeWithTag("crashnoask:state").performScrollTo()
        compose.onNodeWithText("On with no limit · since 18:00").assertExists()
        val bmp = compose.onNodeWithTag("crashnoask:No limit").performScrollTo().captureToImage().asAndroidBitmap()
        var red = 0
        for (x in 0 until bmp.width) for (y in 0 until bmp.height) if (bmp.getPixel(x, y) == errorArgb) red++
        assertTrue("chosen No limit is filled with the error colour ($red of ${bmp.width * bmp.height})",
            red > bmp.width * bmp.height / 3)
        shot("nolimit-dark")
    }

    @Test fun tapsGoToTheActions() {
        show(info(fourHours))
        compose.onNodeWithText("On until 18:00 (3 h 45 min left)", substring = true).assertExists()
        compose.onNodeWithTag("crashnoask:1 h").performScrollTo().performClick()
        compose.onNodeWithTag("crashnoask:No limit").performScrollTo().performClick()
        compose.onNodeWithTag("crashnoask:Off").performScrollTo().performClick()
        compose.onNodeWithTag("custom:crash").performScrollTo().performClick()
        assertEquals(listOf("crash 1 h", "crash No limit", "crash Off", "custom crash"), calls)
        shot("4h-light")
    }

    @Test fun offAtTheLaptopMeansNoChoice() {
        show(info(off, crashOn = false))
        compose.onNodeWithTag("crashnoask:1 h").performScrollTo().assertIsNotEnabled()
        compose.onNodeWithTag("crashnoask:needs").performScrollTo()
        compose.onNodeWithText(WithoutAsking.CRASH_LOGIN_ON).assertExists()
        compose.onNodeWithTag("custom:crash").assertDoesNotExist()
    }

    @Test fun anOlderBrokerHasNoRow() {
        show(SudoJson.info(JSONObject("""{"version":"0.1.5","bypass":{"on":false},"custom_lengths":true,
            "cache":{"minutes":15},"chat_grants":{"hours":12,"minutes":720,"active":0}}""")))
        compose.onNodeWithTag("crashnoask:Off").assertDoesNotExist()
        compose.onNodeWithText(WithoutAsking.TITLE).assertDoesNotExist()
    }

    @Test fun theDialogForNoLimitWarnsInRed() {
        compose.setContent {
            GatewayTheme(false) {
                errorArgb = MaterialTheme.colorScheme.error.toArgb()
                WithoutAskingDialog("Main laptop", WithoutAsking.Choice.NoLimit, SavedKind.FINGERPRINT, showsField = false,
                    password = "", busy = false, error = null, onPassword = {}, onTypeInstead = { calls.add("type") },
                    onConfirm = { calls.add("on") }, onCancel = { calls.add("cancel") })
            }
        }
        compose.onNodeWithText("Log back in without asking, with no limit?").assertExists()
        compose.onNodeWithTag("crashdialog:danger").assertExists()
        compose.onNodeWithTag("crashdialog:saved").assertExists()
        compose.onNodeWithText("Turn on with no limit").assertExists()
        assertTrue("the confirm button is red", redPixels("crashdialog:confirm", scroll = false) > 100)
        compose.onNodeWithTag("crashdialog:confirm").performClick()
        compose.onNodeWithText("Type the password instead").performClick()
        assertEquals(listOf("on", "type"), calls)
        // a dialog has its own window: the dialog node itself, not the activity's window
        val img = compose.onNode(androidx.compose.ui.test.isDialog()).captureToImage().asAndroidBitmap()
        File(File("build/outputs/shots").apply { mkdirs() }, "crashnoask-dialog-nolimit-light.png").outputStream()
            .use { img.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    // The typed variant (a password field in the dialog) is not drawn here: under Robolectric a text field in a dialog
    // never goes idle (the same limit as the set-up dialog, record 2026-12-26_1652 bug 6).

    @Test fun theCrashScreenSaysWhoAsked() {
        val line = "Asked by claude-code #c12c3e."
        compose.setContent {
            GatewayTheme(false) {
                Surface(color = MaterialTheme.colorScheme.surface) {
                    CrashLoginContent(CrashScreenState("Main laptop", CrashInfo("session", 90.0, "GNOME crashed"), "relogin",
                        100.0, 700.0, 200.0, false, true, asked = line), "", onPassword = {}, onApprove = {}, onDeny = {},
                        onSetUp = {})
                }
            }
        }
        compose.onNodeWithTag("crash:asked").assertExists()
        compose.onNodeWithText(line).assertExists()
        shot("crash-screen-asked-light")
    }
}
