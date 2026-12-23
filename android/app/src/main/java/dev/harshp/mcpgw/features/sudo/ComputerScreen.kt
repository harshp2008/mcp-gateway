@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package dev.harshp.mcpgw.features.sudo

import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.ui.Live
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.Route
import dev.harshp.mcpgw.ui.StatusColors
import dev.harshp.mcpgw.ui.StatusDot
import dev.harshp.mcpgw.ui.fmtDuration
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.windowLabel
import kotlinx.coroutines.delay

private val WINDOW_CHOICES = listOf(5 to "5 min", 15 to "15 min", 60 to "1 hour", 0 to "Until I turn it off")

/** Per computer: approval window, saved password, bypass (arm -> countdown -> confirm), log, remove. */
@Composable
fun ComputerScreen(nav: Nav, name: String) {
    val ctx = LocalContext.current
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val device = DeviceStore.get(ctx, name)
    if (device == null) { LaunchedEffect(Unit) { nav.pop() }; return }
    val info = Infos.map[name]?.getOrNull()
    val online = Infos.online(name)
    var status by remember { mutableStateOf<String?>(null) }
    var confirmRemove by remember { mutableStateOf(false) }
    // Bypass arming (server times, Unix seconds).
    var confirmAfter by remember { mutableDoubleStateOf(0.0) }
    var armExpires by remember { mutableDoubleStateOf(0.0) }
    var now by remember { mutableDoubleStateOf(nowSec()) }
    val armed = armExpires > now && info?.bypassOn != true
    LaunchedEffect(Unit) { Infos.refresh(ctx, name) }
    LaunchedEffect(info) {
        // Armed earlier and not confirmed yet: pick the countdown up again.
        if (info != null && !info.bypassOn && info.confirmAfter != null && info.armExpires != null && info.armExpires > nowSec()) {
            confirmAfter = info.confirmAfter; armExpires = info.armExpires
        }
    }
    LaunchedEffect(armed) { while (armed) { now = nowSec(); delay(250) } }

    fun bg(work: (SudoApi) -> String?) {
        val api = SudoApi(device.client())
        Thread {
            val msg = try { work(api) } catch (e: Exception) { "Failed: ${e.message ?: "network error"}" }
            android.os.Handler(android.os.Looper.getMainLooper()).post { status = msg; Infos.refresh(ctx, name) }
        }.start()
    }

    Scaffold(topBar = {
        TopAppBar(title = { Text(Discovery.friendly(name)) }, navigationIcon = {
            IconButton(onClick = { nav.pop() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        })
    }) { pad ->
        Column(
            Modifier.padding(pad).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                StatusDot(when (online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12)
                Spacer(Modifier.width(10.dp))
                Text(
                    when (online) { true -> "Online" + (info?.version?.takeIf { it.isNotEmpty() }?.let { " · broker $it" } ?: ""); false -> "Offline: ${Infos.error(name) ?: "?"}"; null -> "Checking..." },
                    style = MaterialTheme.typography.bodyMedium,
                )
            }
            status?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary) }

            Section("Approval window") {
                Text(
                    "After you approve once with the password, $name keeps it for this long. sudo still asks this phone " +
                        "for every command, but inside the window it's a one-tap Approve with no password.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                Spacer(Modifier.height(10.dp))
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    WINDOW_CHOICES.forEach { (m, label) ->
                        FilterChip(
                            selected = info?.cacheMinutes == m, enabled = info != null,
                            onClick = { bg { a -> val r = a.setWindow(m); if (r.ok) "Approval window: ${windowLabel(m)}" else "Not changed: ${r.error}" } },
                            label = { Text(label) },
                        )
                    }
                }
                if (info != null) {
                    Spacer(Modifier.height(6.dp))
                    Text(
                        if (info.cached) "Window open" + (if (info.cacheExpiresIn >= 0) ", ${fmtDuration(info.cacheExpiresIn)} left" else " until you turn it off")
                        else "Window closed: the next sudo needs the password.",
                        style = MaterialTheme.typography.bodySmall,
                    )
                    if (info.cached) TextButton(onClick = { bg { a -> if (a.forget()) "Window closed." else "Server didn't confirm." } }) {
                        Text("Close the window now")
                    }
                }
            }

            Section("Password on this phone") {
                val saved = PasswordVault.has(ctx, name)
                Text(
                    if (saved) "Saved, encrypted in the phone's keystore. Approve unlocks it with fingerprint or screen lock."
                    else "Not saved. Turn on \"Remember for this computer\" when you approve or pair.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                if (saved) TextButton(onClick = { PasswordVault.forget(ctx, name); Live.bump(); status = "Saved password forgotten." }) {
                    Text("Forget saved password")
                }
            }

            BypassCard(
                name = name, on = info?.bypassOn == true, enabled = info != null, armed = armed,
                waitLeft = confirmAfter - now, confirmLeft = armExpires - now,
                onArm = {
                    bg { a ->
                        val r = a.arm()
                        android.os.Handler(android.os.Looper.getMainLooper()).post {
                            confirmAfter = r.confirmAfter; armExpires = r.armExpires; now = nowSec()
                        }
                        null
                    }
                },
                onCancelArm = { armExpires = 0.0 },
                onConfirm = { bg { a -> val r = a.confirm(); if (r.ok) { armExpires = 0.0; "Bypass is ON." } else "Not accepted: ${r.error ?: "try again in a moment"}" } },
                onOff = { bg { a -> if (a.off()) "Bypass is off." else "Server didn't confirm; refresh to check." } },
            )

            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(onClick = { nav.push(Route.Log(name)) }) { Text("View log") }
                TextButton(onClick = { confirmRemove = true }, colors = ButtonDefaults.textButtonColors(contentColor = MaterialTheme.colorScheme.error)) {
                    Text("Remove this computer")
                }
            }
            Spacer(Modifier.height(24.dp))
        }
    }

    if (confirmRemove) AlertDialog(
        onDismissRequest = { confirmRemove = false },
        title = { Text("Remove ${Discovery.friendly(name)}?") },
        text = { Text("The phone forgets this computer, its token and any saved password. Pair again to add it back.") },
        confirmButton = {
            TextButton(onClick = {
                DeviceStore.remove(ctx, name); PasswordVault.forget(ctx, name); PendingStore.remove(name); Infos.map.remove(name)
                WatchService.start(ctx)
                Toast.makeText(ctx, "Removed", Toast.LENGTH_SHORT).show()
                confirmRemove = false; nav.pop()
            }) { Text("Remove") }
        },
        dismissButton = { TextButton(onClick = { confirmRemove = false }) { Text("Cancel") } },
    )
}

