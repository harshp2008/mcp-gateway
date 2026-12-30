@file:OptIn(ExperimentalMaterial3Api::class, ExperimentalMaterial3ExpressiveApi::class)

package dev.harshp.mcpgw.features.sudo

import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.materialIcon
import androidx.compose.material.icons.materialPath
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ButtonGroupDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.FilledTonalIconButton
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButtonDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TimeInput
import androidx.compose.material3.TimePicker
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.material3.rememberTimePickerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberUpdatedState
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.ui.ChoiceButton
import kotlinx.coroutines.delay

/** material-icons-core has no minus sign. */
private val Minus: ImageVector = materialIcon("Filled.Minus") {
    materialPath { moveTo(19f, 13f); horizontalLineTo(5f); verticalLineToRelative(-2f); horizontalLineToRelative(14f); close() }
}

/** How long a held + or − waits before it repeats, and how fast it then goes. */
private const val HOLD_MS = 500L
private const val REPEAT_MS = 100L

/**
 * The "Custom time" bottom sheet (Harsh approved the mockup, 26 Dec 11:46): tonal cards for days (where the range
 * passes a day), hours and minutes, each with + above and − below a very large number, and one button that says what
 * it sets. "Don't ask me for" can also run until a clock time (M3 TimePicker; an earlier time means tomorrow). The
 * app's own range check gives the message; the broker has the last word ([error] is what it said). [onSet] gets the
 * value; the sheet stays open until the caller closes it.
 */
@Composable
fun CustomLengthSheet(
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
    val sheet = rememberModalBottomSheetState(skipPartiallyExpanded = true)
    ModalBottomSheet(onDismissRequest = { if (!busy) onDismiss() }, sheetState = sheet, modifier = Modifier.testTag("custom-sheet")) {
        CustomLengthContent(kind, now, is24h, clock, error, busy, onSet, start)
    }
}

/** The sheet's content; opens on [start] (the value set last), else 1 hour. */
@Composable
fun CustomLengthContent(
    kind: Lengths.Kind,
    now: Double,
    is24h: Boolean,
    clock: (Double) -> String,
    error: String?,
    busy: Boolean,
    onSet: (Lengths.Custom) -> Unit,
    start: Lengths.Custom? = null,
) {
    val first = Lengths.parts(kind, ((start as? Lengths.Custom.For)?.minutes ?: 60).coerceIn(kind.min, kind.max))
    val startUntil = (start as? Lengths.Custom.Until)?.minuteOfDay
    var until by remember { mutableStateOf(startUntil != null && kind == Lengths.Kind.NOASK) }
    var days by remember { mutableStateOf(first.first.toString()) }
    var hours by remember { mutableStateOf(first.second.toString()) }
    var mins by remember { mutableStateOf(first.third.toString()) }
    val time = rememberTimePickerState(initialHour = (startUntil ?: 18 * 60) / 60, initialMinute = (startUntil ?: 0) % 60, is24Hour = is24h)

    val total = Lengths.parse(if (kind.hasDays) days else "", hours, mins)
    val forError = Lengths.check(kind, total)
    val end = Lengths.untilEnd(now, time.hour * 60 + time.minute)
    val untilError = Lengths.checkUntil(now, end)
    val valid = if (until) untilError == null else forError == null
    /** Move one part of the time up or down. */
    fun step(part: Lengths.Part, up: Boolean) {
        val next = Lengths.parts(kind, Lengths.step(kind, Lengths.parse(days, hours, mins) ?: 0, part, up))
        days = next.first.toString(); hours = next.second.toString(); mins = next.third.toString()
    }
    /** Would that change anything? */
    fun canStep(part: Lengths.Part, up: Boolean) = !busy && Lengths.step(kind, total ?: 0, part, up) != total

    Column(
        Modifier.fillMaxWidth().verticalScroll(rememberScrollState()).padding(start = 24.dp, end = 24.dp, bottom = 24.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text("Custom time", style = MaterialTheme.typography.titleLarge)
        Text(
            when (kind) {
                Lengths.Kind.NOASK -> SudoSettings.NOASK_TITLE
                Lengths.Kind.TRUST -> SudoSettings.TRUST_TITLE
                Lengths.Kind.REMEMBER -> SudoSettings.REMEMBER_TITLE
                Lengths.Kind.CRASH -> WithoutAsking.TITLE
            },
            style = MaterialTheme.typography.bodyMedium, color = MaterialTheme.colorScheme.onSurfaceVariant,
            textAlign = TextAlign.Center,
        )
        if (kind == Lengths.Kind.NOASK) Row(horizontalArrangement = Arrangement.spacedBy(ButtonGroupDefaults.ConnectedSpaceBetween)) {
            ChoiceButton("For", !until, { until = false }, shapes = ButtonGroupDefaults.connectedLeadingButtonShapes(),
                modifier = Modifier.weight(1f).heightIn(min = 48.dp).testTag("sheet:for"))
            ChoiceButton("Until", until, { until = true }, shapes = ButtonGroupDefaults.connectedTrailingButtonShapes(),
                modifier = Modifier.weight(1f).heightIn(min = 48.dp).testTag("sheet:until"))
        }
        if (!until) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                for ((part, value) in listOf(Lengths.Part.DAYS to days, Lengths.Part.HOURS to hours, Lengths.Part.MINUTES to mins)) {
                    if (part == Lengths.Part.DAYS && !kind.hasDays) continue
                    TimeCard(
                        part.word, value,
                        onValue = {
                            when (part) {
                                Lengths.Part.DAYS -> days = it
                                Lengths.Part.HOURS -> hours = it
                                Lengths.Part.MINUTES -> mins = it
                            }
                        },
                        canUp = canStep(part, true), canDown = canStep(part, false), onStep = { up -> step(part, up) },
                        modifier = Modifier.weight(1f),
                    )
                }
            }
        } else if (LocalDensity.current.fontScale >= 1.5f) {
            TimeInput(state = time)      // the dial's numbers run into each other at large font sizes
        } else {
            TimePicker(state = time)
        }
        val shown = error ?: if (until) untilError else forError
        Text(
            shown ?: when {
                until -> "Ends ${clock(end)}"
                kind == Lengths.Kind.NOASK || kind == Lengths.Kind.CRASH -> "Ends ${clock(now + total!! * 60.0)}"
                else -> kind.rangeText.replaceFirstChar { it.uppercase() }
            },
            style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center,
            color = if (shown != null) MaterialTheme.colorScheme.error else MaterialTheme.colorScheme.onSurfaceVariant,
            modifier = Modifier.testTag("sheet:preview"),
        )
        Button(
            enabled = valid && !busy, shapes = ButtonDefaults.shapes(),
            contentPadding = ButtonDefaults.contentPaddingFor(ButtonDefaults.MediumContainerHeight),
            modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight).testTag("sheet:set"),
            onClick = { onSet(if (until) Lengths.Custom.Until(time.hour * 60 + time.minute) else Lengths.Custom.For(total!!)) },
        ) {
            Text(
                when {
                    busy -> "Setting…"
                    !valid -> "Set"
                    until -> "Set until " + Lengths.clockOf(time.hour * 60 + time.minute, is24h)
                    else -> "Set " + Lengths.label(total!!)
                },
                style = MaterialTheme.typography.titleMedium, textAlign = TextAlign.Center,
            )
        }
    }
}

