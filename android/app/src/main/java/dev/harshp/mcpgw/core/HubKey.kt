package dev.harshp.mcpgw.core

import org.json.JSONArray
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/**
 * The hub's own Tailscale key (docs/TAILSCALE_HUB_KEY.md): when the owner gave the hub an OAuth
 * client, its helper (gateway/ts_hubkey.py, port 8769 on the hub's tailnet address) approves a new
 * device of theirs, turns its key expiry off and removes an old offline copy, each when this app
 * asks. Off on the hub unless set up there; nothing here changes when it is off.
 *
 * The app reaches the helper with its existing pairing: the token of one paired computer, plus that
 * computer's name as the hub knows it (`X-Mcpgw-Computer`). The helper checks the token with that
 * computer's sudo broker (broker 0.1.9 `/v1/whoami`), which also tells the app which hub the computer
 * is joined to. No new secret is kept on the phone.
 *
 * The parsing and the choices below have no Android types, so `app/src/test` runs them on the JVM.
 */
object HubKey {
    const val PORT = 8769

    /** One of the owner's Gateway devices that the hub may act on (it joined in the last hour). */
    data class Device(
        val id: String, val name: String, val hostname: String, val os: String, val created: String,
        val approved: Boolean, val keyExpiryOff: Boolean, val online: Boolean, val oldCopies: List<OldCopy>,
    )

    /** An offline, older device with the same host name: left by a reinstall or cleared app data. */
    data class OldCopy(val id: String, val name: String, val lastSeen: String)

    /** One action of the hub's key, as its log has it. */
    data class Action(val time: Long, val action: String, val device: String, val result: String,
                      val phone: String, val computer: String)

    /** The hub's card: devices waiting for approval, devices that just joined, the newest actions. */
    data class Card(val waiting: List<Device>, val recent: List<Device>, val log: List<Action>, val error: String? = null) {
        /** Something for the user to do. */
        val actionable: Boolean get() = waiting.isNotEmpty() || recent.any { !it.keyExpiryOff || it.oldCopies.isNotEmpty() }
    }

    /** How to reach the helper: the hub's base URL and the paired computer whose token vouches for this app. */
    data class Route(val base: String, val token: String, val computer: String, val hubName: String)

    /** The hub a computer is joined to: its tailnet host, its name, and the name it knows the computer by. */
    data class JoinedHub(val host: String, val name: String, val device: String)

    /** The hub this computer is joined to, from the broker's `/v1/whoami` (null: not joined, or an older broker). */
    fun hubOf(whoami: JSONObject): JoinedHub? {
        if (!whoami.optBoolean("ok") || whoami.optString("service") != "mcpgw-sudo") return null
        val hub = whoami.optJSONObject("hub") ?: return null
        val host = hub.optString("host").trim()
        val device = hub.optString("device").trim()
        if (host.isEmpty() || device.isEmpty() || !hostOk(host)) return null
        // the hub's own name; without one its address (the first label of a name, never of an IP address)
        val name = hub.optString("name").trim().ifEmpty { if (host.any { it.isLetter() }) host.substringBefore('.') else host }
        return JoinedHub(host, name.take(40), device)
    }

    /** A host name or address the app may send a token to: a tailnet one (checked again by GatewayClient). */
    fun hostOk(host: String): Boolean {
        if (!Regex("^[A-Za-z0-9.-]{1,253}$").matches(host)) return false
        if (host.endsWith(".ts.net") || !host.contains('.')) return true
        val p = host.split('.').map { it.toIntOrNull() ?: return false }
        return p.size == 4 && p[0] == 100 && p[1] in 64..127 && p[2] in 0..255 && p[3] in 0..255
    }

    fun baseUrl(host: String): String = "http://$host:$PORT"

    fun parseCard(j: JSONObject): Card {
        if (!j.optBoolean("ok")) {
            return Card(emptyList(), emptyList(), parseLog(j.optJSONArray("log")), errorText(j))
        }
        return Card(devices(j.optJSONArray("waiting")), devices(j.optJSONArray("recent")), parseLog(j.optJSONArray("log")))
    }

