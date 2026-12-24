@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.ui.Live
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.PasswordDialog
import dev.harshp.mcpgw.ui.RememberRow
import dev.harshp.mcpgw.ui.Route
import dev.harshp.mcpgw.ui.SectionTitle
import dev.harshp.mcpgw.ui.StatusColors
import dev.harshp.mcpgw.ui.StatusDot
import dev.harshp.mcpgw.ui.fmtClock
import dev.harshp.mcpgw.ui.fmtDuration
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.windowLabel
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

private val WINDOW_CHOICES = listOf(5 to "5 min", 15 to "15 min", 60 to "1 hour", 0 to "Until I turn it off")
/** v0.4 per-chat approval length (broker range 0..168 h, default 12). */
private val GRANT_CHOICES = listOf(0 to "Off", 1 to "1 h", 4 to "4 h", 12 to "12 h", 24 to "24 h", 168 to "7 days")
private val mainHandler = Handler(Looper.getMainLooper())

/** Which password dialog is open on the computer screen. */
private enum class PwMode { SET, RESUPPLY }

/** Per computer: approval window, password on this phone, bypass (pop-up), history, remove. Flat list. */
@Composable
fun ComputerScreen(nav: Nav, name: String) {
    val ctx = LocalContext.current
    val act = ctx as Activity
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val device = DeviceStore.get(ctx, name)
    if (device == null) { LaunchedEffect(Unit) { nav.pop() }; return }
    val info = Infos.map[name]?.getOrNull()
    val online = Infos.online(name)
    val friendly = Discovery.friendly(name)
    var status by remember { mutableStateOf<String?>(null) }
    var confirmRemove by remember { mutableStateOf(false) }
    var confirmNoLimit by remember { mutableStateOf(false) }
    var now by remember { mutableDoubleStateOf(nowSec()) }
    var bypassDialog by remember { mutableStateOf(false) }
    var pwMode by remember { mutableStateOf<PwMode?>(null) }
    var pwBusy by remember { mutableStateOf(false) }
    var pwError by remember { mutableStateOf<String?>(null) }
    // While this screen is in front, look again every 10 s: another phone (or the time limit) may have changed it.
    LaunchedEffect(Unit) {
        while (true) {
            if ((act as ComponentActivity).lifecycle.currentState.isAtLeast(Lifecycle.State.RESUMED)) Infos.refresh(ctx, name)
            now = nowSec()
            delay(10_000)
        }
    }
    // v0.4: live chat grants (null = not loaded yet, or an older broker without /v1/grants).
    var grants by remember { mutableStateOf<Grants?>(null) }
    var grantsReload by remember { mutableIntStateOf(0) }
    val grantsSupported = info?.chatGrantHours != null
    LaunchedEffect(grantsSupported, info?.chatGrantsActive, info?.chatGrantHours, grantsReload) {
        if (!grantsSupported) { grants = null; return@LaunchedEffect }
        grants = withContext(Dispatchers.IO) { runCatching { SudoApi(device.client()).grants() }.getOrNull() }
    }

    // Guards afterBypassOff against running twice (switch handler + the leftover check below).
    val converting = remember { mutableStateOf(false) }

    fun bg(work: (SudoApi) -> String?) {
        val api = SudoApi(device.client())
        Thread {
            val msg = try { work(api) } catch (e: Exception) { "Failed: ${e.message ?: "network error"}" }
            mainHandler.post { if (msg != null) status = msg; Infos.refresh(ctx, name); Live.bump() }
        }.start()
    }

    /** Bypass on, broker lost the password: re-send the saved copy, or ask for it. */
    fun fixBypass() {
        val r = PasswordVault.readBypass(ctx, name)
        if (r is PasswordVault.Read.Ok && !PasswordVault.isRejected(ctx, name)) {
            bg { a ->
                val res = a.resupply(r.password)
                if (res.ok) "Password re-sent to $friendly." else {
                    if (res.error == "wrong_password") PasswordVault.setRejected(ctx, name, true)
                    "Not accepted: ${Approver.errorText(res.error, res.triesLeft)}"
                }
            }
        } else { pwError = null; pwMode = PwMode.RESUPPLY }
    }

    /** Bypass off: drop the no-prompt copy; keep (or create, one prompt) the fingerprint copy if "remember". */
    fun afterBypassOff() {
        if (converting.value || !PasswordVault.hasBypass(ctx, name)) return
        val keep = PasswordVault.wantsRemember(ctx, name) && !PasswordVault.hasLocked(ctx, name)
        val r = PasswordVault.readBypass(ctx, name)
        if (keep && r is PasswordVault.Read.Ok) {
            converting.value = true
            PasswordVault.save(act, name, r.password) { _, _ -> converting.value = false; PasswordVault.forgetBypass(ctx, name); Live.bump() }
        } else {
            PasswordVault.forgetBypass(ctx, name); Live.bump()
        }
    }

    // v0.4: bypass went off elsewhere (CLI, another phone) while a no-prompt copy is still here:
    // turn it into the fingerprint copy (one prompt) or drop it, as "remember" says.
    LaunchedEffect(info?.bypassOn) {
        if (info != null && !info.bypassOn && PasswordVault.hasBypass(ctx, name)) afterBypassOff()
    }

    Scaffold(topBar = {
        TopAppBar(title = { Text(friendly) }, navigationIcon = {
            IconButton(onClick = { nav.pop() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        })
    }) { pad ->
        Column(Modifier.padding(pad).verticalScroll(rememberScrollState())) {
            ListItem(
                leadingContent = { StatusDot(when (online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12) },
                headlineContent = {
                    Text(when (online) {
                        true -> "Online" + (info?.version?.takeIf { it.isNotEmpty() }?.let { " · broker $it" } ?: "")
                        false -> "Offline: ${Infos.error(name) ?: "?"}"
                        null -> "Checking..."
                    })
                },
            )
            status?.let {
                Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.primary,
                    modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
            }
            HorizontalDivider()

            // ---- Approval window
            SectionTitle("Approval window", Modifier.padding(start = 12.dp))
            Text(
                "After you approve once with the password, $friendly keeps it this long. sudo still asks this phone " +
                    "for every command, but inside the window it's one tap, no password.",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                modifier = Modifier.padding(horizontal = 16.dp),
            )
            FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
                WINDOW_CHOICES.forEach { (m, label) ->
                    FilterChip(
                        selected = info?.cacheMinutes == m, enabled = info != null,
                        onClick = { bg { a -> val r = a.setWindow(m); if (r.ok) "Approval window: ${windowLabel(m)}" else "Not changed: ${r.error}" } },
                        label = { Text(label) },
                    )
                }
            }
            if (info != null) {
                ListItem(
                    headlineContent = {
                        Text(if (info.cached) "Window open" + (if (info.cacheExpiresIn >= 0) ", ${fmtDuration(info.cacheExpiresIn)} left" else " until you turn it off")
                            else "Window closed: the next sudo needs the password.", style = MaterialTheme.typography.bodyMedium)
                    },
                    trailingContent = if (info.cached && !info.bypassOn) {
                        { TextButton(onClick = { bg { a -> if (a.forget()) "Window closed." else "Server didn't confirm." } }) { Text("Close now") } }
                    } else null,
                )
            }
            HorizontalDivider()

            // ---- v0.4.1 bypass length (hidden for an older broker without the time limit)
            val choices = info?.let { BypassLimit.choices(it) }.orEmpty()
            if (info != null && choices.isNotEmpty()) {
                SectionTitle("Bypass length", Modifier.padding(start = 12.dp))
                Text(
                    "When you turn bypass on, $friendly turns it off by itself after this long" +
                        (if (info.bypassNoLimitOk) " (with No limit it stays on until you turn it off). " else ". ") +
                        "A shorter length also shortens a bypass that is already on; a longer one applies the next time.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp),
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
                    choices.forEach { h ->
                        FilterChip(
                            selected = BypassLimit.selected(info, h),
                            onClick = {
                                if (h == null) { if (!info.bypassNoLimit) confirmNoLimit = true }
                                else bg { a -> val r = a.setBypassHours(h); if (r.ok) "Bypass length: ${BypassLimit.label(h)}" else "Not changed: ${r.error}" }
                            },
                            label = { Text(BypassLimit.label(h)) },
                        )
                    }
                }
                HorizontalDivider()
            }

            // ---- v0.4 per-chat approval (hidden for an older broker)
            if (info?.chatGrantHours != null) {
                val hours = info.chatGrantHours
                SectionTitle("Per-chat approval", Modifier.padding(start = 12.dp))
                Text(
                    "After you approve a request from an AI chat, that same chat can run sudo on $friendly without asking " +
                        "for this long. Other chats still ask. This never covers a reboot.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.padding(horizontal = 16.dp),
                )
                FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp)) {
                    val choices = if (GRANT_CHOICES.any { it.first == hours }) GRANT_CHOICES else GRANT_CHOICES + (hours to "$hours h")
                    choices.forEach { (h, label) ->
                        FilterChip(
                            selected = hours == h,
                            onClick = {
                                bg { a ->
                                    val r = a.setChatGrantHours(h)
                                    mainHandler.post { grantsReload++ }
                                    if (r.ok) (if (h == 0) "Per-chat approval off: every chat asks again." else "A chat you approve is allowed for $label.")
                                    else "Not changed: ${r.error}"
                                }
                            },
                            label = { Text(label) },
                        )
                    }
                }
                val list = grants?.grants
                SectionTitle("Chats allowed", Modifier.padding(start = 12.dp))
                when {
                    list == null -> Text("Loading...", style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
                    list.isEmpty() -> Text("No chat is allowed right now.", style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.padding(horizontal = 16.dp, vertical = 6.dp))
                    else -> {
                        list.forEach { g ->
                            val left = (g.expires - nowSec()).toInt().coerceAtLeast(0)
                            ListItem(
                                headlineContent = { Text(g.chat, fontFamily = Mono) },
                                supportingContent = { Text("Allowed for another ${fmtDuration(left)}") },
                                trailingContent = {
                                    TextButton(onClick = {
                                        bg { a ->
                                            val r = a.revokeGrant(g.id)
                                            mainHandler.post { grantsReload++ }
                                            if (r.ok) "${g.chat} has to ask again." else "Not revoked: ${r.error}"
                                        }
                                    }) { Text("Revoke") }
                                },
                            )
                        }
                        ListItem(
                            headlineContent = { Text("Revoke all chats", color = MaterialTheme.colorScheme.error) },
                            modifier = Modifier.clickable {
                                bg { a ->
                                    val r = a.revokeAllGrants()
                                    mainHandler.post { grantsReload++ }
                                    if (r.ok) "Every chat has to ask again." else "Not revoked: ${r.error}"
                                }
                            },
                        )
                    }
                }
                HorizontalDivider()
            }

            // ---- Password on this phone
            val saved = PasswordVault.has(ctx, name)
            val rejected = PasswordVault.isRejected(ctx, name)
            ListItem(
                headlineContent = { Text("Password") },
                supportingContent = {
                    Text(
                        when {
                            rejected -> "$friendly rejected the saved password. Change it."
                            // Saved by 0.3.0 (fingerprint copy only) while bypass is on: no silent re-send yet.
                            saved && info?.bypassOn == true && !PasswordVault.hasBypass(ctx, name) ->
                                "Saved on this phone. Tap Change once so a broker restart can be fixed without asking you."
                            saved -> "Saved on this phone"
                            else -> "Not saved"
                        },
                        color = if (rejected) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                },
                trailingContent = {
                    Row {
                        if (saved) TextButton(onClick = { PasswordVault.forget(ctx, name); Live.bump(); status = "Saved password forgotten." }) { Text("Forget") }
                        TextButton(enabled = info != null, onClick = { pwError = null; pwMode = PwMode.SET }) { Text(if (saved) "Change" else "Set") }
                    }
                },
            )
            HorizontalDivider()

            // ---- Bypass
            val on = info?.bypassOn == true
            val ready = info?.bypassReady == true
            val danger = MaterialTheme.colorScheme.error
            ListItem(
                leadingContent = if (on) { { Icon(Icons.Filled.Warning, null, tint = danger) } } else null,
                headlineContent = { Text("Bypass all permissions") },
                supportingContent = {
                    Text(
                        BypassLimit.status(info, now, ::fmtDuration) { fmtClock(ctx, it) } +
                            (if (on && !ready) " (tap to fix)" else ""),
                        color = if (on) danger else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                },
                trailingContent = {
                    Switch(
                        checked = on, enabled = info != null,
                        onCheckedChange = { want ->
                            if (want) bypassDialog = true
                            else bg { a -> if (a.off()) { mainHandler.post { afterBypassOff() }; "Bypass is off." } else "Server didn't confirm; refresh to check." }
                        },
                        colors = SwitchDefaults.colors(checkedTrackColor = danger, checkedThumbColor = Color.White),
                    )
                },
                modifier = if (on && !ready) Modifier.clickable { fixBypass() } else Modifier,
            )
            HorizontalDivider()

            ListItem(
                headlineContent = { Text("History") },
                supportingContent = { Text("Recent sudo uses on $friendly") },
                trailingContent = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null) },
                modifier = Modifier.clickable { nav.push(Route.History(name)) },
            )
            HorizontalDivider()
            ListItem(
                headlineContent = { Text("Remove this computer", color = MaterialTheme.colorScheme.error) },
                modifier = Modifier.clickable { confirmRemove = true },
            )
            Spacer(Modifier.height(24.dp))
        }
    }

    if (bypassDialog && info != null) BypassDialog(
        act = act as ComponentActivity, name = name, friendly = friendly, api = SudoApi(device.client()),
        hours = info.bypassHours, noLimit = info.bypassNoLimit,
        onClose = { msg -> bypassDialog = false; if (msg != null) status = msg; Infos.refresh(ctx, name); Live.bump() },
    )

    pwMode?.let { mode ->
        PasswordDialog(
            title = if (mode == PwMode.SET) "Password for $friendly" else "$friendly needs the password",
            message = if (mode == PwMode.SET) "Checked with $friendly before it's saved on this phone."
                else "The broker restarted and forgot it, so bypass can't run sudo. It's checked, handed back and saved.",
            busy = pwBusy, error = pwError, confirmLabel = "Save",
            onSubmit = { _, pw, remember ->
                pwBusy = true; pwError = null
                val api = SudoApi(device.client())
                val bypassOn = info?.bypassOn == true
                Thread {
                    val r = try {
                        if (mode == PwMode.RESUPPLY || (bypassOn && info?.bypassReady == false)) api.resupply(pw) else api.check(pw)
                    } catch (e: Exception) { AnswerResult(false, e.message ?: "network error") }
                    mainHandler.post {
                        if (!r.ok) { pwBusy = false; pwError = Approver.errorText(r.error, r.triesLeft); return@post }
                        Approver.savePassword(act, name, pw, remember, bypassOn) { why ->
                            pwBusy = false; pwMode = null
                            status = why ?: if (remember || bypassOn) "Password saved on this phone." else "Password is correct (not saved)."
                            Infos.refresh(ctx, name); Live.bump()
                        }
                    }
                }.start()
            },
            onDismiss = { if (!pwBusy) pwMode = null },
        )
    }

    if (confirmNoLimit) AlertDialog(
        onDismissRequest = { confirmNoLimit = false },
        icon = { Icon(Icons.Filled.Warning, null, tint = MaterialTheme.colorScheme.error) },
        title = { Text("No time limit for bypass?") },
        text = { Text(BypassLimit.noLimitWarning(friendly)) },
        confirmButton = {
            TextButton(onClick = {
                confirmNoLimit = false
                bg { a -> val r = a.setBypassHours(null); if (r.ok) "Bypass length: No limit" else "Not changed: ${r.error}" }
            }) { Text("Use no limit", color = MaterialTheme.colorScheme.error) }
        },
        dismissButton = { TextButton(onClick = { confirmNoLimit = false }) { Text("Cancel") } },
    )

    if (confirmRemove) AlertDialog(
        onDismissRequest = { confirmRemove = false },
        title = { Text("Remove $friendly?") },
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

private enum class Phase { ARMING, COUNTDOWN, PASSWORD, SENDING }

/**
 * v0.3.1 bypass pop-up. Arm -> 25 s countdown (server's confirm_after) that must be watched in one
 * go: leaving the screen (pause / stop / screen off) or dismissing the dialog cancels it. Then the
 * sudo password (prefilled from this phone with fingerprint if saved) -> confirm -> bypass on, and
 * the password is kept in the no-prompt bypass copy so a broker restart can be healed silently.
 * [onClose] gets a status line (or null).
 */
@Composable
private fun BypassDialog(
    act: ComponentActivity, name: String, friendly: String, api: SudoApi, hours: Double?, noLimit: Boolean,
    onClose: (String?) -> Unit,
) {
    var phase by remember { mutableStateOf(Phase.ARMING) }
    var confirmAfter by remember { mutableDoubleStateOf(0.0) }
    var armExpires by remember { mutableDoubleStateOf(0.0) }
    var now by remember { mutableDoubleStateOf(nowSec()) }
    var error by remember { mutableStateOf<String?>(null) }
    var pw by remember { mutableStateOf("") }
    val canRemember = remember { PasswordVault.canRemember(act) }
    var rememberIt by remember { mutableStateOf(canRemember && PasswordVault.wantsRemember(act, name)) }
    var armTry by remember { mutableStateOf(0) }
    var triedUnlock by remember { mutableStateOf(false) }
    // The saved password the prefill unlocked (not saved state, cleared on close).
    var prefilled by remember { mutableStateOf<String?>(null) }

    fun close(msg: String?) { pw = ""; prefilled = null; onClose(msg) }

    LaunchedEffect(armTry) {
        phase = Phase.ARMING; error = null
        Thread {
            val r = runCatching { api.arm() }
            mainHandler.post {
                r.onSuccess { confirmAfter = it.confirmAfter; armExpires = it.armExpires; now = nowSec(); phase = Phase.COUNTDOWN }
                    .onFailure { error = "Couldn't start: ${it.message ?: "network error"}" }
            }
        }.start()
    }
    LaunchedEffect(phase) {
        while (phase == Phase.COUNTDOWN || phase == Phase.PASSWORD) {
            now = nowSec()
            if (phase == Phase.COUNTDOWN && now >= confirmAfter) phase = Phase.PASSWORD
            delay(200)
        }
    }
    // The countdown has to be watched in one go: any pause/stop (other app, recents, screen off) cancels it.
    val watching = phase == Phase.ARMING || phase == Phase.COUNTDOWN
    DisposableEffect(watching) {
        val obs = LifecycleEventObserver { _, e ->
            if (watching && (e == Lifecycle.Event.ON_PAUSE || e == Lifecycle.Event.ON_STOP)) close("Bypass not turned on: you left the countdown.")
        }
        act.lifecycle.addObserver(obs)
        onDispose { act.lifecycle.removeObserver(obs) }
    }
    // Prefill from this phone once the password step shows. This is the ONLY fingerprint prompt of
    // the whole flow (v0.4): what it unlocked is remembered, so saving afterwards needs no second one.
    LaunchedEffect(phase) {
        if (phase != Phase.PASSWORD || triedUnlock || pw.isNotEmpty()) return@LaunchedEffect
        triedUnlock = true
        val b = PasswordVault.readBypass(act, name)
        if (b is PasswordVault.Read.Ok) { pw = b.password; prefilled = b.password; return@LaunchedEffect }
        if (PasswordVault.hasLocked(act, name)) PasswordVault.unlock(act, name, onPassword = { pw = it; prefilled = it }, onFail = { })
    }

    fun confirm() {
        val p = pw
        if (p.isEmpty()) { error = "Type the password first."; return }
        phase = Phase.SENDING; error = null
        Thread {
            val r = try { api.confirm(p) } catch (e: Exception) { AnswerResult(false, e.message ?: "network error") }
            mainHandler.post {
                if (r.ok) {
                    pw = ""
                    val matches = prefilled != null && prefilled == p
                    prefilled = null
                    Approver.saveForBypass(act, name, p, rememberIt && canRemember, lockedMatches = matches) { why ->
                        close(if (why == null) "Bypass is ON." else "Bypass is ON. $why")
                    }
                } else {
                    error = Approver.errorText(r.error, r.triesLeft)
                    phase = if (r.error == "not_armed_or_too_early") Phase.COUNTDOWN.also { armTry++ } else Phase.PASSWORD
                }
            }
        }.start()
    }

    val danger = MaterialTheme.colorScheme.error
    AlertDialog(
        onDismissRequest = { if (phase != Phase.SENDING) close(if (phase == Phase.PASSWORD) null else "Bypass not turned on.") },
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn, dismissOnClickOutside = false),
        icon = { Icon(Icons.Filled.Warning, null, tint = danger) },
        title = { Text("Turn on bypass for $friendly?", color = danger) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    // v0.4.1: hours == null = no time limit (chosen, or an older broker without one)
                    "Every sudo command on $friendly will run with no prompt at all " +
                        (if (hours != null) "for ${BypassLimit.label(hours)}, then it turns itself off (or earlier, when you turn it off). "
                            else "until you turn it off. ") +
                        "Anything (or anyone) with a shell there gets root. You only get a quiet notification afterwards." +
                        (if (noLimit) "\n\nNo limit: " + BypassLimit.noLimitWarning(friendly) else ""),
                    color = danger, style = MaterialTheme.typography.bodyMedium,
                )
                when (phase) {
                    Phase.ARMING -> Text(error ?: "Starting...", style = MaterialTheme.typography.bodyMedium)
                    Phase.COUNTDOWN -> {
                        val left = kotlin.math.ceil(confirmAfter - now).toInt().coerceAtLeast(0)
                        val total = 25.0
                        Text("Read the warning. Wait $left s", style = MaterialTheme.typography.titleMedium)
                        LinearProgressIndicator(
                            progress = { (1 - (confirmAfter - now) / total).toFloat().coerceIn(0f, 1f) },
                            color = danger, modifier = Modifier.fillMaxWidth(),
                        )
                        Text("Leaving this screen cancels it.", style = MaterialTheme.typography.bodySmall,
                            color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    Phase.PASSWORD, Phase.SENDING -> {
                        val left = (armExpires - now).toInt()
                        OutlinedTextField(
                            value = pw, onValueChange = { pw = it }, singleLine = true,
                            label = { Text("sudo password for $friendly") },
                            visualTransformation = PasswordVisualTransformation(),
                            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                            enabled = phase == Phase.PASSWORD, isError = error != null,
                            supportingText = { Text(error ?: if (left > 0) "$left s to confirm" else "Time ran out: start again") },
                            modifier = Modifier.fillMaxWidth(),
                        )
                        RememberRow(rememberIt, canRemember) { rememberIt = it }
                    }
                }
                if (phase == Phase.COUNTDOWN && error != null) Text(error!!, color = danger, style = MaterialTheme.typography.bodySmall)
            }
        },
        confirmButton = {
            val left = armExpires - now
            when {
                phase == Phase.PASSWORD && left <= 0 -> TextButton(onClick = { armTry++ }) { Text("Start again") }
                else -> Button(
                    onClick = { confirm() },
                    enabled = phase == Phase.PASSWORD && pw.isNotEmpty(),
                    colors = ButtonDefaults.buttonColors(containerColor = danger, contentColor = MaterialTheme.colorScheme.onError),
                ) { Text(if (phase == Phase.SENDING) "Checking..." else "Turn on bypass") }
            }
        },
        dismissButton = {
            TextButton(enabled = phase != Phase.SENDING, onClick = { close(null) }) { Text("Cancel") }
        },
    )
}
