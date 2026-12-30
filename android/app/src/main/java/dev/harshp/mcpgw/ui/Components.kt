// LoadingIndicator is still marked experimental in material3 1.5.0.
@file:OptIn(androidx.compose.material3.ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.ui

import android.app.Activity
import android.content.Intent
import android.net.Uri
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.provider.Settings
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import kotlinx.coroutines.launch
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Card
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.layout.wrapContentWidth
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.ColumnScope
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
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.AssistChip
import androidx.compose.material3.AssistChipDefaults
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.LoadingIndicator
import androidx.compose.material3.ToggleButton
import androidx.compose.material3.ToggleButtonDefaults
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.Icon
import androidx.activity.compose.LocalActivity
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.core.SetupLogic
import dev.harshp.mcpgw.features.sudo.PasswordStore
import dev.harshp.mcpgw.features.sudo.SavedKind
import dev.harshp.mcpgw.features.sudo.SavedPassword

/** A coloured status dot. */
@Composable
fun StatusDot(color: Color, size: Int = 10) {
    Box(Modifier.size(size.dp).background(color, CircleShape))
}

/** An M3 filled card on the surfaceContainer tone (0.7.1: the default card shape, no outline). */
@Composable
fun SectionCard(
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer)
    if (onClick == null) Card(modifier.fillMaxWidth(), colors = colors, content = content)
    else Card(onClick, modifier.fillMaxWidth(), colors = colors, content = content)
}

/** An icon or dot beside its text, centred on the text's height, with an optional control at the end. */
@Composable
fun IconRow(
    icon: @Composable () -> Unit,
    modifier: Modifier = Modifier,
    trailing: (@Composable () -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    Row(modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 12.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) { icon() }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f), content = content)
        if (trailing != null) { Spacer(Modifier.width(8.dp)); trailing() }
    }
}

/** A screen's content centred and at most 640 dp wide, so a tablet does not stretch its lines and buttons. */
fun Modifier.readingWidth(): Modifier =
    fillMaxWidth().wrapContentWidth(Alignment.CenterHorizontally).widthIn(max = 640.dp).fillMaxWidth()

/** A screen's column of cards: centred and at most 640 dp wide, so a tablet does not stretch them. */
@Composable
fun CardColumn(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxSize().verticalScroll(rememberScrollState()), horizontalAlignment = Alignment.CenterHorizontally) {
        Column(
            Modifier.widthIn(max = 640.dp).fillMaxWidth().padding(start = 16.dp, end = 16.dp, top = 8.dp, bottom = 32.dp),
            // 0.7.2: 8 dp between cards (was 12; audit L1), so more fits on the first screen
            verticalArrangement = Arrangement.spacedBy(8.dp), content = content,
        )
    }
}

/**
 * One choice of a single-choice setting: an M3 Expressive toggle button, which morphs to full round when chosen.
 * [chosenRisk] paints the chosen one in the amber caution role (0.7.2: "Don't ask me for", a chosen risk; deviation
 * D7), never in error red. [shapes]: the connected button group's shape for its place in the row. A screen reader
 * reads it as a radio button.
 */
@Composable
fun ChoiceButton(
    label: String,
    selected: Boolean,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    chosenRisk: Boolean = false,
    /** 0.7.4 (Harsh, 26 Dec 13:49: "a dangerous option with a red color"): the error role, chosen or not. */
    danger: Boolean = false,
    shapes: androidx.compose.material3.ToggleButtonShapes? = null,
    contentPadding: androidx.compose.foundation.layout.PaddingValues =
        ToggleButtonDefaults.contentPaddingFor(androidx.compose.material3.ButtonDefaults.MinHeight),
) {
    val colors = MaterialTheme.colorScheme
    val amber = caution
    ToggleButton(
        checked = selected,
        onCheckedChange = { onClick() },
        enabled = enabled,
        shapes = shapes ?: ToggleButtonDefaults.shapesFor(androidx.compose.material3.ButtonDefaults.MinHeight),
        colors = if (danger) ToggleButtonDefaults.colors(
            containerColor = colors.surfaceContainerHighest, contentColor = colors.error,
            checkedContainerColor = colors.error, checkedContentColor = colors.onError,
        ) else ToggleButtonDefaults.colors(
            containerColor = colors.surfaceContainerHighest, contentColor = colors.onSurfaceVariant,
            checkedContainerColor = if (chosenRisk) amber.caution else colors.primary,
            checkedContentColor = if (chosenRisk) amber.onCaution else colors.onPrimary,
        ),
        contentPadding = contentPadding,
        modifier = modifier.semantics { role = Role.RadioButton },
    ) { Text(label, style = if (selected) MaterialTheme.typography.labelLargeEmphasized else MaterialTheme.typography.labelLarge,
        maxLines = 2, textAlign = androidx.compose.ui.text.style.TextAlign.Center) }
}