/** One tonal card: + above, the number (also typed), − below, and the unit spelled in full. */
@Composable
private fun TimeCard(
    unit: String,
    value: String,
    onValue: (String) -> Unit,
    canUp: Boolean,
    canDown: Boolean,
    onStep: (up: Boolean) -> Unit,
    modifier: Modifier,
) {
    val big = if (LocalDensity.current.fontScale >= 1.5f) MaterialTheme.typography.displaySmall
        else MaterialTheme.typography.displayLarge
    Surface(shape = MaterialTheme.shapes.large, color = MaterialTheme.colorScheme.surfaceContainerHighest, modifier = modifier) {
        Column(Modifier.padding(vertical = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            StepButton(Icons.Filled.Add, "More $unit", "sheet:$unit:up", canUp) { onStep(true) }
            BasicTextField(
                value = value, onValueChange = { v -> onValue(v.filter(Char::isDigit).take(3)) }, singleLine = true,
                textStyle = big.copy(color = MaterialTheme.colorScheme.onSurface, textAlign = TextAlign.Center),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                cursorBrush = SolidColor(MaterialTheme.colorScheme.primary),
                modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp).testTag("sheet:$unit")
                    .semantics { contentDescription = unit },
            )
            StepButton(Minus, "Less $unit", "sheet:$unit:down", canDown) { onStep(false) }
            Text(unit, style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.onSurfaceVariant, maxLines = 1)
        }
    }
}

/** + or −: one step per tap; held down it repeats until let go or the range ends. */
@Composable
private fun StepButton(icon: ImageVector, description: String, tag: String, enabled: Boolean, onStep: () -> Unit) {
    val source = remember { MutableInteractionSource() }
    val pressed by source.collectIsPressedAsState()
    var repeated by remember { mutableStateOf(false) }
    val step by rememberUpdatedState(onStep)
    val on by rememberUpdatedState(enabled)
    LaunchedEffect(pressed) {
        if (!pressed) return@LaunchedEffect
        repeated = false
        delay(HOLD_MS)
        while (on) {
            repeated = true
            step()
            delay(REPEAT_MS)
        }
    }
    FilledTonalIconButton(
        onClick = { if (!repeated) step(); repeated = false },   // letting go after a hold is not one more step
        enabled = enabled, shapes = IconButtonDefaults.shapes(), interactionSource = source,
        modifier = Modifier.testTag(tag),
    ) { Icon(icon, description) }
}
