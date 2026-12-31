package dev.harshp.mcpgw.core

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.util.Log
import app.clipsync.tsnet.tsbridge.Host
import app.clipsync.tsnet.tsbridge.Node
import app.clipsync.tsnet.tsbridge.Tsbridge
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.net.NetworkInterface
import java.util.Collections
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.Executors

/**
 * The app's own Tailscale node (built-in Tailscale), so the phone reaches the laptops without the
 * Tailscale app being switched on.
 *
 * Reused from clipsync-lab (android/tsbridge + tailnet/Tailnet.kt, branch feat/embedded-tailscale):
 * the same prebuilt gomobile library `app/libs/tsbridge.aar` (Tailscale's tsnet, userspace
 * networking, no VpnService, so it does not take Android's one VPN slot), and the same Android
 * glue (interface list and default network handed to Go). See NOTICE for the licences.
 *
 * How requests use it: [portFor] gives a 127.0.0.1 port that the Go side carries to one
 * "host:port" on the tailnet. GatewayClient sends the HTTP request there (with the real Host
 * header). The Go side refuses any target that is not a peer of this node, so the loopback port
 * can never reach the open internet.
 *
 * Nothing here logs the sign-in URL. Node keys live in noBackupFilesDir/tailscale (app-private,
 * out of backups, not Keystore-encrypted).
 */
object EmbeddedTailnet {
    private const val TAG = "mcpgw"
    private const val PREFS = "tailnet"

    /** The built-in Tailscale node's state, with its line of text. */
    enum class Phase(val line: String) {
        OFF("Off (uses the Tailscale app if it is on)"),
        UNAVAILABLE("Not available on this phone (needs arm64)"),
        STARTING("Starting..."),
        NEEDS_SIGN_IN("Not signed in. Tap to sign in."),
        NEEDS_APPROVAL("Waiting for approval in the Tailscale admin page"),
        CONNECTED("Connected"),
        FAILED("Failed to start. Tap for options."),
    }

    /** What the node reports. */
    data class Status(
        val state: String = "",
        val authUrl: String = "",
        /** Unix seconds; 0 when the node key does not expire. */
        val keyExpiry: Long = 0,
        val ip: String = "",
        val name: String = "",
        val error: String = "",
        val dialError: String = "",
    ) {
        val machine: String get() = name.substringBefore('.')
        override fun toString() = "Status($state)" // never the sign-in URL

        companion object {
            fun parse(json: String): Status = try {
                val o = JSONObject(json)
                Status(
                    o.optString("state"), o.optString("authUrl"), o.optLong("keyExpiry"), o.optString("ip"),
                    o.optString("name"), o.optString("error"), o.optString("dialError"),
                )
            } catch (e: Exception) {
                Status()
            }
        }
    }

    private lateinit var app: Context
    private val executor = Executors.newSingleThreadExecutor { r -> Thread(r, "tailnet").apply { isDaemon = true } }
    private val listeners = CopyOnWriteArrayList<() -> Unit>()
    private val ports = ConcurrentHashMap<String, Int>()

    @Volatile private var node: Node? = null
    @Volatile var status: Status? = null
        private set
    @Volatile var startError: String? = null
        private set
    @Volatile private var unavailable = false
    private var network: DefaultNetwork? = null
    private var generation = 0

    /** Start it if the setting is on. */
    fun init(ctx: Context) {
        app = ctx.applicationContext
        if (enabled) start()
    }

    private fun prefs() = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    /** On by default. Off: requests go only through the Tailscale app (the v0.1 behaviour). */
    var enabled: Boolean
        get() = prefs().getBoolean("enabled", true)
        set(v) {
            prefs().edit().putBoolean("enabled", v).apply()
            if (v) start() else executor.execute { close() }
        }

    val phase: Phase
        get() {
            val s = status
            return when {
                !enabled -> Phase.OFF
                unavailable -> Phase.UNAVAILABLE
                startError != null -> Phase.FAILED
                s == null -> Phase.STARTING
                s.state == "Running" -> Phase.CONNECTED
                s.state == "NeedsLogin" -> Phase.NEEDS_SIGN_IN
                s.state == "NeedsMachineAuth" -> Phase.NEEDS_APPROVAL
                else -> Phase.STARTING
            }
        }

    /**
     * 0.7.8: the user chose "Keep it on" for key expiry in the Tailscale step. Cleared by a sign-out
     * (a new node starts with the question again).
     */
    var keepKeyExpiry: Boolean
        get() = prefs().getBoolean("keep_key_expiry", false)
        set(v) { prefs().edit().putBoolean("keep_key_expiry", v).apply(); publish() }