/** 0.7.2: a section header outside the cards: titleSmall in primary, lined up with the cards' text (audit L2). */
@Composable
fun SectionTitle(text: String, modifier: Modifier = Modifier) {
    Text(
        text, style = MaterialTheme.typography.titleSmall,
        color = MaterialTheme.colorScheme.primary,
        modifier = modifier.padding(top = 16.dp, bottom = 0.dp, start = 16.dp)
    )
}

/** Where a row sits in a segmented list: the outer corners are 16 dp, the inner ones 4 dp (M3 Expressive lists). */
enum class Segment { ONLY, FIRST, MIDDLE, LAST }

/** The corners of a row in a grouped list. */
fun segmentShape(s: Segment): androidx.compose.foundation.shape.RoundedCornerShape {
    val big = 16.dp; val small = 4.dp
    return when (s) {
        Segment.ONLY -> androidx.compose.foundation.shape.RoundedCornerShape(big)
        Segment.FIRST -> androidx.compose.foundation.shape.RoundedCornerShape(big, big, small, small)
        Segment.MIDDLE -> androidx.compose.foundation.shape.RoundedCornerShape(small)
        Segment.LAST -> androidx.compose.foundation.shape.RoundedCornerShape(small, small, big, big)
    }
}

/**
 * 0.7.2: one segmented row inside a card (the caution row of a computer that is not asking, the offline row): an
 * icon, a headline (titleMedium) and a supporting line (bodyMedium) on [container], an optional action at the end.
 * A tap on the row itself does [onClick] (announced as [onClickLabel]).
 */
@Composable
fun SegmentedRow(
    icon: @Composable () -> Unit,
    headline: String,
    supporting: String?,
    container: Color,
    content: Color,
    segment: Segment,
    modifier: Modifier = Modifier,
    onClick: (() -> Unit)? = null,
    onClickLabel: String? = null,
    trailing: (@Composable () -> Unit)? = null,
) {
    val m = modifier.fillMaxWidth().padding(horizontal = 8.dp)
        .background(container, segmentShape(segment))
        .let { if (onClick != null) it.clickable(role = Role.Button, onClickLabel = onClickLabel, onClick = onClick) else it }
    // At a large font size the action goes under the text, so the headline keeps the width (Q9: 200 %).
    val below = androidx.compose.ui.platform.LocalDensity.current.fontScale >= 1.5f
    IconRow(icon = icon, modifier = m, trailing = if (below) null else trailing) {
        Text(headline, style = MaterialTheme.typography.titleMedium, color = content)
        if (supporting != null) Text(supporting, style = MaterialTheme.typography.bodyMedium, color = content)
        if (below && trailing != null) trailing()
    }
}

/** The dot colour for the built-in Tailscale. */
@Composable
fun tailnetColor(): Color = when (EmbeddedTailnet.phase) {
    EmbeddedTailnet.Phase.CONNECTED -> StatusColors.online
    EmbeddedTailnet.Phase.OFF, EmbeddedTailnet.Phase.STARTING -> StatusColors.unknown
    else -> StatusColors.offline
}

/** The Tailscale status chip on Home; tap for sign in / out / off. */
@Composable
fun TailnetChip() {
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    var open by remember { mutableStateOf(false) }
    val label = when (EmbeddedTailnet.phase) {
        EmbeddedTailnet.Phase.CONNECTED -> "Tailscale connected"
        EmbeddedTailnet.Phase.NEEDS_SIGN_IN -> "Tailscale: sign in"
        EmbeddedTailnet.Phase.NEEDS_APPROVAL -> "Tailscale: needs approval"
        EmbeddedTailnet.Phase.OFF -> "Built-in Tailscale off"
        EmbeddedTailnet.Phase.STARTING -> "Tailscale starting"
        EmbeddedTailnet.Phase.FAILED -> "Tailscale failed"
        EmbeddedTailnet.Phase.UNAVAILABLE -> "Built-in Tailscale n/a"
    }
    AssistChip(
        onClick = { open = true },
        label = { Text(label) },
        leadingIcon = { StatusDot(tailnetColor(), 9) },
        colors = AssistChipDefaults.assistChipColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHigh),
        border = null,
    )
    if (open) TailnetDialog { open = false }
}

