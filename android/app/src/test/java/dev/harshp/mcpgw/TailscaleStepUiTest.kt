package dev.harshp.mcpgw

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ActivityScenario
import dev.harshp.mcpgw.core.TailPeer
import dev.harshp.mcpgw.core.TailscaleSetup.Stage
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.TailscaleStepActions
import dev.harshp.mcpgw.ui.TailscaleStepContent
import dev.harshp.mcpgw.ui.TailscaleStepState
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * Onboarding's Tailscale step in each stage (record 2026-12-31_0608): which buttons it shows, what they do,
 * and renders light and dark (build/outputs/shots/phone-tailscale-<stage>-<theme>.png).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class TailscaleStepUiTest {
    @get:Rule val compose = createEmptyComposeRule()

    private val now = 1_800_000_000L
    private fun state(stage: Stage, expiry: Long = 0, waiting: Boolean = false, stale: List<TailPeer> = emptyList(),
                      summary: String = "Signed in as gateway-sm-x616b-1 (100.71.4.20)") =
        TailscaleStepState(stage, summary, "gateway-sm-x616b-1", expiry, now, waiting, stale)

    private val calls = mutableListOf<String>()
    private val actions = TailscaleStepActions(
        openAdmin = { calls += "admin:$it" }, cancelAdmin = { calls += "cancel" },
        keepExpiry = { calls += "keep:$it" }, turnOn = { calls += "on" }, openMachines = { calls += "machines" },
    )

    private fun show(s: TailscaleStepState, dark: Boolean = false, name: String? = null) {
        RuntimeEnvironment.setQualifiers(if (dark) "+night" else "+notnight")
        val sc = ActivityScenario.launch(ComponentActivity::class.java)
        open += sc
        run {
            sc.onActivity { a ->
                a.setContent {
                    GatewayTheme(dark) {
                        Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                            Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp)) {
                                TailscaleStepContent(s, actions) { Button(onClick = { calls += "signin" }) { Text("Sign in (opens the browser)") } }
                            }
                        }
                    }
                }
            }
            compose.waitForIdle()
            if (name != null) { sc.onActivity { save(it, "$name-" + if (dark) "dark" else "light") }; sc.close(); open -= sc }
        }
    }

    // Click tests keep their activity open until the test ends (closing it drops the compose tree).
    private val open = mutableListOf<ActivityScenario<ComponentActivity>>()
    @After fun closeAll() { open.forEach { it.close() }; open.clear() }

    private fun save(a: Activity, name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        val view = a.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap))
        File(dir, "phone-tailscale-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private val oldCopy = listOf(TailPeer("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", "100.65.153.68", "android", false, true))

    @Test fun renders() {
        val cases = listOf(
            "signin" to state(Stage.SIGN_IN, summary = "Not signed in. Tap to sign in."),
            "approval" to state(Stage.APPROVAL, summary = "Waiting for approval in the Tailscale admin page"),
            "approval-waiting" to state(Stage.APPROVAL, waiting = true),
            "key-expiry" to state(Stage.KEY_EXPIRY, expiry = now + 180 * 86_400L, stale = oldCopy),
            "ready" to state(Stage.READY),
            "ready-kept" to state(Stage.READY, expiry = now + 180 * 86_400L),
        )
        for ((name, s) in cases) for (dark in listOf(false, true)) show(s, dark, name)
    }

    @Test fun approvalHasOneButtonToTheApprovalPage() {
        show(state(Stage.APPROVAL))
        compose.onNodeWithText("Approve this device").performClick()
        assertEquals(listOf("admin:APPROVAL"), calls)
        compose.onNodeWithText("Keep it on").assertDoesNotExist()
    }

    @Test fun waitingOnTheAdminPageCanBeOpenedAgainOrCancelled() {
        show(state(Stage.APPROVAL, waiting = true))
        compose.onNodeWithText("Approve this device").assertDoesNotExist()
        compose.onNodeWithText("Open it again").performClick()
        compose.onNodeWithText("Cancel").performClick()
        assertEquals(listOf("admin:APPROVAL", "cancel"), calls)
    }

    @Test fun keyExpiryTurnOffOrKeep() {
        show(state(Stage.KEY_EXPIRY, expiry = now + 180 * 86_400L))
        compose.onNodeWithText("Turn off key expiry").performClick()
        compose.onNodeWithText("Keep it on").performClick()
        assertEquals(listOf("admin:KEY_EXPIRY", "keep:true"), calls)
    }

    @Test fun keptExpiryCanBeTurnedOffLater() {
        show(state(Stage.READY, expiry = now + 180 * 86_400L))
        compose.onNodeWithText("Turn key expiry off instead").performClick()
        assertEquals(listOf("keep:false"), calls)
    }

    @Test fun readyWithExpiryOffHasNoButtons() {
        show(state(Stage.READY))
        compose.onNodeWithText("Key expiry is off: this device stays signed in.").assertExists()
        compose.onNodeWithText("Turn key expiry off instead").assertDoesNotExist()
        compose.onNodeWithText("Open the Machines page").assertDoesNotExist()
    }

    @Test fun anOldCopyIsNamedWithAWayToRemoveIt() {
        show(state(Stage.READY, stale = oldCopy))
        compose.onNodeWithText("The old entry gateway-sm-x616b (100.65.153.68) is offline", substring = true).assertExists()
        compose.onNodeWithText("Open the Machines page").performClick()
        assertEquals(listOf("machines"), calls)
    }

    @Test fun signInShowsTheSignInButton() {
        show(state(Stage.SIGN_IN, summary = "Not signed in. Tap to sign in."))
        compose.onNodeWithText("Sign in (opens the browser)").performClick()
        compose.onNodeWithText("Approve this device").assertDoesNotExist()
        assertEquals(listOf("signin"), calls)
    }

    @Test fun offHasTurnOn() {
        show(state(Stage.OFF, summary = "Off (uses the Tailscale app if it is on)"))
        compose.onNodeWithText("Turn on").performClick()
        assertEquals(listOf("on"), calls)
    }
}