    /** 0.7.8: where onboarding's Tailscale step is (TailscaleSetup). */
    val setupStage: TailscaleSetup.Stage
        get() = TailscaleSetup.stage(phase, status?.keyExpiry ?: 0, keepKeyExpiry)

    /** 0.7.8: the host name this device asks for on the tailnet. */
    val myHostname: String get() = nodeHostname(Build.MODEL)

    /**
     * 0.7.8: offline older copies of this device on the tailnet (TailscaleSetup.staleCopies).
     * Blocking like [peers]; call off the main thread.
     */
    fun staleCopies(): List<TailPeer> {
        val all = peers()
        val stale = TailscaleSetup.staleCopies(status?.name.orEmpty(), myHostname, all)
        // Counts only: no names or addresses in the log.
        Log.i(TAG, "tailnet: ${all.size} peers, ${all.count { !it.online }} offline, ${stale.size} older copies of this device")
        return stale
    }

    /** One line for the main screen. */
    fun summary(): String {
        val s = status
        return when (phase) {
            Phase.CONNECTED -> "Signed in as ${s?.machine?.ifEmpty { "?" }}" + (s?.ip?.takeIf { it.isNotEmpty() }?.let { " ($it)" } ?: "")
            Phase.FAILED -> "Failed to start: ${startError.orEmpty()}"
            Phase.NEEDS_SIGN_IN -> if (s?.error?.isNotEmpty() == true) "Not signed in (${redact(s.error)}). Tap to sign in." else Phase.NEEDS_SIGN_IN.line
            else -> phase.line
        }
    }

    /** Be told when the state changes. */
    fun addListener(l: () -> Unit) = listeners.add(l)
    /** Stop being told. */
    fun removeListener(l: () -> Unit) = listeners.remove(l)
    private fun publish() = listeners.forEach { runCatching { it() } }

    /** Bring the node up. */
    fun start() = executor.execute { if (enabled) run() }

    /** 0.5.2: read the node's state again now (SignInReturn's safety net while a sign-in is pending). */
    fun poke() = executor.execute { refresh() }

    /**
     * Loopback port for [target] ("host:port", IPv6 in brackets) while the node is connected,
     * else null. Safe from any thread.
     */
    fun portFor(target: String): Int? {
        if (phase != Phase.CONNECTED) return null
        ports[target]?.let { return it }
        val n = node ?: return null
        synchronized(ports) {
            ports[target]?.let { return it }
            return try {
                n.forward(target).toInt().also { ports[target] = it }
            } catch (e: Exception) {
                Log.w(TAG, "tailnet: cannot forward a target")
                null
            }
        }
    }

    /**
     * 0.5.2: the other nodes this node sees (names, IPs, OS, online, same user), for the computer
     * list. Blocking (up to 3 s in the node); call off the main thread. Empty while not connected,
     * and with an older tsbridge.aar that has no peers().
     */
    fun peers(): List<TailPeer> {
        if (phase != Phase.CONNECTED) return emptyList()
        val n = node ?: return emptyList()
        return try {
            TailPeer.parseList(n.peers())
        } catch (e: Throwable) {
            Log.w(TAG, "tailnet: no peer list (${e.javaClass.simpleName})")
            emptyList()
        }
    }

    /** Last reason the node could not carry a connection (for error messages). */
    fun lastDialError(): String = status?.dialError.orEmpty()

    /**
     * 0.5.1: true while a sign-in waits for its page. The Sign in buttons show a spinner and ignore
     * taps meanwhile (before, every tap queued another 20-second wait on the tailnet thread, so the
     * button looked dead and the error came long after).
     */
    @Volatile var signingIn = false
        private set

    /**
     * 0.5.1: the phone has a network with internet that is not a VPN, the kind the node uses.
     * Without one the node cannot reach Tailscale, so there is no sign-in page to wait for.
     */
    fun online(): Boolean = runCatching { (network ?: DefaultNetwork(app)).current().isNotEmpty() }.getOrDefault(true)

    /**
     * Get a one-time sign-in page and hand it to [onUrl] (on the tailnet thread; the caller opens
     * the browser). [onFail] gets a short reason. Returns what happened to the tap: only
     * [SetupLogic.SignInGate.GO] starts a sign-in; OFFLINE and ALREADY also call [onFail] at once,
     * BUSY calls nothing (one is already waiting).
     */
    fun signIn(onUrl: (String) -> Unit, onFail: (String) -> Unit): SetupLogic.SignInGate {
        val gate = SetupLogic.signInGate(online(), signingIn, phase == Phase.CONNECTED)
        when (gate) {
            SetupLogic.SignInGate.BUSY -> return gate
            SetupLogic.SignInGate.OFFLINE -> { onFail(SetupLogic.OFFLINE_TEXT); return gate }
            SetupLogic.SignInGate.ALREADY -> { onFail("already signed in"); return gate }
            SetupLogic.SignInGate.GO -> {}
        }
        signingIn = true
        publish()
        executor.execute {
            try {
                getSignInPage(onUrl, onFail)
            } finally {
                signingIn = false
                publish()
            }
        }
        return gate
    }

