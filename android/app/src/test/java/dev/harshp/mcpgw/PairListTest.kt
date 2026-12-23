package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.FoundComputer
import dev.harshp.mcpgw.core.HelloReply
import dev.harshp.mcpgw.core.PairList
import dev.harshp.mcpgw.core.PairList.Node
import dev.harshp.mcpgw.core.PairList.Why
import dev.harshp.mcpgw.core.TailPeer
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.5.2: "Pair your computers" lists the user's computers by itself (2026-12-24 tablet bug). */
class PairListTest {
    private val main = TailPeer("harsh.tail0505d6.ts.net", "harsh", "100.78.225.111", "linux", true, true)
    private val old = TailPeer("harsh-patel-asus-vivobook.tail0505d6.ts.net", "harsh-patel-asus-vivobook", "100.107.154.125", "linux", true, true)
    private val box = TailPeer("rk3188-box.tail0505d6.ts.net", "rk3188-box", "100.102.147.28", "linux", true, true)
    private val phone = TailPeer("gateway-sm-a556e.tail0505d6.ts.net", "gateway-sm-a556e", "100.79.40.75", "android", true, true)
    private val stale = TailPeer("harshs-tab-s9-fe.tail0505d6.ts.net", "harshs-tab-s9-fe", "100.69.17.117", "linux", false, true)
    private val peers = listOf(main, old, box, phone, stale)

    // The brokers' real replies, read from both laptops on 2026-12-24.
    private val mainHello = HelloReply.parse(JSONObject("""{"service": "mcpgw-sudo", "device": "main-laptop", "version": "0.1.1",
        "computers": [{"name": "main-laptop", "host": "harsh.tail0505d6.ts.net", "ip": "100.78.225.111"},
        {"name": "old-laptop", "host": "harsh-patel-asus-vivobook.tail0505d6.ts.net", "ip": "100.107.154.125"}]}"""))
    private val oldHello = HelloReply.parse(JSONObject("""{"service": "mcpgw-sudo", "device": "old-laptop", "version": "0.1.1",
        "computers": [{"name": "old-laptop", "host": "harsh-patel-asus-vivobook.tail0505d6.ts.net", "ip": "100.107.154.125"},
        {"name": "main-laptop", "host": "harsh.tail0505d6.ts.net", "ip": "100.78.225.111"}]}"""))

    @Test fun freshInstallAsksEveryOnlineComputerOfTheSameUser() {
        // The bug: no seeds on a fresh install meant nothing was asked at all.
        assertEquals(listOf(main.ip, old.ip, box.ip), PairList.targets(peers, emptySet()))
    }

    @Test fun phonesOfflineAndOtherUsersAreNotAsked() {
        val theirs = main.copy(sameUser = false, ip = "100.64.0.9")
        assertEquals(emptyList<String>(), PairList.targets(listOf(phone, stale, theirs), emptySet()))
    }

    @Test fun seedsAreKeptAndNotAskedTwice() {
        val t = PairList.targets(listOf(main), listOf("HARSH.tail0505d6.ts.net", "100.78.225.111", "laptop.example.ts.net"))
        assertEquals(listOf(main.ip, "laptop.example.ts.net"), t)
    }

    @Test fun bothLaptopsListedOnceWithFriendlyNames() {
        val r = PairList.result(Node.CONNECTED, peers, mapOf(main.ip to mainHello, old.ip to oldHello, box.ip to null))
        assertEquals(Why.NONE, r.why)
        assertEquals(listOf("main-laptop", "old-laptop"), r.computers.map { it.name })
        assertEquals(listOf("Main laptop", "Old laptop"), r.computers.map { PairList.friendly(it.name) })
        // Paired by MagicDNS name, as the broker reports it and as 0.3/0.4 stored it.
        assertEquals(listOf(main.name, old.name), r.computers.map { it.host })
        assertEquals(listOf(main.ip, old.ip), r.computers.map { it.ip })
        assertEquals(listOf("rk3188-box"), r.withoutHelper)
    }

    @Test fun oneAnswerIsEnoughForTheWholeList() {
        val r = PairList.result(Node.CONNECTED, peers, mapOf(main.ip to mainHello, old.ip to null))
        assertEquals(listOf("main-laptop", "old-laptop"), r.computers.map { it.name })
    }

    @Test fun anAnswerFromASeedNameIsNotListedTwice() {
        // Tailscale app route: no peer list, one typed seed.
        val r = PairList.result(Node.OFF, emptyList(), mapOf("harsh.tail0505d6.ts.net" to mainHello))
        assertEquals(2, r.computers.size)
        assertEquals(Why.NONE, r.why)
    }