@Composable
private fun Section(title: String, content: @Composable ColumnScope.() -> Unit) {
    Card(
        shape = MaterialTheme.shapes.large,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(18.dp)) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.height(6.dp))
            content()
        }
    }
}

@Composable
private fun BypassCard(
    name: String, on: Boolean, enabled: Boolean, armed: Boolean, waitLeft: Double, confirmLeft: Double,
    onArm: () -> Unit, onCancelArm: () -> Unit, onConfirm: () -> Unit, onOff: () -> Unit,
) {
    val danger = MaterialTheme.colorScheme.error
    Card(
        shape = MaterialTheme.shapes.large,
        colors = CardDefaults.cardColors(
            containerColor = if (on || armed) MaterialTheme.colorScheme.errorContainer else MaterialTheme.colorScheme.surfaceContainerHigh
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text("Bypass all permissions", style = MaterialTheme.typography.titleMedium)
                    Text(if (on) "ON: sudo runs without asking" else "Off", style = MaterialTheme.typography.bodyMedium,
                        color = if (on) danger else MaterialTheme.colorScheme.onSurfaceVariant)
                }
                Switch(
                    checked = on || armed, enabled = enabled,
                    onCheckedChange = { want -> if (want) onArm() else if (on) onOff() else onCancelArm() },
                    colors = SwitchDefaults.colors(checkedTrackColor = danger, checkedThumbColor = Color.White),
                )
            }
            if (armed || on) {
                Spacer(Modifier.height(10.dp))
                Row(verticalAlignment = Alignment.Top) {
                    Icon(Icons.Filled.Warning, null, tint = danger)
                    Spacer(Modifier.width(8.dp))
                    Text(
                        "Bypass lets EVERY sudo command on $name run with no prompt at all, until you turn it off. " +
                            "Anything (or anyone) with a shell on that computer gets root. You only get a quiet notification afterwards.",
                        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onErrorContainer,
                    )
                }
            }
            if (armed) {
                Spacer(Modifier.height(12.dp))
                val wait = kotlin.math.ceil(waitLeft).toInt()
                Button(
                    onClick = onConfirm, enabled = wait <= 0,
                    colors = ButtonDefaults.buttonColors(containerColor = danger, contentColor = MaterialTheme.colorScheme.onError),
                    modifier = Modifier.fillMaxWidth().height(52.dp),
                ) {
                    Text(if (wait > 0) "Turn on bypass (wait $wait s)" else "Turn on bypass (${confirmLeft.toInt()} s to confirm)")
                }
            }
        }
    }
}
