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
    /** Whether a computer can be reached, and why not. */
    data class Status(val online: Boolean, val error: String?)

    private val pending = ConcurrentHashMap<String, List<PendingRequest>>()
    private val status = ConcurrentHashMap<String, Status>()
    private val listeners = CopyOnWriteArraySet<() -> Unit>()
    private val main = Handler(Looper.getMainLooper())

    /** Store a computer's waiting requests. */
    fun set(device: String, reqs: List<PendingRequest>) {
        val old = pending.put(device, reqs)
        if (old != reqs) notifyListeners()
    }

    /** Store whether it can be reached. */
    fun setStatus(device: String, online: Boolean, error: String? = null) {
        val s = Status(online, error)
        if (status.put(device, s) != s) notifyListeners()
    }

    /** Drop a computer that was removed from the phone. */
    fun remove(device: String) {
        pending.remove(device); status.remove(device); notifyListeners()
    }

    /** Drop one request locally right after the phone answered it. */
    fun drop(device: String, id: String) {
        pending[device]?.let { list -> pending[device] = list.filter { it.id != id } }
        notifyListeners()
    }

    /** Every waiting request of every computer, oldest first. */
    fun all(): List<Pair<String, PendingRequest>> =
        pending.flatMap { (d, list) -> list.map { d to it } }.sortedBy { it.second.requestedAt }

    /** One request. */
    fun find(device: String, id: String): PendingRequest? = pending[device]?.firstOrNull { it.id == id }

    /** A computer's last known status. */
    fun status(device: String): Status? = status[device]

    /** Be told on the main thread when anything changes. */
    fun addListener(l: () -> Unit) { listeners.add(l) }
    /** Stop being told. */
    fun removeListener(l: () -> Unit) { listeners.remove(l) }

    private fun notifyListeners() = main.post { listeners.forEach { it() } }
}
