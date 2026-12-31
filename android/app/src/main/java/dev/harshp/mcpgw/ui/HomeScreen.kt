@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.ui

import android.Manifest
import android.app.Activity
import android.app.NotificationManager
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import android.os.PowerManager
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LargeFlexibleTopAppBar
import androidx.compose.foundation.layout.Arrangement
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
import dev.harshp.mcpgw.features.sudo.SavedKind
import dev.harshp.mcpgw.features.sudo.SavedPassword
import dev.harshp.mcpgw.features.sudo.VaultStore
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
import dev.harshp.mcpgw.features.sudo.ClaudePermissionActivity
import dev.harshp.mcpgw.features.sudo.ClaudeText
import dev.harshp.mcpgw.features.sudo.CrashLoginActivity
import dev.harshp.mcpgw.features.sudo.Approver
import dev.harshp.mcpgw.features.sudo.Infos
import dev.harshp.mcpgw.features.sudo.PendingRequest
import dev.harshp.mcpgw.features.sudo.PendingStore
import dev.harshp.mcpgw.features.sudo.ApproveRule
import dev.harshp.mcpgw.features.sudo.AnswerResult
import dev.harshp.mcpgw.features.sudo.LastOnline
import dev.harshp.mcpgw.features.sudo.OfflineRule
import dev.harshp.mcpgw.features.sudo.SudoApi
import dev.harshp.mcpgw.features.sudo.UndoInfo
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.text.TextLayoutResult
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.coroutines.delay

/** 0.5.1: also false when notifications are switched off in the app's settings (any Android version). */
fun notificationsAllowed(ctx: Context) = (Build.VERSION.SDK_INT < 33 ||
    ctx.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) == PackageManager.PERMISSION_GRANTED) &&
    ctx.getSystemService(NotificationManager::class.java)?.areNotificationsEnabled() != false

/** Is the app excused from battery optimisation? */
fun batteryExempt(ctx: Context) =
    ctx.getSystemService(PowerManager::class.java)?.isIgnoringBatteryOptimizations(ctx.packageName) == true

/** The home screen: waiting requests and the paired computers. */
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
    // the hub's Tailscale key card: read every 10 s while Home is on screen (nothing when the hub has no key)
    LaunchedEffect(Unit) { while (true) { withContext(Dispatchers.IO) { HubKeyLive.refresh(ctx) }; delay(10_000) } }

    var now by remember { mutableDoubleStateOf(nowSec()) }        // for the bypass time left
    LaunchedEffect(Unit) { while (true) { now = nowSec(); delay(15_000) } }
    val computers = devices.map { d ->
        HomeComputer(d.name, Discovery.friendly(d.name), Infos.online(d.name), Infos.error(d.name), Infos.map[d.name]?.getOrNull(),
            lastOnlineAt = LastOnline.get(ctx, d.name))
    }
    // rule 15: Turn off and Approve + trust offer Undo; the computer of the last action answers the steps
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    var undoDevice by remember { mutableStateOf<String?>(null) }
    val undo = remember {
        UndoSnackbars(snack, scope, call = { token, step, redo ->
            val d = undoDevice?.let { DeviceStore.get(ctx, it) } ?: error("no computer")
            withContext(Dispatchers.IO) { SudoApi(d.client()).undo(token, step, redo) }
        }, after = { Infos.refresh(ctx); Live.bump() })
    }
    val main = remember { android.os.Handler(android.os.Looper.getMainLooper()) }
    /** Show a message, with Undo when there is one. */
    fun said(device: String, msg: String, u: UndoInfo?) { undoDevice = device; undo.start(msg, u) }
    /** Turn a computer's bypass off from its card. */
    fun turnOff(name: String) {
        val d = DeviceStore.get(ctx, name) ?: return
        Thread {
            val r = try { SudoApi(d.client()).offResult() } catch (e: Exception) { AnswerResult(false, null) }
            main.post {
                said(name, if (r.ok) "${Discovery.friendly(name)} asks again." else "Couldn't reach ${Discovery.friendly(name)}. Nothing changed.", r.undo)
                Infos.refresh(ctx, name); Live.bump()
            }
        }.start()
    }

    Scaffold(
        snackbarHost = { SnackbarHost(snack) },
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
                turnOff = { turnOff(it) },
            ),
            modifier = Modifier.padding(pad),
            status = { TailnetChip() },
            hubKey = { HubKeySection(ctx) },
            waiting = if (pending.isEmpty()) null else {
                { pending.forEach { (device, r) -> key("$device/${r.id}") { RequestCard(device, r) { m, u -> said(device, m, u) } } } }
            },
        )
    }
}

