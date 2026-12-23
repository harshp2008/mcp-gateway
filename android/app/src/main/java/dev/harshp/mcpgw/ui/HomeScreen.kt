@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.ui

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import android.widget.Toast
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.ElevatedCard
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LargeTopAppBar
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.input.nestedscroll.nestedScroll
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.Device
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.features.sudo.ApprovalActivity
import dev.harshp.mcpgw.features.sudo.Approver
import dev.harshp.mcpgw.features.sudo.Infos
import dev.harshp.mcpgw.features.sudo.PendingRequest
import dev.harshp.mcpgw.features.sudo.PendingStore
import kotlinx.coroutines.delay

fun notificationsAllowed(ctx: Context) = Build.VERSION.SDK_INT < 33 ||
    ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED

fun batteryExempt(ctx: Context) =
    ctx.getSystemService(PowerManager::class.java)?.isIgnoringBatteryOptimizations(ctx.packageName) == true

@Composable
fun HomeScreen(nav: Nav) {
    val ctx = LocalContext.current
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val devices = DeviceStore.all(ctx)
    val pending = PendingStore.all()
    var menu by remember { mutableStateOf(false) }
    val scroll = TopAppBarDefaults.exitUntilCollapsedScrollBehavior()

    LaunchedEffect(Unit) { while (true) { Infos.refresh(ctx); delay(30_000) } }

    Scaffold(
        modifier = Modifier.nestedScroll(scroll.nestedScrollConnection),
        topBar = {
            LargeTopAppBar(
                title = { Text("Gateway") },
                actions = {
                    IconButton(onClick = { Infos.refresh(ctx); Live.bump() }) { Icon(Icons.Filled.Refresh, "Refresh") }
                    IconButton(onClick = { menu = true }) { Icon(Icons.Filled.MoreVert, "More") }
                    DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                        DropdownMenuItem(text = { Text("Run setup again") }, onClick = { menu = false; nav.push(Route.Onboarding) })
                        DropdownMenuItem(text = { Text("Add a computer") }, onClick = { menu = false; nav.push(Route.Add()) })
                    }
                },
                scrollBehavior = scroll,
            )
        },
    ) { pad ->
        LazyColumn(
            contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = pad.calculateTopPadding(), bottom = pad.calculateBottomPadding() + 24.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            item { Row(verticalAlignment = Alignment.CenterVertically) { TailnetChip() } }
            item { SetupCard(nav) }
            item { SectionTitle("Waiting for you") }
            if (pending.isEmpty()) item {
                Card(
                    colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
                    shape = MaterialTheme.shapes.large, modifier = Modifier.fillMaxWidth(),
                ) {
                    Row(Modifier.padding(20.dp), verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Filled.Check, null, tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.width(12.dp))
                        Text("Nothing waiting. Requests pop up here and as a notification.", style = MaterialTheme.typography.bodyMedium)
                    }
                }
            }
            items(pending, key = { "${it.first}/${it.second.id}" }) { (device, r) -> RequestCard(device, r) }
            item { SectionTitle("Computers") }
            if (devices.isEmpty()) item {
                Text("No computers paired yet.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 4.dp))
            }
            items(devices, key = { it.name }) { d -> ComputerCard(d) { nav.push(Route.Computer(d.name)) } }
            item {
                FilledTonalButton(onClick = { nav.push(Route.Add()) }, modifier = Modifier.fillMaxWidth().height(52.dp)) {
                    Icon(Icons.Filled.Add, null); Spacer(Modifier.width(8.dp)); Text("Add a computer")
                }
            }
            item { SectionTitle("Coming later") }
            item {
                Text(
                    "See a computer's screen, run gateway tools and browse storage from the phone.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(start = 4.dp),
                )
            }
        }
    }
}

/** Shown only while something the watcher needs is missing. */
@Composable
private fun SetupCard(nav: Nav) {
    val ctx = LocalContext.current
    val missing = buildList {
        if (!notificationsAllowed(ctx)) add("Notifications are off: requests can't pop up.")
        if (!batteryExempt(ctx)) add("Battery optimisation is on: Android may stop the watcher.")
        when (EmbeddedTailnet.phase) {
            EmbeddedTailnet.Phase.NEEDS_SIGN_IN -> add("Built-in Tailscale is not signed in.")
            EmbeddedTailnet.Phase.NEEDS_APPROVAL -> add("Approve this phone in the Tailscale admin page.")
            else -> {}
        }
    }
    if (missing.isEmpty()) return
    Card(
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.tertiaryContainer),
        shape = MaterialTheme.shapes.large, modifier = Modifier.fillMaxWidth().padding(top = 4.dp),
    ) {
        Column(Modifier.padding(18.dp)) {
            Text("Finish setup", style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.onTertiaryContainer)
            Spacer(Modifier.height(6.dp))
            missing.forEach { Text("• $it", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onTertiaryContainer) }
            Spacer(Modifier.height(10.dp))
            Button(onClick = { nav.push(Route.Onboarding) }) { Text("Fix it") }
        }
    }
}

