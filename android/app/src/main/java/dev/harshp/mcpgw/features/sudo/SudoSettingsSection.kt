@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ButtonGroupDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RichTooltip
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.ToggleButton
import androidx.compose.material3.ToggleButtonDefaults
import androidx.compose.material3.ToggleButtonShapes
import androidx.compose.material3.TooltipAnchorPosition
import androidx.compose.material3.TooltipBox
import androidx.compose.material3.TooltipDefaults
import androidx.compose.material3.rememberTooltipState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.ui.ChoiceButton
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.SectionCard
import dev.harshp.mcpgw.ui.SectionTitle
import dev.harshp.mcpgw.ui.Segment
import dev.harshp.mcpgw.ui.SegmentedRow
import dev.harshp.mcpgw.ui.caution
import dev.harshp.mcpgw.ui.fmtDuration
import kotlinx.coroutines.launch

/** What the three settings can do; the computer screen talks to the broker, the UI tests only record the calls. */
data class SudoSettingsActions(
    val remember: (minutes: Int) -> Unit = {},
    val forgetPassword: () -> Unit = {},
    val noAsk: (SudoSettings.NoAsk) -> Unit = {},
    val fixBypass: () -> Unit = {},
    /** Minutes; 0 = off. */
    val trust: (minutes: Int) -> Unit = {},
    val revoke: (ChatGrant) -> Unit = {},
    val revokeAll: () -> Unit = {},
    /** 0.7.2: open the Custom time sheet of one setting. */
    val custom: (Lengths.Kind) -> Unit = {},
    /** 0.7.4 (broker 0.1.6): a choice of "Log back in without asking". */
    val crashNoAsk: (WithoutAsking.Choice) -> Unit = {},
)

/**
 * The three sudo settings of one computer. Each card has its title with an (i) for the full explanation, one line of
 * help, and one connected group: four presets and, on a sudo helper that takes any length (0.1.5), a pencil for Custom
 * (Harsh approved the mockup, 26 Dec 2026). An older helper gets a line saying how to update it instead. [info] is null
 * while the computer has not answered: the choices are then off. [is24h]: the phone's clock.
 */
@Composable
fun SudoSettingsSection(
    info: SudoInfo?,
    grants: Grants?,
    now: Double,
    clock: (Double) -> String,
    actions: SudoSettingsActions,
    grantsFailed: Boolean = false,
    friendly: String = "the computer",
    is24h: Boolean = true,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SettingCard { RememberSetting(info, friendly, actions) }
        SettingCard { NoAskSetting(info, friendly, now, clock, actions, is24h) }
        val trust = info?.trustMinutes
        if (trust != null) SettingCard { TrustSetting(info, friendly, trust, grants, grantsFailed, now, actions) }
        val crash = info?.crashBypass
        if (crash != null) SettingCard { CrashNoAskSetting(info, crash, friendly, now, clock, actions) }
    }
}

@Composable
private fun SettingCard(content: @Composable ColumnScope.() -> Unit) {
    SectionCard {
        content()
        Spacer(Modifier.height(12.dp))
    }
}

/** A ListItem that sits on its card's tone, not on its own. */
@Composable
private fun onCard() = ListItemDefaults.colors(containerColor = Color.Transparent)

