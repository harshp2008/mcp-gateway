package dev.harshp.mcpgw.core

import android.content.Context
import android.net.Uri
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** A gateway computer seen on the tailnet (from some broker's /v1/hello?computers=1). [ip] is "" when unknown. */
data class FoundComputer(val host: String, val name: String, val ip: String = "")

sealed class PairResult {
    data class Ok(val device: String) : PairResult()
    data class Failed(val message: String, val wrongPassword: Boolean = false) : PairResult()
}

/**
 * Finding and pairing computers. Storage is the same as v0.2 (prefs "pairing"/"seeds" plus the
 * paired devices' hosts), so an upgrade keeps everything.
 */
object Discovery {
    private const val PORT = 8768

    fun seeds(ctx: Context): MutableSet<String> {
        val p = ctx.getSharedPreferences("pairing", Context.MODE_PRIVATE)
        val set = (p.getStringSet("seeds", emptySet()) ?: emptySet()).toMutableSet()
        DeviceStore.all(ctx).forEach { set.add(Uri.parse(it.baseUrl).host ?: "") }
        set.remove("")
        return set
    }

    fun addSeed(ctx: Context, host: String) {
        val h = cleanHost(host)
        if (h.isEmpty()) return
        val p = ctx.getSharedPreferences("pairing", Context.MODE_PRIVATE)
        p.edit().putStringSet("seeds", seeds(ctx).apply { add(h) }).apply()
    }

    fun cleanHost(s: String) = s.trim().removePrefix("http://").removePrefix("mcpgw-pair://")
        .substringBefore('/').substringBefore('?').let { if (it.startsWith("[")) it else it.substringBefore(':') }

    fun friendly(n: String) = PairList.friendly(n)

    fun hostOf(d: Device): String = Uri.parse(d.baseUrl).host ?: ""

    /**
     * Blocking; call off the main thread. Waits up to 15 s for the built-in Tailscale node to leave
     * STARTING, then asks, all at once with short timeouts, every online computer of the same
     * Tailscale user that the node sees, plus the seeds (0.5.2; before, only the seeds, which a
     * fresh install does not have, so the list was always empty). Returns in about 20 s at most.
     */
    fun find(ctx: Context): PairList.Result {
        var w = 0
        while (EmbeddedTailnet.enabled && EmbeddedTailnet.phase == EmbeddedTailnet.Phase.STARTING && w < 30) {
            Thread.sleep(500); w++
        }
        val node = nodeState()
        val peers = if (node == PairList.Node.CONNECTED) EmbeddedTailnet.peers() else emptyList()
        val targets = PairList.targets(peers, seeds(ctx))
        val answers = ask(targets)
        val r = PairList.result(node, peers, answers)
        Log.i("mcpgw", "find: node ${node.name.lowercase()}, ${peers.size} peers, ${targets.size} asked, " +
            "${answers.values.count { it != null }} answered, ${r.computers.size} listed" +
            if (r.why != PairList.Why.NONE) " (${r.why.name.lowercase()})" else "")
        return r
    }

    private fun nodeState(): PairList.Node = when (EmbeddedTailnet.phase) {
        EmbeddedTailnet.Phase.OFF, EmbeddedTailnet.Phase.UNAVAILABLE -> PairList.Node.OFF
        EmbeddedTailnet.Phase.CONNECTED -> PairList.Node.CONNECTED
        EmbeddedTailnet.Phase.NEEDS_SIGN_IN -> PairList.Node.NEEDS_SIGN_IN
        EmbeddedTailnet.Phase.NEEDS_APPROVAL -> PairList.Node.NEEDS_APPROVAL
        EmbeddedTailnet.Phase.STARTING -> PairList.Node.STARTING
        EmbeddedTailnet.Phase.FAILED -> PairList.Node.FAILED
    }

    /** /v1/hello?computers=1 on every target in parallel; null for a target that did not answer as a broker. */
    private fun ask(targets: List<String>): Map<String, HelloReply?> {
        if (targets.isEmpty()) return emptyMap()
        val pool = Executors.newFixedThreadPool(minOf(8, targets.size)) { r -> Thread(r, "find").apply { isDaemon = true } }
        return try {
            val jobs = targets.map { h ->
                Callable {
                    try {
                        HelloReply.parse(GatewayClient("http://${hostPart(h)}:$PORT", "", connectTimeoutMs = 3_000).get("/v1/hello?computers=1", 6_000))
                    } catch (e: Exception) {
                        Log.w("mcpgw", "hello failed: ${e.javaClass.simpleName}")
                        null
                    }
                }
            }
            val done = pool.invokeAll(jobs, 15, TimeUnit.SECONDS)
            targets.zip(done).associate { (h, f) -> h to (if (f.isCancelled) null else runCatching { f.get() }.getOrNull()) }
        } finally {
            pool.shutdownNow()
        }
    }

    /** IPv6 needs brackets in a URL. */
    private fun hostPart(h: String) = if (h.contains(':') && !h.startsWith("[")) "[$h]" else h

    /** Blocking. The password goes out once in the request body and is not kept here. */
    fun pair(ctx: Context, host: String, password: String): PairResult {
        val h = cleanHost(host)
        if (h.isEmpty()) return PairResult.Failed("Type the computer's name")
        return try {
            val base = "http://$h:$PORT"
            val r = GatewayClient(base, "").post(
                "/v1/pair", JSONObject().put("password", password).put("phone", Build.MODEL ?: "phone"), 30_000
            )
            if (r.optBoolean("ok") && r.optString("token").isNotEmpty()) {
                val name = r.optString("device").ifEmpty { h }
                DeviceStore.put(ctx, Device(name, base, r.optString("token")))
                addSeed(ctx, h)
                PairResult.Ok(name)
            } else when (r.optString("error")) {
                "wrong_password" -> PairResult.Failed("Wrong password (${r.optInt("tries_left")} tries left)", true)
                "locked" -> PairResult.Failed("Too many wrong passwords. Try again in ${r.optInt("retry_after") / 60 + 1} min")
                "not_your_tailnet" -> PairResult.Failed("This phone is not signed in to the same Tailscale account")
                "password_needed" -> PairResult.Failed("Type the password", true)
                else -> PairResult.Failed("Pairing failed: " + r.optString("error").ifEmpty { "unknown" })
            }
        } catch (e: Exception) {
            PairResult.Failed("Could not reach $h: ${e.message}")
        }
    }
}
