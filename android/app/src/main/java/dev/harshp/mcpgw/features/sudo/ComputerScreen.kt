@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.features.sudo

import dev.harshp.mcpgw.ui.SectionCard
import dev.harshp.mcpgw.ui.UndoSnackbars
import dev.harshp.mcpgw.ui.caution
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.runtime.rememberCoroutineScope
import android.content.Context
import androidx.core.content.edit
import dev.harshp.mcpgw.ui.IconRow
import dev.harshp.mcpgw.ui.CardColumn
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.DateRange
import android.app.Activity
import android.os.Handler
import android.os.Looper
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.automirrored.filled.KeyboardArrowRight
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import dev.harshp.mcpgw.ui.DialogText
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Scaffold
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
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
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
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.PasswordDialog
import dev.harshp.mcpgw.ui.RememberRow
import dev.harshp.mcpgw.ui.Route
import dev.harshp.mcpgw.ui.StatusColors
import dev.harshp.mcpgw.ui.StatusDot
import dev.harshp.mcpgw.ui.fmtClock
import dev.harshp.mcpgw.ui.nowSec
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.delay
import kotlinx.coroutines.withContext

private val mainHandler = Handler(Looper.getMainLooper())

/** 0.7.2: the last custom value of each setting per computer, saved only after the broker accepted it. */
object CustomStore {
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("mcpgw.custom", Context.MODE_PRIVATE)
    /** The custom lengths last used for this computer, per setting. */
    fun get(ctx: Context, device: String): Map<Lengths.Kind, Lengths.Custom?> =
        Lengths.Kind.entries.associateWith { Lengths.decode(prefs(ctx).getString(Lengths.prefKey(device, it), null)) }
    /** Remember one. */
    fun put(ctx: Context, device: String, kind: Lengths.Kind, c: Lengths.Custom) {
        prefs(ctx).edit { putString(Lengths.prefKey(device, kind), Lengths.encode(c)) }
    }
}

/** Which password dialog is open on the computer screen. */
private enum class PwMode { SET, RESUPPLY }

