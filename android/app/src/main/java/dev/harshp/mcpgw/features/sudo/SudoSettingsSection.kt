@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class, ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.outlined.Info
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ButtonGroupDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.FilterChip
import androidx.compose.material3.FilterChipDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.ListItem
import androidx.compose.material3.ListItemDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.RichTooltip
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.TimePicker
import androidx.compose.material3.TooltipAnchorPosition
import androidx.compose.material3.TooltipBox
import androidx.compose.material3.TooltipDefaults
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.material3.rememberTooltipState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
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
    /** 0.7.2: open the Custom… sheet of one setting. */
    val custom: (Lengths.Kind) -> Unit = {},
)

/**
 * The three sudo settings of one computer. 0.7.2 (design review Q3-Q5): each card has its title (16 sp) with an (i)
 * for the full explanation, one line of help (14 sp), a connected group of four quick choices, and a chip row with the
 * remembered custom value and Custom… (broker 0.1.5). [info] is null while the computer has not answered: the
 * choices are then off. [remembered] is the last custom value per setting on this phone. [is24h]: the phone's clock.
 */
@Composable
fun SudoSettingsSection(
    info: SudoInfo?,
    grants: Grants?,
    now: Double,
    clock: (Double) -> String,
    actions: SudoSettingsActions,
    grantsFailed: Boolean = false,
    remembered: Map<Lengths.Kind, Lengths.Custom?> = emptyMap(),
    is24h: Boolean = true,
) {
    Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
        SettingCard { RememberSetting(info, actions, (remembered[Lengths.Kind.REMEMBER] as? Lengths.Custom.For)?.minutes) }
        SettingCard { NoAskSetting(info, now, clock, actions, remembered[Lengths.Kind.NOASK], is24h) }
        val trust = info?.trustMinutes
        if (trust != null) SettingCard {
            TrustSetting(info, trust, grants, grantsFailed, now, actions, (remembered[Lengths.Kind.TRUST] as? Lengths.Custom.For)?.minutes)
        }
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

/**
 * The connected button group (M3 Expressive): the quick choices on one row, each the same width, the selected one
 * morphs to full round. Labels wrap to two lines at a large font size rather than being cut.
 */
@Composable
private fun <T> QuickGroup(
    items: List<T>,
    label: (T) -> String,
    selected: (T) -> Boolean,
    enabled: Boolean,
    onClick: (T) -> Unit,
    tag: (T) -> String,
    chosenRisk: (T) -> Boolean = { false },
) {
    Row(
        horizontalArrangement = Arrangement.spacedBy(ButtonGroupDefaults.ConnectedSpaceBetween),
        // one height for the whole group, also when one label wraps to two lines
        modifier = Modifier.fillMaxWidth().height(IntrinsicSize.Min).padding(horizontal = 16.dp),
    ) {
        items.forEachIndexed { i, item ->
            val shapes = when (i) {
                0 -> ButtonGroupDefaults.connectedLeadingButtonShapes()
                items.lastIndex -> ButtonGroupDefaults.connectedTrailingButtonShapes()
                else -> ButtonGroupDefaults.connectedMiddleButtonShapes()
            }
            ChoiceButton(
                label = label(item), selected = selected(item), enabled = enabled, onClick = { onClick(item) },
                chosenRisk = chosenRisk(item), shapes = shapes,
                modifier = Modifier.weight(1f).fillMaxHeight().heightIn(min = 48.dp).testTag(tag(item)),
            )
        }
    }
}

/** The chip row under the group: extra values (remembered, or in effect elsewhere), then Custom…. */
@Composable
private fun ChipRow(content: @Composable () -> Unit) {
    FlowRow(
        horizontalArrangement = Arrangement.spacedBy(8.dp),
        modifier = Modifier.padding(horizontal = 16.dp, vertical = 4.dp),
    ) { content() }
}

@Composable
private fun ValueChip(label: String, selected: Boolean, enabled: Boolean, tag: String, risk: Boolean = false, onClick: () -> Unit) {
    val amber = caution
    FilterChip(
        selected = selected, onClick = onClick, enabled = enabled, label = { Text(label) },
        colors = if (risk) FilterChipDefaults.filterChipColors(selectedContainerColor = amber.caution, selectedLabelColor = amber.onCaution)
            else FilterChipDefaults.filterChipColors(),
        modifier = Modifier.heightIn(min = 48.dp).testTag(tag),
    )
}

@Composable
private fun CustomChip(kind: Lengths.Kind, enabled: Boolean, actions: SudoSettingsActions) {
    FilterChip(
        selected = false, onClick = { actions.custom(kind) }, enabled = enabled,
        label = { Text("Custom…") },
        leadingIcon = { Icon(Icons.Filled.Edit, null, Modifier.size(FilterChipDefaults.IconSize)) },
        modifier = Modifier.heightIn(min = 48.dp).testTag("custom:${kind.key}"),
    )
}

@Composable
private fun RememberSetting(info: SudoInfo?, actions: SudoSettingsActions, remembered: Int?) {
    SettingHeader(SudoSettings.REMEMBER_TITLE, SudoSettings.REMEMBER_LINE, SudoSettings.REMEMBER_HELP)
    Column(Modifier.selectableGroup()) {
        QuickGroup(
            SudoSettings.REMEMBER_CHOICES, { SudoSettings.rememberLabel(it) }, { info?.cacheMinutes == it }, info != null,
            { actions.remember(it) }, { "remember:$it" },
        )
        val extra = SudoSettings.extraMinutes(SudoSettings.REMEMBER_CHOICES, info?.cacheMinutes, remembered)
        if (extra.isNotEmpty() || info?.customLengths == true) ChipRow {
            extra.forEach { m ->
                ValueChip(SudoSettings.rememberLabel(m), info?.cacheMinutes == m, info != null, "remember:$m") { actions.remember(m) }
            }
            if (info?.customLengths == true) CustomChip(Lengths.Kind.REMEMBER, true, actions)
        }
    }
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
    info: SudoInfo?, now: Double, clock: (Double) -> String, actions: SudoSettingsActions, remembered: Lengths.Custom?, is24h: Boolean,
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
    Column(Modifier.selectableGroup()) {
        QuickGroup(
            quick, { SudoSettings.noAskLabel(it, is24h) }, { selected == it }, info != null, { actions.noAsk(it) },
            { "noask:" + SudoSettings.noAskLabel(it) }, chosenRisk = { it != SudoSettings.NoAsk.Off },
        )
        val extra = info?.let { SudoSettings.noAskExtra(it, remembered) } ?: emptyList()
        if (extra.isNotEmpty() || info?.customLengths == true) ChipRow {
            extra.forEach { c ->
                ValueChip(SudoSettings.noAskLabel(c, is24h), selected == c, info != null, "noask:" + SudoSettings.noAskLabel(c), risk = true) {
                    actions.noAsk(c)
                }
            }
            if (info?.customLengths == true) CustomChip(Lengths.Kind.NOASK, true, actions)
        }
    }
}

@Composable
private fun TrustSetting(
    info: SudoInfo, minutes: Int, grants: Grants?, failed: Boolean, now: Double, actions: SudoSettingsActions, remembered: Int?,
) {
    SettingHeader(SudoSettings.TRUST_TITLE, SudoSettings.TRUST_LINE, SudoSettings.TRUST_HELP)
    Column(Modifier.selectableGroup()) {
        QuickGroup(
            SudoSettings.TRUST_CHOICES, { SudoSettings.trustLabel(it) }, { minutes == it }, true, { actions.trust(it) }, { "trust:$it" },
        )
        val extra = SudoSettings.extraMinutes(SudoSettings.TRUST_CHOICES, minutes, remembered)
        if (extra.isNotEmpty() || info.customLengths) ChipRow {
            extra.forEach { m -> ValueChip(SudoSettings.trustLabel(m), minutes == m, true, "trust:$m") { actions.trust(m) } }
            if (info.customLengths) CustomChip(Lengths.Kind.TRUST, true, actions)
        }
    }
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

// ------------------------------------------------------------------------------------------------ the Custom… sheet

/**
 * Q3's picker: a modal bottom sheet. "For": days / hours / min fields in the style of M3's TimeInput (there is no M3
 * duration picker: deviation D6), with a preview of when it ends. "Until" (bypass only): M3's TimePicker dial; a time
 * earlier than now means tomorrow. The app's own range check gives the message; the broker has the last word
 * ([error] shows what it said). [onSet] gets the value; the sheet stays open until the caller closes it.
 */
@Composable
fun CustomLengthSheet(
    kind: Lengths.Kind,
    friendly: String,
    now: Double,
    is24h: Boolean,
    clock: (Double) -> String,
    error: String?,
    busy: Boolean,
    onSet: (Lengths.Custom) -> Unit,
    onDismiss: () -> Unit,
    start: Lengths.Custom? = null,
) {
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(onDismissRequest = { if (!busy) onDismiss() }, sheetState = sheet, modifier = Modifier.testTag("custom-sheet")) {
        CustomLengthContent(kind, now, is24h, clock, error, busy, onSet, onDismiss, start)
    }
}

/** The sheet's content; opens on [start] (the remembered value), else empty "For". */
@Composable
fun CustomLengthContent(
    kind: Lengths.Kind,
    now: Double,
    is24h: Boolean,
    clock: (Double) -> String,
    error: String?,
    busy: Boolean,
    onSet: (Lengths.Custom) -> Unit,
    onDismiss: () -> Unit,
    start: Lengths.Custom? = null,
) {
    val startFor = (start as? Lengths.Custom.For)?.minutes
    val startUntil = (start as? Lengths.Custom.Until)?.minuteOfDay
    var until by remember { mutableStateOf(startUntil != null && kind == Lengths.Kind.NOASK) }
    fun part(v: Int?) = v?.takeIf { it > 0 }?.toString() ?: ""
    val d0 = if (kind == Lengths.Kind.REMEMBER) 0 else (startFor ?: 0) / 1440
    var days by remember { mutableStateOf(part(d0)) }
    var hours by remember { mutableStateOf(part(startFor?.let { (it - d0 * 1440) / 60 })) }
    var mins by remember { mutableStateOf(part(startFor?.let { it % 60 })) }
    val time = rememberTimePickerState(initialHour = (startUntil ?: 18 * 60) / 60, initialMinute = (startUntil ?: 0) % 60, is24Hour = is24h)
    val title = when (kind) {
        Lengths.Kind.NOASK -> SudoSettings.NOASK_TITLE
        Lengths.Kind.TRUST -> SudoSettings.TRUST_TITLE
        Lengths.Kind.REMEMBER -> SudoSettings.REMEMBER_TITLE
    }
    val minutes = Lengths.parse(days, hours, mins)
    val forError = if (days.isBlank() && hours.isBlank() && mins.isBlank()) null else Lengths.check(kind, minutes)
    val end = Lengths.untilEnd(now, time.hour * 60 + time.minute)
    val untilError = Lengths.checkUntil(now, end)
    val valid = if (until) untilError == null else (minutes != null && Lengths.check(kind, minutes) == null)
    run {
        Column(
            Modifier.verticalScroll(rememberScrollState()).padding(start = 24.dp, end = 24.dp, bottom = 24.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            Text(title, style = MaterialTheme.typography.titleMedium)
            Text(kind.rangeText.replaceFirstChar { it.uppercase() } + if (kind == Lengths.Kind.NOASK) ", or until a time" else "",
                style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
            if (kind == Lengths.Kind.NOASK) Row(horizontalArrangement = Arrangement.spacedBy(ButtonGroupDefaults.ConnectedSpaceBetween)) {
                ChoiceButton("For", !until, { until = false }, shapes = ButtonGroupDefaults.connectedLeadingButtonShapes(),
                    modifier = Modifier.weight(1f).testTag("sheet:for"))
                ChoiceButton("Until", until, { until = true }, shapes = ButtonGroupDefaults.connectedTrailingButtonShapes(),
                    modifier = Modifier.weight(1f).testTag("sheet:until"))
            }
            if (!until) {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.Top) {
                    if (kind != Lengths.Kind.REMEMBER) NumberField(days, { days = it }, "days", Modifier.weight(1f).testTag("sheet:days"))
                    NumberField(hours, { hours = it }, "hours", Modifier.weight(1f).testTag("sheet:hours"))
                    NumberField(mins, { mins = it }, "min", Modifier.weight(1f).testTag("sheet:min"))
                }
                val shown = error ?: forError
                Text(
                    shown ?: minutes?.takeIf { it > 0 }?.let {
                        if (kind == Lengths.Kind.NOASK) "Ends ${clock(now + it * 60.0)}" else Lengths.label(it)
                    } ?: "Pick ${kind.rangeText}",
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (shown != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.testTag("sheet:preview"),
                )
            } else {
                TimePicker(state = time, modifier = Modifier.align(Alignment.CenterHorizontally))
                Text(
                    error ?: untilError ?: "Until ${clock(end)} (${Lengths.label(((end - now) / 60).toInt())})",
                    style = MaterialTheme.typography.bodyMedium,
                    color = if (error != null || untilError != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
                    modifier = Modifier.testTag("sheet:preview"),
                )
            }
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp, Alignment.End)) {
                TextButton(onClick = onDismiss, enabled = !busy, shapes = ButtonDefaults.shapes()) { Text("Cancel") }
                Button(
                    enabled = valid && !busy, shapes = ButtonDefaults.shapes(), modifier = Modifier.testTag("sheet:set"),
                    onClick = {
                        onSet(if (until) Lengths.Custom.Until(time.hour * 60 + time.minute) else Lengths.Custom.For(minutes!!))
                    },
                ) { Text(if (busy) "Setting…" else if (kind == Lengths.Kind.NOASK) "Next" else "Set") }
            }
            Spacer(Modifier.width(1.dp))
        }
    }
}

@Composable
private fun NumberField(value: String, onChange: (String) -> Unit, label: String, modifier: Modifier) {
    OutlinedTextField(
        value = value, onValueChange = { v -> onChange(v.filter(Char::isDigit).take(5)) }, singleLine = true,
        label = { Text(label) },
        textStyle = MaterialTheme.typography.headlineMedium,
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
        modifier = modifier,
    )
}
