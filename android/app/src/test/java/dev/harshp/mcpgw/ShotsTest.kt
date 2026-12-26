package dev.harshp.mcpgw

import android.app.Activity
import android.graphics.Bitmap
import android.graphics.Canvas
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Snackbar
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.test.junit4.createEmptyComposeRule
import androidx.compose.ui.unit.dp
import androidx.test.core.app.ActivityScenario
import androidx.test.core.app.ApplicationProvider
import dev.harshp.mcpgw.features.sudo.ApprovalActivity
import dev.harshp.mcpgw.features.sudo.ChatGrant
import dev.harshp.mcpgw.features.sudo.ComputerContent
import dev.harshp.mcpgw.features.sudo.ComputerState
import dev.harshp.mcpgw.features.sudo.CustomLengthContent
import dev.harshp.mcpgw.features.sudo.Grants
import dev.harshp.mcpgw.features.sudo.Lengths
import dev.harshp.mcpgw.features.sudo.PendingRequest
import dev.harshp.mcpgw.features.sudo.SudoJson
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.HomeActions
import dev.harshp.mcpgw.ui.HomeComputer
import dev.harshp.mcpgw.ui.HomeContent
import dev.harshp.mcpgw.ui.RequestCardLayout
import org.json.JSONObject
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.File

/**
 * 0.7.2 screenshots of every changed screen (no device: `tablet-ok` was absent), drawn from the real composables
 * with /v1/info JSON shaped as broker 0.1.5 answers. Each subclass is one size and font scale; each screen is taken
 * light and dark. Output: build/outputs/shots/<size>-<font>-<screen>-<theme>.png.
 */
@GraphicsMode(GraphicsMode.Mode.NATIVE)
abstract class ShotsBase(private val size: String, private val font: String) {
    @get:Rule val compose = createEmptyComposeRule()

    private fun info(json: String) = SudoJson.info(JSONObject(json))
    private val asking = info("""{"version":"0.1.5","bypass":{"on":false},"bypass_hours":4,"bypass_minutes":240,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"minutes":720,"active":1}}""")
    private val notAsking = info("""{"version":"0.1.5","bypass":{"on":true,"ready":true,"until":7720,"since":-6680,"ran":40,"recent":["apt-get update"]},"bypass_hours":4,"bypass_minutes":240,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":15,"cached":true,"expires_in":-1},"chat_grants":{"hours":12,"minutes":720,"active":0}}""")
    private val ownValues = info("""{"version":"0.1.5","bypass":{"on":true,"ready":true,"until":8500,"since":-500},"bypass_hours":2.5,"bypass_minutes":150,"bypass_no_limit":true,"custom_lengths":true,"cache":{"minutes":90,"cached":true,"expires_in":-1},"chat_grants":{"hours":48,"minutes":2880,"active":0}}""")
    private val oldHelper = info("""{"version":"0.1.3","bypass":{"on":false},"bypass_hours":4,"bypass_no_limit":true,"cache":{"minutes":15,"cached":true,"expires_in":840},"chat_grants":{"hours":12,"active":0}}""")
    private val laptops = listOf(
        HomeComputer("main", "Main laptop", true, null, notAsking),
        HomeComputer("old", "OLD-LAPTOP", false, "timeout", null, lastOnlineAt = 400.0),
    )
    private val clock: (Double) -> String = { "18:40" }
    private val short = PendingRequest("r1", "apt-get install -y ripgrep", "/home/harsh", 0.0, 1060.0, false,
        chat = "claude-ai #3f9a1c", grantHours = 12, grantMinutes = 720)
    private val long = short.copy(id = "r2", cmd = "rsync -a --delete /home/harsh/Documents/GITHUB\\ PROJECTS/ /mnt/backup/projects/ " +
        "&& chown -R harsh:harsh /mnt/backup/projects\n&& find /mnt/backup -name '*.tmp' -delete\n&& sync\n&& echo done")

    private fun save(a: Activity, name: String) {
        val dir = File("build/outputs/shots").apply { mkdirs() }
        val view = a.window.decorView
        val bitmap = Bitmap.createBitmap(view.width, view.height, Bitmap.Config.ARGB_8888)
        view.draw(Canvas(bitmap))
        File(dir, "$size-$font-$name.png").outputStream().use { bitmap.compress(Bitmap.CompressFormat.PNG, 100, it) }
    }