    @Test fun aBrokerWithoutAListStillShowsItself() {
        val bare = HelloReply.parse(JSONObject("""{"service": "mcpgw-sudo", "device": "main-laptop"}"""))
        val r = PairList.result(Node.CONNECTED, peers, mapOf(main.ip to bare))
        assertEquals(listOf(FoundComputer(main.name, "main-laptop", main.ip)), r.computers)
    }

    @Test fun somethingElseOnPort8768IsNotAGatewayComputer() {
        assertNull(HelloReply.parse(JSONObject("""{"service": "other"}""")))
        assertNull(HelloReply.parse(JSONObject("{}")))
    }

    @Test fun peerListParses() {
        val p = TailPeer.parseList("""[{"name":"harsh.t.ts.net","host":"harsh","ip":"100.78.225.111","os":"linux","online":true,"sameUser":true},
            {"name":"x","os":"android"}, 7]""")
        assertEquals(2, p.size)
        assertTrue(p[0].isComputer && p[0].sameUser && p[0].online)
        assertFalse(p[1].isComputer)
        assertEquals(emptyList<TailPeer>(), TailPeer.parseList("not json"))
        assertEquals(emptyList<TailPeer>(), TailPeer.parseList("[]"))
    }

    @Test fun emptyListSaysWhy() {
        val none = emptyMap<String, HelloReply?>()
        assertEquals(Why.TAILSCALE_OFF, PairList.result(Node.OFF, emptyList(), none).why)
        assertEquals(Why.NOT_SIGNED_IN, PairList.result(Node.NEEDS_SIGN_IN, emptyList(), none).why)
        assertEquals(Why.NOT_SIGNED_IN, PairList.result(Node.FAILED, emptyList(), none).why)
        assertEquals(Why.NEEDS_APPROVAL, PairList.result(Node.NEEDS_APPROVAL, emptyList(), none).why)
        assertEquals(Why.STARTING, PairList.result(Node.STARTING, emptyList(), none).why)
        assertEquals(Why.NO_COMPUTERS, PairList.result(Node.CONNECTED, listOf(phone), none).why)
        val other = PairList.result(Node.CONNECTED, listOf(main.copy(sameUser = false)), none)
        assertEquals(Why.OTHER_ACCOUNT, other.why)
        assertTrue(PairList.message(other).contains("different Tailscale account"))
        assertTrue(PairList.message(other).contains("harsh"))
        val off = PairList.result(Node.CONNECTED, listOf(stale), none)
        assertEquals(Why.ALL_OFFLINE, off.why)
        val noHelper = PairList.result(Node.CONNECTED, peers, mapOf(main.ip to null, old.ip to null, box.ip to null))
        assertEquals(Why.NO_HELPER, noHelper.why)
        assertTrue(PairList.message(noHelper).contains("harsh, harsh-patel-asus-vivobook, rk3188-box"))
        assertTrue(PairList.message(noHelper).contains("mcp-gateway-sudo"))
        for (w in Why.values()) if (w != Why.NONE) {
            assertTrue(w.name, PairList.message(PairList.Result(emptyList(), w)).isNotBlank())
        }
        assertEquals("", PairList.message(PairList.Result(emptyList(), Why.NONE)))
    }

    @Test fun retriesOnlyWhenTheListMayStillFillIn() {
        assertTrue(PairList.retryLater(PairList.Result(emptyList(), Why.NO_HELPER)))
        assertTrue(PairList.retryLater(PairList.Result(emptyList(), Why.STARTING)))
        assertFalse(PairList.retryLater(PairList.Result(emptyList(), Why.NONE)))
        assertFalse(PairList.retryLater(PairList.Result(emptyList(), Why.NOT_SIGNED_IN))) // waits for the node instead
        assertFalse(PairList.retryLater(PairList.Result(emptyList(), Why.OTHER_ACCOUNT)))
    }

    @Test fun ipOrName() {
        assertTrue(PairList.isIp("100.78.225.111"))
        assertTrue(PairList.isIp("fd7a:115c:a1e0::1"))
        assertTrue(PairList.isIp("[fd7a:115c:a1e0::1]"))
        assertFalse(PairList.isIp("harsh"))
        assertFalse(PairList.isIp("harsh.tail0505d6.ts.net"))
        assertFalse(PairList.isIp("1.2.3"))
    }
}