/** Open Tailscale's sign-in page. */
fun startTailnetSignIn(act: Activity) {
    val gate = EmbeddedTailnet.signIn(
        // 0.5.2: a Custom Tab when the browser offers one, and the app comes back by itself when
        // the node is signed in (SignInReturn); Tailscale's page has no way back to the app.
        onUrl = { url -> SignInReturn.open(act, url) },
        onFail = { why -> act.runOnUiThread { Toast.makeText(act, "Sign-in: $why", Toast.LENGTH_LONG).show() } },
    )
    if (gate == SetupLogic.SignInGate.GO) Toast.makeText(act, "Getting the Tailscale sign-in page...", Toast.LENGTH_SHORT).show()
    Live.bump()
}

/**
 * 0.5.1: the Sign in button with its states: a spinner while the page is being fetched (taps are
 * ignored then), and, when the phone has no internet, a line saying so with a button to the
 * system's Internet panel. Used by onboarding and the Tailscale dialog.
 */
@Composable
fun TailnetSignInButton(act: Activity, compact: Boolean = false) {
    liveTick()
    val online = rememberOnline()
    if (EmbeddedTailnet.signingIn) {
        Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(vertical = 8.dp)) {
            LoadingIndicator(Modifier.size(32.dp))
            Spacer(Modifier.width(8.dp))
            Text("Getting the sign-in page...", style = MaterialTheme.typography.bodyLarge)
        }
    } else if (compact) {
        TextButton(onClick = { startTailnetSignIn(act) }, shapes = ButtonDefaults.shapes()) { Text("Sign in (opens the browser)") }
    } else {
        Button(onClick = { startTailnetSignIn(act) }, shapes = ButtonDefaults.shapes()) { Text("Sign in (opens the browser)") }
    }
    if (!online) {
        Spacer(Modifier.height(8.dp))
        Text("No internet connection: turn on Wi-Fi or mobile data first.",
            style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.error)
        TextButton(onClick = { openInternetSettings(act) }, shapes = ButtonDefaults.shapes()) { Text("Open Wi-Fi settings") }
    }
}

/** Android's internet panel. */
fun openInternetSettings(act: Activity) {
    try {
        act.startActivity(Intent(Settings.Panel.ACTION_INTERNET_CONNECTIVITY))
    } catch (e: Exception) {
        runCatching { act.startActivity(Intent(Settings.ACTION_WIFI_SETTINGS)) }
    }
}

/** True while the phone has a non-VPN network with internet; redraws when that changes. */
@Composable
fun rememberOnline(): Boolean {
    val ctx = LocalContext.current
    var online by remember { mutableStateOf(EmbeddedTailnet.online()) }
    DisposableEffect(ctx) {
        val cm = ctx.getSystemService(ConnectivityManager::class.java)
        val cb = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(network: Network) { online = EmbeddedTailnet.online() }
            override fun onLost(network: Network) { online = EmbeddedTailnet.online() }
            override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) { online = EmbeddedTailnet.online() }
        }
        val ok = runCatching { cm.registerDefaultNetworkCallback(cb) }.isSuccess
        online = EmbeddedTailnet.online()
        onDispose { if (ok) runCatching { cm.unregisterNetworkCallback(cb) } }
    }
    return online
}

