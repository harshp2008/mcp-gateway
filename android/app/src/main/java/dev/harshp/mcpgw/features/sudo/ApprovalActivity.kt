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
        setContent {
            GatewayTheme {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                    ApprovalScreen(device, id, cmd, cwd, requestedAt, expiresAt, needsPw, answerNow && !reboot, reboot, chat, grantHours)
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
        chat: String?, grantHours: Int,
    ) {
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
        LaunchedEffect(Unit) { if (answerNow && (!needsPw || hasSaved)) approve() }

        Column(
            Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).readingWidth().padding(20.dp),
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
                    Text(cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyLarge)
                    if (cwd.isNotEmpty()) {
                        Spacer(Modifier.height(8.dp))
                        Text("in $cwd", fontFamily = Mono, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                }
            }
            if (chat != null) {
                Column {
                    Text("Asked by", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Text(chat, fontFamily = Mono, style = MaterialTheme.typography.titleMedium)
                    if (grantHours > 0) Text(
                        "Approving also lets this chat run sudo on ${Discovery.friendly(device)} for $grantHours h without asking. " +
                            "Other chats still ask.",
                        style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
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
                    style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                hasSaved -> Text(
                    "Your saved password is unlocked with fingerprint or screen lock and sent to $device.",
                    style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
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
            Spacer(Modifier.height(4.dp))
            Button(
                onClick = { approve() }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight),
            ) {
                Icon(if (needsPw && hasSaved) Icons.Filled.Lock else Icons.Filled.Check, null, Modifier.size(22.dp))
                Spacer(Modifier.width(10.dp))
                Text(if (busy) "Working..." else if (needsPw && hasSaved) "Approve with fingerprint" else "Approve",
                    style = MaterialTheme.typography.titleMedium)
            }
            if (grantHours > 0) {
                TextButton(onClick = { approve(grant = false) }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                    modifier = Modifier.fillMaxWidth()) {
                    Text("Approve once (only this command)")
                }
            }
            OutlinedButton(
                onClick = { deny() }, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = MaterialTheme.colorScheme.error),
            ) {
                Icon(Icons.Filled.Close, null); Spacer(Modifier.width(8.dp)); Text("Deny")
            }
            if (needsPw && hasSaved) {
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.Center, verticalAlignment = Alignment.CenterVertically) {
                    TextButton(onClick = { hasSaved = false }, shapes = ButtonDefaults.shapes()) { Text("Type the password instead") }
                }
            }
            if (gone || expired) {
                TextButton(onClick = { finish() }, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) { Text("Close") }
            }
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

        fun intent(ctx: Context, device: String, r: PendingRequest, answerNow: Boolean = false): Intent =
            Intent(ctx, ApprovalActivity::class.java)
                // unique per request (and per button: PendingIntents ignore extras)
                .setAction((if (answerNow) "dev.harshp.mcpgw.APPROVE_NOW:" else "dev.harshp.mcpgw.APPROVE:") + "$device:${r.id}")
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