/** Title (titleMedium) with the (i) for the full text in a rich tooltip, then the one line of help (Q5). */
@Composable
private fun SettingHeader(title: String, line: String, help: String) {
    val tip = rememberTooltipState(isPersistent = true)
    val scope = rememberCoroutineScope()
    Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(start = 16.dp, top = 8.dp, end = 4.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, modifier = Modifier.weight(1f, fill = false))
        TooltipBox(
            positionProvider = TooltipDefaults.rememberTooltipPositionProvider(TooltipAnchorPosition.Above),
            tooltip = {
                // a step lighter than the cards behind it, so it reads as on top (dark theme has no visible shadow)
                RichTooltip(
                    title = { Text(title) },
                    colors = TooltipDefaults.richTooltipColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHighest),
                ) { Text(help, style = MaterialTheme.typography.bodyMedium) }
            },
            state = tip,
        ) {
            IconButton(onClick = { scope.launch { tip.show() } }, shapes = IconButtonDefaults.shapes()) {
                Icon(Icons.Outlined.Info, "About: $title", tint = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
    Note(line, Modifier.testTag("line:$title"))
}

@Composable
private fun Note(text: String, modifier: Modifier = Modifier) {
    Text(
        text, style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
        modifier = modifier.padding(start = 16.dp, end = 16.dp, bottom = 8.dp),
    )
}

/** The pencil at the end of a duration group; [selected] while a value of the user's own is in effect. */
private class CustomButton(
    val tag: String, val about: String, val selected: Boolean, val risk: Boolean, val onClick: () -> Unit,
)

/** Padding tightened so that five fit in one row at the app's own text size (Harsh, 26 Dec 11:48). */
private val ButtonInset = 4.dp
private val GroupInset = 12.dp
private val PencilWidth = 48.dp

/**
 * The connected button group (M3 Expressive): the presets and the pencil in one row, the presets each the same width,
 * the selected one morphs to full round. Only when a label would not fit on one line (large font sizes) it becomes two
 * rows: three presets, then the rest and "Custom" spelled out.
 */
@Composable
private fun <T> DurationGroup(
    items: List<T>,
    label: (T) -> String,
    selected: (T) -> Boolean,
    enabled: Boolean,
    onClick: (T) -> Unit,
    tag: (T) -> String,
    custom: CustomButton?,
    spoken: (T) -> String = label,
    chosenRisk: (T) -> Boolean = { false },
    danger: (T) -> Boolean = { false },
) {
    val measurer = rememberTextMeasurer()
    val style = MaterialTheme.typography.labelLargeEmphasized
    val density = LocalDensity.current
    val gap = ButtonGroupDefaults.ConnectedSpaceBetween
    BoxWithConstraints(Modifier.fillMaxWidth().padding(horizontal = GroupInset)) {
        val pencil = if (custom != null) PencilWidth + gap else 0.dp
        val each = (maxWidth - pencil - gap * (items.size - 1)) / items.size
        val oneRow = items.all {
            val text = measurer.measure(label(it), style, softWrap = false, maxLines = 1).size.width
            with(density) { text.toDp() } + ButtonInset * 2 <= each
        }
        val rows = if (oneRow) listOf(items) else listOf(items.take(3), items.drop(3))
        Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
            rows.forEachIndexed { r, row ->
                val last = custom?.takeIf { r == rows.lastIndex }
                val count = row.size + if (last != null) 1 else 0
                if (count > 0) Row(
                    horizontalArrangement = Arrangement.spacedBy(gap),
                    // one height for the whole group, also when one label wraps
                    modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Min),
                ) {
                    row.forEachIndexed { i, item ->
                        val words = spoken(item)
                        ChoiceButton(
                            label = label(item), selected = selected(item), enabled = enabled, onClick = { onClick(item) },
                            chosenRisk = chosenRisk(item), danger = danger(item), shapes = connectedShapes(i, count),
                            contentPadding = PaddingValues(horizontal = ButtonInset, vertical = 8.dp),
                            modifier = Modifier.weight(1f).fillMaxHeight().heightIn(min = 48.dp).testTag(tag(item))
                                .semantics { if (words != label(item)) contentDescription = words },
                        )
                    }
                    if (last != null) Pencil(
                        last, enabled, word = !oneRow, shapes = connectedShapes(row.size, count),
                        modifier = (if (oneRow) Modifier.width(PencilWidth) else Modifier.weight(1f))
                            .fillMaxHeight().heightIn(min = 48.dp),
                    )
                }
            }
        }
    }
}

/** The connected group's shape for place [i] of [count]; a button alone keeps the toggle button's own. */
@Composable
private fun connectedShapes(i: Int, count: Int): ToggleButtonShapes? = when {
    count == 1 -> null
    i == 0 -> ButtonGroupDefaults.connectedLeadingButtonShapes()
    i == count - 1 -> ButtonGroupDefaults.connectedTrailingButtonShapes()
    else -> ButtonGroupDefaults.connectedMiddleButtonShapes()
}

