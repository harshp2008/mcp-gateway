package dev.harshp.mcpgw.features.sudo

import android.content.Context
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.mutableStateMapOf
import dev.harshp.mcpgw.core.DeviceStore

/** Latest /v1/info per computer, for the screens (Compose state, written on the main thread). */
object Infos {
    val map = mutableStateMapOf<String, Result<SudoInfo>>()
    private val main = Handler(Looper.getMainLooper())

    fun refresh(ctx: Context, only: String? = null) {
        for (d in DeviceStore.all(ctx)) {
            if (only != null && d.name != only) continue
            Thread {
                val r = try {
                    Result.success(SudoApi(d.client()).info())
                } catch (e: Exception) {
                    Result.failure<SudoInfo>(e)
                }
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

    fun error(name: String): String? =
        map[name]?.exceptionOrNull()?.message ?: PendingStore.status(name)?.takeIf { !it.online }?.error
}
