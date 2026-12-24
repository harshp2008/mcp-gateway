@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.ui

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import android.widget.Toast
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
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
import androidx.compose.material.icons.filled.DateRange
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
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.ListItem
import androidx.compose.material3.TextButton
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
import androidx.activity.compose.LocalActivity
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.Device
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.features.sudo.ApprovalActivity
import dev.harshp.mcpgw.features.sudo.Approver
import dev.harshp.mcpgw.features.sudo.BypassLimit
import dev.harshp.mcpgw.features.sudo.Infos
import dev.harshp.mcpgw.features.sudo.PendingRequest
import dev.harshp.mcpgw.features.sudo.PendingStore
import kotlinx.coroutines.delay

/** 0.5.1: also false when notifications are switched off in the app's settings (any Android version). */
fun notificationsAllowed(ctx: Context) = (Build.VERSION.SDK_INT < 33 ||
    ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
    ctx.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() != false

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
                        DropdownMenuItem(text = { Text("Check for updates") }, onClick = { menu = false; nav.push(Route.Updates) })
                    }
                },
                scrollBehavior = scroll,
            )
        },
    ) { pad ->
        LazyColumn(
            contentPadding = PaddingValues(top = pad.calculateTopPadding(), bottom = pad.calculateBottomPadding() + 24.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            item { Row(Modifier.padding(horizontal = 16.dp), verticalAlignment = Alignment.CenterVertically) { TailnetChip() } }
            item { SetupCard(nav) }
            if (Updater.State.phase == Updater.Phase.AVAILABLE) item {
                ListItem(
                    leadingContent = { Icon(Icons.Filled.Refresh, null, tint = MaterialTheme.colorScheme.primary) },
                    headlineContent = { Text("Update available: ${Updater.State.release?.version ?: ""}") },
                    trailingContent = { Icon(Icons.Filled.KeyboardArrowRight, null) },
                    modifier = Modifier.clickable { nav.push(Route.Updates) },
                )
                HorizontalDivider()
            }
            item { SectionTitle("Waiting for you", Modifier.padding(start = 12.dp)) }
            if (pending.isEmpty()) item {
                ListItem(
                    leadingContent = { Icon(Icons.Filled.Check, null, tint = MaterialTheme.colorScheme.primary) },
                    headlineContent = { Text("Nothing waiting") },
                    supportingContent = { Text("Requests show up here and as a notification.") },
                )
            }
            items(pending, key = { "${it.first}/${it.second.id}" }) { (device, r) ->
                Box(Modifier.padding(horizontal = 16.dp, vertical = 5.dp)) { RequestCard(device, r) }
            }
            item { SectionTitle("Computers", Modifier.padding(start = 12.dp)) }
            if (devices.isEmpty()) item {
                Text("No computers paired yet.", style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp))
            }
            items(devices, key = { it.name }) { d -> ComputerRow(d) { nav.push(Route.Computer(d.name)) }; HorizontalDivider() }
            item {
                ListItem(
                    leadingContent = { Icon(Icons.Filled.Add, null) },
                    headlineContent = { Text("Add a computer") },
                    modifier = Modifier.clickable { nav.push(Route.Add()) },
                )
            }
            item { SectionTitle("History", Modifier.padding(start = 12.dp)) }
            item {
                ListItem(
                    leadingContent = { Icon(Icons.Filled.DateRange, null) },
                    headlineContent = { Text("Recent sudo uses") },
                    supportingContent = { Text("Every computer, newest first") },
                    trailingContent = { Icon(Icons.Filled.KeyboardArrowRight, null) },
                    modifier = Modifier.clickable { nav.push(Route.History()) },
                )
            }
            item {
                Text(
                    "Coming later: see a computer's screen, run gateway tools and browse storage from the phone.",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 20.dp),
                )
            }
        }
    }
}

/** Shown only while something the watcher needs is missing. */
@Composable
private fun SetupCard(nav: Nav) {
    val ctx = LocalContext.current
    liveTick() // 0.5.1: was never redrawn (same nav every time, so Compose skipped it)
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
    ListItem(
        leadingContent = { Icon(Icons.Filled.Warning, null, tint = MaterialTheme.colorScheme.tertiary) },
        headlineContent = { Text("Finish setup") },
        supportingContent = { Text(missing.joinToString("\n")) },
        trailingContent = { TextButton(onClick = { nav.push(Route.Onboarding) }) { Text("Fix it") } },
    )
    HorizontalDivider()
}

@Composable
private fun RequestCard(device: String, r: PendingRequest) {
    val act = LocalActivity.current as Activity
    liveTick() // saved password state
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
            r.chat?.let { chat ->
                Text(
                    "Asked by $chat" + if (r.grants) ". Approve allows this chat for ${r.grantHours} h." else "",
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onPrimaryContainer,
                )
            }
            Text(
                when {
                    !r.needsPassword -> "The computer still has your password: one tap."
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
                            r.isReboot -> act.startActivity(ApprovalActivity.intent(act, device, r))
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
private fun ComputerRow(d: Device, onClick: () -> Unit) {
    val ctx = LocalContext.current
    liveTick() // saved password state
    val online = Infos.online(d.name)
    val info = Infos.map[d.name]?.getOrNull()
    val bad = info?.bypassOn == true || online == false
    var now by remember { mutableDoubleStateOf(nowSec()) }        // for the bypass time left
    LaunchedEffect(info?.bypassOn) { while (info?.bypassOn == true) { now = nowSec(); delay(15_000) } }
    ListItem(
        leadingContent = { StatusDot(when (online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12) },
        headlineContent = { Text(Discovery.friendly(d.name)) },
        supportingContent = {
            val line = when {
                // time left and end time, or "no limit" (BypassLimit.status)
                info?.bypassOn == true -> BypassLimit.status(info, now, ::fmtDuration) { fmtClock(ctx, it) }
                info != null -> "Password remembered ${windowLabel(info.cacheMinutes)}" +
                    (if (info.cached) " · held now" + (if (info.cacheExpiresIn >= 0) ", ${fmtDuration(info.cacheExpiresIn)} left" else "") else "") +
                    ((info.chatGrantsActive ?: 0).takeIf { it > 0 }?.let { " · $it chat" + (if (it == 1) "" else "s") + " allowed" } ?: "")
                online == false -> "Offline: ${Infos.error(d.name) ?: "?"}"
                else -> "Checking..."
            }
            val pw = if (PasswordVault.has(ctx, d.name)) "Password saved on this phone" else "Password not saved"
            Text("$line\n$pw", maxLines = 3, overflow = TextOverflow.Ellipsis,
                color = if (bad) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant)
        },
        trailingContent = {
            if (info?.bypassOn == true) Icon(Icons.Filled.Warning, null, tint = MaterialTheme.colorScheme.error)
            else Icon(Icons.Filled.KeyboardArrowRight, null, tint = MaterialTheme.colorScheme.onSurfaceVariant)
        },
        modifier = Modifier.clickable(onClick = onClick),
    )
}