/** Green: a brand-green pencil on the green tonal role until chosen, then like any chosen button (amber for a risk). */
@Composable
private fun Pencil(button: CustomButton, enabled: Boolean, word: Boolean, shapes: ToggleButtonShapes?, modifier: Modifier) {
    val colors = MaterialTheme.colorScheme
    val amber = caution
    ToggleButton(
        checked = button.selected,
        onCheckedChange = { button.onClick() },
        enabled = enabled,
        shapes = shapes ?: ToggleButtonDefaults.shapesFor(ButtonDefaults.MinHeight),
        colors = ToggleButtonDefaults.colors(
            containerColor = colors.secondaryContainer, contentColor = colors.primary,
            checkedContainerColor = if (button.risk) amber.caution else colors.primary,
            checkedContentColor = if (button.risk) amber.onCaution else colors.onPrimary,
        ),
        contentPadding = PaddingValues(horizontal = ButtonInset),
        modifier = modifier.testTag(button.tag).semantics { role = Role.RadioButton; contentDescription = button.about },
    ) {
        Icon(Icons.Filled.Edit, null, Modifier.size(20.dp))
        if (word) Text("Custom", style = MaterialTheme.typography.labelLarge, modifier = Modifier.padding(start = 4.dp), maxLines = 1)
    }
}

/** The pencil of one setting; none on a sudo helper that cannot take any length (never a Custom that cannot work). */
private fun customButton(
    info: SudoInfo?, kind: Lengths.Kind, title: String, own: String?, actions: SudoSettingsActions, risk: Boolean = false,
): CustomButton? = if (info?.customLengths != true) null else CustomButton(
    "custom:${kind.key}", "Custom time for $title" + (own?.let { ", now $it" } ?: ""), own != null, risk,
) { actions.custom(kind) }

/** Under a group: the value of one's own that is in effect, and why there is no Custom here. */
@Composable
private fun DurationLines(info: SudoInfo?, friendly: String, kind: Lengths.Kind, own: String?) {
    if (info == null) return
    if (own != null) Note(
        (if (info.customLengths) "Custom: " else "Set to ") + own, Modifier.testTag("own:${kind.key}").padding(top = 4.dp),
    )
    if (!info.customLengths) Column(Modifier.testTag("oldhelper:${kind.key}").padding(start = 16.dp, top = 4.dp, end = 16.dp, bottom = 8.dp)) {
        val color = MaterialTheme.colorScheme.onSurfaceVariant
        Text(SudoSettings.oldHelperNote(friendly, info.version), style = MaterialTheme.typography.bodyMedium, color = color)
        Text(SudoSettings.SELF_UPDATE, style = MaterialTheme.typography.bodyMedium, color = color, fontFamily = Mono)
    }
}

@Composable
private fun RememberSetting(info: SudoInfo?, friendly: String, actions: SudoSettingsActions) {
    SettingHeader(SudoSettings.REMEMBER_TITLE, SudoSettings.REMEMBER_LINE, SudoSettings.REMEMBER_HELP)
    val own = info?.cacheMinutes?.takeIf { it !in SudoSettings.REMEMBER_CHOICES }?.let { SudoSettings.rememberLabel(it) }
    Column(Modifier.selectableGroup()) {
        DurationGroup(
            SudoSettings.REMEMBER_CHOICES, { SudoSettings.rememberShort(it) }, { info?.cacheMinutes == it }, info != null,
            { actions.remember(it) }, { "remember:$it" },
            customButton(info, Lengths.Kind.REMEMBER, SudoSettings.REMEMBER_TITLE, own, actions),
            spoken = { SudoSettings.rememberLabel(it) },
        )
    }
    DurationLines(info, friendly, Lengths.Kind.REMEMBER, own)
    if (info == null) return
    val line = when {
        !info.cached -> "No password held: the next sudo needs it typed."
        info.bypassOn -> "Password held while not asking."
        info.cacheExpiresIn >= 0 -> "Password held, ${fmtDuration(info.cacheExpiresIn)} left."
        else -> "Password held until restart."
    }
    ListItem(
        colors = onCard(),
        trailingContent = if (info.cached && !info.bypassOn) {
            { TextButton(onClick = actions.forgetPassword, shapes = ButtonDefaults.shapes()) { Text("Forget now") } }
        } else null,
    ) { Text(line, style = MaterialTheme.typography.bodyMedium) }
}

