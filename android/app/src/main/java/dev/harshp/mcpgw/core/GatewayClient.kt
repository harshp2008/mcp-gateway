package dev.harshp.mcpgw.core

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.URL

/**
 * The one HTTP client of the app. Every feature (sudo now; screen, tools, storage later) talks to
 * a computer through this class, so auth and the tailnet-only rule live in one place.
 *
 * - Sends `Authorization: Bearer <token>` on every request.
 * - Refuses to connect unless the host resolves to a Tailscale address (100.64.0.0/10 or
 *   fd7a:115c:a1e0::/48), because the traffic is plain HTTP and only the tailnet encrypts it.
 * - Must be called off the main thread.
 */
class GatewayClient(val baseUrl: String, private val token: String) {

    class GatewayException(message: String, val http: Int = 0) : IOException(message)

    fun get(path: String, readTimeoutMs: Int = 10_000): JSONObject =
        request("GET", path, null, readTimeoutMs)

    fun post(path: String, body: JSONObject = JSONObject(), readTimeoutMs: Int = 15_000): JSONObject =
        request("POST", path, body, readTimeoutMs)

    private fun request(method: String, path: String, body: JSONObject?, readTimeoutMs: Int): JSONObject {
        val url = URL(baseUrl.trimEnd('/') + path)
        if (url.protocol != "http" && url.protocol != "https") throw GatewayException("Bad URL scheme")
        checkTailnet(url.host)
        val c = url.openConnection() as HttpURLConnection
        try {
            c.requestMethod = method
            c.connectTimeout = 8_000
            c.readTimeout = readTimeoutMs
            c.useCaches = false
            c.instanceFollowRedirects = false
            c.setRequestProperty("Authorization", "Bearer $token")
            c.setRequestProperty("Accept", "application/json")
            if (body != null) {
                val bytes = body.toString().toByteArray(Charsets.UTF_8)
                c.doOutput = true
                c.setRequestProperty("Content-Type", "application/json; charset=utf-8")
                c.setFixedLengthStreamingMode(bytes.size)
                c.outputStream.use { it.write(bytes) }
                bytes.fill(0) // best effort: the body may hold a password
            }
            val code = c.responseCode
            val stream = if (code in 200..299) c.inputStream else c.errorStream
            val text = stream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            if (code == 401 || code == 403) throw GatewayException("Token rejected (HTTP $code)", code)
            val json = try {
                if (text.isBlank()) JSONObject() else JSONObject(text)
            } catch (e: JSONException) {
                throw GatewayException("HTTP $code: reply is not JSON", code)
            }
            if (code !in 200..299) {
                // Keep a JSON error body (e.g. {"error":"wrong_password"}) for the caller.
                if (json.has("error")) {
                    json.put("ok", false)
                    return json
                }
                throw GatewayException("HTTP $code", code)
            }
            return json
        } finally {
            c.disconnect()
        }
    }

    companion object {
        private val okHosts = java.util.concurrent.ConcurrentHashMap<String, Boolean>()

        /** Throws unless every address of [host] is inside Tailscale's ranges. */
        fun checkTailnet(host: String) {
            if (okHosts[host] == true) return
            val addrs = try {
                InetAddress.getAllByName(host)
            } catch (e: Exception) {
                throw GatewayException("Can't resolve $host (is Tailscale on?)")
            }
            if (addrs.isEmpty() || !addrs.all { isTailnetAddress(it) }) {
                throw GatewayException("$host is not a Tailscale address; refusing plain HTTP")
            }
            okHosts[host] = true
        }

        fun isTailnetAddress(a: InetAddress): Boolean {
            val b = a.address
            fun u(i: Int) = b[i].toInt() and 0xff
            return when (b.size) {
                4 -> u(0) == 100 && (u(1) and 0xc0) == 64
                16 -> u(0) == 0xfd && u(1) == 0x7a && u(2) == 0x11 && u(3) == 0x5c && u(4) == 0xa1 && u(5) == 0xe0
                else -> false
            }
        }
    }
}
