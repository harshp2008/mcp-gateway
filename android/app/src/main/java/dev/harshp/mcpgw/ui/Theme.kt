package dev.harshp.mcpgw.ui

import android.os.Handler
import android.os.Looper
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.luminance
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import android.content.Context
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

// Harsh's signature look, taken from UScreen Pro (0.7.0): emerald on green-tinted surfaces, small corners, no
// gradients or elevation shadows. Colours: UScreen android/app/src/main/java/com/uscreen/ui/Theme.kt (DarkPalette,
// LightPalette and colorScheme()), which mirrors uscreen-pro-gui/src/index.css. A fixed scheme: the wallpaper-based
// Material You colours used before 0.7.0 turned the app blue.
private val LightScheme = lightColorScheme(
    primary = Color(0xFF047857), onPrimary = Color(0xFFFFFFFF),
    primaryContainer = Color(0xFFDCEDE3), onPrimaryContainer = Color(0xFF0B2A1D),
    secondary = Color(0xFF0B2A1D), onSecondary = Color(0xFFFFFFFF),
    secondaryContainer = Color(0xFFC9EBD9), onSecondaryContainer = Color(0xFF0B2A1D),
    tertiary = Color(0xFF1B6B3A), onTertiary = Color(0xFFFFFFFF),
    tertiaryContainer = Color(0xFFC9EBD9), onTertiaryContainer = Color(0xFF0B2A1D),
    background = Color(0xFFF5FBF7), onBackground = Color(0xFF141D1B),
    surface = Color(0xFFF5FBF7), onSurface = Color(0xFF141D1B),
    surfaceVariant = Color(0xFFD4E7E0), onSurfaceVariant = Color(0xFF3A4A45),
    surfaceContainerLowest = Color(0xFFFFFFFF), surfaceContainerLow = Color(0xFFECF6F1),
    surfaceContainer = Color(0xFFE6F0EC), surfaceContainerHigh = Color(0xFFDDEBE5),
    surfaceContainerHighest = Color(0xFFD4E7E0),
    outline = Color(0xFF6B7C75), outlineVariant = Color(0xFFB8CBC4),
    error = Color(0xFFBA1A1A), onError = Color(0xFFFFFFFF),
    errorContainer = Color(0xFFFFDAD6), onErrorContainer = Color(0xFF410002),
)
private val DarkScheme = darkColorScheme(
    primary = Color(0xFF34D399), onPrimary = Color(0xFF00382A),
    primaryContainer = Color(0xFF183F2C), onPrimaryContainer = Color(0xFFCFE9DB),
    secondary = Color(0xFFCFE9DB), onSecondary = Color(0xFF0B2A1D),
    secondaryContainer = Color(0xFF2F4A3C), onSecondaryContainer = Color(0xFFCFE9DB),
    tertiary = Color(0xFF8FD6A3), onTertiary = Color(0xFF0B2A1D),
    tertiaryContainer = Color(0xFF2F4A3C), onTertiaryContainer = Color(0xFFCFE9DB),
    background = Color(0xFF0C1513), onBackground = Color(0xFFDBE5E0),
    surface = Color(0xFF0C1513), onSurface = Color(0xFFDBE5E0),
    surfaceVariant = Color(0xFF3A4A45), onSurfaceVariant = Color(0xFFB8CBC4),
    surfaceContainerLowest = Color(0xFF0C1513), surfaceContainerLow = Color(0xFF141D1B),
    surfaceContainer = Color(0xFF18211F), surfaceContainerHigh = Color(0xFF232E2B),
    surfaceContainerHighest = Color(0xFF3A4A45),
    outline = Color(0xFF85968F), outlineVariant = Color(0xFF3A4A45),
    error = Color(0xFFFFB4AB), onError = Color(0xFF690005),
    errorContainer = Color(0xFF93000A), onErrorContainer = Color(0xFFFFDAD6),
)

// UScreen's radius scale (4, 6, 8, 12).
private val GatewayShapes = Shapes(
    extraSmall = RoundedCornerShape(4.dp),
    small = RoundedCornerShape(6.dp),
    medium = RoundedCornerShape(8.dp),
    large = RoundedCornerShape(12.dp),
    extraLarge = RoundedCornerShape(12.dp),
)

// UScreen's type: the system sans (Roboto), medium-weight titles, its compact size scale.
private val GatewayType = Typography().let { t ->
    fun TextStyle.sans(size: Int, weight: FontWeight, line: Int) =
        copy(fontSize = size.sp, fontWeight = weight, lineHeight = line.sp)
    t.copy(
        headlineSmall = t.headlineSmall.copy(fontWeight = FontWeight.Medium),
        headlineMedium = t.headlineMedium.copy(fontWeight = FontWeight.Medium),
        titleLarge = t.titleLarge.sans(20, FontWeight.Medium, 28),
        titleMedium = t.titleMedium.sans(14, FontWeight.Medium, 20),
        titleSmall = t.titleSmall.sans(12, FontWeight.Medium, 16),
        bodyLarge = t.bodyLarge.sans(14, FontWeight.Normal, 20),
        bodyMedium = t.bodyMedium.sans(12, FontWeight.Normal, 16),
        bodySmall = t.bodySmall.sans(11, FontWeight.Normal, 16),
        labelLarge = t.labelLarge.sans(12, FontWeight.Medium, 16),
        labelMedium = t.labelMedium.sans(11, FontWeight.Medium, 16),
        labelSmall = t.labelSmall.sans(10, FontWeight.Medium, 14),
    )
}

