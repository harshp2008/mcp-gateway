package dev.harshp.mcpgw.features.sudo

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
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
import dev.harshp.mcpgw.ui.readingWidth
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.foundation.layout.heightIn
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.RememberRow
import dev.harshp.mcpgw.ui.UndoSnackbars
import androidx.compose.foundation.layout.Box
import androidx.compose.material3.FilledTonalButton
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.testTag
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import dev.harshp.mcpgw.ui.nowSec
import kotlinx.coroutines.delay

/**
 * One sudo request: computer, exact command, cwd, countdown; Approve / Deny.
 * - needs_password false (the computer still holds the password): one-tap Approve.
 * - needs_password true + saved password: Approve unlocks it with fingerprint / screen lock.
 * - needs_password true, nothing saved: password field + "Remember for this computer".
 * FLAG_SECURE: no screenshots or recents thumbnail. The typed password lives only in Compose
 * state (not saved instance state) and is cleared when sent and when the screen stops.
 */
class ApprovalActivity : ComponentActivity() {

    private val typed = mutableStateOf("")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        enableEdgeToEdge()
        val device = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        val id = intent.getStringExtra(EXTRA_ID) ?: return finish()
        val cmd = intent.getStringExtra(EXTRA_CMD) ?: ""
        val cwd = intent.getStringExtra(EXTRA_CWD) ?: ""
        val requestedAt = intent.getDoubleExtra(EXTRA_REQUESTED, 0.0)
        val expiresAt = intent.getDoubleExtra(EXTRA_EXPIRES, 0.0)
        val needsPw = intent.getBooleanExtra(EXTRA_NEEDS_PW, false)
        val answerNow = intent.getBooleanExtra(EXTRA_NOW, false)
        val reboot = intent.getBooleanExtra(EXTRA_REBOOT, false) || cmd.startsWith(PendingRequest.REBOOT_CMD)
        // v0.4 per-chat approval (absent from older brokers: then nothing about chats is shown).
        val chat = intent.getStringExtra(EXTRA_CHAT)
        val grantHours = if (reboot) 0 else intent.getIntExtra(EXTRA_GRANT_HOURS, 0)
        val trustMinutes = if (reboot) 0 else intent.getIntExtra(EXTRA_TRUST_MIN, grantHours * 60)
        // the notification's "Only this" answers at once with grant false; "Approve + trust" with the default
        val nowGrant: Boolean? = if (intent.getIntExtra(EXTRA_GRANT, -1) == 0) false else null
        // SECURITY (Q2): a notification can only answer at once for a command it showed whole; a cut-off one is
        // never answered from here without the full request on screen (the notification has no such action either)
        val oneTap = ApproveRule.oneTap(cmd, measuredOverflow = null)
        setContent {
            GatewayTheme {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                    ApprovalScreen(device, id, cmd, cwd, requestedAt, expiresAt, needsPw, answerNow && !reboot && oneTap, reboot, chat,
                        trustMinutes, nowGrant)
                }
            }
        }
    }

    override fun onStop() {
        super.onStop()
        typed.value = ""
    }

    override fun onDestroy() {
        typed.value = ""
        super.onDestroy()
    }

    @Composable
    private fun ApprovalScreen(
        device: String, id: String, cmd: String, cwd: String,
        requestedAt: Double, expiresAt: Double, needsPw: Boolean, answerNow: Boolean, reboot: Boolean,
        chat: String?, trustMinutes: Int, nowGrant: Boolean?,
    ) {
        val snack = remember { SnackbarHostState() }
        val scope = rememberCoroutineScope()
        val undo = remember {
            UndoSnackbars(snack, scope, call = { token, step, redo ->
                val d = dev.harshp.mcpgw.core.DeviceStore.get(this, device) ?: error("no computer")
                withContext(Dispatchers.IO) { SudoApi(d.client()).undo(token, step, redo) }
            })
        }
        // after "Approve + trust": the screen stays with the Undo snackbar for the trust (the command is in the past)
        var approvedWithUndo by remember { mutableStateOf(false) }
        var seenEnd by remember { mutableStateOf(false) }
        var barTop by remember { androidx.compose.runtime.mutableFloatStateOf(Float.MAX_VALUE) }
        var now by remember { mutableDoubleStateOf(nowSec()) }
        var busy by remember { mutableStateOf(false) }
        var status by remember { mutableStateOf<String?>(null) }
        var gone by remember { mutableStateOf(false) }
        var hasSaved by remember { mutableStateOf(needsPw && PasswordVault.has(this, device)) }
        val canRemember = remember { PasswordVault.canRemember(this) }
        var rememberIt by remember { mutableStateOf(canRemember) }
        LaunchedEffect(Unit) { while (true) { now = nowSec(); delay(500) } }
        val left = if (expiresAt > 0) (expiresAt - now) else Double.MAX_VALUE
        val expired = expiresAt > 0 && left <= 0
        val total = if (expiresAt > 0 && requestedAt > 0) (expiresAt - requestedAt).coerceAtLeast(1.0) else 0.0
        val enabled = !busy && !expired && !gone

        fun finishWith(approved: Boolean) {
            Toast.makeText(this, if (approved) "Approved" else "Denied", Toast.LENGTH_SHORT).show()
            finish()
        }

        fun handle(approve: Boolean, r: AnswerResult, usedSaved: Boolean) {
            busy = false
            if (r.ok && approve && r.undo != null) {
                approvedWithUndo = true; gone = true
                undo.start("Approved. ${r.chatGrant?.chat ?: chat ?: "The chat"} is trusted.", r.undo)
                return
            }
            if (r.ok) return finishWith(approve)
            if (r.error == "expired" || r.error == "not_found") gone = true
            if (usedSaved && r.error == "wrong_password") hasSaved = false
            status = if (usedSaved && r.error == "wrong_password")
                "The saved password didn't work (changed on the computer?). Type it again." else Approver.errorText(r.error)
        }

        /** [grant] false = "Approve once": this chat gets no grant (v0.4). null = the broker's default. */
        fun approve(grant: Boolean? = null) {
            if (!enabled) return
            status = null
            when {
                !needsPw -> { busy = true; Approver.send(this, device, id, true, null, grant) { handle(true, it, false) } }
                hasSaved -> {
                    busy = true
                    Approver.approveWithSaved(this, device, id, onStatus = { status = it }, grant = grant) { handle(true, it, true) }
                }
                else -> {
                    val pw = typed.value
                    if (pw.isEmpty()) { status = "Type the password first."; return }
                    typed.value = "" // cleared from the UI before the network call starts
                    busy = true
                    val keep = rememberIt && canRemember
                    Approver.send(this, device, id, true, pw, grant) { r ->
                        if (r.ok && keep) {
                            status = "Approved. Confirm to save the password..."
                            PasswordVault.save(this, device, pw) { saved, why ->
                                if (!saved && why != null && why != "Cancelled") Toast.makeText(this, "Not saved: $why", Toast.LENGTH_LONG).show()
                                finishWith(true)
                            }
                        } else handle(true, r, false)
                    }
                }
            }
        }

        fun deny() {
            if (!enabled) return
            busy = true; status = null
            typed.value = ""
            Approver.send(this, device, id, false, null) { handle(false, it, false) }
        }

        // Notification "Approve": answer at once when no typing is needed (never for a reboot).
        LaunchedEffect(Unit) { if (answerNow && (!needsPw || hasSaved)) approve(nowGrant) }

        Box(Modifier.fillMaxSize().safeDrawingPadding().imePadding()) {
        Column(Modifier.fillMaxSize()) {
        // the full request scrolls; the buttons below it never do (design review 2A)
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).readingWidth().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(if (reboot) "Reboot request" else "sudo request", style = MaterialTheme.typography.labelLarge,
                color = if (reboot) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.primary)
            Text(Discovery.friendly(device), style = MaterialTheme.typography.headlineMedium)
            if (reboot) Text(
                "Approving restarts ${Discovery.friendly(device)} and logs it in once without the password. " +
                    "Anything unsaved there is lost.",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.error,
            )
            Card(
                colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHighest),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(16.dp)) {
                    Text("Command", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    // the whole command: no line limit, long lines wrap, selectable to copy
                    SelectionContainer {
                        Text(cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.testTag("full-cmd"))
                    }
                    // the end of the command: once it has been above the button bar, it has been on screen
                    Spacer(Modifier.height(1.dp).fillMaxWidth().onGloballyPositioned {
                        if (it.boundsInWindow().bottom <= barTop) seenEnd = true
                    })
                    if (cwd.isNotEmpty()) {
                        Spacer(Modifier.height(8.dp))
                        Text("in $cwd", fontFamily = Mono, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            if (chat != null) {
                Column {
                    Text("Asked by", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(chat, fontFamily = Mono, style = MaterialTheme.typography.bodyMedium)
                    if (trustMinutes > 0) Text(
                        "\"${ApproveRule.approveLabel(trustMinutes)}\" also lets this chat run sudo on ${Discovery.friendly(device)} " +
                            "for ${Lengths.label(trustMinutes)} without asking. \"Only this\" approves this command alone.",
                        style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                }
            }
            if (expiresAt > 0) {
                Column {
                    Text(
                        if (expired) "Expired" else "Expires in ${left.toInt()} s",
                        style = MaterialTheme.typography.bodyLarge,
                        color = if (expired || left < 15) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    if (total > 0) {
                        Spacer(Modifier.height(8.dp))
                        LinearWavyProgressIndicator(
                            progress = { (left / total).toFloat().coerceIn(0f, 1f) },
                            modifier = Modifier.fillMaxWidth(),
                        )
                    }
                }
            }
            when {
                !needsPw -> Text(
                    "This computer still has your password: just approve.",
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                hasSaved -> Text(
                    SavedPassword.approveLine(VaultStore(this@ApprovalActivity, device).kind(), Discovery.friendly(device)),
                    style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                else -> {
                    OutlinedTextField(
                        value = typed.value, onValueChange = { typed.value = it }, singleLine = true,
                        label = { Text("Password for ${Discovery.friendly(device)}") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                        enabled = enabled,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    RememberRow(rememberIt, canRemember) { rememberIt = it }
                }
            }
            status?.let {
                Text(it, color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.bodyLarge)
            }
            if (gone || expired) {
                TextButton(onClick = { finish() }, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) { Text("Close") }
            }
        }
        // ---- the bottom bar: never scrolls
        if (!approvedWithUndo) Column(
            Modifier.readingWidth().padding(horizontal = 16.dp, vertical = 12.dp)
                .onGloballyPositioned { barTop = it.boundsInWindow().top },
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (!seenEnd) Text("Scroll to read all", style = MaterialTheme.typography.bodyMedium,
                color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.testTag("scroll-hint"))
            val tall = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { approve() }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                    modifier = tall.weight(1f).testTag("btn:approve"),
                ) {
                    if (needsPw && hasSaved) { Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp)) }
                    Text(if (busy) "Working..." else ApproveRule.approveLabel(trustMinutes),
                        textAlign = androidx.compose.ui.text.style.TextAlign.Center)
                }
                if (trustMinutes > 0) FilledTonalButton(
                    onClick = { approve(grant = false) }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                    modifier = tall.weight(1f).testTag("btn:only"),
                ) { Text(ApproveRule.ONLY_THIS) }
            }
            OutlinedButton(
                onClick = { deny() }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = tall.fillMaxWidth().testTag("btn:deny"),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            ) { Text("Deny") }
            if (needsPw && hasSaved) {
                TextButton(onClick = { hasSaved = false }, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) {
                    Text("Type the password instead")
                }
            }
        }
        }
        SnackbarHost(snack, Modifier.align(Alignment.BottomCenter))
        }
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        private const val EXTRA_ID = "id"
        private const val EXTRA_CMD = "cmd"
        private const val EXTRA_CWD = "cwd"
        private const val EXTRA_REQUESTED = "requested_at"
        private const val EXTRA_EXPIRES = "expires_at"
        private const val EXTRA_NEEDS_PW = "needs_password"
        private const val EXTRA_NOW = "answer_now"
        private const val EXTRA_REBOOT = "reboot"
        private const val EXTRA_CHAT = "chat"
        private const val EXTRA_GRANT_HOURS = "grant_hours"
        private const val EXTRA_TRUST_MIN = "trust_minutes"
        private const val EXTRA_GRANT = "grant"

        /** [grant] false = answer now with "Only this" (no trust); null = the broker's default (trust when on). */
        fun intent(ctx: Context, device: String, r: PendingRequest, answerNow: Boolean = false, grant: Boolean? = null): Intent =
            Intent(ctx, ApprovalActivity::class.java)
                // unique per request (and per button: PendingIntents ignore extras)
                .setAction((if (!answerNow) "dev.harshp.mcpgw.APPROVE:" else if (grant == false) "dev.harshp.mcpgw.APPROVE_ONLY:"
                    else "dev.harshp.mcpgw.APPROVE_NOW:") + "$device:${r.id}")
                .putExtra(EXTRA_GRANT, if (grant == false) 0 else -1)
                .putExtra(EXTRA_TRUST_MIN, if (r.grants) r.trustMinutes ?: 0 else 0)
                .putExtra(EXTRA_NOW, answerNow)
                .putExtra(EXTRA_REBOOT, r.isReboot)
                .putExtra(EXTRA_DEVICE, device)
                .putExtra(EXTRA_ID, r.id)
                .putExtra(EXTRA_CMD, r.cmd)
                .putExtra(EXTRA_CWD, r.cwd)
                .putExtra(EXTRA_REQUESTED, r.requestedAt)
                .putExtra(EXTRA_EXPIRES, r.expiresAt)
                .putExtra(EXTRA_NEEDS_PW, r.needsPassword)
                .putExtra(EXTRA_CHAT, r.chat)
                .putExtra(EXTRA_GRANT_HOURS, if (r.grants) r.grantHours ?: 0 else 0)
    }
}
