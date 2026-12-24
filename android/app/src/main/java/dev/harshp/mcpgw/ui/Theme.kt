package dev.harshp.mcpgw.ui

import android.os.Build
import android.os.Handler
import android.os.Looper
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import android.content.Context
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

// Fallback scheme (phones without Material You, Android 10/11): deep blue + teal.
private val LightFallback = lightColorScheme(
    primary = Color(0xFF2B5BB5), onPrimary = Color.White,
    primaryContainer = Color(0xFFD9E2FF), onPrimaryContainer = Color(0xFF001945),
    secondary = Color(0xFF00696E), secondaryContainer = Color(0xFF9CF0F6),
    tertiary = Color(0xFF7B4E7F), tertiaryContainer = Color(0xFFFFD6FD),
    surface = Color(0xFFFBF8FF), surfaceContainer = Color(0xFFEFEDF4),
    surfaceContainerHigh = Color(0xFFE9E7EF), surfaceContainerHighest = Color(0xFFE3E2E9),
)
private val DarkFallback = darkColorScheme(
    primary = Color(0xFFB0C6FF), onPrimary = Color(0xFF002C70),
    primaryContainer = Color(0xFF0B439B), onPrimaryContainer = Color(0xFFD9E2FF),
    secondary = Color(0xFF80D4DA), secondaryContainer = Color(0xFF004F53),
    tertiary = Color(0xFFEBB5ED), tertiaryContainer = Color(0xFF613766),
    surface = Color(0xFF121318), surfaceContainer = Color(0xFF1E1F25),
    surfaceContainerHigh = Color(0xFF292A2F), surfaceContainerHighest = Color(0xFF33343A),
)

// Expressive-style shapes: big, soft corners.
private val GatewayShapes = Shapes(
    extraSmall = RoundedCornerShape(10.dp),
    small = RoundedCornerShape(14.dp),
    medium = RoundedCornerShape(20.dp),
    large = RoundedCornerShape(28.dp),
    extraLarge = RoundedCornerShape(36.dp),
)

private val Base = Typography()
private val GatewayType = Base.copy(
    displaySmall = Base.displaySmall.copy(fontWeight = FontWeight.SemiBold),
    headlineLarge = Base.headlineLarge.copy(fontWeight = FontWeight.SemiBold),
    headlineMedium = Base.headlineMedium.copy(fontWeight = FontWeight.SemiBold),
    headlineSmall = Base.headlineSmall.copy(fontWeight = FontWeight.SemiBold),
    titleLarge = Base.titleLarge.copy(fontWeight = FontWeight.SemiBold),
    titleMedium = Base.titleMedium.copy(fontWeight = FontWeight.SemiBold),
    labelLarge = Base.labelLarge.copy(fontWeight = FontWeight.SemiBold, fontSize = 15.sp),
)

val Mono = FontFamily.Monospace

@Composable
fun GatewayTheme(content: @Composable () -> Unit) {
    val dark = isSystemInDarkTheme()
    val ctx = LocalContext.current
    val scheme = when {
        Build.VERSION.SDK_INT >= 31 -> if (dark) dynamicDarkColorScheme(ctx) else dynamicLightColorScheme(ctx)
        dark -> DarkFallback
        else -> LightFallback
    }
    MaterialTheme(colorScheme = scheme, typography = GatewayType, shapes = GatewayShapes, content = content)
}

/** Status colours that stay readable on both light and dark surfaces. */
object StatusColors {
    val online @Composable get() = if (isSystemInDarkTheme()) Color(0xFF7DDC8E) else Color(0xFF1E8E3E)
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
 * "tomorrow 09:30" or "24 Dec 09:30" when it is not today. Used for "Bypass on, turns off at ...".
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