    private fun getSignInPage(onUrl: (String) -> Unit, onFail: (String) -> Unit) {
        if (!enabled) prefs().edit().putBoolean("enabled", true).apply()
        run()
        val n = node ?: return onFail(startError ?: "the node did not start")
        refresh()
        if (status?.state == "Running") return onFail("already signed in")
        if (status?.authUrl.isNullOrEmpty()) {
            try {
                n.login()
            } catch (e: Exception) {
                return onFail(if (online()) "could not ask Tailscale for a sign-in page" else SetupLogic.OFFLINE_TEXT)
            }
        }
        // A fresh node asks for its page by itself; either way it shows up in Status within seconds.
        repeat(40) {
            refresh()
            val url = status?.authUrl.orEmpty()
            if (url.isNotEmpty()) return onUrl(url)
            if (!online()) return onFail(SetupLogic.OFFLINE_TEXT)
            Thread.sleep(500)
        }
        onFail("Tailscale gave no sign-in page within 20 s. Check the connection and tap Sign in again.")
    }

    /** Remove this phone's node from the tailnet and forget its keys. */
    fun signOut() = executor.execute {
        node?.let { n -> runCatching { n.logout() }.onFailure { Log.w(TAG, "tailnet: sign-out failed") } }
        close()
        File(app.noBackupFilesDir, "tailscale").deleteRecursively()
        prefs().edit().remove("keep_key_expiry").apply()
        if (enabled) run()
    }

    private fun run() {
        if (node != null || unavailable) return
        val dir = File(app.noBackupFilesDir, "tailscale")
        val net = network ?: DefaultNetwork(app).also { d ->
            network = d
            d.watch { name -> executor.execute { node?.networkChanged(name) } }
        }
        val mine = ++generation
        var told = ""
        val host = object : Host {
            override fun interfacesJSON(): String = interfaces()
            override fun defaultInterface(): String = net.current().also { told = it }
            override fun changed() = executor.execute { if (mine == generation) refresh() }
        }
        startError = null
        val n = try {
            Tsbridge.start(dir.absolutePath, nodeHostname(Build.MODEL), "", testControlUrl(), host)
        } catch (e: UnsatisfiedLinkError) {
            unavailable = true
            null
        } catch (e: ExceptionInInitializerError) {
            unavailable = true
            null
        } catch (e: NoClassDefFoundError) {
            unavailable = true
            null
        } catch (e: Exception) {
            startError = redact(e.message.orEmpty()).ifEmpty { "unknown error" }
            null
        }
        if (n == null) {
            Log.w(TAG, "tailnet: start failed")
            publish()
            return
        }
        node = n
        // Only if the network moved while the node was starting (see tsbridge Host.DefaultInterface).
        net.current().let { if (it != told) n.networkChanged(it) }
        Log.i(TAG, "tailnet: node started")
        refresh()
    }

    private fun refresh() {
        val n = node ?: return
        val before = status?.state
        status = Status.parse(n.status())
        if (status?.state != before) Log.i(TAG, "tailnet: state ${status?.state}")
        if (status?.state != "Running") ports.clear()
        publish()
    }

    private fun close() {
        generation++
        ports.clear()
        status = null
        startError = null
        node?.let { runCatching { it.close() } }
        node = null
        publish()
    }

    private fun interfaces(): String {
        val out = JSONArray()
        val list = runCatching { Collections.list(NetworkInterface.getNetworkInterfaces()) }.getOrDefault(emptyList())
        for (nif in list) {
            runCatching {
                val addrs = JSONArray()
                nif.interfaceAddresses.forEach { a ->
                    // "fe80::1%wlan0" -> "fe80::1"
                    a.address?.hostAddress?.substringBefore('%')?.let { addrs.put("$it/${a.networkPrefixLength}") }
                }
                out.put(
                    JSONObject().put("name", nif.name).put("index", nif.index).put("mtu", nif.mtu)
                        .put("up", nif.isUp).put("loopback", nif.isLoopback).put("pointToPoint", nif.isPointToPoint)
                        .put("multicast", nif.supportsMulticast()).put("addrs", addrs)
                )
            }
        }
        return out.toString()
    }

