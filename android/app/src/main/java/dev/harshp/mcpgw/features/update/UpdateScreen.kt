@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.features.update

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.UpdateLogic
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.core.Updater.Phase
import dev.harshp.mcpgw.ui.Live
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.SectionTitle
import dev.harshp.mcpgw.ui.fmtAgo

/** v0.4: App updates (GitHub Releases). Flat list like the Computer screen. */
@Composable
fun UpdateScreen(nav: Nav) {
    val ctx = LocalContext.current
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val s = Updater.State
    var auto by remember { mutableStateOf(Updater.autoCheck(ctx)) }
    val current = remember { Updater.currentVersionName(ctx) }
    val code = remember { Updater.currentVersionCode(ctx) }
    val busy = s.phase == Phase.CHECKING || s.phase == Phase.DOWNLOADING || s.phase == Phase.VERIFYING || s.phase == Phase.INSTALLING
    LaunchedEffect(Unit) { if (s.phase == Phase.IDLE) Updater.check(ctx) }

    Scaffold(topBar = {
        TopAppBar(
            title = { Text("App updates") },
            navigationIcon = { IconButton(onClick = { nav.pop() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
            actions = { IconButton(enabled = !busy, onClick = { Updater.check(ctx) }) { Icon(Icons.Filled.Refresh, "Check for updates") } },
        )
    }) { pad ->
        Column(Modifier.padding(pad).verticalScroll(rememberScrollState())) {
            ListItem(
                headlineContent = { Text("This app: $current") },
                supportingContent = {
                    val last = Updater.lastCheck(ctx)
                    Text("Version code $code" + if (last > 0) " · checked ${fmtAgo(last / 1000.0)}" else "")
                },
            )
            HorizontalDivider()

            val r = s.release
            when (s.phase) {
                Phase.CHECKING -> Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 2.dp); Spacer(Modifier.width(12.dp)); Text("Checking GitHub...")
                }
                else -> {}
            }
            if (r != null && (s.phase == Phase.AVAILABLE || s.phase == Phase.DOWNLOADING || s.phase == Phase.VERIFYING ||
                    s.phase == Phase.INSTALLING || (s.phase == Phase.ERROR && r.version != current))) {
                SectionTitle("Gateway ${r.version}", Modifier.padding(start = 12.dp))
                if (r.notes.isNotBlank()) Text(
                    r.notes, style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                )
                Text(
                    r.apkName + (if (r.apkSize > 0) " · ${"%.1f".format(r.apkSize / 1_048_576.0)} MB" else ""),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
                )
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    if (!Updater.canInstall(ctx)) {
                        Text(
                            "Android asks once before an app may install updates: tap below, turn on " +
                                "\"Allow from this source\" for Gateway, then come back.",
                            style = MaterialTheme.typography.bodyMedium,
                        )
                        FilledTonalButton(onClick = { runCatching { ctx.startActivity(Updater.installPermissionIntent(ctx)) } }) {
                            Text("Open the install setting")
                        }
                    }
                    when (s.phase) {
                        Phase.DOWNLOADING -> {
                            Text("Downloading...", style = MaterialTheme.typography.bodyMedium)
                            LinearProgressIndicator(progress = { s.progress }, modifier = Modifier.fillMaxWidth())
                        }
                        Phase.VERIFYING -> Text("Checking the file and its signature...", style = MaterialTheme.typography.bodyMedium)
                        else -> if (s.askMetered) {
                            // 0.5.0: mobile data: ask before ~40 MB
                            Text(UpdateLogic.meteredQuestion(r.version, s.meta?.size ?: r.apkSize), style = MaterialTheme.typography.bodyMedium)
                            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                                Button(onClick = { Updater.downloadAndInstall(ctx, allowMetered = true) }) { Text("Update now") }
                                FilledTonalButton(onClick = {
                                    Updater.remindOnWifi(ctx, r.version)
                                    s.askMetered = false
                                    s.message = "Gateway will remind you when this phone is on Wi-Fi."
                                }) { Text("On Wi-Fi") }
                            }
                        } else Button(
                            enabled = !busy && Updater.canInstall(ctx),
                            onClick = { Updater.downloadAndInstall(ctx) },
                            modifier = Modifier.fillMaxWidth().height(56.dp),
                            shape = MaterialTheme.shapes.extraLarge,
                        ) { Text("Download and install") }
                    }
                    Text(
                        "Before installing, the app checks the file against the release's SHA256SUMS and that it is signed with " +
                            "the same key as this app. Android then asks you to confirm. Pairings and saved passwords stay.",
                        style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
                HorizontalDivider()
            }
            s.message?.let {
                Text(it, style = MaterialTheme.typography.bodyMedium,
                    color = if (s.phase == Phase.ERROR) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 10.dp))
            }
            // 0.5.0: how updates reach this phone, and Android's 2027 rule for apps from unregistered developers.
            SectionTitle("About updates", Modifier.padding(start = 12.dp))
            Text(
                "The easy way: plug this phone into a laptop that runs the gateway (USB or Wireless debugging). The " +
                    "laptop updates the app by itself (mcp-gateway app update). This screen is the optional way to " +
                    "update without a laptop.\n\nFrom 2027 Android asks for a one-time \"advanced flow\" on the " +
                    "phone before an app from a developer that is not registered with Google can update itself. " +
                    "Gateway is not registered (on purpose: no Play Store, no Google account needed). Updates from a " +
                    "laptop over adb never need that step.",
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp),
            )
            HorizontalDivider()
            ListItem(
                headlineContent = { Text("Check once a day") },
                supportingContent = { Text("Wi-Fi or mobile data. Only a small check; the app is downloaded when you tap Download.") },
                trailingContent = { Switch(checked = auto, onCheckedChange = { auto = it; Updater.setAutoCheck(ctx, it) }) },
            )
            HorizontalDivider()
            Spacer(Modifier.height(24.dp))
        }
    }
}