/** The built-in Tailscale's details and controls. */
@Composable
fun TailnetDialog(onClose: () -> Unit) {
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val act = LocalActivity.current as Activity
    val phase = EmbeddedTailnet.phase
    var confirmOut by remember { mutableStateOf(false) }
    if (confirmOut) {
        AlertDialog(
            onDismissRequest = { confirmOut = false },
            title = { Text("Sign out?") },
            text = { DialogText("Removes this phone's built-in node from your tailnet and forgets its keys. You can sign in again later.") },
            confirmButton = { TextButton(onClick = { EmbeddedTailnet.signOut(); confirmOut = false; onClose() }, shapes = ButtonDefaults.shapes()) { Text("Sign out") } },
            dismissButton = { TextButton(onClick = { confirmOut = false }, shapes = ButtonDefaults.shapes()) { Text("Cancel") } },
        )
        return
    }
    AlertDialog(
        onDismissRequest = onClose,
        title = { Text("Tailscale (built in)") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    StatusDot(tailnetColor()); Spacer(Modifier.width(8.dp))
                    Text(EmbeddedTailnet.summary(), style = MaterialTheme.typography.bodyLarge)
                }
                val s = EmbeddedTailnet.status
                if (s != null && s.keyExpiry > 0) Text("Key expires ${fmtTime(s.keyExpiry.toDouble())}", style = MaterialTheme.typography.bodyMedium)
                Spacer(Modifier.height(12.dp))
                Text(
                    "The app runs its own Tailscale node, so sudo requests reach the phone even when the Tailscale app is off. " +
                        "If both are on, the built-in one is tried first.",
                    style = MaterialTheme.typography.bodyLarge,
                )
                Spacer(Modifier.height(8.dp))
                when (phase) {
                    EmbeddedTailnet.Phase.CONNECTED ->
                        TextButton(onClick = { confirmOut = true }, shapes = ButtonDefaults.shapes()) { Text("Sign out and forget this phone") }
                    EmbeddedTailnet.Phase.OFF ->
                        TextButton(onClick = { EmbeddedTailnet.enabled = true }, shapes = ButtonDefaults.shapes()) { Text("Turn on") }
                    EmbeddedTailnet.Phase.UNAVAILABLE -> {}
                    else -> TailnetSignInButton(act, compact = true)
                }
                if (phase != EmbeddedTailnet.Phase.OFF && phase != EmbeddedTailnet.Phase.UNAVAILABLE) {
                    TextButton(onClick = { EmbeddedTailnet.enabled = false }, shapes = ButtonDefaults.shapes()) { Text("Turn off (use only the Tailscale app)") }
                }
            }
        },
        confirmButton = { TextButton(onClick = onClose, shapes = ButtonDefaults.shapes()) { Text("Close") } },
    )
}

/**
 * Password entry in its own secure window (FLAG_SECURE via SecureFlagPolicy.SecureOn): no
 * screenshots. The text lives only in this composable's state (not saved state) and is handed
 * to [onSubmit] once.
 */
@Composable
fun PasswordDialog(
    title: String,
    message: String,
    askHost: Boolean = false,
    busy: Boolean = false,
    error: String? = null,
    confirmLabel: String = "Pair",
    /** 0.7.4: the password saved on this phone for this computer: "Fill with fingerprint" fills the field. */
    fill: PasswordStore? = null,
    fillTitle: String = "Fill the saved password",
    /** [fromSaved]: the field holds the saved password, unchanged (no need to save it again). */
    onSubmit: (host: String, password: String, remember: Boolean, fromSaved: Boolean) -> Unit,
    onDismiss: () -> Unit,
) {
    val ctx = LocalContext.current
    var host by remember { mutableStateOf("") }
    var pw by remember { mutableStateOf("") }
    val canRemember = remember { PasswordVault.canRemember(ctx) }
    var rememberIt by remember { mutableStateOf(canRemember) }
    val saved = remember { fill?.kind() ?: SavedKind.NONE }
    var filled by remember { mutableStateOf<String?>(null) }
    var fillError by remember { mutableStateOf<String?>(null) }
    val fromSaved = filled != null && filled == pw
    AlertDialog(
        onDismissRequest = { if (!busy) { pw = ""; onDismiss() } },
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
        title = { Text(title) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(message, style = MaterialTheme.typography.bodyLarge)
                if (askHost) OutlinedTextField(
                    value = host, onValueChange = { host = it }, singleLine = true,
                    label = { Text("Computer name") },
                    placeholder = { Text("laptop.tail1234.ts.net") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri, autoCorrectEnabled = false, imeAction = ImeAction.Next),
                    modifier = Modifier.fillMaxWidth(),
                )
                OutlinedTextField(
                    value = pw, onValueChange = { pw = it }, singleLine = true,
                    label = { Text("sudo password") },
                    visualTransformation = PasswordVisualTransformation(),
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false, imeAction = ImeAction.Done),
                    isError = error != null || fillError != null,
                    supportingText = (error ?: fillError ?: if (fromSaved) SavedPassword.FILLED else null)?.let { { Text(it) } },
                    enabled = !busy,
                    modifier = Modifier.fillMaxWidth().testTag("dialog-password"),
                )
                if (saved != SavedKind.NONE && !fromSaved) FilledTonalButton(
                    enabled = !busy, shapes = ButtonDefaults.shapes(), modifier = Modifier.testTag("btn:fill"),
                    onClick = {
                        fillError = null
                        fill?.unlock(fillTitle, onPassword = { pw = it; filled = it },
                            onFail = { why -> if (why != SavedPassword.CANCELLED) fillError = why })
                    },
                ) {
                    Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                    Text(if (saved == SavedKind.FINGERPRINT) "Fill with fingerprint" else "Fill the saved password")
                }
                if (!fromSaved) RememberRow(rememberIt, canRemember) { rememberIt = it }
            }
        },
        confirmButton = {
            Button(enabled = !busy && pw.isNotEmpty() && (!askHost || host.isNotBlank()), shapes = ButtonDefaults.shapes(), onClick = {
                val p = pw; val wasSaved = fromSaved; pw = ""; filled = null
                onSubmit(host, p, rememberIt && canRemember, wasSaved)
            }) { Text(if (busy) "Checking..." else confirmLabel) }
        },
        dismissButton = {
            TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = { pw = ""; onDismiss() }) { Text("Cancel") }
        },
    )
}

