@file:OptIn(ExperimentalMaterial3Api::class, androidx.compose.material3.ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.ui

import android.Manifest
import android.app.Activity
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.os.Build
import android.os.SystemClock
import android.util.Log
import android.provider.Settings
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Build
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Done
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material.icons.filled.Search
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LoadingIndicator
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.MaterialShapes
import androidx.compose.material3.toShape
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.activity.compose.LocalActivity
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.HubKey
import dev.harshp.mcpgw.core.FoundComputer
import dev.harshp.mcpgw.core.PairList
import dev.harshp.mcpgw.core.PairResult
import dev.harshp.mcpgw.core.Pairing
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.features.sudo.VaultStore
import dev.harshp.mcpgw.core.SetupLogic
import dev.harshp.mcpgw.core.AutoAdvance
import dev.harshp.mcpgw.core.TailPeer
import dev.harshp.mcpgw.core.TailscaleSetup
import dev.harshp.mcpgw.core.TailscaleSetup.Stage
import dev.harshp.mcpgw.features.sudo.Infos
import dev.harshp.mcpgw.features.sudo.WatchService
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

private const val STEPS = 7

/** Welcome -> notifications -> background -> Tailscale -> computers -> (optional) wireless debugging -> done. Re-runnable. */
@Composable
fun OnboardingScreen(nav: Nav, onDone: () -> Unit) {
    var step by rememberSaveable { mutableIntStateOf(0) }
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    // 0.7.8: the Tailscale step moves on by itself only once the device is usable (signed in,
    // approved, key expiry handled) and only after the user worked on it here; Next waits for it.
    val stage = EmbeddedTailnet.setupStage
    val advance = remember { AutoAdvance() }
    LaunchedEffect(step, stage) {
        if (step != 3) return@LaunchedEffect
        if (advance.observe(stage)) {
            delay(1_500) // long enough to see the card turn green
            if (step == 3 && EmbeddedTailnet.setupStage == Stage.READY) step = 4
        }
    }
    val blocked = step == 3 && !TailscaleSetup.canContinue(stage)
    Column(Modifier.fillMaxSize().safeDrawingPadding().imePadding().readingWidth().padding(horizontal = 16.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 8.dp)) {
            if (step > 0) IconButton(onClick = { step-- }, shapes = IconButtonDefaults.shapes()) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            else Spacer(Modifier.size(48.dp))
            LinearWavyProgressIndicator(progress = { (step + 1) / STEPS.toFloat() }, modifier = Modifier.weight(1f).padding(horizontal = 8.dp))
            // 0.5.1: the last step had an invisible but tappable "" button here.
            val skip = SetupLogic.skipLabel(step, STEPS)
            if (skip != null) TextButton(onClick = onDone, shapes = ButtonDefaults.shapes()) { Text(skip) } else Spacer(Modifier.size(48.dp))
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(top = 12.dp)) {
            when (step) {
                0 -> WelcomeStep()
                1 -> NotificationsStep()
                2 -> BackgroundStep()
                3 -> TailscaleStep()
                4 -> ComputersStep()
                5 -> WirelessDebuggingStep()
                else -> DoneStep()
            }
        }
        Row(Modifier.fillMaxWidth().padding(vertical = 16.dp), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
            if (blocked) {
                Text("Finish this step to go on", style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.weight(1f).padding(end = 12.dp))
            }
            Button(
                onClick = { if (step < STEPS - 1) step++ else onDone() },
                enabled = !blocked,
                modifier = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight),
                shapes = ButtonDefaults.shapes(),
            ) {
                Text(when (step) { 0 -> "Get started"; 5 -> "Skip / Next"; STEPS - 1 -> "Done"; else -> "Next" }, style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

@Composable
private fun StepHeader(icon: ImageVector, title: String, body: String) {
    Surface(shape = MaterialShapes.Cookie9Sided.toShape(), color = MaterialTheme.colorScheme.primaryContainer, modifier = Modifier.size(72.dp)) {
        Box(contentAlignment = Alignment.Center) {
            Icon(icon, null, Modifier.size(36.dp), tint = MaterialTheme.colorScheme.onPrimaryContainer)
        }
    }
    Spacer(Modifier.height(16.dp))
    Text(title, style = MaterialTheme.typography.headlineMedium)
    Spacer(Modifier.height(8.dp))
    Text(body, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    Spacer(Modifier.height(16.dp))
}

@Composable
private fun StateCard(ok: Boolean, okText: String, notOkText: String, content: @Composable ColumnScope.() -> Unit = {}) {
    Card(
        colors = CardDefaults.cardColors(
            containerColor = if (ok) MaterialTheme.colorScheme.secondaryContainer else MaterialTheme.colorScheme.surfaceContainerHigh
        ),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(16.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (ok) Icon(Icons.Filled.CheckCircle, null, tint = StatusColors.online)
                else StatusDot(MaterialTheme.colorScheme.outline, 12)
                Spacer(Modifier.width(12.dp))
                Text(if (ok) okText else notOkText, style = MaterialTheme.typography.titleMedium)
            }
            content()
        }
    }
}

@Composable
private fun WelcomeStep() {
    StepHeader(
        Icons.Filled.Lock, "Approve sudo from your phone",
        "When something on your computer runs sudo through the gateway, this phone gets a notification. " +
            "You see the exact command and tap Approve or Deny. Your computers talk to the phone only over your Tailscale network.",
    )
    Text("Setup takes about a minute: notifications, background, Tailscale, then pair your computers.",
        style = MaterialTheme.typography.bodyLarge)
}

@Composable
private fun NotificationsStep() {
    val ctx = LocalContext.current
    val act = LocalActivity.current as Activity
    liveTick() // 0.5.1: redraw after Allow / coming back from Settings (see liveTick)
    var askedAt by remember { mutableStateOf(0L) }
    val launcher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        // Answered faster than a person can: Android did not show its dialog (refused twice
        // before), so the app's notification settings are the only way to turn them on.
        val ms = SystemClock.elapsedRealtime() - askedAt
        Log.i("mcpgw", "onboarding: notification request answered in $ms ms, granted=$granted")
        if (SetupLogic.afterRequest(granted, ms, rationale(act)) == SetupLogic.NotifyAction.OPEN_SETTINGS) openNotificationSettings(ctx)
        Live.bump()
    }
    StepHeader(Icons.Filled.Notifications, "Notifications",
        "Requests arrive as a notification you can answer right away. There's also one quiet, permanent notification while the app watches your computers.")
    val ok = notificationsAllowed(ctx)
    StateCard(ok, "Notifications are on", "Notifications are off") {
        if (!ok) {
            Spacer(Modifier.height(12.dp))
            Button(shapes = ButtonDefaults.shapes(), onClick = {
                when (SetupLogic.notifyAction(notificationsAllowed(ctx), Build.VERSION.SDK_INT)) {
                    SetupLogic.NotifyAction.ASK -> {
                        askedAt = SystemClock.elapsedRealtime()
                        launcher.launch(Manifest.permission.POST_NOTIFICATIONS)
                    }
                    SetupLogic.NotifyAction.OPEN_SETTINGS -> openNotificationSettings(ctx)
                    SetupLogic.NotifyAction.NONE -> Live.bump()
                }
            }) { Text("Allow notifications") }
            TextButton(onClick = { openNotificationSettings(ctx) }, shapes = ButtonDefaults.shapes()) { Text("Open notification settings") }
        }
    }
}

private fun rationale(act: Activity): Boolean =
    Build.VERSION.SDK_INT >= 33 && act.shouldShowRequestPermissionRationale(Manifest.permission.POST_NOTIFICATIONS)

private fun openNotificationSettings(ctx: Context) {
    try {
        ctx.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, ctx.packageName))
    } catch (e: Exception) {
        openAppDetails(ctx)
    }
}

private fun openAppDetails(ctx: Context) {
    runCatching { ctx.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, Uri.parse("package:${ctx.packageName}"))) }
}