/** One computer as Home shows it. [info] is null until it has answered. [lastOnlineAt]: epoch s, null = never seen. */
data class HomeComputer(
    val name: String, val friendly: String, val online: Boolean?, val error: String?, val info: SudoInfo?,
    val lastOnlineAt: Double? = null,
)

/** Where Home's cards lead. */
data class HomeActions(
    val open: (computer: String) -> Unit = {},
    val history: () -> Unit = {},
    val add: () -> Unit = {},
    val fixSetup: () -> Unit = {},
    val update: () -> Unit = {},
    /** 0.7.2: Turn off on a computer's caution row (no dialog, no password; Undo in the snackbar). */
    val turnOff: (computer: String) -> Unit = {},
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
    /** The hub's Tailscale key card (docs/TAILSCALE_HUB_KEY.md); draws nothing when the hub has no key. */
    hubKey: @Composable () -> Unit = {},
) {
    val colors = MaterialTheme.colorScheme
    CardColumn(modifier) {
        status()
        if (setup.isNotEmpty()) SectionCard {
            IconRow(
                icon = { Icon(Icons.Filled.Warning, null, tint = caution.caution) },
                trailing = { TextButton(onClick = actions.fixSetup, shapes = ButtonDefaults.shapes()) { Text("Fix it") } },
            ) {
                Text("Finish setup", style = MaterialTheme.typography.titleMedium)
                setup.forEach { Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant) }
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
        hubKey()

        // 0.7.2: Q1 a computer that is not asking is an amber caution row with Turn off right there (never error red:
        // it is a state the user chose); Q8 an offline one is at the top only if it was online in the last hour.
        val off = computers.filter { it.info?.bypassOn == true }
        val offlineTop = computers.filter { it.online == false && OfflineRule.atTop(now, it.lastOnlineAt) }
        val asking = computers.filter { it.online == true && it.info != null && !it.info.bypassOn }
        val rows = offlineTop.size + off.size
        if (waiting == null || rows > 0) SectionCard(modifier = Modifier.testTag("approvals")) {
            Text("Approvals", style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.padding(start = 16.dp, top = 12.dp, bottom = 8.dp))
            var i = 0
            fun seg(): Segment { val s = when { rows == 1 -> Segment.ONLY; i == 0 -> Segment.FIRST; i == rows - 1 -> Segment.LAST
                else -> Segment.MIDDLE }; i++; return s }
            offlineTop.forEach { c ->
                SegmentedRow(
                    icon = { Icon(Icons.Filled.Warning, null, tint = colors.error) },
                    headline = OfflineRule.headline(c.friendly),
                    supporting = OfflineRule.supporting(c.lastOnlineAt?.let(clock)),
                    container = colors.surfaceContainerHigh, content = colors.onSurface, segment = seg(),
                    onClick = { actions.open(c.name) }, onClickLabel = "Open ${c.friendly}",
                    modifier = Modifier.padding(bottom = 2.dp).testTag("offline:${c.name}"),
                )
            }
            off.forEach { c ->
                val amber = caution
                SegmentedRow(
                    icon = { Icon(Icons.Outlined.Notifications, null, tint = amber.onContainer) },
                    headline = "${c.friendly}: not asking",
                    supporting = HomeText.bypass(c.info!!, now, ::fmtDuration, clock),
                    container = amber.container, content = amber.onContainer, segment = seg(),
                    onClick = { actions.open(c.name) }, onClickLabel = "Open ${c.friendly}",
                    trailing = {
                        TextButton(
                            onClick = { actions.turnOff(c.name) }, shapes = ButtonDefaults.shapes(),
                            colors = ButtonDefaults.textButtonColors(contentColor = amber.onContainer),
                            modifier = Modifier.heightIn(min = 48.dp).testTag("turnoff:${c.name}"),
                        ) { Text("Turn off") }
                    },
                    modifier = Modifier.padding(bottom = 2.dp).testTag("bypass:${c.name}"),
                )
            }
            // "Nothing waiting" only for the computers that are online and asking (bug B5)
            if (waiting == null && asking.isNotEmpty()) {
                IconRow(icon = { Icon(Icons.Filled.Check, null, tint = StatusColors.online) }) {
                    Text(if (asking.size == computers.size) "Nothing waiting"
                        else "Nothing waiting from " + asking.joinToString(", ") { it.friendly },
                        style = MaterialTheme.typography.titleMedium)
                    Text("Requests appear here and as a notification.", style = MaterialTheme.typography.bodyMedium,
                        color = colors.onSurfaceVariant)
                }
            } else if (rows > 0) Spacer(Modifier.height(8.dp))
        }

        SectionTitle("Computers")
        if (computers.isEmpty()) Text(HomeText.NO_COMPUTERS, style = MaterialTheme.typography.bodyMedium,
            color = colors.onSurfaceVariant, modifier = Modifier.padding(start = 16.dp))
        computers.forEach { c -> ComputerCard(c, OfflineRule.atTop(now, c.lastOnlineAt), clock) { actions.open(c.name) } }
        OutlinedButton(onClick = actions.add, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) {
            Icon(Icons.Filled.Add, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text("Add a computer")
        }

        SectionCard(onClick = actions.history) {
            IconRow(
                icon = { Icon(Icons.Filled.DateRange, null, tint = colors.primary) },
                trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onSurfaceVariant) },
            ) {
                Text("Recent sudo uses", style = MaterialTheme.typography.titleMedium)
                Text("Every computer, newest first", style = MaterialTheme.typography.bodyMedium,
                    color = colors.onSurfaceVariant)
            }
        }
    }
}