/** The "remember for this computer" switch. */
@Composable
fun RememberRow(checked: Boolean, enabled: Boolean, onChange: (Boolean) -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.fillMaxWidth()) {
        Column(Modifier.weight(1f)) {
            Text("Remember for this computer", style = MaterialTheme.typography.titleMedium)
            Text(
                if (enabled) "Saved encrypted in the phone's keystore; unlocked by fingerprint or screen lock."
                else "Set a screen lock on the phone to use this.",
                style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }
        Spacer(Modifier.width(8.dp))
        Switch(checked = checked && enabled, enabled = enabled, onCheckedChange = onChange)
    }
}

/** A dialog's paragraph: bodyMedium 14 sp (0.7.2, M3's dialog body), and it scrolls when a large font does not fit. */
@Composable
fun DialogText(text: String) {
    Text(text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.verticalScroll(rememberScrollState()))
}

/**
 * Rule 15 on a screen: the snackbars that walk an action's Undo and Redo steps (one action per snackbar: the next
 * step). [call] does one step on the broker (off the main thread) and returns its answer. A new [start] ends the
 * walk before it (any new action on the screen clears the stack).
 */
class UndoSnackbars(
    val host: androidx.compose.material3.SnackbarHostState,
    private val scope: kotlinx.coroutines.CoroutineScope,
    private val call: suspend (token: String, step: Int, redo: Boolean) -> dev.harshp.mcpgw.features.sudo.UndoReply,
    private val after: () -> Unit = {},
) {
    private var job: kotlinx.coroutines.Job? = null

    /** Show [message]; with [undo] (broker 0.1.5) the snackbar offers Undo, then each next step. */
    fun start(message: String, undo: dev.harshp.mcpgw.features.sudo.UndoInfo?) {
        job?.cancel()
        job = scope.launch { walk(message, undo?.let { dev.harshp.mcpgw.features.sudo.UndoSteps(it) }) }
    }

    /** A plain message (no step to offer). */
    fun say(message: String) = start(message, null)

    private suspend fun walk(first: String, start: dev.harshp.mcpgw.features.sudo.UndoSteps?) {
        var message = first
        var steps = start
        while (true) {
            val action = steps?.action
            val r = host.showSnackbar(message, actionLabel = action, withDismissAction = true,
                duration = androidx.compose.material3.SnackbarDuration.Long)
            if (r != androidx.compose.material3.SnackbarResult.ActionPerformed || steps == null) return
            val (step, redo) = steps.next() ?: return
            val reply = try { call(steps.info.token, step, redo) } catch (e: Exception) {
                dev.harshp.mcpgw.features.sudo.UndoReply(false, "network", null, null, null)
            }
            after()
            if (!reply.ok) { host.showSnackbar(dev.harshp.mcpgw.features.sudo.UndoSteps.refusal(reply), withDismissAction = true,
                duration = androidx.compose.material3.SnackbarDuration.Long); return }
            steps = if (redo) steps.afterRedo() else steps.afterUndo()
            message = reply.text ?: if (redo) "Done again." else "Undone."
        }
    }
}