val Mono = FontFamily.Monospace

@Composable
fun GatewayTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = if (dark) DarkScheme else LightScheme, typography = GatewayType,
        shapes = GatewayShapes, content = content)
}

/** Status colours, from the same palette (UScreen's success and warning tones). */
object StatusColors {
    private val dark @Composable get() = MaterialTheme.colorScheme.surface.luminance() < 0.5f
    val online @Composable get() = if (dark) Color(0xFF8FD6A3) else Color(0xFF1B6B3A)
    val warn @Composable get() = if (dark) Color(0xFFF2C46D) else Color(0xFF7A5900)
    val offline @Composable get() = MaterialTheme.colorScheme.error
    val unknown @Composable get() = MaterialTheme.colorScheme.outline
}

/**
 * One counter that every screen reads, bumped whenever the watcher's pending list, a computer's
 * status or the built-in Tailscale state changes (and on resume), so Compose redraws.
 */
object Live {
    var tick by mutableIntStateOf(0)
        private set
    private val main = Handler(Looper.getMainLooper())
    fun bump() { if (Looper.myLooper() == Looper.getMainLooper()) tick++ else main.post { tick++ } }
}

/**
 * 0.5.1: call this at the top of every composable that shows something Compose cannot see change
 * (a permission, the battery exemption, saved data, the Tailscale node). It reads [Live.tick] in
 * the CALLER's recompose scope, so that composable redraws on every bump.
 *
 * Why each composable needs it: with Kotlin 2.x (strong skipping) a composable whose parameters did
 * not change is skipped when its parent redraws. NotificationsStep() and BackgroundStep() have no
 * parameters, so they were never redrawn after Allow: the parent read the tick, the steps did not,
 * and "Notifications are off" / "Battery optimisation is on" stayed on screen (0.5.0 bug).
 */
@Composable
@ReadOnlyComposable
fun liveTick(): Int = Live.tick

fun nowSec(): Double = System.currentTimeMillis() / 1000.0

fun fmtTime(epochSec: Double): String =
    SimpleDateFormat("d MMM HH:mm:ss", Locale.getDefault()).format(Date((epochSec * 1000).toLong()))

/** "just now", "2 min ago", "3 h ago", then "20 Dec 09:12". */
fun fmtAgo(epochSec: Double): String {
    val d = (nowSec() - epochSec).toLong()
    return when {
        d < 45 -> "just now"
        d < 3600 -> "${(d + 30) / 60} min ago"
        d < 6 * 3600 -> "${d / 3600} h ago"
        else -> SimpleDateFormat("d MMM HH:mm", Locale.getDefault()).format(Date((epochSec * 1000).toLong()))
    }
}

/** "12 min", "1 h 5 min", "40 s". */
fun fmtDuration(sec: Int): String = when {
    sec < 60 -> "$sec s"
    sec < 3600 -> "${sec / 60} min"
    else -> "${sec / 3600} h" + (if (sec % 3600 >= 60) " ${(sec % 3600) / 60} min" else "")
}

/** "Remember my password for", as it reads after "Password remembered": "for 15 min", "until restart". */
fun windowLabel(minutes: Int): String = when (minutes) {
    0 -> "until restart"
    in 1..59 -> "for $minutes min"
    else -> if (minutes % 60 == 0) "for ${minutes / 60} h" else "for $minutes min"
}

/**
 * v0.4.1: a clock time in the phone's own zone and 12/24-hour setting ("14:05", "2:05 PM");
 * "tomorrow 09:30" or "24 Dec 09:30" when it is not today. Used for "Bypass on, 1 h left, until ...".
 */
fun fmtClock(ctx: Context, epochSec: Double): String {
    val ms = (epochSec * 1000).toLong()
    val time = android.text.format.DateFormat.getTimeFormat(ctx).format(Date(ms))
    val day = Calendar.getInstance().apply { timeInMillis = ms }
    val today = Calendar.getInstance()
    val sameDay = { a: Calendar, b: Calendar -> a.get(Calendar.YEAR) == b.get(Calendar.YEAR) && a.get(Calendar.DAY_OF_YEAR) == b.get(Calendar.DAY_OF_YEAR) }
    if (sameDay(day, today)) return time
    val tomorrow = (today.clone() as Calendar).apply { add(Calendar.DAY_OF_YEAR, 1) }
    if (sameDay(day, tomorrow)) return "tomorrow $time"
    return SimpleDateFormat("d MMM", Locale.getDefault()).format(Date(ms)) + " " + time
}