@Composable
private fun ComputerCard(c: HomeComputer, offlineAtTop: Boolean, clock: (Double) -> String, onClick: () -> Unit) {
    val colors = MaterialTheme.colorScheme
    SectionCard(onClick = onClick, modifier = Modifier.testTag("computer:${c.name}")) {
        IconRow(
            icon = {
                StatusDot(when (c.online) {
                    true -> StatusColors.online
                    false -> if (offlineAtTop) StatusColors.offline else colors.outline    // long offline: grey (Q8)
                    null -> StatusColors.unknown
                }, 12)
            },
            trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onSurfaceVariant) },
        ) {
            Text(c.friendly, style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = TextOverflow.Ellipsis)
            if (c.online == false) {
                // the raw exception is on the computer's screen, behind Details (design review 4A)
                Text(OfflineRule.greyLine(c.lastOnlineAt?.let(clock)), style = MaterialTheme.typography.bodyMedium,
                    color = colors.onSurfaceVariant)
            } else {
                Text(HomeText.connection(c.online), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
                c.info?.let { info ->
                    Text(HomeText.password(info, ::fmtDuration), style = MaterialTheme.typography.bodyMedium,
                        color = colors.onSurfaceVariant)
                    HomeText.chats(info)?.let {
                        Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
                    }
                }
            }
        }
    }
}

/**
 * One waiting request on Home. 0.7.2 (Q2): two approve buttons of equal size, "Approve + trust 12 h" (the chat's trust
 * length, named on the button) and "Only this"; Deny under them. SECURITY: a command that is cut off on the card
 * (measured overflow, more than 3 lines or 240 characters: [ApproveRule]) can never be approved in one tap; the card
 * then offers only Review, which opens the full request.
 */
