package dev.harshp.mcpgw.core

import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.InetAddress
import java.net.SocketTimeoutException
import java.net.URL

/**
 * The one HTTP client of the app. Every feature (sudo now; screen, tools, storage later) talks to
 * a computer through this class, so auth and the tailnet-only rule live in one place.
 *
 * - Sends `Authorization: Bearer <token>` on every request.
 * - Route 1, the app's own Tailscale node ([EmbeddedTailnet]): while it is connected, a plain
 *   http:// request to a tailnet host (100.64.0.0/10, fd7a:115c:a1e0::/48 or *.ts.net, judged by
 *   text because the node resolves MagicDNS itself) goes to a 127.0.0.1 port that the node carries
 *   over WireGuard to that host. The node refuses targets that are not its peers.
 * - Route 2, the Tailscale app's VPN (as in v0.1), used when route 1 is off, not signed in, or
 *   the connection could not be carried: refuses to connect unless the host resolves to a
 *   Tailscale address, because the traffic is plain HTTP and only the tailnet encrypts it.
 * - A read timeout on route 1 is not retried on route 2 (the request may have reached the
 *   computer already, e.g. a long-poll or an approve).
 * - Must be called off the main thread.
 */
class GatewayClient(
    val baseUrl: String,
    private val token: String,
    /** 0.5.2: discovery asks computers that may not run the broker, so it waits less. */
    private val connectTimeoutMs: Int = 8_000,
    /** Extra request headers (the hub's Tailscale key helper wants `X-Mcpgw-Computer`, docs/TAILSCALE_HUB_KEY.md). */
    private val headers: Map<String, String> = emptyMap(),
) {

    /** A broker call that failed, with the HTTP status if there was one. */
    class GatewayException(message: String, val http: Int = 0) : IOException(message)

    /** GET a JSON object. */
    fun get(path: String, readTimeoutMs: Int = 10_000): JSONObject =
        request("GET", path, null, readTimeoutMs)

    /** POST a JSON object. */
    fun post(path: String, body: JSONObject = JSONObject(), readTimeoutMs: Int = 15_000): JSONObject =
        request("POST", path, body, readTimeoutMs)

    private fun request(method: String, path: String, body: JSONObject?, readTimeoutMs: Int): JSONObject {
        val url = URL(baseUrl.trimEnd('/') + path)
        if (url.protocol != "http" && url.protocol != "https") throw GatewayException("Bad URL scheme")
        var embeddedError: String? = null
        if (url.protocol == "http" && EmbeddedTailnet.isTailnetHost(url.host)) {
            val port = if (url.port > 0) url.port else url.defaultPort
            val local = EmbeddedTailnet.portFor("${url.host}:$port")
            if (local != null) {
                try {
                    return send(URL("http", "127.0.0.1", local, url.file), url.authority, method, body, readTimeoutMs)
                } catch (e: GatewayException) {
                    throw e
                } catch (e: SocketTimeoutException) {
                    throw e
                } catch (e: IOException) {
                    // The node closed the connection without carrying it: try the Tailscale app.
                    embeddedError = EmbeddedTailnet.lastDialError().ifEmpty { e.javaClass.simpleName }
                }
            }
        }
        try {
            checkTailnet(url.host)
            return send(url, null, method, body, readTimeoutMs)
        } catch (e: IOException) {
            if ((e is GatewayException && e.http != 0) || e is SocketTimeoutException) throw e
            val builtIn = embeddedError?.let { "built-in Tailscale: ${EmbeddedTailnet.redact(it)}" }
                ?: if (EmbeddedTailnet.enabled) "built-in Tailscale: ${EmbeddedTailnet.phase.name.lowercase()}" else null
            throw GatewayException(listOfNotNull(builtIn, e.message).joinToString("; "))
        }
    }

    /** One HTTP exchange with [url]. [hostHeader] is the real host:port when [url] is the loopback forward. */
    private fun send(url: URL, hostHeader: String?, method: String, body: JSONObject?, readTimeoutMs: Int): JSONObject {
        val c = url.openConnection() as HttpURLConnection
        try {
            c.requestMethod = method
            c.connectTimeout = connectTimeoutMs
            c.readTimeout = readTimeoutMs
            c.useCaches = false
            c.instanceFollowRedirects = false
            c.setRequestProperty("Authorization", "Bearer $token")
            c.setRequestProperty("Accept", "application/json")
            if (hostHeader != null) c.setRequestProperty("Host", hostHeader)
            headers.forEach { (k, v) -> c.setRequestProperty(k, v) }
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
                throw GatewayException("Can't resolve $host (Tailscale app off?)")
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
