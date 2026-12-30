package dev.harshp.mcpgw.core

import android.content.Context
import android.net.Uri
import org.json.JSONArray
import org.json.JSONObject

/** A paired computer. [name] is unique and is the key everywhere in the app. */
data class Device(val name: String, val baseUrl: String, val token: String) {
    /** An HTTP client for this computer's broker. */
    fun client() = GatewayClient(baseUrl, token)
}

/**
 * Paired computers, in normal SharedPreferences (MODE_PRIVATE, so only this app can read them).
 * androidx.security (EncryptedSharedPreferences) is not in the offline Gradle cache, so it is
 * not used in v0.1. allowBackup=false keeps the tokens out of cloud backups.
 * Passwords are never stored anywhere.
 */
object DeviceStore {
    private const val PREFS = "devices"
    private const val KEY = "list"
    private const val STATE = "state"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** The paired computers. */
    @Synchronized
    fun all(ctx: Context): List<Device> {
        val arr = try {
            JSONArray(prefs(ctx).getString(KEY, "[]"))
        } catch (e: Exception) {
            JSONArray()
        }
        return (0 until arr.length()).mapNotNull {
            val o = arr.optJSONObject(it) ?: return@mapNotNull null
            Device(o.optString("name"), o.optString("url"), o.optString("token"))
        }
    }

    /** One by name. */
    fun get(ctx: Context, name: String): Device? = all(ctx).firstOrNull { it.name == name }

    /** Add or replace one. */
    @Synchronized
    fun put(ctx: Context, d: Device) = save(ctx, all(ctx).filter { it.name != d.name } + d)

    /** Unpair one. */
    @Synchronized
    fun remove(ctx: Context, name: String) {
        save(ctx, all(ctx).filter { it.name != name })
        state(ctx).edit().remove("logmark:$name").apply()
    }

    private fun save(ctx: Context, list: List<Device>) {
        val arr = JSONArray()
        list.forEach { arr.put(JSONObject().put("name", it.name).put("url", it.baseUrl).put("token", it.token)) }
        prefs(ctx).edit().putString(KEY, arr.toString()).apply()
    }

    private fun state(ctx: Context) = ctx.getSharedPreferences(STATE, Context.MODE_PRIVATE)

    /** Newest log time already seen for [name], or -1 if never polled (first poll sets a baseline). */
    fun logMark(ctx: Context, name: String): Double =
        state(ctx).getString("logmark:$name", null)?.toDoubleOrNull() ?: -1.0

    /** Remember how far its history has been seen. */
    fun setLogMark(ctx: Context, name: String, t: Double) =
        state(ctx).edit().putString("logmark:$name", t.toString()).apply()
}

/** Parses `mcpgw-sudo://HOST:8768?device=NAME&token=TOKEN`. */
object Pairing {
    const val SCHEME = "mcpgw-sudo"

    /** Read a mcpgw:// pairing string. */
    fun parse(raw: String): Device {
        val s = raw.trim()
        require(s.startsWith("$SCHEME://")) { "Pairing string must start with $SCHEME://" }
        val uri = Uri.parse(s)
        val host = uri.host?.takeIf { it.isNotBlank() } ?: throw IllegalArgumentException("No host in pairing string")
        val port = if (uri.port > 0) uri.port else 8768
        val token = uri.getQueryParameter("token")?.takeIf { it.isNotBlank() }
            ?: throw IllegalArgumentException("No token in pairing string")
        val name = uri.getQueryParameter("device")?.takeIf { it.isNotBlank() } ?: host
        val h = if (host.contains(':')) "[$host]" else host
        return Device(name, "http://$h:$port", token)
    }
}
