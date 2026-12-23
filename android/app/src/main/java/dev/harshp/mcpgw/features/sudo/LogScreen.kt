@file:OptIn(ExperimentalMaterial3Api::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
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
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.fmtTime
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext

/** Last 50 sudo events of one computer (phone / cached / bypass / denied / expired). */
@Composable
fun LogScreen(nav: Nav, name: String) {
    val ctx = LocalContext.current
    var reload by remember { mutableIntStateOf(0) }
    var res by remember { mutableStateOf<Result<List<LogEntry>>?>(null) }
    LaunchedEffect(reload) {
        res = null
        val d = DeviceStore.get(ctx, name)
        res = withContext(Dispatchers.IO) {
            try {
                Result.success(SudoApi(d!!.client()).log(50).sortedByDescending { it.time })
            } catch (e: Exception) {
                Result.failure(e)
            }
        }
    }
    Scaffold(topBar = {
        TopAppBar(
            title = { Text("Log · ${Discovery.friendly(name)}") },
            navigationIcon = { IconButton(onClick = { nav.pop() }) { Icon(Icons.AutoMirrored.Filled.ArrowBack, "Back") } },
            actions = { IconButton(onClick = { reload++ }) { Icon(Icons.Filled.Refresh, "Refresh") } },
        )
    }) { pad ->
        val r = res
        when {
            r == null -> Row(Modifier.padding(pad).padding(24.dp), verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(); Spacer(Modifier.width(12.dp)); Text("Loading...")
            }
            r.isFailure -> Text("Couldn't load: ${r.exceptionOrNull()?.message}", color = MaterialTheme.colorScheme.error,
                modifier = Modifier.padding(pad).padding(24.dp))
            else -> {
                val entries = r.getOrDefault(emptyList())
                LazyColumn(
                    contentPadding = PaddingValues(start = 16.dp, end = 16.dp, top = pad.calculateTopPadding() + 4.dp, bottom = pad.calculateBottomPadding() + 24.dp),
                    verticalArrangement = Arrangement.spacedBy(8.dp),
                    modifier = Modifier.fillMaxSize(),
                ) {
                    if (entries.isEmpty()) item { Text("No entries yet.", modifier = Modifier.padding(8.dp)) }
                    items(entries) { e -> LogRow(e) }
                }
            }
        }
    }
}

@Composable
private fun LogRow(e: LogEntry) {
    val (bg, fg) = when (e.how) {
        "bypass" -> MaterialTheme.colorScheme.errorContainer to MaterialTheme.colorScheme.onErrorContainer
        "denied", "expired" -> MaterialTheme.colorScheme.surfaceContainerHighest to MaterialTheme.colorScheme.onSurfaceVariant
        "cached" -> MaterialTheme.colorScheme.secondaryContainer to MaterialTheme.colorScheme.onSecondaryContainer
        else -> MaterialTheme.colorScheme.primaryContainer to MaterialTheme.colorScheme.onPrimaryContainer
    }
    Card(
        shape = MaterialTheme.shapes.medium,
        colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainer),
        modifier = Modifier.fillMaxWidth(),
    ) {
        Column(Modifier.padding(14.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Surface(color = bg, shape = MaterialTheme.shapes.small) {
                    Text(e.how, color = fg, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(horizontal = 8.dp, vertical = 3.dp))
                }
                Spacer(Modifier.width(8.dp))
                Text(fmtTime(e.time) + (e.exitCode?.let { " · exit $it" } ?: ""),
                    style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
            Spacer(Modifier.height(6.dp))
            Text(e.cmd, fontFamily = Mono, style = MaterialTheme.typography.bodyMedium)
        }
    }
}
