package dev.harshp.mcpgw.core

import org.json.JSONArray
import org.json.JSONObject

/**
 * 0.5.2: the pure part of "Pair your computers" (no Android, unit-tested in PairListTest).
 *
 * Before 0.5.2 the list was built only from "seeds": hosts of computers already paired or typed in
 * once. A fresh install has none, so the list was always empty and the only way on was to type a
 * MagicDNS name. Now the candidates are the app's own Tailscale node's peers (tsbridge
 * Node.peers(), added in 0.5.2): every online computer (linux/windows/macOS) signed in as the same
 * Tailscale user as this device is asked for `/v1/hello?computers=1`, plus the old seeds. Each
 * broker that answers also lists the other gateway computers it knows, so one answer is enough.
 */

/** A peer of the app's Tailscale node, as tsbridge's Node.peers() reports it. */
data class TailPeer(
    val name: String,
    val host: String,
    val ip: String,
    val os: String,
    val online: Boolean,
    val sameUser: Boolean,
) {
    /** The broker runs on desktop computers only (the broker's own gateway_computers() filter). */
    val isComputer: Boolean get() = os in COMPUTER_OS

    /** What to call it in a sentence: its own host name, else the first label of its DNS name, else its IP. */
    val label: String get() = host.ifEmpty { name.substringBefore('.') }.ifEmpty { ip }

    companion object {
        val COMPUTER_OS = setOf("linux", "windows", "macOS")

        fun parseList(json: String): List<TailPeer> = try {
            val a = JSONArray(json)
            (0 until a.length()).mapNotNull { i ->
                val o = a.optJSONObject(i) ?: return@mapNotNull null
                TailPeer(
                    o.optString("name"), o.optString("host"), o.optString("ip"), o.optString("os"),
                    o.optBoolean("online"), o.optBoolean("sameUser"),
                )
            }
        } catch (e: Exception) {
            emptyList()
        }
    }
}

/** One broker's answer to /v1/hello?computers=1 (only the parts discovery uses). */
data class HelloReply(val device: String, val computers: List<FoundComputer>) {
    companion object {
        /** null unless the reply is from a gateway sudo broker. */
        fun parse(o: JSONObject): HelloReply? {
            if (o.optString("service") != "mcpgw-sudo") return null
            val list = ArrayList<FoundComputer>()
            o.optJSONArray("computers")?.let { arr ->
                for (i in 0 until arr.length()) {
                    val c = arr.optJSONObject(i) ?: continue
                    val host = c.optString("host")
                    if (host.isNotEmpty()) list.add(FoundComputer(host, c.optString("name").ifEmpty { host }, c.optString("ip")))
                }
            }
            return HelloReply(o.optString("device"), list)
        }
    }
}

/** The list of computers shown when adding one. */
object PairList {
    /** "main-laptop" -> "Main laptop" (the broker's device names are short slugs). */
    fun friendly(n: String) = n.replace('-', ' ').replace('_', ' ').replaceFirstChar { it.uppercase() }

    /** A bare IPv4 or IPv6 address (not a name). */
    fun isIp(h: String): Boolean {
        val s = h.removePrefix("[").removeSuffix("]")
        if (s.contains(':')) return s.all { it.isDigit() || it in 'a'..'f' || it in 'A'..'F' || it == ':' || it == '.' }
        val parts = s.split('.')
        return parts.size == 4 && parts.all { p -> p.isNotEmpty() && p.length <= 3 && p.all { it.isDigit() } }
    }

    /** Why the list is empty (NONE when it is not). */
    enum class Why { NONE, TAILSCALE_OFF, NOT_SIGNED_IN, NEEDS_APPROVAL, STARTING, NO_COMPUTERS, OTHER_ACCOUNT, ALL_OFFLINE, NO_HELPER }

    /** The node's state as far as discovery cares (EmbeddedTailnet.Phase mapped, so tests need no Android). */
    enum class Node { OFF, CONNECTED, NEEDS_SIGN_IN, NEEDS_APPROVAL, STARTING, FAILED }

    /** The computers found, and why none or some are missing. */
    data class Result(
        val computers: List<FoundComputer>,
        val why: Why,
        /** Same-user online computers that did not answer as gateway computers (labels). */
        val withoutHelper: List<String> = emptyList(),
        /** Computers on the tailnet that are someone else's, or offline (labels), for the message. */
        val others: List<String> = emptyList(),
    )

    /**
     * Hosts to ask: the IP of every online computer of the same user, then the seeds. A peer
     * already named by a seed (by IP or DNS name) is asked once.
     */
    fun targets(peers: List<TailPeer>, seeds: Collection<String>): List<String> {
        val out = LinkedHashSet<String>()
        val seen = HashSet<String>()
        for (p in peers) if (p.sameUser && p.online && p.isComputer && p.ip.isNotEmpty()) {
            out.add(p.ip); seen.add(p.ip); if (p.name.isNotEmpty()) seen.add(p.name.lowercase())
        }
        for (s in seeds) if (s.isNotEmpty() && s.lowercase() !in seen) out.add(s)
        return out.toList()
    }

