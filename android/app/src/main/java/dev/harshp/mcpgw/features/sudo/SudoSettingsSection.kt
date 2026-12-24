@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.padding
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Warning
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RichTooltip
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TooltipAnchorPosition
import androidx.compose.material3.TooltipBox
import androidx.compose.material3.TooltipDefaults
import androidx.compose.material3.rememberTooltipState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.ui.ChoiceButton
import dev.harshp.mcpgw.ui.IconRow
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.SectionCard
import dev.harshp.mcpgw.ui.SectionTitle
import dev.harshp.mcpgw.ui.fmtDuration
import kotlinx.coroutines.launch

/** What the three settings can do; the computer screen talks to the broker, the UI tests only record the calls. */
data class SudoSettingsActions(
    val remember: (minutes: Int) -> Unit = {},
    val forgetPassword: () -> Unit = {},
    val noAsk: (SudoSettings.NoAsk) -> Unit = {},
    val fixBypass: () -> Unit = {},
    val trust: (hours: Int) -> Unit = {},
    val revoke: (ChatGrant) -> Unit = {},
    val revokeAll: () -> Unit = {},
)

/**
 * The three sudo settings of one computer (0.7.0): each with its name, one line that says what it does, the same
 * text behind an (i), and its choices. [info] is null while the computer has not answered: the choices are then off.
 * [now] and [clock] are for the time left and the end time. [grantsFailed]: the list of trusted chats could not be
 * read (it is being tried again).
 */
@Composable
fun SudoSettingsSection(
    info: SudoInfo?,
    grants: Grants?,
    now: Double,
    clock: (Double) -> String,
    actions: SudoSettingsActions,
    grantsFailed: Boolean = false,
) {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        SettingCard { RememberSetting(info, actions) }
        SettingCard { NoAskSetting(info, now, clock, actions) }
        if (info?.chatGrantHours != null) SettingCard { TrustSetting(info.chatGrantHours, grants, grantsFailed, now, actions) }
    }
}

@Composable
private fun SettingCard(content: @Composable ColumnScope.() -> Unit) {
    SectionCard {
        content()
        Spacer(Modifier.height(8.dp))
    }
}

/** A ListItem that sits on its card's tone, not on its own. */
@Composable
private fun onCard() = ListItemDefaults.colors(containerColor = Color.Transparent)

@Composable
private fun SettingHeader(title: String, help: String) {
    val tip = rememberTooltipState(isPersistent = true)
    val scope = rememberCoroutineScope()
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(start = 16.dp, top = 12.dp, end = 4.dp)) {
        Text(
            title, style = MaterialTheme.typography.titleMedium, color = MaterialTheme.colorScheme.primary,
            modifier = Modifier.weight(1f, fill = false),
        )
        TooltipBox(
            positionProvider = TooltipDefaults.rememberTooltipPositionProvider(TooltipAnchorPosition.Above),
            tooltip = {
                // a step lighter than the cards behind it, so it reads as on top (dark theme has no visible shadow)
                RichTooltip(
                    title = { Text(title) },
                    colors = TooltipDefaults.richTooltipColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHighest),
                ) { Text(help, style = MaterialTheme.typography.bodyLarge) }
            },
            state = tip,
        ) {
            IconButton(onClick = { scope.launch { tip.show() } }, shapes = IconButtonDefaults.shapes()) {
                Icon(Icons.Outlined.Info, "About: $title", tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    Note(help)
}

@Composable
private fun Note(text: String) {
    Text(
        text, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
    )
}

/** One choice out of a few: expressive toggle buttons, wrapping when the text is large. */
@Composable
private fun Choices(content: @Composable () -> Unit) {
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),     // wrapped rows must not touch at large font sizes
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
    ) { content() }
}

