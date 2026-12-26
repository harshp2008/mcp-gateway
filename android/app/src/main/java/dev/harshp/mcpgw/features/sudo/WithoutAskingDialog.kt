package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.window.DialogProperties
import androidx.compose.ui.window.SecureFlagPolicy

/**
 * 0.7.4: turning "Log back in without asking" on, or giving it more time. What it does in plain words, the warning in the
 * error red for No limit, and the password: the saved one after a fingerprint (or with no prompt while bypass is on),
 * else typed. The confirm button is red only for No limit. No countdown (unlike bypass): see the record's deviations.
 * No Android services here, so CrashNoAskUiTest can draw it.
 */
@Composable
fun WithoutAskingDialog(
    friendly: String, choice: WithoutAsking.Choice, saved: SavedKind, showsField: Boolean, password: String,
    busy: Boolean, error: String?,
    onPassword: (String) -> Unit, onTypeInstead: () -> Unit, onConfirm: () -> Unit, onCancel: () -> Unit,
) {
    val colors = MaterialTheme.colorScheme
    val danger = choice == WithoutAsking.Choice.NoLimit
    AlertDialog(
        onDismissRequest = { if (!busy) onCancel() },
        properties = DialogProperties(securePolicy = SecureFlagPolicy.SecureOn),
        title = { Text(WithoutAsking.dialogTitle(choice)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(WithoutAsking.dialogText(friendly, choice), style = MaterialTheme.typography.bodyMedium)
                if (danger) Text(WithoutAsking.danger(friendly), style = MaterialTheme.typography.bodyMedium,
                    color = colors.error, modifier = Modifier.testTag("crashdialog:danger"))
                if (showsField) {
                    OutlinedTextField(
                        value = password, onValueChange = onPassword, singleLine = true, label = { Text("sudo password") },
                        visualTransformation = PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
                        isError = error != null, supportingText = { Text(error ?: "$friendly checks it with sudo.") },
                        enabled = !busy, modifier = Modifier.fillMaxWidth().testTag("crashdialog:password"),
                    )
                } else {
                    Text(SavedPassword.line(saved, friendly), style = MaterialTheme.typography.bodyMedium,
                        color = colors.onSurfaceVariant, modifier = Modifier.testTag("crashdialog:saved"))
                    error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.error) }
                    TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = onTypeInstead) {
                        Text("Type the password instead")
                    }
                }
            }
        },
        confirmButton = {
            Button(
                enabled = !busy && (!showsField || password.isNotEmpty()), shapes = ButtonDefaults.shapes(),
                colors = if (danger) ButtonDefaults.buttonColors(containerColor = colors.error, contentColor = colors.onError)
                    else ButtonDefaults.buttonColors(),
                modifier = Modifier.testTag("crashdialog:confirm"), onClick = onConfirm,
            ) { Text(if (busy) "Turning on..." else WithoutAsking.confirmLabel(choice)) }
        },
        dismissButton = {
            TextButton(enabled = !busy, shapes = ButtonDefaults.shapes(), onClick = onCancel) { Text("Cancel") }
        },
    )
}