@Composable
private fun RequestCard(device: String, r: PendingRequest, said: (String, UndoInfo?) -> Unit) {
    val act = LocalActivity.current as Activity
    liveTick() // saved password state
    var now by remember { mutableDoubleStateOf(nowSec()) }
    var busy by remember { mutableStateOf(false) }
    LaunchedEffect(r.id) { while (true) { now = nowSec(); delay(1000) } }
    val left = (r.expiresAt - now).toInt()
    val saved = r.needsPassword && PasswordVault.has(act, device)
    /** Handle the reply to an answer. */
    fun done(res: AnswerResult, approve: Boolean) {
        busy = false
        if (!res.ok) { said(Approver.errorText(res.error), null); return }
        val u = res.undo
        said(if (!approve) "Denied." else if (u != null) "Approved. ${res.chatGrant?.chat ?: "The chat"} is trusted." else "Approved.", u)
    }
    /** Approve a request, asking for what it still needs. */
    fun approve(grant: Boolean?) {
        when {
            r.isClaude -> act.startActivity(ClaudePermissionActivity.intent(act, device, r))
            r.isReboot -> act.startActivity(ApprovalActivity.intent(act, device, r))
            !r.needsPassword -> { busy = true; Approver.send(act, device, r.id, true, null, grant) { done(it, true) } }
            saved -> { busy = true; Approver.approveWithSaved(act, device, r.id, onStatus = {}, grant = grant) { done(it, true) } }
            else -> act.startActivity(ApprovalActivity.intent(act, device, r))
        }
    }
    RequestCardLayout(
        friendly = Discovery.friendly(device), r = r, left = left, busy = busy, saved = saved,
        savedKind = if (saved) VaultStore(act, device).kind() else SavedKind.NONE,
        onOpen = { act.startActivity(when { r.isCrash -> CrashLoginActivity.intent(act, device, r)
            r.isClaude -> ClaudePermissionActivity.intent(act, device, r); else -> ApprovalActivity.intent(act, device, r) }) },
        crash = { act.startActivity(CrashLoginActivity.intent(act, device, r)) },
        review = { act.startActivity(if (r.isClaude) ClaudePermissionActivity.intent(act, device, r) else ApprovalActivity.intent(act, device, r)) },
        approve = { grant -> approve(grant) },
        deny = { busy = true; Approver.send(act, device, r.id, false, null) { done(it, false) } },
    )
}