/** Per computer: the three sudo settings (SudoSettingsSection), password on this phone, history, remove. Flat list. */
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
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    var grantsReload by remember { mutableIntStateOf(0) }
    // rule 15: every change here that can be undone offers Undo, then each next step
    val undo = remember(name) {
        UndoSnackbars(snack, scope, call = { token, step, redo ->
            withContext(Dispatchers.IO) { SudoApi(device.client()).undo(token, step, redo) }
        }, after = { Infos.refresh(ctx, name); grantsReload++; Live.bump() })
    }
    var remembered by remember(name) { mutableStateOf(CustomStore.get(ctx, name)) }
    var customKind by remember { mutableStateOf<Lengths.Kind?>(null) }
    var customBusy by remember { mutableStateOf(false) }
    var customError by remember { mutableStateOf<String?>(null) }
    // a custom "Don't ask" value waiting for the turn-on dialog: remembered only once bypass is on with it
    var pendingCustom by remember { mutableStateOf<Lengths.Custom?>(null) }
    val is24h = android.text.format.DateFormat.is24HourFormat(ctx)
    var confirmRemove by remember { mutableStateOf(false) }
    var now by remember { mutableDoubleStateOf(nowSec()) }
    // The choice of "Don't ask me for" being confirmed in the pop-up (null = no pop-up).
    var bypassDialog by remember { mutableStateOf<SudoSettings.NoAsk?>(null) }
    // 0.7.4: the "Log back in without asking" choice waiting for its dialog, and a custom value waiting for it
    var crashDialog by remember { mutableStateOf<WithoutAsking.Choice?>(null) }
    var crashCustom by remember { mutableStateOf<Lengths.Custom?>(null) }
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
    val grantsSupported = info?.chatGrantHours != null
    // 0.7.1: a failed read is tried again (it used to say "Loading..." until something else changed).
    var grantsFailed by remember { mutableStateOf(false) }
    LaunchedEffect(grantsSupported, info?.chatGrantsActive, info?.chatGrantHours, grantsReload) {
        if (!grantsSupported) { grants = null; grantsFailed = false; return@LaunchedEffect }
        while (true) {
            val read = withContext(Dispatchers.IO) { runCatching { SudoApi(device.client()).grants() }.getOrNull() }
            grantsFailed = read == null
            if (read != null) { grants = read; break }
            delay(10_000)
        }
    }

    // Guards afterBypassOff against running twice (the Off chip + the leftover check below).
    val converting = remember { mutableStateOf(false) }

    /** Work off the main thread; its answer is a snackbar, with Undo when the broker returned how to undo it. */
    fun bgU(work: (SudoApi) -> Pair<String?, UndoInfo?>) {
        val api = SudoApi(device.client())
        Thread {
            val (msg, u) = try { work(api) } catch (e: Exception) { Lengths.brokerError(friendly, null) to null }
            mainHandler.post { if (msg != null) undo.start(msg, u); Infos.refresh(ctx, name); Live.bump() }
        }.start()
    }

    /** Run a broker call off the main thread and show its message. */
    fun bg(work: (SudoApi) -> String?) = bgU { a -> work(a) to null }

    val custom = info?.customLengths == true

    /** Bypass length: minutes on broker 0.1.5, hours on older ones. */
    fun setLength(a: SudoApi, hours: Double): AnswerResult =
        if (custom) a.setBypassMinutes(Math.round(hours * 60).toInt()) else a.setBypassHours(hours)

    /**
     * 0.7.4: hand the fingerprint copy to the broker (one prompt) instead of asking to type it, and keep the no-prompt
     * bypass copy so the next broker restart needs nothing. Also the "Fix" of a 0.3.0 save while bypass is on.
     * Cancelled: nothing is sent. Refused: the copy is dropped and the typed dialog opens.
     */
    fun resupplyFromFingerprint() {
        PasswordVault.unlock(act, name, title = "Send the saved password to $friendly",
            onPassword = { pw ->
                val api = SudoApi(device.client())
                Thread {
                    val res = try {
                        if (info?.bypassOn == true && info.bypassReady == false) api.resupply(pw) else api.check(pw)
                    } catch (e: Exception) { AnswerResult(false, e.message ?: "network error") }
                    mainHandler.post {
                        when {
                            res.ok -> {
                                if (info?.bypassOn == true) PasswordVault.saveBypass(ctx, name, pw)
                                undo.say("Saved password sent to $friendly.")
                            }
                            res.error == "wrong_password" -> {
                                PasswordVault.forgetLocked(ctx, name)
                                pwError = SavedPassword.refused(friendly); pwMode = PwMode.RESUPPLY
                            }
                            else -> undo.say("Not sent: ${Approver.errorText(res.error, res.triesLeft)}")
                        }
                        Infos.refresh(ctx, name); Live.bump()
                    }
                }.start()
            },
            onFail = { why -> if (why != SavedPassword.CANCELLED) undo.say(why) })
    }

    /** Bypass on, broker lost the password: re-send the saved copy (no prompt, else the
     * fingerprint copy after a fingerprint), or ask for it. */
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
        } else if (PasswordVault.hasLocked(ctx, name)) resupplyFromFingerprint() else { pwError = null; pwMode = PwMode.RESUPPLY }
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

    Scaffold(snackbarHost = { SnackbarHost(snack) }, topBar = {
        TopAppBar(title = { Text(friendly) }, navigationIcon = {
            IconButton(onClick = { nav.pop() }, shapes = IconButtonDefaults.shapes()) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
        })
    }) { pad ->
        val saved = PasswordVault.has(ctx, name)
        ComputerContent(
            state = ComputerState(
                friendly = friendly, online = online, error = Infos.error(name), info = info, grants = grants,
                grantsFailed = grantsFailed,
                message = null, passwordSaved = saved, passwordRejected = PasswordVault.isRejected(ctx, name),
                // Saved by 0.3.0 (fingerprint copy only) while bypass is on: no silent re-send yet.
                needsBypassCopy = saved && info?.bypassOn == true && !PasswordVault.hasBypass(ctx, name),
            ),
            now = now, clock = { fmtClock(ctx, it) },
            actions = SudoSettingsActions(
                    remember = { m ->
                        bg { a ->
                            val r = a.setWindow(m)
                            if (r.ok) "Remember my password for: ${SudoSettings.rememberLabel(m)}" else Lengths.brokerError(friendly, r.error)
                        }
                    },
                    forgetPassword = { bg { a -> if (a.forget()) "Password forgotten." else "Server didn't confirm." } },
                    noAsk = { choice ->
                        when (val step = info?.let { SudoSettings.noAskStep(it, choice) }) {
                            null, SudoSettings.NoAskStep.Nothing -> {}
                            SudoSettings.NoAskStep.TurnOff -> bgU { a ->
                                val r = a.offResult()
                                if (r.ok) { mainHandler.post { afterBypassOff() }; "$friendly asks again." to r.undo }
                                else "Server didn't confirm; refresh to check." to null
                            }
                            is SudoSettings.NoAskStep.Shorten -> bg { a ->
                                val r = setLength(a, step.hours)
                                if (r.ok) "Shortened: ends ${BypassLimit.label(step.hours)} after it was turned on " +
                                    "(off already if that time has passed)."
                                else Lengths.brokerError(friendly, r.error)
                            }
                            is SudoSettings.NoAskStep.Confirm -> bypassDialog = step.choice
                        }
                    },
                    fixBypass = { fixBypass() },
                    trust = { m ->
                        bgU { a ->
                            val r = if (custom) a.setChatGrantMinutes(m) else a.setChatGrantHours(m / 60)
                            mainHandler.post { grantsReload++ }
                            if (!r.ok) Lengths.brokerError(friendly, r.error) to null
                            else if (m == 0) "Every chat asks again." to r.undo
                            else "A chat you approve is trusted for ${SudoSettings.trustLabel(m)}." to r.undo
                        }
                    },
                    revoke = { g ->
                        bgU { a ->
                            val r = a.revokeGrant(g.id)
                            mainHandler.post { grantsReload++ }
                            if (r.ok) "${g.chat} has to ask again." to r.undo else "Not revoked: ${r.error}" to null
                        }
                    },
                    revokeAll = {
                        bgU { a ->
                            val r = a.revokeAllGrants()
                            mainHandler.post { grantsReload++ }
                            if (r.ok) "Every chat has to ask again." to r.undo else "Not revoked: ${r.error}" to null
                        }
                    },
                    custom = { k -> customError = null; customBusy = false; customKind = k },
                    crashNoAsk = { choice ->
                        when (val step = info?.crashBypass?.let { WithoutAsking.step(it, choice) }) {
                            null, WithoutAsking.Step.Nothing -> {}
                            // the no-prompt copy goes at the watcher's next look (it also works for an Undo meanwhile)
                            WithoutAsking.Step.TurnOff -> bgU { a ->
                                val r = a.crashBypassOff()
                                if (r.ok) "An agent's log-in after a crash asks you again." to r.undo
                                else Lengths.brokerError(friendly, r.error) to null
                            }
                            is WithoutAsking.Step.Shorten -> bgU { a ->
                                val r = a.crashBypassOn(step.minutes, null)
                                if (r.ok) "Shortened: ends ${Lengths.label(step.minutes)} after it was turned on." to r.undo
                                else Lengths.brokerError(friendly, r.error) to null
                            }
                            is WithoutAsking.Step.Confirm -> { crashCustom = null; crashDialog = step.choice }
                        }
                    },
                ),
            is24h = is24h,
            forgetSaved = { PasswordVault.forget(ctx, name); Live.bump(); undo.say("Saved password forgotten.") },
            setPassword = { pwError = null; pwMode = PwMode.SET },
            fixBypassCopy = { resupplyFromFingerprint() },
            history = { nav.push(Route.History(name)) },
            crashLogin = { CrashLoginCard(name) },
            remove = { confirmRemove = true },
            modifier = Modifier.padding(pad),
        )
    }

    bypassDialog?.let { choice ->
        if (info != null) BypassDialog(
            act = act as ComponentActivity, name = name, friendly = friendly, api = SudoApi(device.client()),
            choice = choice, setLength = SudoSettings.hasTimeLimit(info),
            running = info.bypassOn, runningHours = if (info.bypassUntil != null) info.bypassHours else null,
            custom = info.customLengths,
            onClose = { msg, on ->
                bypassDialog = null
                val c = pendingCustom; pendingCustom = null
                if (on && c != null) { CustomStore.put(ctx, name, Lengths.Kind.NOASK, c); remembered = CustomStore.get(ctx, name) }
                if (msg != null) undo.say(msg)
                Infos.refresh(ctx, name); Live.bump()
            },
        )
    }

    crashDialog?.let { choice ->
        val store = remember(choice) { VaultStore(act, name) }
        var saved by remember(choice) { mutableStateOf(store.kind()) }
        var typing by remember(choice) { mutableStateOf(false) }
        var pw by remember(choice) { mutableStateOf("") }
        var busy by remember(choice) { mutableStateOf(false) }
        var err by remember(choice) { mutableStateOf<String?>(null) }
        val showsField = saved == SavedKind.NONE || typing
        fun close() { pw = ""; crashDialog = null; crashCustom = null }
        WithoutAskingDialog(
            friendly = friendly, choice = choice, saved = saved, showsField = showsField, password = pw, busy = busy,
            error = err, onPassword = { pw = it }, onTypeInstead = { typing = true; err = null }, onCancel = { close() },
            onConfirm = {
                err = null
                SavedPassword.obtain(if (showsField) pw else "", store, "Fill the saved password for $friendly",
                    onPassword = { p, fromSaved ->
                        busy = true
                        val api = SudoApi(device.client())
                        Thread {
                            val r = try { api.crashBypassOn(WithoutAsking.minutesOf(choice), p) }
                                catch (e: Exception) { AnswerResult(false, null) }
                            // the copy this phone sends for an agent's ask, with no fingerprint, while it is on
                            val kept = r.ok && PasswordVault.saveCrash(ctx, name, p)
                            mainHandler.post {
                                busy = false
                                when {
                                    r.ok -> {
                                        crashCustom?.let { CustomStore.put(ctx, name, Lengths.Kind.CRASH, it); remembered = CustomStore.get(ctx, name) }
                                        val m = WithoutAsking.minutesOf(choice)
                                        val msg = WithoutAsking.turnedOn(choice, m?.let { nowSec() + it * 60.0 }) { fmtClock(ctx, it) } +
                                            if (kept) "" else " This phone could not keep a copy of the password, so an agent's ask needs your tap."
                                        close(); undo.start(msg, r.undo)
                                    }
                                    fromSaved && r.error == "wrong_password" -> {
                                        store.dropUsed(); saved = store.kind(); typing = saved != SavedKind.NONE
                                        err = SavedPassword.refused(friendly)
                                    }
                                    r.error == null -> err = Lengths.brokerError(friendly, null)
                                    else -> err = Approver.errorText(r.error, r.triesLeft).takeIf { r.error in setOf("wrong_password", "locked") }
                                        ?: WithoutAsking.errorText(r.error)
                                }
                                Infos.refresh(ctx, name); Live.bump()
                            }
                        }.start()
                    },
                    onFail = { why -> if (why != null) err = why })
            },
        )
    }

    customKind?.let { kind ->
        CustomLengthSheet(
            kind = kind, now = nowSec(), is24h = is24h, clock = { fmtClock(ctx, it) },
            error = customError, busy = customBusy, start = remembered[kind],
            onDismiss = { customKind = null },
            onSet = { c ->
                customError = null
                if (kind == Lengths.Kind.CRASH) {
                    val choice = WithoutAsking.Choice.For((c as Lengths.Custom.For).minutes)
                    when (val step = info?.crashBypass?.let { WithoutAsking.step(it, choice) }) {
                        null, WithoutAsking.Step.Nothing, WithoutAsking.Step.TurnOff -> customKind = null
                        is WithoutAsking.Step.Shorten -> {
                            customBusy = true
                            val api = SudoApi(device.client())
                            Thread {
                                val r = try { api.crashBypassOn(step.minutes, null) } catch (e: Exception) { AnswerResult(false, null) }
                                mainHandler.post {
                                    customBusy = false
                                    if (r.ok) {
                                        CustomStore.put(ctx, name, kind, c); remembered = CustomStore.get(ctx, name); customKind = null
                                        undo.start("Shortened: ends ${Lengths.label(step.minutes)} after it was turned on.", r.undo)
                                    } else customError = Lengths.brokerError(friendly, r.error)
                                    Infos.refresh(ctx, name); Live.bump()
                                }
                            }.start()
                        }
                        is WithoutAsking.Step.Confirm -> { customKind = null; crashDialog = step.choice; crashCustom = c }
                    }
                } else if (kind == Lengths.Kind.NOASK) {
                    val choice = SudoSettings.toNoAsk(c)
                    when (val step = info?.let { SudoSettings.noAskStep(it, choice) }) {
                        null, SudoSettings.NoAskStep.Nothing, SudoSettings.NoAskStep.TurnOff -> customKind = null
                        is SudoSettings.NoAskStep.Shorten -> {
                            customBusy = true
                            val api = SudoApi(device.client())
                            Thread {
                                val r = try { setLength(api, step.hours) } catch (e: Exception) { AnswerResult(false, null) }
                                mainHandler.post {
                                    customBusy = false
                                    if (r.ok) {
                                        CustomStore.put(ctx, name, kind, c); remembered = CustomStore.get(ctx, name); customKind = null
                                        undo.say("Shortened: ends ${BypassLimit.label(step.hours)} after it was turned on.")
                                    } else customError = Lengths.brokerError(friendly, r.error)
                                    Infos.refresh(ctx, name); Live.bump()
                                }
                            }.start()
                        }
                        // more time, or turning it on: the warning, the countdown and the password first
                        is SudoSettings.NoAskStep.Confirm -> { pendingCustom = c; customKind = null; bypassDialog = step.choice }
                    }
                } else {
                    val m = (c as Lengths.Custom.For).minutes
                    customBusy = true
                    val api = SudoApi(device.client())
                    Thread {
                        val r = try { if (kind == Lengths.Kind.TRUST) api.setChatGrantMinutes(m) else api.setWindow(m) }
                            catch (e: Exception) { AnswerResult(false, null) }
                        mainHandler.post {
                            customBusy = false
                            if (r.ok) {
                                CustomStore.put(ctx, name, kind, c); remembered = CustomStore.get(ctx, name); customKind = null
                                grantsReload++
                                undo.say(if (kind == Lengths.Kind.TRUST) "A chat you approve is trusted for ${Lengths.label(m)}."
                                    else "Remember my password for: ${Lengths.label(m)}")
                            } else customError = Lengths.brokerError(friendly, r.error)
                            Infos.refresh(ctx, name); Live.bump()
                        }
                    }.start()
                }
            },
        )
    }

    pwMode?.let { mode ->
        PasswordDialog(
            title = if (mode == PwMode.SET) "Password for $friendly" else "$friendly needs the password",
            message = if (mode == PwMode.SET) "Checked with $friendly before it's saved on this phone."
                else "The broker restarted and forgot it, so bypass can't run sudo. It's checked, handed back and saved.",
            busy = pwBusy, error = pwError, confirmLabel = "Save",
            onSubmit = { _, pw, remember, _ ->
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
                            undo.say(why ?: if (remember || bypassOn) "Password saved on this phone." else "Password is correct (not saved).")
                            Infos.refresh(ctx, name); Live.bump()
                        }
                    }
                }.start()
            },
            onDismiss = { if (!pwBusy) pwMode = null },
        )
    }

    if (confirmRemove) AlertDialog(
        onDismissRequest = { confirmRemove = false },
        title = { Text("Remove $friendly?") },
        text = { DialogText("The phone forgets this computer, its token and any saved password. Pair again to add it back.") },
        confirmButton = {
            TextButton(shapes = ButtonDefaults.shapes(), onClick = {
                DeviceStore.remove(ctx, name); PasswordVault.forget(ctx, name); PendingStore.remove(name); Infos.map.remove(name)
                WatchService.start(ctx)
                Toast.makeText(ctx, "Removed", Toast.LENGTH_SHORT).show()
                confirmRemove = false; nav.pop()
            }) { Text("Remove") }
        },
        dismissButton = { TextButton(onClick = { confirmRemove = false }, shapes = ButtonDefaults.shapes()) { Text("Cancel") } },
    )
}

