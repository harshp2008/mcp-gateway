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
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LargeFlexibleTopAppBar
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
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
import androidx.compose.material3.TextButton
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBarDefaults
import androidx.compose.runtime.key
import androidx.compose.ui.platform.testTag
import dev.harshp.mcpgw.features.sudo.HomeText
import dev.harshp.mcpgw.features.sudo.SudoInfo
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
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.features.sudo.ApprovalActivity
import dev.harshp.mcpgw.features.sudo.CrashLoginActivity
import dev.harshp.mcpgw.features.sudo.Approver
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
    val iconShapes = IconButtonDefaults.shapes()

    LaunchedEffect(Unit) { while (true) { Infos.refresh(ctx); delay(30_000) } }

    var now by remember { mutableDoubleStateOf(nowSec()) }        // for the bypass time left
    LaunchedEffect(Unit) { while (true) { now = nowSec(); delay(15_000) } }
    val computers = devices.map { d ->
        HomeComputer(d.name, Discovery.friendly(d.name), Infos.online(d.name), Infos.error(d.name), Infos.map[d.name]?.getOrNull())
    }

    Scaffold(
        modifier = Modifier.nestedScroll(scroll.nestedScrollConnection),
        topBar = {
            LargeFlexibleTopAppBar(
                title = { Text("Gateway") },
                actions = {
                    IconButton(onClick = { Infos.refresh(ctx); Live.bump() }, shapes = iconShapes) { Icon(Icons.Filled.Refresh, "Refresh") }
                    IconButton(onClick = { menu = true }, shapes = iconShapes) { Icon(Icons.Filled.MoreVert, "More") }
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
        HomeContent(
            computers = computers,
            setup = setupMissing(ctx),
            update = if (Updater.State.phase == Updater.Phase.AVAILABLE) Updater.State.release?.version ?: "" else null,
            now = now,
            clock = { fmtClock(ctx, it) },
            actions = HomeActions(
                open = { nav.push(Route.Computer(it)) }, history = { nav.push(Route.History()) },
                add = { nav.push(Route.Add()) }, fixSetup = { nav.push(Route.Onboarding) },
                update = { nav.push(Route.Updates) },
            ),
            modifier = Modifier.padding(pad),
            status = { TailnetChip() },
            waiting = if (pending.isEmpty()) null else {
                { pending.forEach { (device, r) -> key("$device/${r.id}") { RequestCard(device, r) } } }
            },
        )
    }
}

/** One computer as Home shows it. [info] is null until it has answered. */
data class HomeComputer(val name: String, val friendly: String, val online: Boolean?, val error: String?, val info: SudoInfo?)

/** Where Home's cards lead. */
data class HomeActions(
    val open: (computer: String) -> Unit = {},
    val history: () -> Unit = {},
    val add: () -> Unit = {},
    val fixSetup: () -> Unit = {},
    val update: () -> Unit = {},
)

/** What the watcher still needs, one short line each (empty = nothing). */
private fun setupMissing(ctx: Context): List<String> = buildList {
    if (!notificationsAllowed(ctx)) add("Notifications are off")
    if (!batteryExempt(ctx)) add("Battery optimisation is on")
    when (EmbeddedTailnet.phase) {
        EmbeddedTailnet.Phase.NEEDS_SIGN_IN -> add("Tailscale is not signed in")
        EmbeddedTailnet.Phase.NEEDS_APPROVAL -> add("Approve this phone in Tailscale")
        else -> {}
    }
}

/**
 * Home as cards (0.7.0): anything that needs attention, then the approvals card (is something waiting, is any
 * computer not asking), then one card per computer. Details are a tap away. No state of its own: the UI tests
 * and the phone-size renders use it as it is.
 */
@Composable
fun HomeContent(
    computers: List<HomeComputer>,
    setup: List<String>,
    update: String?,
    now: Double,
    clock: (Double) -> String,
    actions: HomeActions,
    modifier: Modifier = Modifier,
    status: @Composable () -> Unit = {},
    waiting: (@Composable () -> Unit)? = null,
) {
    val colors = MaterialTheme.colorScheme
    CardColumn(modifier) {
        status()
        if (setup.isNotEmpty()) SectionCard {
            IconRow(
                icon = { Icon(Icons.Filled.Warning, null, tint = StatusColors.warn) },
                trailing = { TextButton(onClick = actions.fixSetup, shapes = ButtonDefaults.shapes()) { Text("Fix it") } },
            ) {
                Text("Finish setup", style = MaterialTheme.typography.titleMedium)
                setup.forEach { Text(it, style = MaterialTheme.typography.bodyLarge, color = colors.onSurfaceVariant) }
            }
        }
        if (update != null) SectionCard(onClick = actions.update) {
            IconRow(
                icon = { Icon(Icons.Filled.Refresh, null, tint = colors.primary) },
                trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null) },
            ) { Text("Update available: $update", style = MaterialTheme.typography.titleMedium) }
        }
        if (waiting != null) {
            SectionTitle("Waiting for you")
            waiting()
        }

        val off = computers.filter { it.info?.bypassOn == true }
        val allAsk = computers.isNotEmpty() && computers.all { it.info != null && !it.info.bypassOn }
        // While a request waits above, the card only has something to say about bypass.
        if (waiting == null || off.isNotEmpty() || allAsk) SectionCard {
            Text("Approvals", style = MaterialTheme.typography.titleSmall, color = colors.primary,
                // With a request above, the red "not asking" row follows the heading directly: keep them apart.
                modifier = Modifier.padding(start = 16.dp, top = 12.dp, bottom = if (waiting == null) 0.dp else 8.dp))
            if (waiting == null) IconRow(icon = { Icon(Icons.Filled.Check, null, tint = StatusColors.online) }) {
                Text("Nothing waiting", style = MaterialTheme.typography.titleMedium)
                Text("Requests appear here and as a notification.", style = MaterialTheme.typography.bodyLarge,
                    color = colors.onSurfaceVariant)
            }
            off.forEachIndexed { i, c ->
                if (i > 0 || waiting == null) HorizontalDivider(color = colors.outlineVariant)
                // 0.7.1: a computer that is not asking is marked by the error container, not by a red outline.
                IconRow(
                    icon = { Icon(Icons.Filled.Warning, null, tint = colors.onErrorContainer) },
                    modifier = Modifier.background(colors.errorContainer).clickable { actions.open(c.name) }.testTag("bypass:${c.name}"),
                    trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onErrorContainer) },
                ) {
                    Text("${c.friendly} is not asking", style = MaterialTheme.typography.titleMedium, color = colors.onErrorContainer)
                    Text(HomeText.bypass(c.info!!, now, ::fmtDuration, clock), style = MaterialTheme.typography.bodyLarge,
                        color = colors.onErrorContainer)
                }
            }
            if (allAsk) {
                if (waiting == null) HorizontalDivider(color = colors.outlineVariant)
                IconRow(icon = { Icon(Icons.Filled.Lock, null, tint = colors.primary) }) {
                    Text("Bypass is off", style = MaterialTheme.typography.bodyLarge)
                }
            }
        }

        SectionTitle("Computers")
        if (computers.isEmpty()) Text(HomeText.NO_COMPUTERS, style = MaterialTheme.typography.bodyLarge,
            color = colors.onSurfaceVariant)
        computers.forEach { c -> ComputerCard(c) { actions.open(c.name) } }
        OutlinedButton(onClick = actions.add, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) {
            Icon(Icons.Filled.Add, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text("Add a computer")
        }

        SectionCard(onClick = actions.history) {
            IconRow(
                icon = { Icon(Icons.Filled.DateRange, null, tint = colors.primary) },
                trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onSurfaceVariant) },
            ) {
                Text("Recent sudo uses", style = MaterialTheme.typography.titleMedium)
                Text("Every computer, newest first", style = MaterialTheme.typography.bodyLarge,
                    color = colors.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun ComputerCard(c: HomeComputer, onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    SectionCard(onClick = onClick, modifier = Modifier.testTag("computer:${c.name}")) {
        IconRow(
            icon = {
                StatusDot(when (c.online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12)
            },
            trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onSurfaceVariant) },
        ) {
            Text(c.friendly, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            Text(HomeText.connection(c.online), style = MaterialTheme.typography.bodyLarge,
                color = if (c.online == false) colors.error else colors.onSurfaceVariant)
            if (c.online == false) c.error?.let {
                Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant,
                    maxLines = 2, overflow = TextOverflow.Ellipsis)
            } else c.info?.let { info ->
                Text(HomeText.password(info, ::fmtDuration), style = MaterialTheme.typography.bodyLarge,
                    color = colors.onSurfaceVariant)
                HomeText.chats(info)?.let {
                    Text(it, style = MaterialTheme.typography.bodyLarge, color = colors.onSurfaceVariant)
                }
            }
        }
    }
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
        onClick = { act.startActivity(if (r.isCrash) CrashLoginActivity.intent(act, device, r) else ApprovalActivity.intent(act, device, r)) },
        colors = CardDefaults.elevatedCardColors(containerColor = MaterialTheme.colorScheme.primaryContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(Discovery.friendly(device), style = MaterialTheme.typography.titleMedium,
                    color = MaterialTheme.colorScheme.onPrimaryContainer, modifier = Modifier.weight(1f))
                if (r.expiresAt > 0) Text(if (left > 0) "$left s" else "expired", style = MaterialTheme.typography.labelLarge,
                    color = if (left < 15) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onPrimaryContainer)
            }
            Spacer(Modifier.height(8.dp))
            if (r.isCrash) {
                Text("At the login screen. Log it back in?", style = MaterialTheme.typography.bodyLarge,
                    color = MaterialTheme.colorScheme.onPrimaryContainer)
                Spacer(Modifier.height(12.dp))
                Button(onClick = { act.startActivity(CrashLoginActivity.intent(act, device, r)) }, shapes = ButtonDefaults.shapes(),
                    modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight)) { Text("Answer") }
                return@Column
            }
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
                Text(r.cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyLarge,
                    maxLines = 3, overflow = TextOverflow.Ellipsis, modifier = Modifier.fillMaxWidth().padding(12.dp))
            }
            Spacer(Modifier.height(8.dp))
            r.chat?.let { chat ->
                Text(
                    "Asked by $chat" + if (r.grants) ". Approve trusts it for ${r.grantHours}\u00a0h." else "",
                    style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onPrimaryContainer,
                )
            }
            Text(
                when {
                    !r.needsPassword -> "The computer still has your password: one tap."
                    saved -> "Uses your saved password (fingerprint)."
                    else -> "Needs the password: opens the approval screen."
                },
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onPrimaryContainer,
            )
            Spacer(Modifier.height(12.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    enabled = !busy, onClick = { busy = true; Approver.send(act, device, r.id, false, null) { done(it, false) } },
                    shapes = ButtonDefaults.shapes(),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
                    modifier = Modifier.weight(1f).heightIn(min = ButtonDefaults.MediumContainerHeight),
                ) { Text("Deny") }
                Button(
                    enabled = !busy,
                    shapes = ButtonDefaults.shapes(),
                    onClick = {
                        when {
                            r.isReboot -> act.startActivity(ApprovalActivity.intent(act, device, r))
                            !r.needsPassword -> { busy = true; Approver.send(act, device, r.id, true, null) { done(it, true) } }
                            saved -> { busy = true; Approver.approveWithSaved(act, device, r.id, onStatus = {}) { done(it, true) } }
                            else -> act.startActivity(ApprovalActivity.intent(act, device, r))
                        }
                    },
                    modifier = Modifier.weight(1f).heightIn(min = ButtonDefaults.MediumContainerHeight),
                ) {
                    if (saved) { Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)) }
                    Text("Approve")
                }
            }
        }
    }
}
