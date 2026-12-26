package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.PasswordVault
import dev.harshp.mcpgw.ui.RememberRow
import dev.harshp.mcpgw.ui.IconRow
import dev.harshp.mcpgw.ui.SectionCard

/**
 * The computer page's "Log back in after a crash" card (broker 0.1.4): whether it is on at the laptop, its
 * support level, and "Set up this phone" (a fingerprint-only Keystore key; its public half goes to the laptop
 * with the password: since 0.7.4 the one saved on this phone, filled in after a fingerprint, else typed). Hidden for an older broker. Turning the feature on or off from the phone comes in a
 * later app run; at the laptop: `mcp-gateway-sudo features crash_login on`.
 */
@Composable
fun CrashLoginCard(device: String) {
    val act = LocalActivity.current as Activity
    var st by remember { mutableStateOf<CrashStatus?>(null) }
    var reload by remember { mutableIntStateOf(0) }
    var dialog by remember { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var note by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(reload) {
        Thread({
            val s = try { DeviceStore.get(act, device)?.let { SudoApi(it.client()).crashStatus() } } catch (e: Exception) { null }
            act.runOnUiThread { st = s }
        }, "crash-status").start()
    }
    val s = st ?: return
    val phoneKey = CrashKey.keyId(device)
    val colors = MaterialTheme.colorScheme
    SectionCard {
        IconRow(icon = { Icon(Icons.Filled.Refresh, null, tint = colors.primary) }) {
            Text("Log back in after a crash", style = MaterialTheme.typography.titleMedium)
            Text(CrashLogin.cardText(s, phoneKey), style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            note?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant) }
            if (s.supported) Row {
                TextButton(onClick = { error = null; dialog = true }, shapes = ButtonDefaults.shapes()) {
                    Text(if (phoneKey != null && phoneKey == s.keyId) "Set up again" else "Set up this phone")
                }
            }
        }
    }
    if (dialog) {
        var pw by remember { mutableStateOf("") }
        val store = remember { VaultStore(act, device) }
        var saved by remember { mutableStateOf(store.kind()) }
        var typing by remember { mutableStateOf(false) }
        val canRemember = remember { PasswordVault.canRemember(act) }
        var rememberIt by remember { mutableStateOf(canRemember) }
        val showsField = saved == SavedKind.NONE || typing
        val laptop = Discovery.friendly(device)   // as the crash screen and the prompts name it
        fun close() { pw = ""; dialog = false }
        fun setUp() {
            val notReady = CrashKey.biometricsReady(act)
            if (notReady != null) { error = notReady; return }
            val typedNow = if (showsField) pw else ""
            busy = true; error = null
            CrashSetUp(store, register = { p, done ->
                Thread({
                    val r = try {
                        val pub = CrashKey.create(device)
                        DeviceStore.get(act, device)?.let { SudoApi(it.client()).crashRegister(pub, p) }
                            ?: AnswerResult(false, "This computer is no longer paired")
                    } catch (e: Exception) { AnswerResult(false, e.message ?: "Keystore error") }
                    if (!r.ok) CrashKey.forget(device)
                    act.runOnUiThread { done(r) }
                }, "crash-key").start()
            }).run(typedNow, laptop, onSending = { pw = "" }) { o ->
                busy = false
                val r = o.result
                when {
                    !o.sent || r == null -> { saved = store.kind(); if (saved == SavedKind.NONE) typing = false; error = o.message }
                    r.ok -> {
                        val done = { dialog = false; note = "This phone is set up."; reload++ }
                        if (!o.fromSaved && saved == SavedKind.NONE && rememberIt && canRemember && typedNow.isNotEmpty()) {
                            PasswordVault.setWantsRemember(act, device, true)
                            PasswordVault.save(act, device, typedNow) { _, _ -> done() }
                        } else done()
                    }
                    else -> {
                        if (o.message != null) { saved = store.kind(); typing = saved != SavedKind.NONE }
                        error = o.message ?: CrashLogin.errorText(r.error)
                    }
                }
            }
        }
        CrashSetUpDialog(
            laptop = laptop, saved = saved, showsField = showsField, password = pw, busy = busy, error = error,
            remember = rememberIt, canRemember = canRemember,
            onPassword = { pw = it }, onRemember = { rememberIt = it }, onTypeInstead = { typing = true; error = null },
            onConfirm = { setUp() }, onCancel = { close() },
        )
    }
}

/** The "Set up this phone" dialog without Android services (CrashLoginUiTest draws it). */
@Composable
fun CrashSetUpDialog(
    laptop: String, saved: SavedKind, showsField: Boolean, password: String, busy: Boolean, error: String?,
    remember: Boolean, canRemember: Boolean,
    onPassword: (String) -> Unit, onRemember: (Boolean) -> Unit, onTypeInstead: () -> Unit,
    onConfirm: () -> Unit, onCancel: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = { if (!busy) onCancel() },
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
        title = { Text("Set up this phone") },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(CrashLogin.setUpDialogText(laptop), style = MaterialTheme.typography.bodyMedium)
                if (showsField) {
                    OutlinedTextField(
                        value = password, onValueChange = onPassword, singleLine = true, label = { Text("sudo password") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                        isError = error != null, supportingText = error?.let { { Text(it) } }, enabled = !busy,
                        modifier = Modifier.fillMaxWidth().testTag("setup-password"),
                    )
                    if (saved == SavedKind.NONE) RememberRow(remember, canRemember, onRemember)
                } else {
                    Text(SavedPassword.line(saved, laptop), style = MaterialTheme.typography.bodyMedium,
                        color = MaterialTheme.colorScheme.onSurfaceVariant, modifier = Modifier.testTag("setup-saved"))
                    error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error) }
                    TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = onTypeInstead) {
                        Text("Type the password instead")
                    }
                }
            }
        },
        confirmButton = {
            Button(enabled = !busy && (!showsField || password.isNotEmpty()), shapes = ButtonDefaults.shapes(),
                modifier = Modifier.testTag("setup-confirm"), onClick = onConfirm) {
                if (!showsField && saved == SavedKind.FINGERPRINT && !busy) {
                    Icon(Icons.Filled.Lock, null, Modifier.size(18.dp)); Spacer(Modifier.width(6.dp))
                }
                Text(if (busy) "Setting up..." else CrashLogin.setUpButton(saved, showsField))
            }
        },
        dismissButton = {
            TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = onCancel) { Text("Cancel") }
        },
    )
}