@Composable
private fun BackgroundStep() {
    val ctx = LocalContext.current
    liveTick() // 0.5.1: redraw after the system's "Stop optimising battery usage?" dialog
    StepHeader(Icons.Filled.Settings, "Keep running in the background",
        "A sudo request waits only about a minute. Android's battery optimisation can pause the app when the screen is off, " +
            "and then the request times out. Allowing the app to run unrestricted keeps the watcher (and its built-in Tailscale) alive. " +
            "It mostly sleeps on an open connection, so battery use stays low.")
    val ok = batteryExempt(ctx)
    StateCard(ok, "Runs in the background", "Battery optimisation is on") {
        if (!ok) {
            Spacer(Modifier.height(12.dp))
            Button(shapes = ButtonDefaults.shapes(), onClick = {
                try {
                    ctx.startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:${ctx.packageName}")))
                } catch (e: Exception) {
                    ctx.startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
                }
            }) { Text("Allow") }
            Spacer(Modifier.height(8.dp))
            Text("Samsung: also check Settings > Apps > Gateway > Battery > Unrestricted.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
            TextButton(onClick = { openAppDetails(ctx) }, shapes = ButtonDefaults.shapes()) { Text("Open the app's settings") }
        }
    }
}

@Composable
private fun TailscaleStep() {
    val act = LocalActivity.current as Activity
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val stage = EmbeddedTailnet.setupStage
    val st = EmbeddedTailnet.status
    // 0.7.8: while approval or key expiry is open, read the node every 3 s as well (an admin may
    // change it from another device; the node's own callback is the main signal).
    LaunchedEffect(stage) {
        while (stage == Stage.APPROVAL || stage == Stage.KEY_EXPIRY) { delay(3_000); EmbeddedTailnet.poke() }
    }
    // The hub's Tailscale key (docs/TAILSCALE_HUB_KEY.md): with a paired computer whose hub holds one, approval and
    // key expiry are one tap here. A brand-new device has no pairing yet, so this shows only on a set-up-again
    // device; otherwise another phone's Home card does it, or the Machines page.
    LaunchedEffect(stage) {
        while (stage == Stage.APPROVAL || stage == Stage.KEY_EXPIRY) {
            withContext(Dispatchers.IO) { HubKeyLive.refresh(act) }
            delay(5_000)
        }
    }
    val offer = HubKey.offer(stage, EmbeddedTailnet.myHostname, st?.machine ?: "", HubKeyLive.card)
    // Older copies of this device left on the tailnet by an earlier setup (record 2026-12-31_0608).
    var stale by remember { mutableStateOf<List<TailPeer>>(emptyList()) }
    val connected = stage == Stage.READY || stage == Stage.KEY_EXPIRY
    LaunchedEffect(connected, st?.name) {
        stale = if (connected) withContext(Dispatchers.IO) { EmbeddedTailnet.staleCopies() } else emptyList()
    }
    TailscaleStepContent(
        TailscaleStepState(
            stage = stage,
            summary = EmbeddedTailnet.summary(),
            machine = st?.machine?.ifEmpty { null } ?: EmbeddedTailnet.myHostname,
            keyExpiry = st?.keyExpiry ?: 0,
            nowSec = System.currentTimeMillis() / 1000,
            waitingOnAdmin = SignInReturn.waitingOnAdmin,
            stale = stale,
            hubOffer = offer,
            hubBusy = HubKeyLive.busy.isNotEmpty(),
            hubSaid = HubKeyLive.said,
            hubName = HubKeyLive.route?.hubName ?: "",
        ),
        TailscaleStepActions(
            openAdmin = { from -> SignInReturn.openAdmin(act, from) },
            cancelAdmin = { SignInReturn.cancelAdmin() },
            keepExpiry = { keep -> EmbeddedTailnet.keepKeyExpiry = keep },
            turnOn = { EmbeddedTailnet.enabled = true },
            openMachines = { openMachinesPage(act) },
            useHub = { o ->
                Thread {
                    when (o) {
                        is HubKey.Offer.Approve -> HubKeyLive.act(act, o.id, "Approved by your hub; key expiry off.") { it.approve(o.id) }
                        is HubKey.Offer.KeyOff -> HubKeyLive.act(act, o.id, "Key expiry turned off by your hub.") { it.keyOff(o.id) }
                    }
                    EmbeddedTailnet.poke()
                }.start()
            },
        ),
        signIn = { TailnetSignInButton(act) },
    )
}

/** 0.7.8: what the Tailscale step shows (read from the node by TailscaleStep; built by hand for renders). */
data class TailscaleStepState(
    val stage: Stage,
    val summary: String,
    /** This device's name on the tailnet (or the one it asks for). */
    val machine: String,
    val keyExpiry: Long,
    val nowSec: Long,
    val waitingOnAdmin: Boolean,
    val stale: List<TailPeer> = emptyList(),
    /** What the hub's Tailscale key can do for this device now (null: no key, or nothing). */
    val hubOffer: HubKey.Offer? = null,
    val hubBusy: Boolean = false,
    val hubSaid: String? = null,
    val hubName: String = "",
)

/** 0.7.8: what the Tailscale step's buttons do. */
class TailscaleStepActions(
    val openAdmin: (Stage) -> Unit = {},
    val cancelAdmin: () -> Unit = {},
    val keepExpiry: (Boolean) -> Unit = {},
    val turnOn: () -> Unit = {},
    val openMachines: () -> Unit = {},
    val useHub: (HubKey.Offer) -> Unit = {},
)

/** 0.7.8: the Tailscale step itself, with no node behind it ([signIn] is the sign-in button). */
@Composable
fun TailscaleStepContent(s: TailscaleStepState, a: TailscaleStepActions, signIn: @Composable () -> Unit) {
    val stage = s.stage
    StepHeader(Icons.Filled.Home, "Built-in Tailscale",
        "The app has its own Tailscale node, so requests reach this device even when the Tailscale app is off. " +
            "Sign in once with the account that owns your tailnet.")
    if (stage != Stage.OFF && stage != Stage.UNAVAILABLE) TailscaleChecklist(stage)
    StateCard(stage == Stage.READY, s.summary, stageTitle(stage, s.summary)) {
        Spacer(Modifier.height(12.dp))
        when (stage) {
            Stage.READY -> {
                Text(TailscaleSetup.expiryLine(s.keyExpiry, s.nowSec), style = MaterialTheme.typography.bodyLarge)
                if (s.keyExpiry > 0) {
                    // "Keep it on" was chosen: the way back to turning it off.
                    TextButton(onClick = { a.keepExpiry(false) }, shapes = ButtonDefaults.shapes()) { Text("Turn key expiry off instead") }
                }
            }
            Stage.APPROVAL -> if (s.hubOffer is HubKey.Offer.Approve && !s.waitingOnAdmin) {
                Text("Your tailnet asks an admin to approve new devices. Your hub ${s.hubName} holds a Tailscale key: " +
                    "it can approve ${s.machine} and turn its key expiry off.", style = MaterialTheme.typography.bodyLarge)
                Spacer(Modifier.height(12.dp))
                HubButton(s, "Approve with your hub") { a.useHub(s.hubOffer) }
                OutlinedButton(onClick = { a.openAdmin(Stage.APPROVAL) }, shapes = ButtonDefaults.shapes()) { Text("Use the Machines page instead") }
            } else {
                Text("Your tailnet asks an admin to approve new devices. On the Machines page, find ${s.machine} " +
                    "(marked Needs approval), open its menu and choose Approve. In the same menu, Disable key expiry keeps it signed in.",
                    style = MaterialTheme.typography.bodyLarge)
                Spacer(Modifier.height(12.dp))
                AdminButton(s.waitingOnAdmin, "Approve this device", { a.openAdmin(Stage.APPROVAL) }, a.cancelAdmin)
                Spacer(Modifier.height(8.dp))
                Text("Gateway on another phone or tablet? If your hub holds a Tailscale key, its Home screen shows this " +
                    "device with an Approve button.", style = MaterialTheme.typography.bodyMedium,
                    color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Stage.KEY_EXPIRY -> {
                Text(TailscaleSetup.expiryLine(s.keyExpiry, s.nowSec), style = MaterialTheme.typography.bodyLarge)
                Spacer(Modifier.height(4.dp))
                if (s.hubOffer is HubKey.Offer.KeyOff && !s.waitingOnAdmin) {
                    Text("Your hub ${s.hubName} holds a Tailscale key: it can turn key expiry off for ${s.machine}.",
                        style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(12.dp))
                    HubButton(s, "Turn off key expiry") { a.useHub(s.hubOffer) }
                } else {
                    Text("Turn it off: on the Machines page, open ${s.machine}'s menu and choose Disable key expiry.",
                        style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(12.dp))
                    AdminButton(s.waitingOnAdmin, "Turn off key expiry", { a.openAdmin(Stage.KEY_EXPIRY) }, a.cancelAdmin)
                }
                if (!s.waitingOnAdmin) {
                    TextButton(onClick = { a.keepExpiry(true) }, shapes = ButtonDefaults.shapes()) { Text("Keep it on") }
                }
            }
            Stage.STARTING -> Row(verticalAlignment = Alignment.CenterVertically) {
                LoadingIndicator(Modifier.size(32.dp)); Spacer(Modifier.width(8.dp)); Text("Starting...", style = MaterialTheme.typography.bodyLarge)
            }
            Stage.OFF -> {
                Text("The Tailscale app is used instead. Turn the built-in one on to reach your computers without it.", style = MaterialTheme.typography.bodyLarge)
                Spacer(Modifier.height(8.dp))
                Button(onClick = a.turnOn, shapes = ButtonDefaults.shapes()) { Text("Turn on") }
            }
            Stage.UNAVAILABLE -> Text("Not available on this device; the Tailscale app is used instead.",
                style = MaterialTheme.typography.bodyLarge)
            else -> {
                signIn()
                Spacer(Modifier.height(8.dp))
                Text("After you sign in and tap Connect, the app comes back here by itself.", style = MaterialTheme.typography.bodyLarge)
            }
        }
        TailscaleSetup.staleLine(s.machine, s.stale)?.let { line ->
            Spacer(Modifier.height(12.dp))
            Text(line, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            TextButton(onClick = a.openMachines, shapes = ButtonDefaults.shapes()) { Text("Open the Machines page") }
        }
    }
}

/** The card's title while the step is not done. */
private fun stageTitle(stage: Stage, summary: String): String = when (stage) {
    Stage.APPROVAL -> "Signed in: waiting for approval"
    Stage.KEY_EXPIRY -> "Connected: one thing left"
    else -> summary
}

/** 0.7.8: the three parts of the step, each ticked when done. */
@Composable
private fun TailscaleChecklist(stage: Stage) {
    val signedIn = stage == Stage.APPROVAL || stage == Stage.KEY_EXPIRY || stage == Stage.READY
    val approved = stage == Stage.KEY_EXPIRY || stage == Stage.READY
    Column(Modifier.padding(bottom = 12.dp), verticalArrangement = Arrangement.spacedBy(4.dp)) {
        CheckRow(signedIn, "Sign in and connect", current = !signedIn)
        CheckRow(approved, "Approved on your tailnet", current = stage == Stage.APPROVAL)
        CheckRow(stage == Stage.READY, "Key expiry off, or kept on by you", current = stage == Stage.KEY_EXPIRY)
    }
}

@Composable
private fun CheckRow(done: Boolean, text: String, current: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.heightIn(min = 32.dp)) {
        // One 24 dp slot for the tick or the dot, so the three lines start at the same place.
        Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
            if (done) Icon(Icons.Filled.CheckCircle, null, Modifier.size(20.dp), tint = StatusColors.online)
            else StatusDot(if (current) MaterialTheme.colorScheme.primary else MaterialTheme.colorScheme.outline, 12)
        }
        Spacer(Modifier.width(12.dp))
        Text(text, style = if (current) MaterialTheme.typography.titleSmall else MaterialTheme.typography.bodyMedium,
            color = if (done || current) MaterialTheme.colorScheme.onSurface else MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

/** The one button to the admin page; while the app waits for it: a spinner, Open it again and Cancel. */
@Composable
private fun AdminButton(waiting: Boolean, label: String, open: () -> Unit, cancel: () -> Unit) {
    if (waiting) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LoadingIndicator(Modifier.size(32.dp)); Spacer(Modifier.width(8.dp))
            Text("Waiting for the admin page. This screen moves on by itself.", style = MaterialTheme.typography.bodyLarge, modifier = Modifier.weight(1f))
        }
        Spacer(Modifier.height(8.dp))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(onClick = open, shapes = ButtonDefaults.shapes()) { Text("Open it again") }
            TextButton(onClick = cancel, shapes = ButtonDefaults.shapes()) { Text("Cancel") }
        }
    } else {
        Button(onClick = open, shapes = ButtonDefaults.shapes(),
            modifier = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight)) { Text(label, style = MaterialTheme.typography.titleMedium) }
    }
}

/** The hub's one tap (docs/TAILSCALE_HUB_KEY.md), a spinner while it runs, and its last answer. */
@Composable
private fun HubButton(s: TailscaleStepState, label: String, onClick: () -> Unit) {
    if (s.hubBusy) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            LoadingIndicator(Modifier.size(32.dp)); Spacer(Modifier.width(8.dp))
            Text("Asking your hub...", style = MaterialTheme.typography.bodyLarge)
        }
    } else {
        Button(onClick = onClick, shapes = ButtonDefaults.shapes(),
            modifier = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight)) { Text(label, style = MaterialTheme.typography.titleMedium) }
    }
    s.hubSaid?.let { Text(it, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(top = 4.dp)) }
    Spacer(Modifier.height(8.dp))
}

