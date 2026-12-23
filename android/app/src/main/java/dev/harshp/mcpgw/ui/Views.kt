package dev.harshp.mcpgw.ui

import android.content.Context
import android.graphics.Typeface
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** Tiny helpers so the screens can be built in code without XML layouts or AndroidX. */
fun Context.dp(v: Int): Int = (v * resources.displayMetrics.density).toInt()

fun Context.column(): LinearLayout = LinearLayout(this).apply {
    orientation = LinearLayout.VERTICAL
    setPadding(dp(16), dp(16), dp(16), dp(16))
}

fun Context.scroll(child: View): ScrollView = ScrollView(this).apply {
    isFillViewport = true
    addView(child)
}

fun Context.label(text: CharSequence, sp: Float = 16f, bold: Boolean = false, mono: Boolean = false): TextView =
    TextView(this).apply {
        this.text = text
        textSize = sp
        setPadding(0, dp(4), 0, dp(4))
        typeface = when {
            mono && bold -> Typeface.create(Typeface.MONOSPACE, Typeface.BOLD)
            mono -> Typeface.MONOSPACE
            bold -> Typeface.DEFAULT_BOLD
            else -> Typeface.DEFAULT
        }
        setTextIsSelectable(false)
    }

fun Context.button(text: CharSequence, onClick: () -> Unit): Button = Button(this).apply {
    this.text = text
    isAllCaps = false
    setOnClickListener { onClick() }
}

fun nowSec(): Double = System.currentTimeMillis() / 1000.0

fun fmtTime(epochSec: Double): String =
    SimpleDateFormat("d MMM HH:mm:ss", Locale.getDefault()).format(Date((epochSec * 1000).toLong()))
