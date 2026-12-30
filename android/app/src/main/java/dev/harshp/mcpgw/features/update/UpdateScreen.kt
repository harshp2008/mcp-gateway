@file:OptIn(ExperimentalMaterial3Api::class, androidx.compose.material3.ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.features.update

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.LoadingIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.repeatOnLifecycle
import dev.harshp.mcpgw.core.UpdateLogic
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.core.Updater.Phase
import dev.harshp.mcpgw.ui.Live
import dev.harshp.mcpgw.ui.MarkdownText
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.SectionTitle
import dev.harshp.mcpgw.ui.fmtAgo
import dev.harshp.mcpgw.ui.readingWidth
import kotlinx.coroutines.delay

/** What the App updates screen draws. */
data class UpdateUi(
    val version: String,
    val code: Long,
    /** Last check, epoch ms; 0 = never. */
    val lastCheck: Long = 0,
    val release: UpdateLogic.Release? = null,
    val phase: Phase = Phase.IDLE,
    val busy: Boolean = false,
    val progress: Float = 0f,
    val message: String? = null,
    /** The download size to ask about on mobile data; null = not asking. */
    val meteredSize: Long? = null,
    val canInstall: Boolean = true,
    val autoCheck: Boolean = true,
) {
    /** A newer release is on screen, with its notes and the update button. */
    val offer: Boolean
        get() = release != null && (phase == Phase.AVAILABLE || phase == Phase.DOWNLOADING || phase == Phase.VERIFYING ||
            phase == Phase.INSTALLING || (phase == Phase.ERROR && release.version != version))
}

/** What the update screen's buttons do (replaced in tests). */
class UpdateActions(
    val back: () -> Unit = {},
    val check: () -> Unit = {},
    val download: (allowMetered: Boolean) -> Unit = {},
    val onWifi: () -> Unit = {},
    val installSetting: () -> Unit = {},
    val autoCheck: (Boolean) -> Unit = {},
)

/** v0.4: App updates (GitHub Releases). Flat list like the Computer screen. */
@Composable
fun UpdateScreen(nav: Nav) {
    val ctx = LocalContext.current
    // bumped on resume too: the install permission may have changed in Settings
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val s = Updater.State
    var auto by remember { mutableStateOf(Updater.autoCheck(ctx)) }
    val current = remember { Updater.currentVersionName(ctx) }
    val code = remember { Updater.currentVersionCode(ctx) }
    // also after a restart of the process, or a failed check, left no release to show
    LaunchedEffect(Unit) { if (s.release == null && !s.busy) Updater.check(ctx) }

    // An install Android never answers (the screen was left or swiped away, or could not open from the background)
    // must not keep the buttons off: once this screen is back in front for a moment, offer to try again.
    val lifecycle = LocalLifecycleOwner.current.lifecycle
    LaunchedEffect(lifecycle, s.sessionId, s.handedOver, s.retryOffered) {
        if (!s.handedOver || s.retryOffered) return@LaunchedEffect
        lifecycle.repeatOnLifecycle(Lifecycle.State.RESUMED) {
            delay(Updater.ANSWER_GRACE_MS)
            Updater.noAnswer(s.sessionId)
        }
    }

    val r = s.release
    UpdateContent(
        UpdateUi(
            version = current, code = code, lastCheck = Updater.lastCheck(ctx), release = r, phase = s.phase, busy = s.busy,
            progress = s.progress, message = s.message,
            meteredSize = if (s.askMetered && r != null) s.meta?.size ?: r.apkSize else null,
            canInstall = Updater.canInstall(ctx), autoCheck = auto,
        ),
        UpdateActions(
            back = { nav.pop() },
            check = { Updater.check(ctx) },
            download = { Updater.downloadAndInstall(ctx, allowMetered = it) },
            onWifi = {
                if (r != null) Updater.remindOnWifi(ctx, r.version)
                s.askMetered = false
                s.message = "Gateway will remind you when this phone is on Wi-Fi."
            },
            installSetting = { runCatching { ctx.startActivity(Updater.installPermissionIntent(ctx)) } },
            autoCheck = { auto = it; Updater.setAutoCheck(ctx, it) },
        ),
    )
}

/** The screen itself, with no state of its own: the tests and renders use it as it is. */
@Composable
fun UpdateContent(ui: UpdateUi, actions: UpdateActions, onLink: ((String) -> Unit)? = null) {
    Scaffold(
        topBar = {
            TopAppBar(
                title = { Text("App updates") },
                navigationIcon = {
                    IconButton(onClick = actions.back, shapes = IconButtonDefaults.shapes()) {
                        Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back")
                    }
                },
                actions = {
                    IconButton(enabled = !ui.busy, onClick = actions.check, shapes = IconButtonDefaults.shapes()) {
                        Icon(Icons.Filled.Refresh, "Check for updates")
                    }
                },
            )
        },
        bottomBar = { if (ui.offer) UpdateActionArea(ui, actions) },
    ) { pad ->
        Column(Modifier.padding(pad).verticalScroll(rememberScrollState()).testTag("update:scroll").readingWidth()) {
            ListItem(
                supportingContent = {
                    Text("Version code ${ui.code}" + if (ui.lastCheck > 0) " · checked ${fmtAgo(ui.lastCheck / 1000.0)}" else "")
                },
            ) { Text("This app: ${ui.version}") }
            HorizontalDivider()

            if (ui.phase == Phase.CHECKING) Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                LoadingIndicator(Modifier.size(32.dp)); Spacer(Modifier.width(8.dp))
                Text("Checking GitHub...", style = MaterialTheme.typography.bodyLarge)
            }
            val r = ui.release
            if (ui.offer && r != null) {
                SectionTitle("Gateway ${r.version}")
                if (r.notes.isNotBlank()) MarkdownText(
                    r.notes, Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 8.dp).testTag("update:notes"), onLink,
                )
                Column(Modifier.padding(horizontal = 16.dp, vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(
                        r.apkName + (if (r.apkSize > 0) " · ${"%.1f".format(r.apkSize / 1_048_576.0)} MB" else ""),
                        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (!ui.canInstall) Text(
                        "Android asks once before an app may install updates: tap below, turn on " +
                            "\"Allow from this source\" for Gateway, then come back.",
                        style = MaterialTheme.typography.bodyLarge,
                    )
                    Text(
                        "Before installing, the app checks the file against the release's SHA256SUMS and that it is signed " +
                            "with the same key as this app. Android then asks you to confirm. Pairings and saved passwords stay.",
                        style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.testTag("update:last"),
                    )
                }
                HorizontalDivider()
            } else ui.message?.let { StatusLine(it, ui.phase, Modifier.padding(horizontal = 16.dp, vertical = 10.dp)) }

            // 0.5.0: how updates reach this phone, and Android's 2027 rule for apps from unregistered developers.
            SectionTitle("About updates")
            Text(
                "The easy way: plug this phone into a laptop that runs the gateway (USB or Wireless debugging). The " +
                    "laptop updates the app by itself (mcp-gateway app update). This screen is the optional way to " +
                    "update without a laptop.\n\nFrom 2027 Android asks for a one-time \"advanced flow\" on the " +
                    "phone before an app from a developer that is not registered with Google can update itself. " +
                    "Gateway is not registered (on purpose: no Play Store, no Google account needed). Updates from a " +
                    "laptop over adb never need that step.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 8.dp),
            )
            HorizontalDivider()
            ListItem(
                supportingContent = {
                    Text("Wi-Fi or mobile data. Only a small check; the app is downloaded when you tap Download.",
                        style = MaterialTheme.typography.bodyLarge)
                },
                trailingContent = { Switch(checked = ui.autoCheck, onCheckedChange = actions.autoCheck) },
            ) { Text("Check once a day") }
            HorizontalDivider()
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun StatusLine(text: String, phase: Phase, modifier: Modifier = Modifier) {
    Text(
        text, style = MaterialTheme.typography.bodyLarge,
        color = if (phase == Phase.ERROR) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
        modifier = modifier.testTag("update:status"),
    )
}

/**
 * The pinned bottom action area: what is happening, and the one button that moves the update on. The notes scroll
 * above it (the Scaffold keeps their end clear of it).
 */
@Composable
private fun UpdateActionArea(ui: UpdateUi, actions: UpdateActions) {
    val r = ui.release ?: return
    Surface(color = MaterialTheme.colorScheme.surfaceContainer, modifier = Modifier.fillMaxWidth().testTag("update:bar")) {
        Column(
            Modifier.navigationBarsPadding().readingWidth().padding(horizontal = 16.dp, vertical = 12.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            when (ui.phase) {
                Phase.DOWNLOADING -> {
                    Text("Downloading...", style = MaterialTheme.typography.bodyLarge)
                    LinearWavyProgressIndicator(progress = { ui.progress }, modifier = Modifier.fillMaxWidth())
                }
                Phase.VERIFYING -> Text("Checking the file and its signature...", style = MaterialTheme.typography.bodyLarge)
                else -> ui.message?.let { StatusLine(it, ui.phase) }
            }
            val wide = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight)
            val size = ui.meteredSize
            when {
                !ui.canInstall -> {
                    Text("Allow Gateway to install updates first.", style = MaterialTheme.typography.bodyLarge)
                    Button(onClick = actions.installSetting, modifier = wide.testTag("update:allow"), shapes = ButtonDefaults.shapes()) {
                        Text("Open the install setting", style = MaterialTheme.typography.titleMedium)
                    }
                }
                size != null -> {
                    // 0.5.0: mobile data: ask before ~40 MB
                    Text(UpdateLogic.meteredQuestion(r.version, size), style = MaterialTheme.typography.bodyLarge)
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(onClick = { actions.download(true) }, shapes = ButtonDefaults.shapes()) { Text("Update now") }
                        FilledTonalButton(onClick = actions.onWifi, shapes = ButtonDefaults.shapes()) { Text("On Wi-Fi") }
                    }
                }
                else -> Button(
                    enabled = !ui.busy, onClick = { actions.download(false) }, modifier = wide.testTag("update:install"),
                    shapes = ButtonDefaults.shapes(),
                ) { Text("Download and install", style = MaterialTheme.typography.titleMedium) }
            }
        }
    }
}
