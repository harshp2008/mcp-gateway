package dev.harshp.mcpgw.core

import android.content.Context
import android.util.Log

/**
 * Saved-data schema version (v0.3.1). Pairings ("devices"), saved passwords ("vault" + Android
 * Keystore keys) and app flags ("app") must survive every update. An update installed with
 * `adb install -r` and signed with the same key keeps all of them; this is the one place to change
 * their shape later. Each step must be safe to run twice and must never delete a pairing or a
 * saved password just because it doesn't understand it.
 *
 * - 1: 0.1 .. 0.3.0 (no version stored)
 * - 2: 0.3.1: vault may also hold "bpw:<computer>" (bypass copy), "remember:" and "rejected:" flags.
 *   Nothing to convert: 0.3.0 data is read as is.
 */
object Migrations {
    const val CURRENT = 2
    private const val PREFS = "app"
    private const val KEY = "schema"

    fun run(ctx: Context) {
        val p = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val from = p.getInt(KEY, 1)
        if (from >= CURRENT) return
        var v = from
        try {
            while (v < CURRENT) {
                when (v) {
                    1 -> { /* 1 -> 2: no-op (new keys only) */ }
                }
                v++
            }
            p.edit().putInt(KEY, v).apply()
            Log.i("mcpgw", "prefs schema $from -> $v")
        } catch (e: Exception) {
            // Leave the version where it was so the step runs again next start; never wipe data.
            Log.w("mcpgw", "prefs migration $from -> $CURRENT failed at $v: ${e.javaClass.simpleName}")
        }
    }
}
