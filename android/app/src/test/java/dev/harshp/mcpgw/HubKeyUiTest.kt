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
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ActivityScenario
import dev.harshp.mcpgw.core.HubKey
import dev.harshp.mcpgw.core.TailscaleSetup.Stage
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.HubKeyActions
import dev.harshp.mcpgw.ui.HubKeyCard
import dev.harshp.mcpgw.ui.TailscaleStepActions
import dev.harshp.mcpgw.ui.TailscaleStepContent
import dev.harshp.mcpgw.ui.TailscaleStepState
import org.json.JSONObject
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
import java.util.TimeZone

/**
 * The hub's Tailscale key on screen (docs/TAILSCALE_HUB_KEY.md): Home's card (Approve in one tap, key expiry,
 * Remove only after a yes) and the onboarding step's one tap; renders light and dark in
 * build/outputs/shots/phone-hubkey-<case>-<theme>.png.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class HubKeyUiTest {
    @get:Rule val compose = createEmptyComposeRule()

    private val now = 1_798_712_000L
    private val card = HubKey.parseCard(JSONObject("""
        {"ok": true,
         "waiting": [{"id": "nW", "name": "gateway-pixel-9", "hostname": "gateway-pixel-9", "os": "android",
                      "created": "2026-12-31T10:11:20Z", "approved": false, "key_expiry_off": false, "online": true}],
         "recent": [{"id": "nN", "name": "gateway-sm-x616b-1", "hostname": "gateway-sm-x616b", "os": "android",
                     "created": "2026-12-31T10:03:20Z", "approved": true, "key_expiry_off": false, "online": true,
                     "old_copies": [{"id": "nO", "name": "gateway-sm-x616b", "last_seen": "2026-12-30T10:13:20Z"}]}],
         "log": [{"time": 1798711000, "action": "approve", "device": "gateway-pixel-8", "result": "ok",
                  "by": {"phone": "phone", "computer": "laptop"}}]}
    """.trimIndent()))

    private val calls = mutableListOf<String>()
    private val actions = HubKeyActions(
        approve = { calls += "approve:${it.id}" }, keyOff = { calls += "keyoff:${it.id}" },
        remove = { o, d -> calls += "remove:${o.id}:${d.id}" },
    )

    private val open = mutableListOf<ActivityScenario<ComponentActivity>>()
    @After fun closeAll() { open.forEach { it.close() }; open.clear() }

    private fun show(dark: Boolean = false, name: String? = null, content: @Composable () -> Unit) {
        RuntimeEnvironment.setQualifiers(if (dark) "+night" else "+notnight")
        val sc = ActivityScenario.launch(ComponentActivity::class.java)
        open += sc
        sc.onActivity { a ->
            a.setContent {
                GatewayTheme(dark) {
                    Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                        Column(Modifier.verticalScroll(rememberScrollState()).padding(16.dp)) { content() }
                    }
                }
            }
        }
        compose.waitForIdle()
        if (name != null) { sc.onActivity { save(it, "$name-" + if (dark) "dark" else "light") }; sc.close(); open -= sc }
    }

    private fun save(a: Activity, name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        val view = a.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap))
        File(dir, "phone-hubkey-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    @Composable
    private fun TheCard(c: HubKey.Card = card, busy: String = "", said: String? = null) =
        HubKeyCard(c, "tvbox", "gateway-sm-x616b-1", now, busy, said, actions, TimeZone.getTimeZone("UTC"))

    private fun step(stage: Stage, offer: HubKey.Offer?, busy: Boolean = false, said: String? = null) =
        TailscaleStepState(stage, "Signed in", "gateway-sm-x616b-1", if (stage == Stage.KEY_EXPIRY) now + 180 * 86_400L else 0,
            now, false, hubOffer = offer, hubBusy = busy, hubSaid = said, hubName = "tvbox")

    private val stepActions = TailscaleStepActions(openAdmin = { calls += "admin:$it" }, keepExpiry = { calls += "keep:$it" },
        useHub = { calls += "hub:$it" })

    @Test fun renders() {
        for (dark in listOf(false, true)) {
            show(dark, "card") { TheCard() }
            show(dark, "card-busy") { TheCard(busy = "nW", said = "Key expiry off for gateway-sm-x616b-1.") }
            show(dark, "step-approval") { TailscaleStepContent(step(Stage.APPROVAL, HubKey.Offer.Approve("nW")), stepActions) { } }
            show(dark, "step-key-expiry") { TailscaleStepContent(step(Stage.KEY_EXPIRY, HubKey.Offer.KeyOff("nN")), stepActions) { } }
            show(dark, "step-approval-nokey") { TailscaleStepContent(step(Stage.APPROVAL, null), stepActions) { } }
        }
    }

    @Test fun approveIsOneTap() {
        show { TheCard() }
        compose.onNodeWithText("Approves it and turns its key expiry off", substring = true).assertExists()
        compose.onNodeWithTag("approve:nW").performClick()
        assertEquals(listOf("approve:nW"), calls)
    }

    @Test fun keyExpiryForADeviceThatJustJoined() {
        show { TheCard() }
        compose.onNodeWithText("gateway-sm-x616b-1 (this device)").assertExists()
        compose.onNodeWithTag("keyoff:nN").performClick()
        assertEquals(listOf("keyoff:nN"), calls)
    }

    @Test fun removeAsksFirstAndCancelRemovesNothing() {
        show { TheCard() }
        compose.onNodeWithTag("remove:nO").performClick()
        compose.onNodeWithText("This can't be undone", substring = true).assertExists()
        compose.onNodeWithTag("remove-no").performClick()
        assertEquals(emptyList<String>(), calls)
        compose.onNodeWithText("Remove the old copy?").assertDoesNotExist()
    }

    @Test fun removeAfterYes() {
        show { TheCard() }
        compose.onNodeWithTag("remove:nO").performClick()
        compose.onNodeWithTag("remove-yes").performClick()
        assertEquals(listOf("remove:nO:nN"), calls)
    }

    @Test fun whileAskingTheButtonIsReplacedAndTheResultShown() {
        show { TheCard(busy = "nW", said = "Approved gateway-pixel-9; key expiry off.") }
        compose.onNodeWithTag("approve:nW").assertDoesNotExist()
        compose.onNodeWithText("Asking your hub…").assertExists()
        compose.onNodeWithTag("hubkey-said").assertExists()
    }

    @Test fun theLogIsShown() {
        show { TheCard() }
        compose.onNodeWithText("Approved gateway-pixel-8 · 31 Dec 09:56 · phone via laptop").assertExists()
    }

    @Test fun anErrorIsShown() {
        show { TheCard(HubKey.parseCard(JSONObject("""{"ok": false, "error": "broker_unreachable", "log": []}"""))) }
        compose.onNodeWithText("The hub could not reach your computer to check this phone. Is it on?").assertExists()
    }

    @Test fun stepApprovesWithTheHubInOneTap() {
        show { TailscaleStepContent(step(Stage.APPROVAL, HubKey.Offer.Approve("nW")), stepActions) { } }
        compose.onNodeWithText("Approve with your hub").performClick()
        compose.onNodeWithText("Use the Machines page instead").performClick()
        assertEquals(listOf("hub:Approve(id=nW)", "admin:APPROVAL"), calls)
    }

    @Test fun stepKeyExpiryWithTheHub() {
        show { TailscaleStepContent(step(Stage.KEY_EXPIRY, HubKey.Offer.KeyOff("nN")), stepActions) { } }
        compose.onNodeWithText("Turn off key expiry").performClick()
        compose.onNodeWithText("Keep it on").performClick()
        assertEquals(listOf("hub:KeyOff(id=nN)", "keep:true"), calls)
    }

    @Test fun stepWithoutAHubKeyKeepsTheMachinesPage() {
        show { TailscaleStepContent(step(Stage.APPROVAL, null), stepActions) { Button(onClick = {}) { Text("x") } } }
        compose.onNodeWithText("Approve with your hub").assertDoesNotExist()
        compose.onNodeWithText("Gateway on another phone or tablet?", substring = true).assertExists()
        compose.onNodeWithText("Approve this device").performClick()
        assertEquals(listOf("admin:APPROVAL"), calls)
    }
}
