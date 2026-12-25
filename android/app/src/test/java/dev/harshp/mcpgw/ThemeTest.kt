package dev.harshp.mcpgw

import androidx.compose.material3.ColorScheme
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.TextStyle
import dev.harshp.mcpgw.ui.DarkScheme
import dev.harshp.mcpgw.ui.GatewayType
import dev.harshp.mcpgw.ui.LightScheme
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.7.1: the sizes Harsh asked for after reading 0.7.0 on the phone, and WCAG AA contrast in light and dark. */
class ThemeTest {
    private fun assertAtLeast(sp: Int, name: String, s: TextStyle) {
        assertTrue("$name is not in sp", s.fontSize.isSp)
        assertTrue("$name is ${s.fontSize.value} sp, under $sp", s.fontSize.value >= sp)
    }

    @Test fun bodyAndSubtitlesAreAtLeast16sp() {
        assertAtLeast(16, "bodyLarge", GatewayType.bodyLarge)
        assertAtLeast(16, "titleMedium", GatewayType.titleMedium)
    }

    /** Every role the app or a Material component can pick: nothing is smaller than 14 sp. */
    @Test fun noRoleIsUnder14sp() = with(GatewayType) {
        listOf(
            displayLarge, displayMedium, displaySmall, headlineLarge, headlineMedium, headlineSmall, titleLarge,
            titleMedium, titleSmall, bodyLarge, bodyMedium, bodySmall, labelLarge, labelMedium, labelSmall,
            bodyLargeEmphasized, bodyMediumEmphasized, bodySmallEmphasized, labelLargeEmphasized,
            labelMediumEmphasized, labelSmallEmphasized, titleMediumEmphasized, titleSmallEmphasized,
        ).forEachIndexed { i, s -> assertAtLeast(14, "role #$i", s) }
    }

    private fun ratio(a: Color, b: Color): Float {
        val hi = maxOf(a.luminance(), b.luminance())
        val lo = minOf(a.luminance(), b.luminance())
        return (hi + 0.05f) / (lo + 0.05f)
    }

    private fun check(name: String, c: ColorScheme) {
        val surfaces = listOf(
            "surface" to c.surface, "surfaceContainerLow" to c.surfaceContainerLow,
            "surfaceContainer" to c.surfaceContainer, "surfaceContainerHigh" to c.surfaceContainerHigh,
            "surfaceContainerHighest" to c.surfaceContainerHighest,
        )
        // Main text, secondary text, section titles and messages, error text: on every surface a card or dialog uses.
        val pairs = surfaces.flatMap { (s, bg) ->
            listOf("onSurface on $s" to (c.onSurface to bg), "onSurfaceVariant on $s" to (c.onSurfaceVariant to bg))
        } + surfaces.take(4).flatMap { (s, bg) ->
            listOf("primary on $s" to (c.primary to bg), "error on $s" to (c.error to bg))
        } + listOf(
            "onPrimary" to (c.onPrimary to c.primary), "onError" to (c.onError to c.error),
            "onPrimaryContainer" to (c.onPrimaryContainer to c.primaryContainer),
            "onSecondaryContainer" to (c.onSecondaryContainer to c.secondaryContainer),
            "onErrorContainer" to (c.onErrorContainer to c.errorContainer),
            "inverseOnSurface" to (c.inverseOnSurface to c.inverseSurface),
        )
        val low = pairs.map { (n, p) -> n to ratio(p.first, p.second) }.filter { it.second < 4.5f }
        assertTrue("$name under 4.5:1: $low", low.isEmpty())
    }

    /** 0.7.2 (Q1): the amber caution role, as text on its fills and on the surfaces of cards and dialogs. */
    private fun checkCaution(name: String, a: dev.harshp.mcpgw.ui.CautionColors, c: ColorScheme) {
        val pairs = listOf(
            "onCaution on caution" to (a.onCaution to a.caution),
            "onContainer on container" to (a.onContainer to a.container),
        ) + listOf(c.surface, c.surfaceContainerLow, c.surfaceContainer, c.surfaceContainerHigh, c.surfaceContainerHighest)
            .mapIndexed { i, bg -> "caution on surface #$i" to (a.caution to bg) }
        val low = pairs.map { (n, p) -> n to ratio(p.first, p.second) }.filter { it.second < 4.5f }
        assertTrue("$name caution under 4.5:1: $low", low.isEmpty())
    }

    @Test fun cautionMeetsAA() {
        checkCaution("light", dev.harshp.mcpgw.ui.LightCaution, LightScheme)
        checkCaution("dark", dev.harshp.mcpgw.ui.DarkCaution, DarkScheme)
    }

    @Test fun lightContrastMeetsAA() = check("light", LightScheme)
    @Test fun darkContrastMeetsAA() = check("dark", DarkScheme)
}