@Composable
private fun NoAskSetting(
    info: SudoInfo?, friendly: String, now: Double, clock: (Double) -> String, actions: SudoSettingsActions, is24h: Boolean,
) {
    SettingHeader(SudoSettings.NOASK_TITLE, SudoSettings.NOASK_LINE, SudoSettings.NOASK_HELP + "\n\n" + SudoSettings.NOASK_EXAMPLE)
    val on = info?.bypassOn == true
    val amber = caution
    // Q1: the same caution row as on Home at the top of the card (no Turn off here: Off is right below).
    if (info != null && on) {
        val ready = info.bypassReady
        SegmentedRow(
            icon = { Icon(Icons.Outlined.Notifications, null, tint = amber.onContainer) },
            headline = "Not asking",
            supporting = HomeText.bypass(info, now, ::fmtDuration, clock),
            container = amber.container, content = amber.onContainer, segment = Segment.ONLY,
            onClick = if (ready) null else actions.fixBypass, onClickLabel = "Fix",
            modifier = Modifier.padding(bottom = 8.dp).testTag("noask:state"),
        )
    }
    val quick = info?.let { SudoSettings.noAskChoices(it) }
        ?: (listOf<SudoSettings.NoAsk>(SudoSettings.NoAsk.Off) + SudoSettings.NOASK_HOURS.map { SudoSettings.NoAsk.Hours(it) } + SudoSettings.NoAsk.NoLimit)
    val selected = info?.let { SudoSettings.noAskSelected(it) }
    // a period that is no preset (the pencil's, or set by an older app): the pencil shows as chosen
    val own = selected?.takeIf { it !in quick }?.let { SudoSettings.noAskLabel(it, is24h).replaceFirstChar(Char::lowercase) }
    Column(Modifier.selectableGroup()) {
        DurationGroup(
            quick, { SudoSettings.noAskLabel(it, is24h) }, { selected == it }, info != null, { actions.noAsk(it) },
            { "noask:" + SudoSettings.noAskLabel(it) },
            customButton(info, Lengths.Kind.NOASK, SudoSettings.NOASK_TITLE, own, actions, risk = true),
            chosenRisk = { it != SudoSettings.NoAsk.Off },
        )
    }
    DurationLines(info, friendly, Lengths.Kind.NOASK, own)
}

/**
 * 0.7.4 (broker 0.1.6): "Log back in without asking", the same pattern as the rows above. No limit is drawn in the error
 * red and the warning line under the row says why, in plain words (Harsh, 26 Dec 13:49 IST). While on, the amber state row
 * at the top says until when, as "Don't ask me for" does. Hidden for an older broker; off while the crash log-in is off.
 */
@Composable
private fun CrashNoAskSetting(
    info: SudoInfo, b: CrashBypass, friendly: String, now: Double, clock: (Double) -> String, actions: SudoSettingsActions,
) {
    SettingHeader(WithoutAsking.TITLE, WithoutAsking.LINE, WithoutAsking.HELP)
    val amber = caution
    if (b.on) SegmentedRow(
        icon = { Icon(Icons.Outlined.Notifications, null, tint = amber.onContainer) },
        headline = "Logs back in without asking",
        supporting = WithoutAsking.state(b, now, ::fmtDuration, clock),
        container = amber.container, content = amber.onContainer, segment = Segment.ONLY,
        modifier = Modifier.padding(bottom = 8.dp).testTag("crashnoask:state"),
    )
    val enabled = info.crashLoginOn || b.on
    val selected = WithoutAsking.selected(b)
    val own = selected.takeIf { it !in WithoutAsking.CHOICES }?.let { WithoutAsking.label(it) }
    Column(Modifier.selectableGroup()) {
        DurationGroup(
            WithoutAsking.CHOICES, { WithoutAsking.label(it) }, { selected == it }, enabled, { actions.crashNoAsk(it) },
            { WithoutAsking.tag(it) },
            customButton(info, Lengths.Kind.CRASH, WithoutAsking.TITLE, own, actions, risk = true)?.takeIf { enabled },
            chosenRisk = { it != WithoutAsking.Choice.Off },
            danger = { it == WithoutAsking.Choice.NoLimit },
            spoken = { if (it == WithoutAsking.Choice.NoLimit) "No limit, dangerous" else WithoutAsking.label(it) },
        )
    }
    if (own != null) Note("Custom: $own", Modifier.testTag("own:crash").padding(top = 4.dp))
    Text(
        WithoutAsking.danger(friendly), style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.error,
        modifier = Modifier.padding(start = 16.dp, top = 8.dp, end = 16.dp).testTag("crashnoask:danger"),
    )
    if (!info.crashLoginOn) Column(Modifier.testTag("crashnoask:needs").padding(start = 16.dp, top = 8.dp, end = 16.dp)) {
        val color = MaterialTheme.colorScheme.onSurfaceVariant
        Text(WithoutAsking.NEEDS_CRASH_LOGIN, style = MaterialTheme.typography.bodyMedium, color = color)
        Text(WithoutAsking.CRASH_LOGIN_ON, style = MaterialTheme.typography.bodyMedium, color = color, fontFamily = Mono)
    }
}

