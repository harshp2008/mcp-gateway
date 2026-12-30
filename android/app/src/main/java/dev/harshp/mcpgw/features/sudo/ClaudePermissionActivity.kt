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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableFloatStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.layout.boundsInWindow
import androidx.compose.ui.layout.onGloballyPositioned
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.readingWidth
import kotlinx.coroutines.delay
import org.json.JSONObject

/**
 * One Claude Code permission prompt (docs/PERMISSIONS.md): which session asks, the tool, every field of its input in
 * full, the folder; Allow or Deny. No password, no trust, never answered by bypass. Allow works only once the end of
 * the request has been on screen, so nothing is allowed unseen. FLAG_SECURE like the sudo screen: a prompt can show
 * file contents.
 */
class ClaudePermissionActivity : ComponentActivity() {

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        enableEdgeToEdge()
        val device = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        val id = intent.getStringExtra(EXTRA_ID) ?: return finish()
        val perm = intent.getStringExtra(EXTRA_PERMISSION)?.let { ClaudePermission.parse(JSONObject(it)) } ?: return finish()
        val cwd = intent.getStringExtra(EXTRA_CWD) ?: ""
        val requestedAt = intent.getDoubleExtra(EXTRA_REQUESTED, 0.0)
        val expiresAt = intent.getDoubleExtra(EXTRA_EXPIRES, 0.0)
        setContent {
            GatewayTheme {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                    var busy by remember { mutableStateOf(false) }
                    var status by remember { mutableStateOf<String?>(null) }
                    var gone by remember { mutableStateOf(false) }
                    fun answer(allow: Boolean) {
                        busy = true; status = null
                        Approver.send(this, device, id, allow, null, grant = false) { r ->
                            busy = false
                            if (r.ok) {
                                Toast.makeText(this, if (allow) "Allowed" else "Denied", Toast.LENGTH_SHORT).show()
                                finish()
                            } else {
                                if (r.error == "expired" || r.error == "not_found") gone = true
                                status = ClaudeText.error(r.error)
                            }
                        }
                    }
                    ClaudePermissionScreen(Discovery.friendly(device), perm, cwd, requestedAt, expiresAt, busy, gone,
                        status, onAllow = { answer(true) }, onDeny = { answer(false) }, onClose = { finish() })
                }
            }
        }
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        private const val EXTRA_ID = "id"
        private const val EXTRA_PERMISSION = "permission"
        private const val EXTRA_CWD = "cwd"
        private const val EXTRA_REQUESTED = "requested_at"
        private const val EXTRA_EXPIRES = "expires_at"

        /** Opens the prompt [r] of computer [device]; unique per request (PendingIntents ignore extras). */
        fun intent(ctx: Context, device: String, r: PendingRequest): Intent =
            Intent(ctx, ClaudePermissionActivity::class.java)
                .setAction("dev.harshp.mcpgw.CLAUDE_PERMISSION:$device:${r.id}")
                .putExtra(EXTRA_DEVICE, device)
                .putExtra(EXTRA_ID, r.id)
                .putExtra(EXTRA_PERMISSION, (r.permission ?: ClaudePermission("?", emptyList(), r.cmd)).toJson().toString())
                .putExtra(EXTRA_CWD, r.cwd)
                .putExtra(EXTRA_REQUESTED, r.requestedAt)
                .putExtra(EXTRA_EXPIRES, r.expiresAt)
    }
}

/** The words of the Claude Code prompt screens, notification and Home card, kept in one place for the tests. */
object ClaudeText {
    const val LABEL = "Claude Code asks"
    const val ALLOW = "Allow"
    const val DENY = "Deny"
    const val ONCE = "Allow lets Claude Code go ahead this one time; the next prompt asks again. " +
        "It can't be undone once Claude Code has gone ahead."

    /** "May Claude Code use Bash?" */
    fun question(tool: String) = "May Claude Code use $tool?"

    /** The notification's title. */
    fun title(laptop: String) = "Claude Code on $laptop"

    /** Which session asks, in one line: tmux name, then the short session id, then the mode. */
    fun session(p: ClaudePermission): String = listOfNotNull(
        p.sessionName, p.sessionId?.let { "session ${it.take(8)}" }, p.agent?.let { "agent $it" },
        p.mode?.let { "mode $it" },
    ).joinToString(" · ").ifEmpty { "unknown session" }

    /** An answer that did not go through. */
    fun error(e: String?): String = when (e) {
        "expired", "not_found" -> "This prompt is gone: it was answered on the computer, or it timed out. " +
            "Claude Code shows it there."
        else -> Approver.errorText(e)
    }
}

