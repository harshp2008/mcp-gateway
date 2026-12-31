@file:OptIn(androidx.compose.material3.ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.ui

import android.content.Context
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.filled.Person
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.LoadingIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.HubKey
import dev.harshp.mcpgw.core.HubKeyApi

/**
 * The hub's Tailscale key in the app (docs/TAILSCALE_HUB_KEY.md). [HubKeyLive] keeps the newest card in
 * memory (read every 10 s while Home or the Tailscale step is on screen); [HubKeyCard] draws it.
 */
object HubKeyLive {
    var card by mutableStateOf<HubKey.Card?>(null)
        private set
    var route by mutableStateOf<HubKey.Route?>(null)
        private set
    /** The device id an action is running for ("" = none). */
    var busy by mutableStateOf("")
    /** The last action's result, shown on the card until the next one. */
    var said by mutableStateOf<String?>(null)
    private var routeAt = 0L

    /** Read the card again (off the main thread). Finds the hub first, again every 5 minutes or after a failure. */
    fun refresh(ctx: Context) {
        val now = System.currentTimeMillis()
        var r = route
        // look for the hub at most once a minute while none answers, and again every 5 minutes when one does
        val due = if (r == null) routeAt == 0L || now - routeAt > 60_000 else now - routeAt > 300_000
        if (due) {
            r = HubKeyApi.find(DeviceStore.all(ctx))
            route = r
            routeAt = now
        }
        if (r == null) { card = null; return }
        card = try { HubKeyApi(r).card() } catch (e: Exception) { route = null; null }
        Live.bump()
    }

    /** Run one action for [id] (off the main thread), then read the card again. */
    fun act(ctx: Context, id: String, what: String, call: (HubKeyApi) -> String?) {
        val r = route ?: return
        busy = id
        val err = try { call(HubKeyApi(r)) } catch (e: Exception) { "Couldn't reach the hub. Nothing changed." }
        said = err ?: what
        busy = ""
        refresh(ctx)
    }
}

/** What the card's buttons do. */
class HubKeyActions(
    val approve: (HubKey.Device) -> Unit = {},
    val keyOff: (HubKey.Device) -> Unit = {},
    val remove: (HubKey.OldCopy, HubKey.Device) -> Unit = { _, _ -> },
)

/**
 * The card on Home, shown when the hub holds a key and there is something to see: a device waiting for
 * approval (Approve: approves it and turns key expiry off, one tap), a device that just joined with key expiry
 * still on (Turn off key expiry), an old offline copy (Remove..., after a yes in a dialog), and the hub's newest
 * actions. No state of its own except the open dialog; the UI tests and renders use it as it is.
 */
@Composable
fun HubKeyCard(
    card: HubKey.Card,
    hubName: String,
    myMachine: String,
    nowSec: Long,
    busy: String,
    said: String?,
    actions: HubKeyActions,
    zone: java.util.TimeZone = java.util.TimeZone.getDefault(),
) {
    val colors = MaterialTheme.colorScheme
    var asking by remember { mutableStateOf<Pair<HubKey.OldCopy, HubKey.Device>?>(null) }
    SectionCard(modifier = Modifier.testTag("hubkey")) {
        Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text("New devices on your tailnet", style = MaterialTheme.typography.titleMedium)
            Text("Your hub $hubName holds a Tailscale key, so it can do these for you.",
                style = MaterialTheme.typography.bodyMedium, color = colors.onSurfaceVariant)
            card.error?.let { Text(it, style = MaterialTheme.typography.bodyMedium, color = colors.error) }
            card.waiting.forEach { d ->
                HorizontalDivider()
                DeviceHeader(Icons.Filled.Person, HubKey.label(d, myMachine),
                    "Waiting for approval · signed in ${HubKey.ago(d.created, nowSec)} · ${d.os}")
                if (busy == d.id) Working() else {
                    Button(onClick = { actions.approve(d) }, shapes = ButtonDefaults.shapes(),
                        modifier = Modifier.heightIn(min = ButtonDefaults.MediumContainerHeight).testTag("approve:${d.id}")) {
                        Text("Approve", style = MaterialTheme.typography.titleMedium)
                    }
                    Text("Approves it and turns its key expiry off. Only approve a device you are setting up now.",
                        style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                }
            }
            card.recent.filter { !it.keyExpiryOff || it.oldCopies.isNotEmpty() }.forEach { d ->
                HorizontalDivider()
                DeviceHeader(Icons.Filled.CheckCircle, HubKey.label(d, myMachine),
                    "Joined ${HubKey.ago(d.created, nowSec)}" + if (d.keyExpiryOff) " · key expiry off" else " · key expiry is on")
                if (busy == d.id) Working() else FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (!d.keyExpiryOff) {
                        OutlinedButton(onClick = { actions.keyOff(d) }, shapes = ButtonDefaults.shapes(),
                            modifier = Modifier.testTag("keyoff:${d.id}")) { Text("Turn off key expiry") }
                    }
                    d.oldCopies.forEach { o ->
                        TextButton(onClick = { asking = o to d }, shapes = ButtonDefaults.shapes(),
                            modifier = Modifier.testTag("remove:${o.id}")) { Text("Remove old copy ${o.name}…") }
                    }
                }
            }
            said?.let { Text(it, style = MaterialTheme.typography.bodyMedium, modifier = Modifier.testTag("hubkey-said")) }
            val log = card.log.take(3)
            if (log.isNotEmpty()) {
                HorizontalDivider()
                Text("What the hub did", style = MaterialTheme.typography.titleSmall)
                log.forEach { a ->
                    Text(HubKey.actionLine(a, zone), style = MaterialTheme.typography.bodySmall, color = colors.onSurfaceVariant)
                }
            }
        }
    }
    asking?.let { (o, d) ->
        AlertDialog(
            onDismissRequest = { asking = null },
            icon = { Icon(Icons.Filled.Warning, null, tint = colors.error) },
            title = { Text("Remove the old copy?") },
            text = { Text(HubKey.removeQuestion(o, d, nowSec), style = MaterialTheme.typography.bodyMedium) },
            confirmButton = {
                TextButton(onClick = { asking = null; actions.remove(o, d) }, shapes = ButtonDefaults.shapes(),
                    colors = ButtonDefaults.textButtonColors(contentColor = colors.error),
                    modifier = Modifier.testTag("remove-yes")) { Text("Remove") }
            },
            dismissButton = {
                TextButton(onClick = { asking = null }, shapes = ButtonDefaults.shapes(),
                    modifier = Modifier.testTag("remove-no")) { Text("Cancel") }
            },
        )
    }
}

