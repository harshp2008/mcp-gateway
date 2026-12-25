package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import androidx.activity.compose.LocalActivity
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material.icons.Icons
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
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.ui.IconRow
import dev.harshp.mcpgw.ui.SectionCard

/**
 * The computer page's "Log back in after a crash" card (broker 0.1.4): whether it is on at the laptop, its
 * support level, and "Set up this phone" (a fingerprint-only Keystore key; its public half goes to the laptop
 * with the typed password). Hidden for an older broker. Turning the feature on or off from the phone comes in a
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
        AlertDialog(
            onDismissRequest = { if (!busy) { pw = ""; dialog = false } },
            properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
            title = { Text("Set up this phone") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("This phone makes a key that only your fingerprint can use, and ${s.laptop.ifEmpty { "the laptop" }} " +
                        "keeps its public half. The password is checked once and not saved.", style = MaterialTheme.typography.bodyMedium)
                    OutlinedTextField(
                        value = pw, onValueChange = { pw = it }, singleLine = true, label = { Text("sudo password") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                        isError = error != null, supportingText = error?.let { { Text(it) } }, enabled = !busy,
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                Button(enabled = !busy && pw.isNotEmpty(), shapes = ButtonDefaults.shapes(), onClick = {
                    val notReady = CrashKey.biometricsReady(act)
                    if (notReady != null) error = notReady else {
                    val p = pw; pw = ""
                    busy = true
                    Thread({
                        val r = try {
                            val pub = CrashKey.create(device)
                            DeviceStore.get(act, device)?.let { SudoApi(it.client()).crashRegister(pub, p) }
                                ?: AnswerResult(false, "This computer is no longer paired")
                        } catch (e: Exception) { AnswerResult(false, e.message ?: "Keystore error") }
                        act.runOnUiThread {
                            busy = false
                            if (r.ok) { dialog = false; note = "This phone is set up."; reload++ }
                            else { CrashKey.forget(device); error = CrashLogin.errorText(r.error) }
                        }
                    }, "crash-key").start()
                    }
                }) { Text(if (busy) "Setting up..." else "Set up") }
            },
            dismissButton = {
                TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = { pw = ""; dialog = false }) { Text("Cancel") }
            },
        )
    }
}