    private fun devices(a: JSONArray?): List<Device> = (0 until (a?.length() ?: 0)).mapNotNull { i ->
        val o = a!!.optJSONObject(i) ?: return@mapNotNull null
        val id = o.optString("id")
        if (id.isEmpty()) return@mapNotNull null
        val olds = o.optJSONArray("old_copies")
        Device(
            id = id, name = o.optString("name"), hostname = o.optString("hostname"), os = o.optString("os"),
            created = o.optString("created"), approved = o.optBoolean("approved", true),
            keyExpiryOff = o.optBoolean("key_expiry_off"), online = o.optBoolean("online"),
            oldCopies = (0 until (olds?.length() ?: 0)).mapNotNull { k ->
                val c = olds!!.optJSONObject(k) ?: return@mapNotNull null
                c.optString("id").takeIf { it.isNotEmpty() }?.let { OldCopy(it, c.optString("name"), c.optString("last_seen")) }
            },
        )
    }

    fun parseLog(a: JSONArray?): List<Action> = (0 until (a?.length() ?: 0)).mapNotNull { i ->
        val o = a!!.optJSONObject(i) ?: return@mapNotNull null
        val by = o.optJSONObject("by")
        Action(o.optLong("time"), o.optString("action"), o.optString("device").takeIf { it != "null" } ?: "",
            o.optString("result"), by?.optString("phone") ?: "", by?.optString("computer") ?: "")
    }.sortedByDescending { it.time }

    /** The helper's refusal or Tailscale's error, in plain words. */
    fun errorText(j: JSONObject): String = when (val e = j.optString("error")) {
        "not_yours" -> "That device is not one of your Gateway devices."
        "too_old" -> "That device signed in too long ago for the hub to act on it. Use the Machines page."
        "already_approved" -> "That device is already approved."
        "not_approved" -> "That device is not approved yet."
        "no_such_device" -> "That device is no longer on your tailnet."
        "not_an_old_copy" -> "That entry is not an old copy (it may be online again)."
        "new_too_old", "new_not_approved" -> "The new device is no longer new enough for the hub to tidy up after it."
        "not_confirmed" -> "Not removed: it needs your yes."
        "token_rejected", "unauthorized" -> "The hub could not check this phone's pairing. Pair the computer again."
        "broker_too_old" -> "The computer's sudo helper is too old (needs 0.1.9). Update it, then try again."
        "broker_unreachable" -> "The hub could not reach your computer to check this phone. Is it on?"
        "computer_is_hub" -> "The hub refused: its entry for this computer points at the hub itself. Check the hub's list of computers."
        "too_many_refusals" -> "The hub refused too many requests just now. Try again in a minute."
        "tailscale" -> "Tailscale said no: " + j.optString("message").take(160)
        "" -> "The hub did not answer."
        else -> "The hub refused ($e)."
    }

    /** One log line in plain words, e.g. "Approved gateway-pixel-9 · 16:20 · tablet via laptop". */
    fun actionLine(a: Action, zone: TimeZone = TimeZone.getDefault()): String {
        val what = when (a.action) {
            "approve" -> "Approved"
            "key-expiry-off" -> "Key expiry off for"
            "remove-old-copy" -> "Removed old copy"
            "key-stored" -> "Key stored on the hub"
            "key-wiped" -> "Key deleted from the hub"
            "refused-caller" -> "Refused a request"
            else -> a.action
        }
        val ok = a.result == "ok"
        val subject = if (a.device.isNotEmpty()) " ${a.device}" else ""
        val head = if (ok || a.action == "key-stored" || a.action == "key-wiped" || a.action == "refused-caller") "$what$subject"
            else "$what$subject: ${a.result.replace('_', ' ')}"
        val time = SimpleDateFormat("d MMM HH:mm", Locale.ENGLISH).apply { timeZone = zone }.format(Date(a.time * 1000))
        val who = if (a.phone.isNotEmpty()) " · ${a.phone}" + (if (a.computer.isNotEmpty()) " via ${a.computer}" else "") else ""
        return "$head · $time$who"
    }

    /** "2 min ago", "1 h ago" for a Tailscale time, or "" when it cannot be read. */
    fun ago(rfc3339: String, nowSec: Long): String {
        val t = parseTime(rfc3339) ?: return ""
        val s = (nowSec - t).coerceAtLeast(0)
        return when {
            s < 90 -> "just now"
            s < 3600 -> "${s / 60} min ago"
            s < 86_400 -> "${s / 3600} h ago"
            s < 2 * 86_400 -> "1 day ago"
            else -> "${s / 86_400} days ago"
        }
    }

    /** Tailscale's `2026-12-31T10:20:30Z` (maybe with fractions) as unix seconds. */
    fun parseTime(s: String): Long? {
        val m = Regex("^(\\d{4}-\\d{2}-\\d{2}T\\d{2}:\\d{2}:\\d{2})(\\.\\d+)?Z$").find(s.trim()) ?: return null
        return try {
            SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ss", Locale.ROOT).apply { timeZone = TimeZone.getTimeZone("UTC") }
                .parse(m.groupValues[1])?.time?.div(1000)
        } catch (e: Exception) { null }
    }

