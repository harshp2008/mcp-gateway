package dev.harshp.mcpgw.core

import android.content.Context
import android.net.Uri
import android.os.Build
import android.util.Log
import org.json.JSONObject
import java.util.concurrent.Callable
import java.util.concurrent.ExecutorCompletionService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/** A gateway computer seen on the tailnet (from some broker's /v1/hello?computers=1). [ip] is "" when unknown. */
data class FoundComputer(val host: String, val name: String, val ip: String = "")

/** The outcome of pairing with a computer. */
sealed class PairResult {
    /** Paired. */
    data class Ok(val device: String) : PairResult()
    /** Not paired, and why. */
    data class Failed(val message: String, val wrongPassword: Boolean = false) : PairResult()
}

/**
 * Finding and pairing computers. Storage is the same as v0.2 (prefs "pairing"/"seeds" plus the
 * paired devices' hosts), so an upgrade keeps everything.
 */
object Discovery {
    private const val PORT = 8768

    /** Hosts that may know the other computers: ones typed before and the paired ones. */
    fun seeds(ctx: Context): MutableSet<String> {
        val p = ctx.getSharedPreferences("pairing", Context.MODE_PRIVATE)
        val set = (p.getStringSet("seeds", emptySet()) ?: emptySet()).toMutableSet()
        DeviceStore.all(ctx).forEach { set.add(Uri.parse(it.baseUrl).host ?: "") }
        set.remove("")
        return set
    }

    /** Remember one. */
    fun addSeed(ctx: Context, host: String) {
        val h = cleanHost(host)
        if (h.isEmpty()) return
        val p = ctx.getSharedPreferences("pairing", Context.MODE_PRIVATE)
        p.edit().putStringSet("seeds", seeds(ctx).apply { add(h) }).apply()
    }

    /** Reduce pasted text to a host name. */
    fun cleanHost(s: String) = s.trim().removePrefix("http://").removePrefix("mcpgw-pair://")
        .substringBefore('/').substringBefore('?').let { if (it.startsWith("[")) it else it.substringBefore(':') }

    /** A computer's name as shown. */
    fun friendly(n: String) = PairList.friendly(n)

    /** A paired computer's host name. */
    fun hostOf(d: Device): String = Uri.parse(d.baseUrl).host ?: ""

    /**
     * Blocking; call off the main thread. Waits up to 15 s for the built-in Tailscale node to leave
     * STARTING, then asks, all at once with short timeouts, every online computer of the same
     * Tailscale user that the node sees, plus the seeds (0.5.2; before, only the seeds, which a
     * fresh install does not have, so the list was always empty). Returns in about 30 s at most
     * (15 s for a starting node, 15 s for the answers). [onPartial] gets the list so far, on a
     * worker thread, each time an answer adds to it, so the first computers show in about a
     * second while a silent one is still timing out.
     */
    fun find(ctx: Context, onPartial: ((PairList.Result) -> Unit)? = null): PairList.Result {
        var w = 0
        while (EmbeddedTailnet.enabled && EmbeddedTailnet.phase == EmbeddedTailnet.Phase.STARTING && w < 30) {
            Thread.sleep(500); w++
        }
        val node = nodeState()
        val peers = if (node == PairList.Node.CONNECTED) EmbeddedTailnet.peers() else emptyList()
        val targets = PairList.targets(peers, seeds(ctx))
        val answers = ask(targets) { soFar ->
            if (onPartial != null) {
                val partial = PairList.result(node, peers, soFar)
                if (partial.computers.isNotEmpty()) onPartial(partial)
            }
        }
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
    private fun ask(targets: List<String>, progress: (Map<String, HelloReply?>) -> Unit): Map<String, HelloReply?> {
        if (targets.isEmpty()) return emptyMap()
        val pool = Executors.newFixedThreadPool(minOf(8, targets.size)) { r -> Thread(r, "find").apply { isDaemon = true } }
        val done = ExecutorCompletionService<Pair<String, HelloReply?>>(pool)
        val answers = LinkedHashMap<String, HelloReply?>()
        targets.forEach { answers[it] = null }
        return try {
            for (h in targets) done.submit(Callable {
                h to try {
                    HelloReply.parse(GatewayClient("http://${hostPart(h)}:$PORT", "", connectTimeoutMs = 3_000).get("/v1/hello?computers=1", 6_000))
                } catch (e: Exception) {
                    Log.w("mcpgw", "hello failed: ${e.javaClass.simpleName}")
                    null
                }
            })
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15)
            repeat(targets.size) {
                val left = deadline - System.nanoTime()
                val f = if (left > 0) done.poll(left, TimeUnit.NANOSECONDS) else null
                    ?: return answers // the rest did not answer in time: counted as not gateway computers
                val (h, r) = runCatching { f.get() }.getOrNull() ?: return@repeat
                answers[h] = r
                if (r != null) progress(answers.toMap())
            }
            answers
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
