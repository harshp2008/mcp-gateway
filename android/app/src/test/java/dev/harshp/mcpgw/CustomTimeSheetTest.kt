package dev.harshp.mcpgw

import androidx.compose.foundation.layout.Column
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertTextContains
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performTextReplacement
import androidx.compose.ui.test.performTouchInput
import androidx.compose.ui.semantics.SemanticsActions
import androidx.compose.ui.semantics.SemanticsProperties
import androidx.compose.ui.text.TextLayoutResult
import dev.harshp.mcpgw.features.sudo.CustomLengthContent
import dev.harshp.mcpgw.features.sudo.Lengths
import dev.harshp.mcpgw.ui.GatewayTheme
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode

/** The "Custom time" sheet's content at the phone's size (SM-A556E). */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class CustomTimeSheetTest {
    @get:Rule val compose = createComposeRule()

    private val sets = mutableListOf<Lengths.Custom>()
    private var error by mutableStateOf<String?>(null)
    private var busy by mutableStateOf(false)

    private fun show(kind: Lengths.Kind, start: Lengths.Custom? = null) = compose.setContent {
        GatewayTheme(false) {
            Column {
                CustomLengthContent(kind, now = 1_766_750_000.0, is24h = true, clock = { "14:05" }, error = error, busy = busy,
                    onSet = { sets.add(it) }, start = start)
            }
        }
    }

    private fun tag(t: String) = compose.onNodeWithTag(t)
    private fun tap(t: String) = tag(t).performClick()
    private fun button(text: String) = tag("sheet:set").assertTextContains(text)

    @Test fun opensOnOneHourWithTheUnitsSpelledOut() {
        show(Lengths.Kind.NOASK)
        compose.onNodeWithText("Custom time").assertIsDisplayed()
        for (unit in listOf("days", "hours", "minutes")) compose.onNodeWithText(unit).assertIsDisplayed()
        compose.onNodeWithText("min").assertDoesNotExist()
        button("Set 1 h")
        tag("sheet:set").assertIsDisplayed().assertIsEnabled()
    }

    @Test fun thereIsNoDaysCardWhereTheRangeEndsAtADay() {
        show(Lengths.Kind.REMEMBER)
        compose.onNodeWithText("days").assertDoesNotExist()
        compose.onNodeWithText("hours").assertIsDisplayed()
    }

    @Test fun stepsByAnHourAndFiveMinutes() {
        show(Lengths.Kind.TRUST)
        tap("sheet:hours:up"); button("Set 2 h")
        tap("sheet:minutes:up"); button("Set 2 h 5 min")
        tap("sheet:days:up"); button("Set 1 d 2 h 5 min")
        tap("sheet:minutes:down"); tap("sheet:hours:down"); button("Set 1 d 1 h")
        tap("sheet:set")
        assertEquals(listOf<Lengths.Custom>(Lengths.Custom.For(25 * 60)), sets)
    }

    @Test fun theButtonsStopAtTheEndsOfTheRange() {
        show(Lengths.Kind.REMEMBER, Lengths.Custom.For(1440))
        button("Set 24 h")
        tag("sheet:hours:up").assertIsNotEnabled()
        tag("sheet:minutes:up").assertIsNotEnabled()
        tag("sheet:hours:down").assertIsEnabled()
    }

    @Test fun anyMinuteCanBeTypedAndOutOfRangeIsRefused() {
        show(Lengths.Kind.NOASK)
        tag("sheet:minutes").performTextReplacement("47"); button("Set 1 h 47 min")
        tag("sheet:hours").performTextReplacement("0"); tag("sheet:minutes").performTextReplacement("3")
        tag("sheet:set").assertIsNotEnabled()
        tag("sheet:preview").assertTextContains("Pick 5 minutes to 7 days")
        tag("sheet:minutes").performTextReplacement("90"); button("Set 1 h 30 min")
        assertTrue(sets.isEmpty())
    }

    @Test fun opensOnTheValueSetLast() {
        show(Lengths.Kind.NOASK, Lengths.Custom.For(150))
        button("Set 2 h 30 min")
        tag("sheet:preview").assertTextContains("Ends 14:05")
    }

    @Test fun untilATimeSaysTheTime() {
        show(Lengths.Kind.NOASK, Lengths.Custom.Until(18 * 60))
        button("Set until 18:00")
        tap("sheet:set")
        assertEquals(listOf<Lengths.Custom>(Lengths.Custom.Until(18 * 60)), sets)
        tap("sheet:for"); button("Set 1 h")
    }

    @Test fun theBrokersAnswerIsShownAndBusyHoldsTheButtons() {
        show(Lengths.Kind.TRUST)
        error = "Main laptop said: no"
        compose.waitForIdle()
        tag("sheet:preview").assertTextContains("Main laptop said: no")
        busy = true
        compose.waitForIdle()
        button("Setting…")
        tag("sheet:set").assertIsNotEnabled()
        tag("sheet:hours:up").assertIsNotEnabled()
    }

    /** A 360 dp phone at the largest font: every unit is still drawn whole, on one line. */
    @Config(qualifiers = "w360dp-h780dp-480dpi", fontScale = 2.0f)
    @Test fun theUnitsFitANarrowPhoneAtTheLargestFont() {
        show(Lengths.Kind.NOASK)
        for (unit in listOf("days", "hours", "minutes")) {
            val drawn = mutableListOf<TextLayoutResult>()
            compose.onNodeWithText(unit, useUnmergedTree = true).fetchSemanticsNode()
                .config[SemanticsActions.GetTextLayoutResult].action?.invoke(drawn)
            assertEquals(unit, 1, drawn.single().lineCount)
            val r = drawn.single()
            // the word as laid out is no wider than the room it got
            assertTrue("$unit is cut off", r.getLineRight(0) - r.getLineLeft(0) <= r.size.width + 1f)
        }
    }

    /** Held down, + repeats; letting go is not one more step. */
    @Test fun holdingAButtonRepeats() {
        show(Lengths.Kind.TRUST)
        compose.mainClock.autoAdvance = false
        tag("sheet:hours:up").performTouchInput { down(center) }
        compose.mainClock.advanceTimeBy(1_000)
        tag("sheet:hours:up").performTouchInput { up() }
        compose.mainClock.advanceTimeBy(1_000)
        val held = hours()
        assertTrue("1 h + several, got $held", held in 4..9)
        compose.mainClock.advanceTimeBy(2_000)
        assertEquals("stops on release, and letting go adds nothing", held, hours())
    }

    private fun hours() = tag("sheet:hours").fetchSemanticsNode().config[SemanticsProperties.EditableText].text.toInt()
}