/** The Machines page without a wait (to remove an old copy of this device). */
private fun openMachinesPage(act: Activity) {
    runCatching { act.startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(TailscaleSetup.ADMIN_MACHINES))) }
        .onFailure { Toast.makeText(act, "No browser found", Toast.LENGTH_LONG).show() }
}

@Composable
private fun ComputersStep() {
    StepHeader(Icons.Filled.Search, "Pair your computers",
        "Tap a computer and type its sudo password once. The computer checks it and that this phone is on your tailnet. Repeat for each computer.")
    ComputerFinder()
}

/**
 * v0.4, optional: install test builds from the laptop without a cable (adb over Wi-Fi). Wording
 * follows UScreen's pairing guide (PairingGuideScreen.kt, ManualPairDialog.tsx). Not needed for
 * normal updates: the app updates itself from GitHub Releases.
 */
@Composable
private fun WirelessDebuggingStep() {
    val ctx = LocalContext.current
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    StepHeader(Icons.Filled.Build, "Install builds without a cable (optional)",
        "Only for installing builds from your laptop with adb. Normal updates come from GitHub through the app itself, " +
            "so you can skip this.")
    val dev = devOptionsOn(ctx)
    val wifiAdb = wirelessDebuggingOn(ctx)
    StateCard(wifiAdb, "Wireless debugging is on", if (dev) "Wireless debugging is off" else "Developer options are off") {
        Spacer(Modifier.height(12.dp))
        Text(
            (if (!dev) "0. Settings > About phone > Software information > tap Build number 7 times (turns on Developer options).\n" else "") +
                "1. Connect the phone to the same Wi-Fi network as the laptop.\n" +
                "2. Settings > Developer options > Wireless debugging: switch it on.\n" +
                "3. Tap Pair device with pairing code. On the laptop run: adb pair IP:PORT (the pairing address shown) and type the 6-digit code.\n" +
                "4. The connect address is different: it is on the main Wireless debugging screen, under IP address & Port. " +
                "Run: adb connect IP:PORT\n" +
                "5. Install with adb install -r (never uninstall first: that wipes pairings and saved passwords).",
            style = MaterialTheme.typography.bodyLarge,
        )
        Spacer(Modifier.height(12.dp))
        FilledTonalButton(shapes = ButtonDefaults.shapes(), onClick = {
            try {
                ctx.startActivity(Intent(Settings.ACTION_APPLICATION_DEVELOPMENT_SETTINGS))
            } catch (e: Exception) {
                Toast.makeText(ctx, "Turn on Developer options first (tap Build number 7 times)", Toast.LENGTH_LONG).show()
            }
        }) { Text("Open Developer options") }
        Spacer(Modifier.height(8.dp))
        Text("Wireless debugging turns itself off when the phone changes Wi-Fi network; turn it on again then.",
            style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

private fun devOptionsOn(ctx: android.content.Context): Boolean =
    runCatching { Settings.Global.getInt(ctx.contentResolver, Settings.Global.DEVELOPMENT_SETTINGS_ENABLED, 0) != 0 }.getOrDefault(false)

/** Same read as UScreen's isWifiAdbEnabled (the "adb_wifi_enabled" global setting, Android 11+). */
private fun wirelessDebuggingOn(ctx: android.content.Context): Boolean =
    runCatching { Settings.Global.getInt(ctx.contentResolver, "adb_wifi_enabled", 0) != 0 }.getOrDefault(false)

@Composable
private fun DoneStep() {
    val ctx = LocalContext.current
    liveTick()
    val n = DeviceStore.all(ctx).size
    StepHeader(Icons.Filled.Done, "All set",
        if (n > 0) "Watching $n computer${if (n == 1) "" else "s"}. Requests will pop up as notifications; the Home screen shows what's waiting."
        else "No computer paired yet. You can add one any time from Home.")
}

/**
 * Lists the user's gateway computers; tap one to pair with its password. Used by onboarding and
 * by Add a computer. 0.5.2: the list comes from the built-in Tailscale node's peers (plus the old
 * seeds), searches again by itself when the node becomes connected and, while nothing is found,
 * every 15 s for a few minutes; an empty list says why. Typing a name stays as the fallback.
 */
@Composable
fun ComputerFinder() {
    val ctx = LocalContext.current
    val act = ctx as Activity
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    var search by remember { mutableIntStateOf(0) }
    var searching by remember { mutableStateOf(true) }
    var result by remember { mutableStateOf<PairList.Result?>(null) }
    val found = result?.computers.orEmpty()
    var seed by remember { mutableStateOf("") }
    var target by remember { mutableStateOf<FoundComputer?>(null) }
    var manual by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }

    // Search again by itself once the node is connected (it may still be signing in or starting).
    val connected = EmbeddedTailnet.phase == EmbeddedTailnet.Phase.CONNECTED
    val run = remember { intArrayOf(0) } // which search may still write partial lists
    LaunchedEffect(search, connected) {
        val mine = ++run[0]
        searching = true
        // Show each computer as soon as one answer names it (a silent peer takes up to 6 s).
        result = withContext(Dispatchers.IO) {
            Discovery.find(ctx) { partial -> act.runOnUiThread { if (run[0] == mine && searching) result = partial } }
        }
        searching = false
        // Nothing yet and it may fill in (laptop waking, helper starting): look again quietly, up to 5 min.
        var tries = 0
        while (result?.let { PairList.retryLater(it) } == true && tries < 20) {
            delay(15_000); tries++
            result = withContext(Dispatchers.IO) { Discovery.find(ctx) }
        }
    }
    val paired = DeviceStore.all(ctx).map { Discovery.hostOf(it) }.toSet()

    /** Pair with a computer by its sudo password. */
    fun pair(host: String, pw: String, remember: Boolean) {
        busy = true; error = null
        Thread {
            val r = Discovery.pair(ctx, host, pw)
            act.runOnUiThread {
                busy = false
                when (r) {
                    is PairResult.Ok -> {
                        target = null; manual = false
                        WatchService.start(ctx); Infos.refresh(ctx); Live.bump()
                        Toast.makeText(ctx, "Paired with ${Discovery.friendly(r.device)}", Toast.LENGTH_SHORT).show()
                        if (remember) PasswordVault.save(act, r.device, pw) { ok, why ->
                            if (!ok && why != null && why != "Cancelled") Toast.makeText(ctx, "Password not saved: $why", Toast.LENGTH_LONG).show()
                            Live.bump()
                        }
                    }
                    is PairResult.Failed -> error = r.message
                }
            }
        }.start()
    }

    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        if (searching) Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(4.dp)) {
            LoadingIndicator(Modifier.size(32.dp))
            Spacer(Modifier.width(8.dp))
            Text("Looking for your computers...", style = MaterialTheme.typography.bodyLarge)
        }
        found.forEach { c ->
            val isPaired = c.host in paired
            Card(
                onClick = { if (!busy) { error = null; target = c } },
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Row(Modifier.padding(16.dp), verticalAlignment = Alignment.CenterVertically) {
                    StatusDot(if (isPaired) StatusColors.online else MaterialTheme.colorScheme.primary, 12)
                    Spacer(Modifier.width(12.dp))
                    Column(Modifier.weight(1f)) {
                        Text(Discovery.friendly(c.name), style = MaterialTheme.typography.titleMedium)
                        // The long MagicDNS name is detail: show its first label and the IP.
                        Text(listOf(c.host.substringBefore('.').takeIf { !PairList.isIp(c.host) }, c.ip.ifEmpty { null })
                            .filterNotNull().joinToString("  ·  ").ifEmpty { c.host },
                            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (isPaired) Row(verticalAlignment = Alignment.CenterVertically) {
                        Icon(Icons.Filled.Check, null, tint = StatusColors.online); Spacer(Modifier.width(4.dp)); Text("Paired")
                    } else Text("Pair", color = MaterialTheme.colorScheme.primary, style = MaterialTheme.typography.labelLarge)
                }
            }
        }
        val r = result
        // Only once every answer is in: mid-search a slow computer is not yet "without the helper".
        if (!searching && r != null && found.isNotEmpty() && r.withoutHelper.isNotEmpty()) {
            Text("Also on your tailnet, without the gateway helper: ${r.withoutHelper.distinct().joinToString(", ")}",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        if (!searching && r != null && found.isEmpty()) {
            Text(PairList.message(r), style = MaterialTheme.typography.bodyLarge)
            Text("Or type one computer's Tailscale name (MagicDNS) or IP; the others are listed from it.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
            OutlinedTextField(
                value = seed, onValueChange = { seed = it }, singleLine = true,
                label = { Text("Computer name") }, placeholder = { Text("laptop.tail1234.ts.net") },
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, autoCorrectEnabled = false),
                modifier = Modifier.fillMaxWidth(),
            )
            FilledTonalButton(enabled = seed.isNotBlank(), shapes = ButtonDefaults.shapes(),
                onClick = { Discovery.addSeed(ctx, seed); search++ }) { Text("Look there") }
        }
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            OutlinedButton(enabled = !searching, onClick = { search++ }, shapes = ButtonDefaults.shapes()) {
                Icon(Icons.Filled.Refresh, null, Modifier.size(18.dp)); Spacer(Modifier.width(8.dp)); Text("Search again")
            }
            TextButton(onClick = { error = null; manual = true }, shapes = ButtonDefaults.shapes()) { Text("Type a name") }
        }
    }

    target?.let { c ->
        // 0.7.4: pairing again a computer whose password this phone has saved: fill it after a fingerprint
        val known = DeviceStore.all(ctx).firstOrNull { Discovery.hostOf(it) == c.host }?.name
        PasswordDialog(
            title = "Pair ${Discovery.friendly(c.name)}",
            message = "Type this computer's sudo password. The computer checks it itself.",
            busy = busy, error = error,
            fill = known?.let { VaultStore(act, it) }, fillTitle = "Fill the saved password for ${Discovery.friendly(c.name)}",
            onSubmit = { _, pw, rem, fromSaved -> pair(c.host, pw, rem && !fromSaved) },
            onDismiss = { target = null },
        )
    }
    if (manual) PasswordDialog(
        title = "Pair a computer",
        message = "Its Tailscale name (MagicDNS) or 100.x IP, and its sudo password.",
        askHost = true, busy = busy, error = error,
        onSubmit = { host, pw, rem, _ -> pair(host, pw, rem) },
        onDismiss = { manual = false },
    )
}

/** Add a computer from Home (and from mcpgw-pair:// / mcpgw-sudo:// links). */
@Composable
fun AddComputerScreen(nav: Nav, code: String?) {
    val ctx = LocalContext.current
    var pasted by remember { mutableStateOf(code ?: "") }
    Scaffold(topBar = {
        TopAppBar(title = { Text("Add a computer") }, navigationIcon = {
            IconButton(onClick = { nav.pop() }, shapes = IconButtonDefaults.shapes()) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        })
    }) { pad ->
        Column(Modifier.padding(pad).imePadding().verticalScroll(rememberScrollState()).readingWidth().padding(16.dp)) {
            ComputerFinder()
            SectionTitle("Or paste a pairing code")
            Text("Older brokers print mcpgw-sudo://HOST:8768?device=NAME&token=TOKEN.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(
                value = pasted, onValueChange = { pasted = it }, label = { Text("Pairing code") },
                keyboardOptions = KeyboardOptions(autoCorrectEnabled = false), modifier = Modifier.fillMaxWidth(),
            )
            Spacer(Modifier.height(8.dp))
            FilledTonalButton(enabled = pasted.isNotBlank(), shapes = ButtonDefaults.shapes(), onClick = {
                try {
                    val d = Pairing.parse(pasted)
                    val replacing = DeviceStore.get(ctx, d.name) != null
                    DeviceStore.put(ctx, d)
                    Toast.makeText(ctx, (if (replacing) "Updated " else "Added ") + d.name, Toast.LENGTH_SHORT).show()
                    WatchService.start(ctx); Infos.refresh(ctx); Live.bump()
                    nav.pop()
                } catch (e: Exception) {
                    Toast.makeText(ctx, e.message ?: "Bad pairing code", Toast.LENGTH_LONG).show()
                }
            }) { Text("Add") }
        }
    }
}
