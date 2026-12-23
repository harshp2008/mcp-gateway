package dev.harshp.mcpgw.features.sudo

import android.os.Handler
import android.os.Looper
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArraySet

/**
 * In-memory state shared by the watcher service and the screens: what each computer has
 * pending and whether its last poll worked. Nothing here is written to disk.
 */
object PendingStore {
    data class Status(val online: Boolean, val error: String?)

    private val pending = ConcurrentHashMap<String, List<PendingRequest>>()
    private val status = ConcurrentHashMap<String, Status>()
    private val listeners = CopyOnWriteArraySet<() -> Unit>()
    private val main = Handler(Looper.getMainLooper())

    fun set(device: String, reqs: List<PendingRequest>) {
        val old = pending.put(device, reqs)
        if (old != reqs) notifyListeners()
    }

    fun setStatus(device: String, online: Boolean, error: String? = null) {
        val s = Status(online, error)
        if (status.put(device, s) != s) notifyListeners()
    }

    fun remove(device: String) {
        pending.remove(device); status.remove(device); notifyListeners()
    }

    /** Drop one request locally right after the phone answered it. */
    fun drop(device: String, id: String) {
        pending[device]?.let { list -> pending[device] = list.filter { it.id != id } }
        notifyListeners()
    }

    fun all(): List<Pair<String, PendingRequest>> =
        pending.flatMap { (d, list) -> list.map { d to it } }.sortedBy { it.second.requestedAt }

    fun find(device: String, id: String): PendingRequest? = pending[device]?.firstOrNull { it.id == id }

    fun status(device: String): Status? = status[device]

    fun addListener(l: () -> Unit) { listeners.add(l) }
    fun removeListener(l: () -> Unit) { listeners.remove(l) }

    private fun notifyListeners() = main.post { listeners.forEach { it() } }
}
