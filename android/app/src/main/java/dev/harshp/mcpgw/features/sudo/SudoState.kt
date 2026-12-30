package dev.harshp.mcpgw.features.sudo

import android.content.Context
import androidx.core.content.edit
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.mutableStateMapOf
import dev.harshp.mcpgw.core.DeviceStore

/** Latest /v1/info per computer, for the screens (Compose state, written on the main thread). */
/** 0.7.2 (Q8): when each computer was last seen online (epoch s), kept across a phone restart. */
object LastOnline {
    private fun prefs(ctx: Context) = ctx.getSharedPreferences("mcpgw.lastonline", Context.MODE_PRIVATE)
    /** Remember when something last happened. */
    fun mark(ctx: Context, name: String, at: Double = System.currentTimeMillis() / 1000.0) {
        prefs(ctx).edit { putString(name, at.toString()) }
    }
    /** That time, or null. */
    fun get(ctx: Context, name: String): Double? = runCatching { prefs(ctx).getString(name, null)?.toDouble() }.getOrNull()
}

/** The last /v1/info of each computer, as screen state. */
object Infos {
    val map = mutableStateMapOf<String, Result<SudoInfo>>()
    private val main = Handler(Looper.getMainLooper())

    /** Ask one computer or all of them again. */
    fun refresh(ctx: Context, only: String? = null) {
        for (d in DeviceStore.all(ctx)) {
            if (only != null && d.name != only) continue
            Thread {
                val r = try {
                    Result.success(SudoApi(d.client()).info())
                } catch (e: Exception) {
                    Result.failure<SudoInfo>(e)
                }
                if (r.isSuccess) LastOnline.mark(ctx, d.name)
                main.post { map[d.name] = r }
            }.start()
        }
    }

    /** Online if /v1/info answered, or the watcher's last long-poll worked. */
    fun online(name: String): Boolean? {
        val r = map[name]
        val w = PendingStore.status(name)
        return when {
            r?.isSuccess == true -> true
            w?.online == true -> true
            r == null && w == null -> null
            else -> false
        }
    }

    /** Why a computer's info could not be read. */
    fun error(name: String): String? =
        map[name]?.exceptionOrNull()?.message ?: PendingStore.status(name)?.takeIf { !it.online }?.error
}