    /** What the onboarding's Tailscale step can do through the hub for THIS device. */
    sealed class Offer {
        /** Approve this device and turn its key expiry off, in one tap. */
        data class Approve(val id: String) : Offer()
        /** Turn this device's key expiry off. */
        data class KeyOff(val id: String) : Offer()
    }

    /**
     * The step's offer for this device: on APPROVAL the one waiting device with this device's host
     * name ([myHost], what the node asks for), on KEY_EXPIRY the one recent device whose tailnet name
     * is [myMachine]. Two waiting devices with the same host name: no offer (the user picks on
     * another device's card or the Machines page, so the hub never approves the wrong one).
     */
    fun offer(stage: TailscaleSetup.Stage, myHost: String, myMachine: String, card: Card?): Offer? {
        if (card == null || card.error != null) return null
        return when (stage) {
            TailscaleSetup.Stage.APPROVAL -> card.waiting.filter { it.hostname.equals(myHost, ignoreCase = true) }
                .singleOrNull()?.let { Offer.Approve(it.id) }
            TailscaleSetup.Stage.KEY_EXPIRY -> card.recent.filter { it.name.equals(myMachine, ignoreCase = true) && !it.keyExpiryOff }
                .singleOrNull()?.let { Offer.KeyOff(it.id) }
            else -> null
        }
    }

    /** "this phone" for the card when [d] is this device, else its name. */
    fun label(d: Device, myMachine: String): String =
        if (myMachine.isNotEmpty() && d.name.equals(myMachine, ignoreCase = true)) "${d.name} (this device)" else d.name

    /** The confirmation's text before removing an old copy (the app always asks first). */
    fun removeQuestion(old: OldCopy, of: Device, nowSec: Long): String {
        val seen = ago(old.lastSeen, nowSec).let { if (it.isEmpty()) "" else ", last online $it" }
        return "Remove ${old.name} from your tailnet? It is an old copy of ${of.name}$seen. This can't be undone: " +
            "Tailscale deletes it, and anything still using it would have to sign in again."
    }
}

/**
 * The calls, through [GatewayClient] (tailnet only). Must be called off the main thread.
 * [whoami] reads a paired computer's broker; the rest talk to the hub's helper.
 */
class HubKeyApi(private val route: HubKey.Route) {
    private fun client() = GatewayClient(route.base, route.token, headers = mapOf("X-Mcpgw-Computer" to route.computer))

    fun card(): HubKey.Card = HubKey.parseCard(client().get("/v1/devices", readTimeoutMs = 20_000))

    /** Approve [id] and, with [keyOff], turn its key expiry off in the same tap. null = done, else why not. */
    fun approve(id: String, keyOff: Boolean = true): String? =
        result(client().post("/v1/approve", JSONObject().put("id", id).put("key_expiry_off", keyOff), 30_000))

    fun keyOff(id: String): String? = result(client().post("/v1/key-expiry", JSONObject().put("id", id), 30_000))

    /** Remove [oldId], an old copy of [ofId]: only after the user said yes ([HubKey.removeQuestion]). */
    fun remove(oldId: String, ofId: String): String? =
        result(client().post("/v1/remove", JSONObject().put("id", oldId).put("of", ofId).put("confirmed", true), 30_000))

    private fun result(j: JSONObject): String? = if (j.optBoolean("ok")) null else HubKey.errorText(j)

    companion object {
        /**
         * The route to the hub's helper through the first paired computer that is joined to a hub whose
         * helper answers; null when none does (no hub key, older brokers, or nothing reachable).
         */
        fun find(devices: List<dev.harshp.mcpgw.core.Device>): HubKey.Route? {
            for (d in devices) {
                val who = try { d.client().get("/v1/whoami", readTimeoutMs = 8_000) } catch (e: Exception) { continue }
                val hub = HubKey.hubOf(who) ?: continue
                val base = HubKey.baseUrl(hub.host)
                val hello = try { GatewayClient(base, "", connectTimeoutMs = 5_000).get("/v1/hello", 5_000) } catch (e: Exception) { continue }
                if (hello.optString("service") == "mcpgw-tskey" && hello.optBoolean("enabled")) {
                    return HubKey.Route(base, d.token, hub.device, hub.name)
                }
            }
            return null
        }
    }
}