@Composable
private fun RememberSetting(info: SudoInfo?, actions: SudoSettingsActions) {
    SettingHeader(SudoSettings.REMEMBER_TITLE, SudoSettings.REMEMBER_HELP)
    Choices {
        SudoSettings.rememberChoices(info?.cacheMinutes).forEach { m ->
            ChoiceButton(
                label = SudoSettings.rememberLabel(m), selected = info?.cacheMinutes == m, enabled = info != null,
                onClick = { actions.remember(m) }, modifier = Modifier.testTag("remember:$m"),
            )
        }
    }
    if (info == null) return
    val line = when {
        !info.cached -> "No password held: the next sudo needs it typed."
        info.bypassOn -> "Password held during bypass."
        info.cacheExpiresIn >= 0 -> "Password held, ${fmtDuration(info.cacheExpiresIn)} left."
        else -> "Password held until restart."
    }
    ListItem(
        colors = onCard(),
        trailingContent = if (info.cached && !info.bypassOn) {
            { TextButton(onClick = actions.forgetPassword, shapes = ButtonDefaults.shapes()) { Text("Forget now") } }
        } else null,
    ) { Text(line, style = MaterialTheme.typography.bodyLarge) }
}

@Composable
private fun NoAskSetting(info: SudoInfo?, now: Double, clock: (Double) -> String, actions: SudoSettingsActions) {
    SettingHeader(SudoSettings.NOASK_TITLE, SudoSettings.NOASK_HELP)
    val on = info?.bypassOn == true
    val colors = MaterialTheme.colorScheme
    Choices {
        val choices = info?.let { SudoSettings.noAskChoices(it) }
            ?: (listOf<SudoSettings.NoAsk>(SudoSettings.NoAsk.Off) +
                SudoSettings.NOASK_HOURS.map { SudoSettings.NoAsk.Hours(it) } + SudoSettings.NoAsk.NoLimit)
        val selected = info?.let { SudoSettings.noAskSelected(it) }
        choices.forEach { c ->
            ChoiceButton(
                label = SudoSettings.noAskLabel(c), selected = selected == c, enabled = info != null,
                onClick = { actions.noAsk(c) }, modifier = Modifier.testTag("noask:" + SudoSettings.noAskLabel(c)),
                danger = c != SudoSettings.NoAsk.Off,     // red while something runs without asking
            )
        }
    }
    if (info != null && on) {
        val ready = info.bypassReady
        val running = Modifier.background(colors.errorContainer)
        IconRow(
            icon = { Icon(Icons.Filled.Warning, null, tint = colors.onErrorContainer) },
            modifier = if (ready) running else running.clickable(onClick = actions.fixBypass),
        ) {
            Text(
                BypassLimit.status(info, now, ::fmtDuration, clock) + if (ready) "" else " (tap to fix)",
                style = MaterialTheme.typography.titleMedium, color = colors.onErrorContainer,
            )
            if (SudoSettings.hasTimeLimit(info)) Text(
                "Shorter counts from the start; longer needs password.",
                style = MaterialTheme.typography.bodyLarge, color = colors.onErrorContainer,
            )
        }
    }
    Note(SudoSettings.NOASK_EXAMPLE)
}

@Composable
private fun TrustSetting(hours: Int, grants: Grants?, failed: Boolean, now: Double, actions: SudoSettingsActions) {
    SettingHeader(SudoSettings.TRUST_TITLE, SudoSettings.TRUST_HELP)
    Choices {
        SudoSettings.trustChoices(hours).forEach { h ->
            ChoiceButton(
                label = SudoSettings.trustLabel(h), selected = hours == h, onClick = { actions.trust(h) },
                modifier = Modifier.testTag("trust:$h"),
            )
        }
    }
    SectionTitle("Chats allowed", Modifier.padding(start = 12.dp))
    val list = grants?.grants
    when {
        list == null -> Note(if (failed) SudoSettings.CHATS_FAILED else "Loading...")
        list.isEmpty() -> {
            Text(
                SudoSettings.NO_CHATS, style = MaterialTheme.typography.bodyLarge,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
            Note(SudoSettings.noChatsHow(hours))
        }
        else -> {
            list.forEach { g ->
                val left = (g.expires - now).toInt().coerceAtLeast(0)
                ListItem(
                    colors = onCard(),
                    supportingContent = {
                        Text("Allowed for another ${fmtDuration(left)}", style = MaterialTheme.typography.bodyLarge)
                    },
                    trailingContent = {
                        TextButton(onClick = { actions.revoke(g) }, shapes = ButtonDefaults.shapes()) { Text("Revoke") }
                    },
                ) { Text(g.chat, fontFamily = Mono) }
            }
            ListItem(
                colors = onCard(),
                modifier = Modifier.clickable(onClick = actions.revokeAll),
            ) { Text("Revoke all chats", color = MaterialTheme.colorScheme.error) }
        }
    }
}
