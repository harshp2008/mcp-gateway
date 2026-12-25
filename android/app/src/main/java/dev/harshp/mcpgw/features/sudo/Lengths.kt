package dev.harshp.mcpgw.features.sudo

import java.util.Calendar
import java.util.TimeZone

/**
 * Q3 (Harsh, 25 Dec 12:13: "the bypass length being a set number... isn't that restrictive?"): any length, or for
 * bypass "until a time", picked in the Custom… sheet; the last one is remembered per computer as an extra chip. The
 * broker checks every value itself (broker 0.1.5); the check here only gives the message before sending. Pure.
 */
object Lengths {
    /** The three settings, with the range the broker accepts for a custom value (minutes). */
    enum class Kind(val key: String, val min: Int, val max: Int, val rangeText: String) {
        NOASK("noask", 5, 7 * 24 * 60, "5 min to 7 days"),
        TRUST("trust", 1, 7 * 24 * 60, "1 min to 7 days"),
        REMEMBER("remember", 1, 24 * 60, "1 min to 24 h"),
    }

    /** "Until a time" must end at least this far ahead: the broker's 5 min plus the 25 s countdown and a margin. */
    const val UNTIL_MIN_SECONDS = 6 * 60

    /** 45 -> "45 min", 60 -> "1 h", 150 -> "2 h 30 min", 1440 -> "24 h", 1500 -> "1 d 1 h", 4320 -> "3 d". */
    fun label(minutes: Int): String {
        val m = minutes.coerceAtLeast(0)
        val (d, rest) = if (m > 24 * 60) m / (24 * 60) to m % (24 * 60) else 0 to m
        val parts = buildList {
            if (d > 0) add("$d d")
            if (rest / 60 > 0) add("${rest / 60} h")
            if (rest % 60 > 0) add("${rest % 60} min")
        }
        return parts.joinToString(" ").ifEmpty { "0 min" }
    }

    /** The error under the fields, or null when the value is in range. */
    fun check(kind: Kind, minutes: Int?): String? =
        if (minutes == null || minutes < kind.min || minutes > kind.max) "Pick ${kind.rangeText}" else null

    /** The For fields (days, hours, minutes; a blank one is 0). null = not a number. */
    fun parse(days: String, hours: String, minutes: String): Int? {
        fun f(s: String): Long? = s.trim().let { t -> if (t.isEmpty()) 0L else if (t.all(Char::isDigit) && t.length <= 6) t.toLong() else null }
        val d = f(days) ?: return null
        val h = f(hours) ?: return null
        val m = f(minutes) ?: return null
        val total = d * 24 * 60 + h * 60 + m
        return if (total > Int.MAX_VALUE) null else total.toInt()
    }

    /** The next time the clock shows [minuteOfDay] (0..1439) after [now] (epoch s), in [zone]: today, else tomorrow. */
    fun untilEnd(now: Double, minuteOfDay: Int, zone: TimeZone = TimeZone.getDefault()): Double {
        val c = Calendar.getInstance(zone).apply {
            timeInMillis = (now * 1000).toLong()
            set(Calendar.HOUR_OF_DAY, minuteOfDay / 60); set(Calendar.MINUTE, minuteOfDay % 60)
            set(Calendar.SECOND, 0); set(Calendar.MILLISECOND, 0)
        }
        if (c.timeInMillis / 1000.0 <= now) c.add(Calendar.DAY_OF_YEAR, 1)
        return c.timeInMillis / 1000.0
    }

    fun checkUntil(now: Double, end: Double): String? =
        if (end - now < UNTIL_MIN_SECONDS) "Pick a time at least 6 min from now" else null

    /** The minute of the day of an epoch time, in [zone]. */
    fun minuteOfDay(epoch: Double, zone: TimeZone = TimeZone.getDefault()): Int {
        val c = Calendar.getInstance(zone).apply { timeInMillis = (epoch * 1000).toLong() }
        return c.get(Calendar.HOUR_OF_DAY) * 60 + c.get(Calendar.MINUTE)
    }

    /** "18:00" or "6:00 PM" for a minute of the day. */
    fun clockOf(minuteOfDay: Int, is24h: Boolean): String {
        val h = minuteOfDay / 60
        val m = "%02d".format(minuteOfDay % 60)
        if (is24h) return "%02d:%s".format(h, m)
        val h12 = if (h % 12 == 0) 12 else h % 12
        return "$h12:$m " + if (h < 12) "AM" else "PM"
    }

    // ---------------------------------------------------------------- the remembered custom value

    sealed interface Custom {
        data class For(val minutes: Int) : Custom
        data class Until(val minuteOfDay: Int) : Custom
    }

    fun encode(c: Custom): String = when (c) {
        is Custom.For -> "m:${c.minutes}"
        is Custom.Until -> "u:${c.minuteOfDay}"
    }

    fun decode(s: String?): Custom? {
        if (s == null || s.length < 3 || s[1] != ':') return null
        val n = s.substring(2).toIntOrNull() ?: return null
        return when (s[0]) {
            'm' -> if (n > 0) Custom.For(n) else null
            'u' -> if (n in 0..1439) Custom.Until(n) else null
            else -> null
        }
    }

    /** Preferences key: one remembered value per setting per computer. */
    fun prefKey(device: String, kind: Kind) = "custom.$device.${kind.key}"

    fun customLabel(c: Custom, is24h: Boolean): String = when (c) {
        is Custom.For -> label(c.minutes)
        is Custom.Until -> "Until " + clockOf(c.minuteOfDay, is24h)
    }

    /** What the broker said, word for word, after the computer's name; a network failure says nothing changed. */
    fun brokerError(friendly: String, error: String?): String =
        if (error == null || error.startsWith("network")) "Couldn't reach $friendly. Nothing changed."
        else "$friendly said: $error"
}