/** The screen itself, without the network (Robolectric renders it in `ClaudePermissionUiTest`). */
@Composable
fun ClaudePermissionScreen(
    laptop: String, perm: ClaudePermission, cwd: String, requestedAt: Double, expiresAt: Double,
    busy: Boolean, gone: Boolean, status: String?, onAllow: () -> Unit, onDeny: () -> Unit, onClose: () -> Unit,
) {
    val c = MaterialTheme.colorScheme
    var now by remember { mutableDoubleStateOf(nowSec()) }
    var seenEnd by remember { mutableStateOf(false) }
    // where the end of the prompt and the top of the button bar are on screen; 0 = not laid out yet. Allow waits until
    // both are known and the end has been above the bar once (it then stays allowed when scrolled back up)
    var endBottom by remember { mutableFloatStateOf(0f) }
    var barTop by remember { mutableFloatStateOf(0f) }
    LaunchedEffect(endBottom, barTop) { if (endBottom > 0f && barTop > 0f && endBottom <= barTop) seenEnd = true }
    LaunchedEffect(Unit) { while (true) { now = nowSec(); delay(500) } }
    val left = if (expiresAt > 0) expiresAt - now else Double.MAX_VALUE
    val expired = expiresAt > 0 && left <= 0
    val total = if (expiresAt > 0 && requestedAt > 0) (expiresAt - requestedAt).coerceAtLeast(1.0) else 0.0
    val enabled = !busy && !expired && !gone
    Column(Modifier.fillMaxSize().safeDrawingPadding()) {
        // the whole prompt scrolls; the buttons never do (as on the sudo screen)
        Column(
            Modifier.weight(1f).verticalScroll(rememberScrollState()).readingWidth().padding(20.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(ClaudeText.LABEL, style = MaterialTheme.typography.labelLarge, color = c.tertiary)
            Text(laptop, style = MaterialTheme.typography.headlineMedium)
            Text(ClaudeText.question(perm.tool), style = MaterialTheme.typography.titleMedium,
                modifier = Modifier.testTag("claude-question"))
            Card(
                colors = CardDefaults.cardColors(containerColor = c.surfaceContainerHighest),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    if (perm.fields.isEmpty()) Text("(no input)", style = MaterialTheme.typography.bodyLarge)
                    perm.fields.forEach { f ->
                        Column {
                            Text(f.label, style = MaterialTheme.typography.labelMedium, color = c.onSurfaceVariant)
                            Spacer(Modifier.height(4.dp))
                            // every field whole: no line limit, long lines wrap, selectable to copy
                            SelectionContainer {
                                Text(f.text, fontFamily = Mono, style = MaterialTheme.typography.bodyLarge,
                                    modifier = Modifier.testTag("field:${f.label}"))
                            }
                        }
                    }
                    // the end of the input: once it has been above the button bar, everything has been on screen
                    Spacer(Modifier.height(1.dp).fillMaxWidth().onGloballyPositioned { endBottom = it.boundsInWindow().bottom })
                }
            }
            Column {
                Text("Folder", style = MaterialTheme.typography.labelMedium, color = c.onSurfaceVariant)
                Text(cwd.ifEmpty { "unknown" }, fontFamily = Mono, style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.testTag("claude-cwd"))
            }
            Column {
                Text("Session", style = MaterialTheme.typography.labelMedium, color = c.onSurfaceVariant)
                Text(ClaudeText.session(perm), fontFamily = Mono, style = MaterialTheme.typography.bodyMedium,
                    modifier = Modifier.testTag("claude-session"))
            }
            if (expiresAt > 0) Column {
                Text(if (expired) "Timed out: Claude Code asks on the computer" else "Waits ${left.toInt()} s more",
                    style = MaterialTheme.typography.bodyLarge,
                    color = if (expired || left < 15) c.error else c.onSurfaceVariant)
                if (total > 0) {
                    Spacer(Modifier.height(8.dp))
                    LinearWavyProgressIndicator(progress = { (left / total).toFloat().coerceIn(0f, 1f) },
                        modifier = Modifier.fillMaxWidth())
                }
            }
            Text(ClaudeText.ONCE, style = MaterialTheme.typography.bodyMedium, color = c.onSurfaceVariant)
            status?.let { Text(it, color = c.error, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.testTag("claude-status")) }
            if (gone || expired) TextButton(onClick = onClose, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth()) { Text("Close") }
        }
        Column(
            Modifier.readingWidth().padding(horizontal = 16.dp, vertical = 12.dp)
                .onGloballyPositioned { barTop = it.boundsInWindow().top },
            verticalArrangement = Arrangement.spacedBy(8.dp),
        ) {
            if (!seenEnd) Text("Scroll to read all before allowing", style = MaterialTheme.typography.bodyMedium,
                color = c.onSurfaceVariant, modifier = Modifier.testTag("scroll-hint"))
            val tall = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(
                    onClick = onDeny, enabled = enabled, shapes = ButtonDefaults.shapes(),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = c.error),
                    modifier = tall.weight(1f).testTag("btn:deny"),
                ) { Text(ClaudeText.DENY) }
                Button(
                    onClick = onAllow, enabled = enabled && seenEnd, shapes = ButtonDefaults.shapes(),
                    modifier = tall.weight(1f).testTag("btn:allow"),
                ) { Text(if (busy) "Working..." else ClaudeText.ALLOW) }
            }
        }
    }
}