/** What the computer screen shows besides the three settings. */
data class ComputerState(
    val friendly: String,
    val online: Boolean?,
    val error: String? = null,
    val info: SudoInfo? = null,
    val grants: Grants? = null,
    /** The answer to the last thing done here. */
    val message: String? = null,
    val passwordSaved: Boolean = false,
    val passwordRejected: Boolean = false,
    val needsBypassCopy: Boolean = false,
    val grantsFailed: Boolean = false,
)

/** The computer screen as cards (0.7.0). No state of its own: the UI tests and phone-size renders use it as it is. */
@Composable
fun ComputerContent(
    state: ComputerState,
    now: Double,
    clock: (Double) -> String,
    modifier: Modifier = Modifier,
    actions: SudoSettingsActions = SudoSettingsActions(),
    forgetSaved: () -> Unit = {},
    setPassword: () -> Unit = {},
    /** 0.7.4: a password saved by 0.3.0 while bypass is on: send it once after a fingerprint (no typing). */
    fixBypassCopy: () -> Unit = {},
    history: () -> Unit = {},
    /** Broker 0.1.4: the "Log back in after a crash" card (it hides itself for an older broker). */
    crashLogin: (@Composable () -> Unit)? = null,
    remove: () -> Unit = {},
    is24h: Boolean = true,
) {
    val colors = MaterialTheme.colorScheme
    val info = state.info
    CardColumn(modifier) {
        SectionCard {
            IconRow(icon = {
                StatusDot(when (state.online) { true -> StatusColors.online; false -> StatusColors.offline; null -> StatusColors.unknown }, 12)
            }) {
                Text(HomeText.connection(state.online), style = MaterialTheme.typography.titleMedium)
                val detail = when (state.online) {
                    true -> info?.version?.takeIf { it.isNotEmpty() }?.let { "Sudo broker $it" }
                    false -> "No answer from ${state.friendly}"
                    null -> null
                }
                if (detail != null) Text(detail, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant,
                    maxLines = 3, overflow = TextOverflow.Ellipsis)
                // the raw exception is behind Details (design review 4A)
                if (state.online == false && state.error != null) {
                    var open by remember { mutableStateOf(false) }
                    TextButton(onClick = { open = !open }, shapes = ButtonDefaults.shapes()) { Text(if (open) "Hide details" else "Details") }
                    if (open) Text(state.error, style = MaterialTheme.typography.bodyMedium, fontFamily = dev.harshp.mcpgw.ui.Mono,
                        color = colors.onSurfaceVariant)
                }
            }
        }
        state.message?.let {
            Text(it, style = MaterialTheme.typography.bodyLarge, color = colors.primary,
                modifier = Modifier.padding(horizontal = 4.dp))
        }

        // ---- the three sudo settings
        SudoSettingsSection(info = info, grants = state.grants, now = now, clock = clock, actions = actions,
            grantsFailed = state.grantsFailed, friendly = state.friendly, is24h = is24h)

        // ---- the password on this phone
        SectionCard {
            IconRow(icon = { Icon(Icons.Filled.Lock, null, tint = colors.primary) }) {
                Text("Password on this phone", style = MaterialTheme.typography.titleMedium)
                Text(
                    when {
                        state.passwordRejected -> "${state.friendly} rejected the saved password. Change it."
                        state.needsBypassCopy -> "Saved. Tap Fix once (your fingerprint), so a broker restart is fixed without asking you."
                        state.passwordSaved -> "Saved, encrypted"
                        else -> "Not saved on this phone. Tap Set to save it."
                    },
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (state.passwordRejected) colors.error else colors.onSurfaceVariant,
                )
                FlowRow {
                    if (state.needsBypassCopy) TextButton(enabled = info != null, onClick = fixBypassCopy,
                        shapes = ButtonDefaults.shapes(), modifier = Modifier.testTag("btn:fix")) { Text("Fix") }
                    TextButton(enabled = info != null, onClick = setPassword, shapes = ButtonDefaults.shapes()) {
                        Text(if (state.passwordSaved) "Change" else "Set")
                    }
                    if (state.passwordSaved) TextButton(onClick = forgetSaved, shapes = ButtonDefaults.shapes()) { Text("Forget") }
                }
            }
        }

        crashLogin?.invoke()

        SectionCard(onClick = history) {
            IconRow(
                icon = { Icon(Icons.Filled.DateRange, null, tint = colors.primary) },
                trailing = { Icon(Icons.AutoMirrored.Filled.KeyboardArrowRight, null, tint = colors.onSurfaceVariant) },
            ) {
                Text("History", style = MaterialTheme.typography.titleMedium)
                Text("Recent sudo uses here", style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            }
        }
        TextButton(onClick = remove, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) {
            Text("Remove this computer", color = colors.error)
        }
    }
}

private enum class Phase { ARMING, COUNTDOWN, PASSWORD, SENDING }

/**
 * v0.3.1 bypass pop-up (0.7.0: for the chosen "Don't ask me for" time). Arm -> 25 s countdown (server's confirm_after) that must be watched in one
 * go: leaving the screen (pause / stop / screen off) or dismissing the dialog cancels it. Then the
 * sudo password (prefilled from this phone with fingerprint if saved) -> confirm -> bypass on, and
 * the password is kept in the no-prompt bypass copy so a broker restart can be healed silently.
 * [choice] is Hours or No limit; with [setLength] (a broker with the time limit) it is stored as `bypass_hours`
 * right before the confirm. A period already running is only ever made longer this way, by the new one.
 * [onClose] gets a status line (or null) and whether bypass is on now.
 * 0.7.2 (Q1): a question, not an alarm: amber (caution) icon, countdown and button, the paragraph in onSurfaceVariant;
 * the gate itself (full warning, 25 s countdown that leaving cancels, the password) is unchanged. [custom]: broker
 * 0.1.5 (lengths in minutes; [choice] may be "until a time", sent as bypass_end).
 */
@Composable
private fun BypassDialog(
    act: ComponentActivity, name: String, friendly: String, api: SudoApi, choice: SudoSettings.NoAsk, setLength: Boolean,
    running: Boolean, runningHours: Double?, custom: Boolean = false, onClose: (String?, Boolean) -> Unit,
) {
    val hours = (choice as? SudoSettings.NoAsk.Hours)?.hours     // null = no time limit (or until a time)
    val untilMinute = (choice as? SudoSettings.NoAsk.Until)?.minuteOfDay
    val is24h = android.text.format.DateFormat.is24HourFormat(act)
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

    /** Close the dialog and wipe the typed password. */
    fun close(msg: String?, on: Boolean = false) { pw = ""; prefilled = null; onClose(msg, on) }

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

    /** Send the password to turn bypass on. */
    fun confirm() {
        val p = pw
        if (p.isEmpty()) { error = "Type the password first."; return }
        phase = Phase.SENDING; error = null
        Thread {
            val r = try {
                if (untilMinute != null) {
                    // "until a time": the end is worked out now, after the countdown; the length setting is not changed
                    val end = Lengths.untilEnd(nowSec(), untilMinute)
                    val bad = Lengths.checkUntil(nowSec(), end)
                    if (bad != null) AnswerResult(false, bad) else api.confirm(p, end)
                } else {
                    val set = if (!setLength) AnswerResult(true, null)
                        else if (custom) api.setBypassMinutes(hours?.let { Math.round(it * 60).toInt() }) else api.setBypassHours(hours)
                    val res = if (set.ok) api.confirm(p) else set
                    // Not turned on: an older broker would keep showing the new length beside the old time left.
                    if (!res.ok && set.ok && setLength && runningHours != null) api.setBypassHours(runningHours)
                    res
                }
            } catch (e: Exception) { AnswerResult(false, e.message ?: "network error") }
            mainHandler.post {
                if (r.ok) {
                    pw = ""
                    val matches = prefilled != null && prefilled == p
                    prefilled = null
                    Approver.saveForBypass(act, name, p, rememberIt && canRemember, lockedMatches = matches) { why ->
                        close(if (why == null) "$friendly is not asking." else "$friendly is not asking. $why", on = true)
                    }
                } else {
                    error = Approver.errorText(r.error, r.triesLeft)
                    phase = if (r.error == "not_armed_or_too_early") Phase.COUNTDOWN.also { armTry++ } else Phase.PASSWORD
                }
            }
        }.start()
    }

    val amber = caution
    val length = when {
        untilMinute != null -> "until " + Lengths.clockOf(untilMinute, is24h)
        hours != null -> "for " + BypassLimit.label(hours)
        else -> "with no limit"
    }
    AlertDialog(
        onDismissRequest = { if (phase != Phase.SENDING) close(if (phase == Phase.PASSWORD) null else "Bypass not turned on.") },
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn, dismissOnClickOutside = false),
        icon = { Icon(Icons.Filled.Warning, null, tint = amber.caution) },
        title = { Text("Stop asking on $friendly $length?") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(
                    "Every admin command from every chat on $friendly will run with no prompt at all " +
                        (if (hours != null || untilMinute != null) "$length, then it turns itself off (or earlier, when you pick Off). "
                            else "until you pick Off. ") +
                        "Anything (or anyone) with a shell there gets root. You only get a quiet notification afterwards." +
                        (if (running) "\n\nBypass is on now: this replaces the time that is left." else "") +
                        (if (hours == null && untilMinute == null) "\n\nNo limit: " + BypassLimit.noLimitWarning(friendly) else ""),
                    color = MaterialTheme.colorScheme.onSurfaceVariant, style = MaterialTheme.typography.bodyMedium,
                )
                when (phase) {
                    Phase.ARMING -> Text(error ?: "Starting...", style = MaterialTheme.typography.bodyLarge)
                    Phase.COUNTDOWN -> {
                        val left = kotlin.math.ceil(confirmAfter - now).toInt().coerceAtLeast(0)
                        val total = 25.0
                        Text("Read the warning. Wait $left s", style = MaterialTheme.typography.titleMedium)
                        LinearWavyProgressIndicator(
                            progress = { (1 - (confirmAfter - now) / total).toFloat().coerceIn(0f, 1f) },
                            color = amber.caution, modifier = Modifier.fillMaxWidth(),
                        )
                        Text("Leaving this screen cancels it.", style = MaterialTheme.typography.bodyLarge,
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
                if (phase == Phase.COUNTDOWN && error != null) Text(error!!, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyMedium)
            }
        },
        confirmButton = {
            val left = armExpires - now
            when {
                phase == Phase.PASSWORD && left <= 0 -> TextButton(onClick = { armTry++ }, shapes = ButtonDefaults.shapes()) { Text("Start again") }
                else -> TextButton(
                    onClick = { confirm() },
                    shapes = ButtonDefaults.shapes(),
                    enabled = phase == Phase.PASSWORD && pw.isNotEmpty(),
                    colors = ButtonDefaults.textButtonColors(contentColor = amber.caution),
                ) { Text(if (phase == Phase.SENDING) "Checking..." else "Stop asking") }
            }
        },
        dismissButton = {
            TextButton(enabled = phase != Phase.SENDING, shapes = ButtonDefaults.shapes(), onClick = { close(null) }) { Text("Cancel") }
        },
    )
}
