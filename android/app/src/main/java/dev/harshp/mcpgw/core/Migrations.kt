package dev.harshp.mcpgw.core

import android.content.Context
import android.util.Log

/**
 * Saved-data schema version (v0.3.1). Pairings ("devices"), saved passwords ("vault" + Android
 * Keystore keys) and app flags ("app") must survive every update. An update signed with the same
 * key (adb install -r, or the v0.4 in-app updater) keeps all of them; this is the one place to
 * change their shape later. Each step must be safe to run twice and must never delete a pairing
 * or a saved password just because it doesn't understand it. Keystore aliases
 * (`mcpgw_pw_<sha256(name)[:12]>` and `..._b`) never change.
 *
 * - 1: 0.1 .. 0.3.0 (no version stored)
 * - 2: 0.3.1: vault may also hold "bpw:<computer>" (bypass copy), "remember:" and "rejected:" flags.
 *   Nothing to convert: 0.3.0 data is read as is.
 * - 3: 0.4.0: new prefs file "updates" (auto, notified, last_check) with defaults that need no
 *   writing; per-chat approval lives on the computers, not on the phone. Nothing to convert.
 *
 * The steps run on a plain [Store] so `app/src/test/.../MigrationsTest.kt` can run them on the JVM.
 */
object Migrations {
    const val CURRENT = 3
    const val PREFS = "app"
    const val KEY = "schema"

    /** Just enough of SharedPreferences for the steps (and for an in-memory test store). */
    interface Store {
        fun getInt(file: String, key: String, def: Int): Int
        fun putInt(file: String, key: String, v: Int)
    }

    /**
     * Runs every step from the stored version up to [CURRENT] and stores the new version.
     * Returns the version now stored. A newer stored version (downgrade) is left alone. A failing
     * step leaves the version where it was so it runs again next start; data is never wiped.
     */
    fun migrate(store: Store, log: (String) -> Unit = {}): Int {
        val from = store.getInt(PREFS, KEY, 1)
        if (from >= CURRENT) return from
        var v = from
        try {
            while (v < CURRENT) {
                when (v) {
                    1 -> { /* 1 -> 2: no-op (new keys only) */ }
                    2 -> { /* 2 -> 3: no-op (new "updates" prefs, defaults are read-time) */ }
                }
                v++
            }
            store.putInt(PREFS, KEY, v)
            log("prefs schema $from -> $v")
            return v
        } catch (e: Exception) {
            log("prefs migration $from -> $CURRENT failed at $v: ${e.javaClass.simpleName}")
            return from
        }
    }

    /** Apply the pending changes to saved data after an update. */
    fun run(ctx: Context) {
        val store = object : Store {
            override fun getInt(file: String, key: String, def: Int) =
                ctx.getSharedPreferences(file, Context.MODE_PRIVATE).getInt(key, def)
            override fun putInt(file: String, key: String, v: Int) {
                ctx.getSharedPreferences(file, Context.MODE_PRIVATE).edit().putInt(key, v).apply()
            }
        }
        migrate(store) { Log.i("mcpgw", it) }
    }
}