@Composable
private fun TrustSetting(
    info: SudoInfo, friendly: String, minutes: Int, grants: Grants?, failed: Boolean, now: Double, actions: SudoSettingsActions,
) {
    SettingHeader(SudoSettings.TRUST_TITLE, SudoSettings.TRUST_LINE, SudoSettings.TRUST_HELP)
    val own = minutes.takeIf { it !in SudoSettings.TRUST_CHOICES }?.let { SudoSettings.trustLabel(it) }
    Column(Modifier.selectableGroup()) {
        DurationGroup(
            SudoSettings.TRUST_CHOICES, { SudoSettings.trustLabel(it) }, { minutes == it }, true, { actions.trust(it) },
            { "trust:$it" }, customButton(info, Lengths.Kind.TRUST, SudoSettings.TRUST_TITLE, own, actions),
        )
    }
    DurationLines(info, friendly, Lengths.Kind.TRUST, own)
    SectionTitle("Trusted chats", Modifier.padding(top = 4.dp))
    Spacer(Modifier.height(4.dp))
    val list = grants?.grants
    when {
        list == null -> Note(if (failed) SudoSettings.CHATS_FAILED else "Loading...")
        list.isEmpty() -> {
            Text(
                SudoSettings.NO_CHATS, style = MaterialTheme.typography.bodyMedium,
                modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
            )
            Note(SudoSettings.noChatsHow(minutes))
        }
        else -> {
            list.forEach { g ->
                val left = (g.expires - now).toInt().coerceAtLeast(0)
                // L5 (audit): the id never breaks mid-word beside Revoke; a long one is cut in the middle
                ListItem(
                    colors = onCard(),
                    supportingContent = {
                        Text(if (g.paused) "Paused while trust is off · ${fmtDuration(left)} left"
                            else "Trusted for another ${fmtDuration(left)}", style = MaterialTheme.typography.bodyMedium)
                    },
                    trailingContent = {
                        TextButton(onClick = { actions.revoke(g) }, shapes = ButtonDefaults.shapes()) { Text("Revoke") }
                    },
                ) {
                    Text(middleCut(g.chat), fontFamily = Mono, style = MaterialTheme.typography.bodyMedium, maxLines = 1,
                        overflow = TextOverflow.Ellipsis, softWrap = false,
                        modifier = Modifier.semantics { contentDescription = g.chat })
                }
            }
            ListItem(
                colors = onCard(),
                modifier = Modifier.clickable(onClick = actions.revokeAll),
            ) { Text("Revoke all chats", color = MaterialTheme.colorScheme.error, style = MaterialTheme.typography.labelLarge) }
        }
    }
}

/** "claude-code #c12c3e" stays; a longer label keeps its start and its "#id": "claude-…#c12c3e". */
fun middleCut(label: String, max: Int = 22): String {
    if (label.length <= max) return label
    val hash = label.lastIndexOf('#')
    val tail = if (hash >= 0 && label.length - hash <= 10) label.substring(hash) else label.takeLast(7)
    val head = label.take((max - tail.length - 1).coerceAtLeast(3))
    return "$head…$tail"
}