    private fun shot(name: String, tall: Boolean = false, content: @Composable () -> Unit) {
        for (dark in listOf(false, true)) {
            if (tall) RuntimeEnvironment.setQualifiers("+h1900dp")
            RuntimeEnvironment.setQualifiers(if (dark) "+night" else "+notnight")
            ActivityScenario.launch(ComponentActivity::class.java).use { sc ->
                sc.onActivity { a -> a.setContent { GatewayTheme(dark) { Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) { content() } } } }
                compose.waitForIdle()
                sc.onActivity { save(it, "$name-" + if (dark) "dark" else "light") }
            }
        }
    }

    @Test fun homeNotAskingAndOffline() = shot("home-bypass-offline") {
        HomeContent(laptops, emptyList(), update = null, now = 1000.0, clock = clock, actions = HomeActions())
    }

    @Test fun homeTurnedOffWithUndo() = shot("home-undo") {
        Box(Modifier.fillMaxSize()) {
            HomeContent(listOf(HomeComputer("main", "Main laptop", true, null, asking)), emptyList(), update = null, now = 1000.0,
                clock = clock, actions = HomeActions())
            Snackbar(action = { TextButton(onClick = {}) { Text("Undo") } }, modifier = Modifier.align(Alignment.BottomCenter).padding(12.dp)) {
                Text("Main laptop asks again.")
            }
        }
    }

    @Test fun homeRequestShort() = shot("home-request") {
        HomeContent(listOf(HomeComputer("main", "Main laptop", true, null, asking)), emptyList(), update = null, now = 1000.0,
            clock = clock, actions = HomeActions(), waiting = {
                RequestCardLayout("Main laptop", short, 60, busy = false, saved = false, onOpen = {}, crash = {}, review = {},
                    approve = {}, deny = {})
            })
    }

    @Test fun homeRequestCutOff() = shot("home-request-cutoff") {
        HomeContent(listOf(HomeComputer("main", "Main laptop", true, null, asking)), emptyList(), update = null, now = 1000.0,
            clock = clock, actions = HomeActions(), waiting = {
                RequestCardLayout("Main laptop", long, 60, busy = false, saved = false, onOpen = {}, crash = {}, review = {},
                    approve = {}, deny = {})
            })
    }

    @Test fun computerAsking() = shot("computer-asking", tall = true) {
        ComputerContent(ComputerState("Main laptop", true, info = asking,
            grants = Grants(listOf(ChatGrant("a", "claude-ai #3f9a1c", 500.0, 8200.0)), 12), passwordSaved = true),
            now = 1000.0, clock = clock)
    }

    @Test fun computerNotAsking() = shot("computer-not-asking", tall = true) {
        ComputerContent(ComputerState("Main laptop", true, info = notAsking, grants = Grants(emptyList(), 12), passwordSaved = true),
            now = 1000.0, clock = clock)
    }

    /** Values of one's own in effect: the pencil is the chosen one on each row. */
    @Test fun computerOwnValues() = shot("computer-own-values", tall = true) {
        ComputerContent(ComputerState("Main laptop", true, info = ownValues, grants = Grants(emptyList(), 48), passwordSaved = true),
            now = 1000.0, clock = clock)
    }

    /** A sudo helper older than 0.1.5: no pencil, and each row says how to update. */
    @Test fun computerOldHelper() = shot("computer-old-helper", tall = true) {
        ComputerContent(ComputerState("Main laptop", true, info = oldHelper, grants = Grants(emptyList(), 12), passwordSaved = true),
            now = 1000.0, clock = clock)
    }

    @Test fun customRemember() = shot("custom-remember") {
        Column(Modifier.fillMaxWidth().wrapContentWidth().widthIn(max = 640.dp).padding(top = 24.dp)) {
            CustomLengthContent(Lengths.Kind.REMEMBER, now = 1_766_750_000.0, is24h = true, clock = clock, error = null,
                busy = false, onSet = {}, start = Lengths.Custom.For(90))
        }
    }

    @Test fun customFor() = shot("custom-for") {
        Column(Modifier.fillMaxWidth().wrapContentWidth().widthIn(max = 640.dp).padding(top = 24.dp)) {   // the sheet's max width
            CustomLengthContent(Lengths.Kind.NOASK, now = 1_766_750_000.0, is24h = true, clock = clock, error = null, busy = false,
                onSet = {}, start = Lengths.Custom.For(150))
        }
    }

    @Test fun customUntil() = shot("custom-until", tall = true) {
        Column(Modifier.fillMaxWidth().wrapContentWidth().widthIn(max = 640.dp).padding(top = 24.dp)) {   // the sheet's max width
            CustomLengthContent(Lengths.Kind.NOASK, now = 1_766_750_000.0, is24h = true, clock = clock, error = null, busy = false,
                onSet = {}, start = Lengths.Custom.Until(18 * 60))
        }
    }

    @Test fun customBrokerSaidNo() = shot("custom-error") {
        Column(Modifier.fillMaxWidth().wrapContentWidth().widthIn(max = 640.dp).padding(top = 24.dp)) {   // the sheet's max width
            CustomLengthContent(Lengths.Kind.TRUST, now = 1_766_750_000.0, is24h = true, clock = clock,
                error = Lengths.brokerError("Main laptop", "chat_grant_minutes must be 0..10080"), busy = false,
                onSet = {}, start = Lengths.Custom.For(2880))
        }
    }

    @Test fun approvalScreenLongCommand() {
        for (dark in listOf(false, true)) {
            RuntimeEnvironment.setQualifiers(if (dark) "+night" else "+notnight")
            val i = ApprovalActivity.intent(ApplicationProvider.getApplicationContext(), "main", long.copy(expiresAt = 0.0))
            ActivityScenario.launch<ApprovalActivity>(i).use { sc ->
                compose.waitForIdle()
                sc.onActivity { save(it, "approval-cutoff-" + if (dark) "dark" else "light") }
            }
        }
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
class ShotsPhoneTest : ShotsBase("phone", "default")

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi", fontScale = 2.0f)
class ShotsPhoneLargeTest : ShotsBase("phone", "200")

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w1205dp-h753dp-340dpi")
class ShotsTabletTest : ShotsBase("tablet", "default")

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w1205dp-h753dp-340dpi", fontScale = 2.0f)
class ShotsTabletLargeTest : ShotsBase("tablet", "200")