    /**
     * 0.7.8, test runs only: a debuggable build reads the control server from
     * noBackupFilesDir/test-control-url (written with `adb shell run-as`), so an emulator can sign in
     * against tsbridge's harness (Tailscale's test control server) instead of Tailscale. A release
     * build is not debuggable, so it always uses Tailscale ("").
     */
    private fun testControlUrl(): String {
        if (app.applicationInfo.flags and android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE == 0) return ""
        val url = runCatching { File(app.noBackupFilesDir, "test-control-url").readText().trim() }.getOrDefault("")
        if (url.isNotEmpty()) Log.w(TAG, "tailnet: TEST control server in use (debug build)")
        return if (url.startsWith("http://") || url.startsWith("https://")) url else ""
    }

    /** The name this phone asks for in the tailnet, e.g. "gateway-sm-a556e". */
    fun nodeHostname(model: String): String {
        val tail = model.lowercase().replace(Regex("[^a-z0-9]+"), "-").trim('-')
        return if (tail.isEmpty()) "gateway-phone" else "gateway-$tail".take(63).trimEnd('-')
    }

    /** A server message that is safe to show: no key and no link in it. */
    fun redact(message: String): String =
        message.replace(Regex("tskey-[A-Za-z0-9_-]+"), "tskey-…").replace(Regex("https?://\\S+"), "…").take(200)

    /**
     * True for a host only a tailnet can reach, judged by its text alone (the embedded node
     * resolves MagicDNS names itself, so the phone's DNS is not asked): 100.64.0.0/10,
     * fd7a:115c:a1e0::/48, or a *.ts.net name.
     */
    fun isTailnetHost(host: String): Boolean {
        val h = host.removePrefix("[").removeSuffix("]").lowercase()
        if (h.endsWith(".ts.net")) return true
        if (h.startsWith("fd7a:115c:a1e0:")) return true
        val parts = h.split('.')
        if (parts.size != 4) return false
        val octets = parts.map { it.toIntOrNull() ?: return false }
        return octets.all { it in 0..255 } && octets[0] == 100 && octets[1] in 64..127
    }
}

/**
 * The physical network the node uses (never a VPN, so the Tailscale app's VPN being on does not
 * matter), and a call whenever it changes. Android gives Go no notice of this by itself.
 * Copied from clipsync-lab tailnet/Tailnet.kt.
 */
internal class DefaultNetwork(private val app: Context) {
    private data class Link(val name: String, val wifi: Boolean)

    private val links = LinkedHashMap<Network, Link>()
    @Volatile private var name = ""

    /** The same choice as [watch], answered now: the node needs it before it starts. */
    fun current(): String {
        val connectivity = app.getSystemService(ConnectivityManager::class.java)
        @Suppress("DEPRECATION") // the callback answers too late for a starting node
        val found = connectivity.allNetworks.mapNotNull { network ->
            val can = connectivity.getNetworkCapabilities(network) ?: return@mapNotNull null
            if (!can.hasCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET) ||
                !can.hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
            ) {
                return@mapNotNull null
            }
            val iface = connectivity.getLinkProperties(network)?.interfaceName ?: return@mapNotNull null
            Link(iface, can.hasTransport(NetworkCapabilities.TRANSPORT_WIFI))
        }
        return (found.firstOrNull { it.wifi } ?: found.firstOrNull())?.name.orEmpty()
    }

    /** Tell the node when the phone's network changes (Android hides the interfaces from it). */
    fun watch(changed: (String) -> Unit) {
        val connectivity = app.getSystemService(ConnectivityManager::class.java)
        // A plain request means "internet, and not a VPN".
        val request = NetworkRequest.Builder().addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET).build()
        connectivity.registerNetworkCallback(
            request,
            object : ConnectivityManager.NetworkCallback() {
                override fun onLinkPropertiesChanged(network: Network, properties: LinkProperties) {
                    val wifi = connectivity.getNetworkCapabilities(network)
                        ?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true
                    synchronized(links) { links[network] = Link(properties.interfaceName.orEmpty(), wifi) }
                    report(changed, force = true)
                }

                override fun onLost(network: Network) {
                    synchronized(links) { links.remove(network) }
                    report(changed, force = false)
                }
            },
        )
    }

    private fun report(changed: (String) -> Unit, force: Boolean) {
        val best = synchronized(links) { (links.values.firstOrNull { it.wifi } ?: links.values.firstOrNull())?.name.orEmpty() }
        val differs = best != name
        name = best
        if (differs || force) changed(best)
    }
}
