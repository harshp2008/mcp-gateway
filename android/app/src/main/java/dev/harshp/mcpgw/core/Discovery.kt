package dev.harshp.mcpgw.core

import android.content.Context
import android.net.Uri
import android.os.Build
import android.util.Log
import org.json.JSONObject

/** A gateway computer seen on the tailnet (from some broker's /v1/hello?computers=1). */
data class FoundComputer(val host: String, val name: String)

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

    fun friendly(n: String) = n.replace('-', ' ').replace('_', ' ').replaceFirstChar { it.uppercase() }

    fun hostOf(d: Device): String = Uri.parse(d.baseUrl).host ?: ""

    /** Blocking. Waits up to 15 s for the built-in Tailscale node, then asks every seed. */
    fun find(ctx: Context): List<FoundComputer> {
        var w = 0
        while (EmbeddedTailnet.enabled && EmbeddedTailnet.phase == EmbeddedTailnet.Phase.STARTING && w < 30) {
            Thread.sleep(500); w++
        }
        val found = LinkedHashMap<String, String>()
        for (h in seeds(ctx)) {
            try {
                val r = GatewayClient("http://$h:$PORT", "").get("/v1/hello?computers=1", 20_000)
                val arr = r.optJSONArray("computers")
                if (arr != null) for (i in 0 until arr.length()) {
                    val o = arr.optJSONObject(i) ?: continue
                    val host = o.optString("host")
                    if (host.isNotEmpty()) found[host] = o.optString("name").ifEmpty { host }
                }
                if (r.optString("service") == "mcpgw-sudo") found.putIfAbsent(h, r.optString("device", h))
            } catch (e: Exception) {
                Log.w("mcpgw", "hello failed: ${e.javaClass.simpleName}")
            }
        }
        return found.map { (h, n) -> FoundComputer(h, n) }
    }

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