@Composable
private fun RequestCard(device: String, r: PendingRequest) {
    val act = LocalContext.current as Activity
    var now by remember { mutableDoubleStateOf(nowSec()) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(r.id) { while (true) { now = nowSec(); delay(1000) } }
    val left = (r.expiresAt - now).toInt()
    val saved = r.needsPassword && PasswordVault.has(act, device)
    fun done(res: dev.harshp.mcpgw.features.sudo.AnswerResult, approve: Boolean) {
        busy = false
        Toast.makeText(act, if (res.ok) (if (approve) "Approved" else "Denied") else Approver.errorText(res.error), Toast.LENGTH_SHORT).show()
    }
    ElevatedCard(
        onClick = { act.startActivity(ApprovalActivity.intent(act, device, r)) },
        shape = MaterialTheme.shapes.large,
        colors = CardDefaults.elevatedCardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(Discovery.friendly(device), style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.weight(1f))
                if (r.expiresAt > 0) Text(if (left > 0) "$left s" else "expired", style = MaterialTheme.typography.labelLarge,
                    color = if (left < 15) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onPrimaryContainer)
            }
            Spacer(Modifier.height(8.dp))
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface), shape = MaterialTheme.shapes.medium) {
                Text(r.cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyMedium,
                    maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.fillMaxWidth().padding(12.dp))
            }
            Spacer(Modifier.height(6.dp))
            Text(
                when {
                    !r.needsPassword -> "Inside the approval window: one tap, no password."
                    saved -> "Uses your saved password (fingerprint)."
                    else -> "Needs the password: opens the approval screen."
                },
                style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onPrimaryContainer,
            )
            Spacer(Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                OutlinedButton(
                    enabled = !busy, onClick = { busy = true; Approver.send(act, device, r.id, false, null) { done(it, false) } },
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                    modifier = Modifier.weight(1f).height(48.dp),
                ) { Text("Deny") }
                Button(
                    enabled = !busy,
                    onClick = {
                        when {
                            !r.needsPassword -> { busy = true; Approver.send(act, device, r.id, true, null) { done(it, true) } }
                            saved -> { busy = true; Approver.approveWithSaved(act, device, r.id, onStatus = {}) { done(it, true) } }
                            else -> act.startActivity(ApprovalActivity.intent(act, device, r))
                        }
                    },
                    modifier = Modifier.weight(1f).height(48.dp),
                ) {
                    if (saved) { Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)) }
                    Text("Approve")
                }
            }
        }
    }
}

@Composable
private fun ComputerCard(d: Device, onClick: () -> Unit) {
    val ctx = LocalContext.current
    val online = Infos.online(d.name)
    val info = Infos.map[d.name]?.getOrNull()
    Card(
        onClick = onClick, shape = MaterialTheme.shapes.large,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Row(Modifier.padding(18.dp), verticalAlignment = Alignment.CenterVertically) {
            StatusDot(when (online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12)
            Spacer(Modifier.width(14.dp))
            Column(Modifier.weight(1f)) {
                Text(Discovery.friendly(d.name), style = MaterialTheme.typography.titleMedium)
                val line = when {
                    info?.bypassOn == true -> "BYPASS ON: sudo runs without asking"
                    info != null -> "Approval window ${windowLabel(info.cacheMinutes)}" +
                        if (info.cached) " · open" + (if (info.cacheExpiresIn >= 0) ", ${fmtDuration(info.cacheExpiresIn)} left" else "") else ""
                    online == false -> "Offline: ${Infos.error(d.name) ?: "?"}"
                    else -> "Checking..."
                }
                Text(line, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis,
                    color = if (info?.bypassOn == true || online == false) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
                if (PasswordVault.has(ctx, d.name)) {
                    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 2.dp)) {
                        Icon(Icons.Filled.Lock, null, Modifier.size(14.dp), tint = MaterialTheme.colorScheme.primary)
                        Spacer(Modifier.width(4.dp))
                        Text("Password saved on this phone", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                    }
                }
            }
            if (info?.bypassOn == true) Icon(Icons.Filled.Warning, null, tint = MaterialTheme.colorScheme.error)
            else Icon(Icons.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        }
    }
}
