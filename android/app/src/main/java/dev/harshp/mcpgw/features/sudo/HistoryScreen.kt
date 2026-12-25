@file:OptIn(ExperimentalMaterial3Api::class, androidx.compose.material3.ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.LoadingIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.FilterChip
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.ListItem
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import dev.harshp.mcpgw.ui.readingWidth
import androidx.compose.material3.Text
import androidx.compose.material3.TopAppBar
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.fmtAgo
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.withContext

/** What History says when there is nothing to list (0.7.1). Pure, so the unit tests can use it. */
object HistoryText {
    /** Q6: what the "Ran without asking" filter keeps: bypass runs and runs of trusted chats. */
    fun ranWithoutAsking(e: LogEntry) = e.how == "bypass" || e.how == "chat"

    /**
     * [computers]: the ones being shown; [failed]: how many of them could not be read; [rows]: entries to list.
     * null = say nothing (there is something to list, or nothing could be read).
     */
    fun empty(computers: List<String>, failed: Int, rows: Int): String? = when {
        rows > 0 -> null
        computers.isEmpty() -> "No computer paired yet, so there is no history."
        failed == computers.size -> null
        computers.size == 1 -> "No sudo use recorded on ${computers[0]} yet. Commands run through the gateway appear here."
        else -> "No sudo use recorded yet. Commands run through the gateway appear here."
    }
}

private data class HistoryRow(val computer: String, val e: LogEntry)


/** v0.3.1: /v1/log of every paired computer merged, newest first; filter chips per computer. */
@Composable
fun HistoryScreen(nav: Nav, only: String?, quiet: Boolean = false) {
    val ctx = LocalContext.current
    val devices = DeviceStore.all(ctx)
    var reload by remember { mutableIntStateOf(0) }
    var filter by remember { mutableStateOf(only) }
    // 0.7.2 (Q6): the summary notification opens this with the "Ran without asking" filter on
    var quietOnly by remember { mutableStateOf(quiet) }
    var rows by remember { mutableStateOf<List<HistoryRow>?>(null) }
    var errors by remember { mutableStateOf<Map<String, String>>(emptyMap()) }
    var open by remember { mutableStateOf<Set<String>>(emptySet()) }
    LaunchedEffect(reload) {
        rows = null
        val res = withContext(Dispatchers.IO) {
            coroutineScope {
                devices.map { d ->
                    async { d.name to runCatching { SudoApi(d.client()).log(100) } }
                }.awaitAll()
            }
        }
        errors = res.mapNotNull { (n, r) -> r.exceptionOrNull()?.let { n to (it.message ?: "network error") } }.toMap()
        rows = res.flatMap { (n, r) -> r.getOrDefault(emptyList()).map { HistoryRow(n, it) } }.sortedByDescending { it.e.time }
    }
    Scaffold(topBar = {
        TopAppBar(
            title = { Text("History") },
            navigationIcon = {
                IconButton(onClick = { nav.pop() }, shapes = IconButtonDefaults.shapes()) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") }
            },
            actions = { IconButton(onClick = { reload++ }, shapes = IconButtonDefaults.shapes()) { Icon(Icons.Filled.Refresh, "Refresh") } },
        )
    }) { pad ->
        LazyColumn(
            contentPadding = PaddingValues(top = pad.calculateTopPadding(), bottom = pad.calculateBottomPadding() + 24.dp),
            modifier = Modifier.fillMaxSize().readingWidth(),
        ) {
            item {
                Row(
                    Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 4.dp),
                    horizontalArrangement = Arrangement.spacedBy(8.dp),
                ) {
                    FilterChip(selected = filter == null, onClick = { filter = null }, label = { Text("All") })
                    devices.forEach { d ->
                        FilterChip(selected = filter == d.name, onClick = { filter = d.name }, label = { Text(Discovery.friendly(d.name)) })
                    }
                    FilterChip(selected = quietOnly, onClick = { quietOnly = !quietOnly }, label = { Text("Ran without asking") },
                        modifier = Modifier.testTag("filter:quiet"))
                }
            }
            errors.filterKeys { filter == null || it == filter }.forEach { (n, msg) ->
                item(key = "err/$n") {
                    Text("${Discovery.friendly(n)}: couldn't load ($msg)", color = MaterialTheme.colorScheme.error,
                        style = MaterialTheme.typography.bodyMedium, modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp))
                }
            }
            val list = rows
            if (list == null) {
                item {
                    Row(Modifier.padding(24.dp), verticalAlignment = Alignment.CenterVertically) {
                        LoadingIndicator(); Spacer(Modifier.width(12.dp)); Text("Loading...", style = MaterialTheme.typography.bodyLarge)
                    }
                }
            } else {
                val shown = list.filter { (filter == null || it.computer == filter) && (!quietOnly || HistoryText.ranWithoutAsking(it.e)) }
                // Not when the log could not be read: the error line above says that, and "none" would read as lost.
                val asked = devices.map { it.name }.filter { filter == null || it == filter }
                val empty = HistoryText.empty(asked.map(Discovery::friendly), asked.count { it in errors }, shown.size)
                if (empty != null) item {
                    Text(empty, style = MaterialTheme.typography.bodyLarge, modifier = Modifier.padding(horizontal = 16.dp, vertical = 24.dp))
                }
                items(shown, key = { "${it.computer}/${it.e.time}/${it.e.cmd.hashCode()}" }) { row ->
                    val k = "${row.computer}/${row.e.time}"
                    val expanded = k in open
                    val e = row.e
                    val bad = e.how == "denied" || e.how == "expired"
                    ListItem(
                        overlineContent = { Text(Discovery.friendly(row.computer)) },
                        supportingContent = {
                            Text(
                                fmtAgo(e.time) + " · " + SudoSettings.howLabel(e) + (e.exitCode?.let { " · exit $it" } ?: "") +
                                    (e.chat?.let { "\n$it" } ?: ""),
                                color = when {
                                    e.how == "bypass" -> MaterialTheme.colorScheme.error
                                    bad -> MaterialTheme.colorScheme.onSurfaceVariant
                                    e.exitCode != null && e.exitCode != 0 -> MaterialTheme.colorScheme.error
                                    else -> MaterialTheme.colorScheme.onSurfaceVariant
                                },
                            )
                        },
                        modifier = Modifier.clickable { open = if (expanded) open - k else open + k },
                    ) {
                        Text(SudoSettings.historyText(e.cmd), fontFamily = Mono, maxLines = if (expanded) 20 else 2, overflow = TextOverflow.Ellipsis)
                    }
                    HorizontalDivider()
                }
            }
        }
    }
}