@Composable
private fun DeviceHeader(icon: androidx.compose.ui.graphics.vector.ImageVector, name: String, line: String) {
    IconRow(icon = { Icon(icon, null, tint = MaterialTheme.colorScheme.primary) }, modifier = Modifier.padding(0.dp)) {
        Text(name, style = MaterialTheme.typography.titleSmall)
        Text(line, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
    }
}

@Composable
private fun Working() {
    androidx.compose.foundation.layout.Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
        LoadingIndicator(Modifier.size(32.dp))
        Spacer(Modifier.width(8.dp))
        Text("Asking your hub…", style = MaterialTheme.typography.bodyLarge)
    }
}

/** Home's wiring: the live card, its actions on a thread, nothing when the hub has no key. */
@Composable
fun HubKeySection(ctx: Context) {
    @Suppress("UNUSED_VARIABLE") val t = Live.tick
    val card = HubKeyLive.card ?: return
    val route = HubKeyLive.route ?: return
    if (!card.actionable && card.log.none { System.currentTimeMillis() / 1000 - it.time < 86_400 } && HubKeyLive.said == null) return
    fun bg(f: () -> Unit) = Thread { f() }.start()
    HubKeyCard(
        card = card, hubName = route.hubName, myMachine = EmbeddedTailnet.status?.machine ?: "",
        nowSec = System.currentTimeMillis() / 1000, busy = HubKeyLive.busy, said = HubKeyLive.said,
        actions = HubKeyActions(
            approve = { d -> bg { HubKeyLive.act(ctx, d.id, "Approved ${d.name}; key expiry off.") { it.approve(d.id) } } },
            keyOff = { d -> bg { HubKeyLive.act(ctx, d.id, "Key expiry off for ${d.name}.") { it.keyOff(d.id) } } },
            remove = { o, d -> bg { HubKeyLive.act(ctx, d.id, "Removed ${o.name}.") { it.remove(o.id, d.id) } } },
        ),
    )
}