/** What a waiting request looks like on Home; [left]: seconds until it expires. */
@Composable
fun RequestCardLayout(
    friendly: String, r: PendingRequest, left: Int, busy: Boolean, saved: Boolean,
    savedKind: SavedKind = if (saved) SavedKind.FINGERPRINT else SavedKind.NONE,
    onOpen: () -> Unit, crash: () -> Unit, review: () -> Unit, approve: (Boolean?) -> Unit, deny: () -> Unit,
) {
    var overflow by remember(r.id) { mutableStateOf<Boolean?>(null) }
    val c = MaterialTheme.colorScheme
    ElevatedCard(
        onClick = onOpen,
        colors = CardDefaults.elevatedCardColors(containerColor = c.primaryContainer),
        modifier = Modifier.fillMaxWidth().testTag("request:${r.id}"),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(friendly, style = MaterialTheme.typography.titleMedium,
                    color = c.onPrimaryContainer, modifier = Modifier.weight(1f))
                if (r.expiresAt > 0) Text(if (left > 0) "$left s" else "expired", style = MaterialTheme.typography.labelLarge,
                    color = if (left < 15) c.error else c.onPrimaryContainer)
            }
            Spacer(Modifier.height(8.dp))
            if (r.isCrash) {
                Text("At the login screen. Log it back in?", style = MaterialTheme.typography.bodyMedium, color = c.onPrimaryContainer)
                Spacer(Modifier.height(12.dp))
                Button(onClick = crash, shapes = ButtonDefaults.shapes(),
                    modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight)) { Text("Answer") }
                return@Column
            }
            if (r.isClaude) {
                // a Claude Code permission prompt: what it asks in short, then Review (the whole prompt) or Deny
                Text(ClaudeText.LABEL, style = MaterialTheme.typography.labelLarge, color = c.onPrimaryContainer)
                Spacer(Modifier.height(4.dp))
                RequestCardBody(r.copy(cmd = r.permission?.summary ?: r.cmd), overflow = {})
                Spacer(Modifier.height(8.dp))
                Text("in ${r.cwd}", fontFamily = Mono, style = MaterialTheme.typography.bodyMedium, color = c.onPrimaryContainer)
                r.permission?.let { Text(ClaudeText.session(it), style = MaterialTheme.typography.bodyMedium, color = c.onPrimaryContainer) }
                Spacer(Modifier.height(12.dp))
                RequestButtons(r, oneTap = false, busy = busy, saved = false, review = review, approve = approve, deny = deny)
                return@Column
            }
            RequestCardBody(r, overflow = { overflow = it })
            Spacer(Modifier.height(8.dp))
            r.chat?.let { chat -> Text("Asked by $chat", style = MaterialTheme.typography.bodyMedium, color = c.onPrimaryContainer) }
            Text(
                when {
                    !r.needsPassword -> "The computer still has your password: one tap."
                    saved -> SavedPassword.cardLine(savedKind)
                    else -> "Needs the password: opens the approval screen."
                },
                style = MaterialTheme.typography.bodyMedium, color = c.onPrimaryContainer,
            )
            Spacer(Modifier.height(12.dp))
            RequestButtons(r, oneTap = !r.isReboot && ApproveRule.oneTap(r.cmd, overflow ?: true), busy = busy, saved = saved,
                review = review, approve = approve, deny = deny)
        }
    }
}

/** The command as the card shows it (mono 16 sp, at most 3 lines); reports whether it is cut off. */
@Composable
fun RequestCardBody(r: PendingRequest, overflow: (Boolean) -> Unit) {
    Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surface)) {
        Text(r.cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyLarge,
            maxLines = ApproveRule.CARD_MAX_LINES, overflow = TextOverflow.Ellipsis,
            onTextLayout = { t: TextLayoutResult -> overflow(t.hasVisualOverflow) },
            modifier = Modifier.fillMaxWidth().padding(12.dp).testTag("request-cmd"))
    }
}

/**
 * The buttons of a waiting request. [oneTap] false (the command is cut off, or not measured yet): only Review and
 * Deny. With trust on: "Approve + trust <length>" and "Only this", the same size, then Deny; with trust off one Approve.
 */
@Composable
fun RequestButtons(
    r: PendingRequest, oneTap: Boolean, busy: Boolean, saved: Boolean,
    review: () -> Unit, approve: (grant: Boolean?) -> Unit, deny: () -> Unit,
) {
    val tall = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight)
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (!oneTap) {
            FilledTonalButton(onClick = review, enabled = !busy, shapes = ButtonDefaults.shapes(),
                modifier = tall.fillMaxWidth().testTag("btn:review")) { Text(ApproveRule.REVIEW) }
        } else Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = { approve(null) },
                modifier = tall.weight(1f).testTag("btn:approve")) {
                if (saved) { Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)) }
                Text(ApproveRule.approveLabel(if (r.grants) r.trustMinutes ?: 0 else 0), textAlign = androidx.compose.ui.text.style.TextAlign.Center)
            }
            if (r.grants) FilledTonalButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = { approve(false) },
                modifier = tall.weight(1f).testTag("btn:only")) { Text(ApproveRule.ONLY_THIS) }
        }
        OutlinedButton(
            enabled = !busy, onClick = deny, shapes = ButtonDefaults.shapes(),
            colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            modifier = tall.fillMaxWidth().testTag("btn:deny"),
        ) { Text("Deny") }
    }
}