    /**
     * The list to show, from every answer ([answers]: asked host -> reply, null when it did not
     * answer as a gateway computer). One entry per computer (by IP, else by host), pairing host =
     * its MagicDNS name when known (what the broker itself reports and what earlier versions
     * stored), sorted by friendly name.
     */
    fun merge(peers: List<TailPeer>, answers: Map<String, HelloReply?>): List<FoundComputer> {
        val byIp = peers.filter { it.ip.isNotEmpty() }.associateBy { it.ip }
        val byName = peers.filter { it.name.isNotEmpty() }.associateBy { it.name.lowercase() }
        val out = LinkedHashMap<String, FoundComputer>()
        fun add(c: FoundComputer) {
            val peer = (if (c.ip.isNotEmpty()) byIp[c.ip] else null) ?: byName[c.host.lowercase()] ?: byIp[c.host]
            val ip = c.ip.ifEmpty { peer?.ip ?: if (isIp(c.host)) c.host else "" }
            // Pair by MagicDNS name when known: what the broker reports and what earlier versions stored.
            val host = if (isIp(c.host) && !peer?.name.isNullOrEmpty()) peer!!.name else c.host
            val name = c.name.ifEmpty { peer?.label.orEmpty() }.ifEmpty { host }
            // The same computer can come as an IP, a DNS name, or both: match on either.
            val key = out.entries.firstOrNull { (k, v) ->
                (ip.isNotEmpty() && (k == ip || v.ip == ip)) || v.host.equals(host, true) || (v.ip.isNotEmpty() && v.ip == c.host)
            }?.key ?: ip.ifEmpty { host.lowercase() }
            val old = out[key]
            if (old == null) out[key] = FoundComputer(host, name, ip)
            else out[key] = old.copy(
                host = if (isIp(old.host) && !isIp(host)) host else old.host,
                ip = old.ip.ifEmpty { ip },
            )
        }
        // Brokers' lists first: they carry name, DNS name and IP together.
        for (r in answers.values) r?.computers?.forEach { add(it) }
        for ((asked, r) in answers) if (r != null) add(FoundComputer(asked, r.device, ""))
        return out.values.sortedBy { friendly(it.name).lowercase() }
    }

    /** The full result: the list plus, when it is empty, why. */
    fun result(node: Node, peers: List<TailPeer>, answers: Map<String, HelloReply?>): Result {
        val found = merge(peers, answers)
        val foundIps = found.map { it.ip }.toSet()
        val mineOnline = peers.filter { it.isComputer && it.sameUser && it.online }
        val withoutHelper = mineOnline.filter { it.ip !in foundIps }.map { it.label }
        if (found.isNotEmpty()) return Result(found, Why.NONE, withoutHelper)
        val why = when (node) {
            Node.OFF -> Why.TAILSCALE_OFF
            Node.NEEDS_SIGN_IN, Node.FAILED -> Why.NOT_SIGNED_IN
            Node.NEEDS_APPROVAL -> Why.NEEDS_APPROVAL
            Node.STARTING -> Why.STARTING
            Node.CONNECTED -> {
                val computers = peers.filter { it.isComputer }
                val mine = computers.filter { it.sameUser }
                when {
                    computers.isEmpty() -> Why.NO_COMPUTERS
                    mine.isEmpty() -> return Result(found, Why.OTHER_ACCOUNT, others = computers.map { it.label })
                    mineOnline.isEmpty() -> return Result(found, Why.ALL_OFFLINE, others = mine.map { it.label })
                    else -> Why.NO_HELPER
                }
            }
        }
        return Result(found, why, withoutHelper)
    }

    /** The sentence under an empty list ("" when the list is not empty). */
    fun message(r: Result): String = when (r.why) {
        Why.NONE -> ""
        Why.TAILSCALE_OFF -> "Built-in Tailscale is off, so this app can't see your tailnet's computers. " +
            "Turn it on (Tailscale step), or type a computer's name below."
        Why.NOT_SIGNED_IN -> "This device isn't signed in to Tailscale yet. Sign in on the Tailscale step; " +
            "your computers show up here by themselves afterwards."
        Why.NEEDS_APPROVAL -> "This device waits for approval in the Tailscale admin page. " +
            "Approve it there; your computers show up here by themselves afterwards."
        Why.STARTING -> "Tailscale is still starting. Your computers show up here as soon as it is connected."
        Why.NO_COMPUTERS -> "Tailscale is connected, but no computers are on this tailnet. " +
            "Sign your laptop in to Tailscale with the same account, then tap Search again."
        Why.OTHER_ACCOUNT -> "The computers on this tailnet (${list(r.others)}) are signed in to a different Tailscale " +
            "account than this device. Sign this device in with your laptops' account, then tap Search again."
        Why.ALL_OFFLINE -> "Your computers (${list(r.others)}) are offline in Tailscale. Turn one on, then tap Search again."
        Why.NO_HELPER -> "Found ${list(r.withoutHelper)} on your tailnet, but none runs the gateway helper " +
            "(mcp-gateway-sudo). Start it there with: systemctl --user start mcp-gateway-sudo, then tap Search again."
    }

    private fun list(names: List<String>): String {
        val n = names.distinct()
        return when {
            n.isEmpty() -> "none"
            n.size <= 3 -> n.joinToString(", ")
            else -> n.take(3).joinToString(", ") + " and ${n.size - 3} more"
        }
    }

    /** Should the finder look again by itself (the tailnet may still be filling in)? */
    fun retryLater(r: Result): Boolean = r.why in setOf(Why.STARTING, Why.NO_COMPUTERS, Why.NO_HELPER, Why.ALL_OFFLINE)
}
