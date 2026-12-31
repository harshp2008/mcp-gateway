package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.AdminWatch
import dev.harshp.mcpgw.core.AdminWatch.Decision
import dev.harshp.mcpgw.core.AutoAdvance
import dev.harshp.mcpgw.core.EmbeddedTailnet.Phase
import dev.harshp.mcpgw.core.TailPeer
import dev.harshp.mcpgw.core.TailscaleSetup
import dev.harshp.mcpgw.core.TailscaleSetup.Return
import dev.harshp.mcpgw.core.TailscaleSetup.Stage
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.TimeZone

/** Onboarding's built-in Tailscale step (record 2026-12-31_0608): stages, the admin-page wait, moving on, old copies. */
class TailscaleSetupTest {
    private val future = 1_900_000_000L // 2030
    private val utc = TimeZone.getTimeZone("UTC")

    @Test fun stagesFromTheNode() {
        assertEquals(Stage.OFF, TailscaleSetup.stage(Phase.OFF, 0, false))
        assertEquals(Stage.UNAVAILABLE, TailscaleSetup.stage(Phase.UNAVAILABLE, 0, false))
        assertEquals(Stage.STARTING, TailscaleSetup.stage(Phase.STARTING, 0, false))
        assertEquals(Stage.FAILED, TailscaleSetup.stage(Phase.FAILED, 0, false))
        assertEquals(Stage.SIGN_IN, TailscaleSetup.stage(Phase.NEEDS_SIGN_IN, 0, false))
        assertEquals(Stage.APPROVAL, TailscaleSetup.stage(Phase.NEEDS_APPROVAL, future, false))
        // Connected with a key expiry date: not done yet.
        assertEquals(Stage.KEY_EXPIRY, TailscaleSetup.stage(Phase.CONNECTED, future, false))
        // Key expiry off, or kept on by the user: done.
        assertEquals(Stage.READY, TailscaleSetup.stage(Phase.CONNECTED, 0, false))
        assertEquals(Stage.READY, TailscaleSetup.stage(Phase.CONNECTED, future, true))
    }

    @Test fun onlyAUsableDeviceOrTheTailscaleAppLetsSetupGoOn() {
        val goOn = Stage.entries.filter { TailscaleSetup.canContinue(it) }.toSet()
        assertEquals(setOf(Stage.READY, Stage.OFF, Stage.UNAVAILABLE), goOn)
        // Half finished never goes on (Harsh, 31 Dec: "it pulls you back... the process is half finished").
        assertFalse(TailscaleSetup.canContinue(Stage.APPROVAL))
        assertFalse(TailscaleSetup.canContinue(Stage.KEY_EXPIRY))
        assertFalse(TailscaleSetup.canContinue(Stage.SIGN_IN))
    }

    @Test fun adminPageIsTheMachinesList() {
        assertEquals("https://login.tailscale.com/admin/machines", TailscaleSetup.ADMIN_MACHINES)
    }

    // ---- the wait while the admin page is open ----

    @Test fun approvedWithKeyExpiryAlreadyOffComesBackAtOnce() {
        val w = AdminWatch()
        w.opened(0, Stage.APPROVAL)
        assertEquals(Decision.NONE, w.onStage(Stage.APPROVAL, appInFront = false, now = 5_000))
        assertEquals(Decision.NONE, w.onStage(Stage.STARTING, false, 6_000))
        assertEquals(Decision(true, Return.READY, true), w.onStage(Stage.READY, false, 9_000))
        assertFalse(w.pending)
    }

    @Test fun approvedButKeyExpiryOnWaitsOnThePageThenComesBack() {
        val w = AdminWatch(graceMs = 30_000)
        w.opened(0, Stage.APPROVAL)
        // Approved at 10 s: the user is on the same page, where Disable key expiry is.
        assertEquals(Decision.NONE, w.onStage(Stage.KEY_EXPIRY, false, 10_000))
        assertEquals(Decision.NONE, w.onStage(Stage.KEY_EXPIRY, false, 25_000))
        // Not turned off within the grace time: back to the app, which shows the key expiry part.
        assertEquals(Decision(true, Return.KEY_EXPIRY, true), w.onStage(Stage.KEY_EXPIRY, false, 40_000))
    }

    @Test fun approvedThenKeyExpiryOffWithinTheGraceTime() {
        val w = AdminWatch(graceMs = 30_000)
        w.opened(0, Stage.APPROVAL)
        w.onStage(Stage.KEY_EXPIRY, false, 10_000)
        assertEquals(Decision(true, Return.READY, true), w.onStage(Stage.READY, false, 20_000))
    }

    @Test fun openedForKeyExpiryWaitsUntilItIsOff() {
        val w = AdminWatch(graceMs = 30_000)
        w.opened(0, Stage.KEY_EXPIRY)
        assertEquals(Decision.NONE, w.onStage(Stage.KEY_EXPIRY, false, 60_000))
        assertEquals(Decision.NONE, w.onStage(Stage.KEY_EXPIRY, false, 120_000))
        assertEquals(Decision(true, Return.READY, true), w.onStage(Stage.READY, false, 130_000))
    }

    @Test fun backInTheAppByHandNothingIsBroughtBack() {
        val w = AdminWatch()
        w.opened(0, Stage.APPROVAL)
        assertEquals(Decision.NONE, w.onStage(Stage.APPROVAL, appInFront = true, now = 3_000))
        assertTrue(w.pending) // approval from another device still turns the step green
        assertEquals(Decision(false, Return.READY, true), w.onStage(Stage.READY, true, 30_000))

        val k = AdminWatch()
        k.opened(0, Stage.APPROVAL)
        assertEquals(Decision(done = true), k.onStage(Stage.KEY_EXPIRY, true, 1_000))
        val k2 = AdminWatch()
        k2.opened(0, Stage.KEY_EXPIRY)
        assertEquals(Decision(done = true), k2.onStage(Stage.KEY_EXPIRY, true, 1_000))
    }

    @Test fun signedOutMeanwhileComesBack() {
        val w = AdminWatch()
        w.opened(0, Stage.KEY_EXPIRY)
        assertEquals(Decision(true, Return.SIGNED_OUT, true), w.onStage(Stage.SIGN_IN, false, 5_000))
    }

    @Test fun adminWaitTimesOutAndStopsOnAClockGoingBack() {
        val w = AdminWatch(timeoutMs = 60_000)
        w.opened(0, Stage.APPROVAL)
        assertEquals(Decision(done = true), w.onStage(Stage.READY, false, 60_001))
        val b = AdminWatch()
        b.opened(10_000, Stage.APPROVAL)
        assertEquals(Decision(done = true), b.onStage(Stage.READY, false, 5_000))
        val c = AdminWatch()
        assertEquals(Decision.NONE, c.onStage(Stage.READY, false, 1))
        c.opened(0, Stage.APPROVAL); c.cancel()
        assertEquals(Decision.NONE, c.onStage(Stage.READY, false, 1))
    }

    @Test fun reopeningStartsTheGraceAgain() {
        val w = AdminWatch(graceMs = 30_000)
        w.opened(0, Stage.APPROVAL)
        w.onStage(Stage.KEY_EXPIRY, false, 10_000)
        w.opened(20_000, Stage.APPROVAL)
        assertEquals(Decision.NONE, w.onStage(Stage.KEY_EXPIRY, false, 45_000))
        assertEquals(Decision(true, Return.KEY_EXPIRY, true), w.onStage(Stage.KEY_EXPIRY, false, 75_000))
    }

    // ---- moving on from the step ----

    @Test fun movesOnOnceAfterTheWorkIsDone() {
        val a = AutoAdvance()
        assertFalse(a.observe(Stage.SIGN_IN))
        assertFalse(a.observe(Stage.APPROVAL))
        assertFalse(a.observe(Stage.STARTING)) // between approved and connected
        assertFalse(a.observe(Stage.KEY_EXPIRY))
        assertTrue(a.observe(Stage.READY))
        assertFalse(a.observe(Stage.READY)) // once
    }

    @Test fun arrivingWhenAlreadyReadyDoesNotMoveOn() {
        val a = AutoAdvance()
        assertFalse(a.observe(Stage.STARTING))
        assertFalse(a.observe(Stage.READY))
        // Going back to the step later and finding it ready: still no jump.
        assertFalse(a.observe(Stage.READY))
    }

    @Test fun turningItOffInBetweenForgetsTheWork() {
        val a = AutoAdvance()
        a.observe(Stage.SIGN_IN)
        a.observe(Stage.OFF)
        assertFalse(a.observe(Stage.READY))
    }

    @Test fun workAfterReadyMovesOnAgain() {
        val a = AutoAdvance()
        a.observe(Stage.KEY_EXPIRY); assertTrue(a.observe(Stage.READY))
        // "Turn key expiry off instead" -> KEY_EXPIRY again, then off.
        a.observe(Stage.KEY_EXPIRY); assertTrue(a.observe(Stage.READY))
    }

    // ---- key expiry text ----

    @Test fun expiryLines() {
        val now = 1_800_000_000L
        assertEquals("Key expiry is off: this device stays signed in.", TailscaleSetup.expiryLine(0, now, utc))
        val line = TailscaleSetup.expiryLine(now + 180 * 86_400L, now, utc)
        assertTrue(line, line.startsWith("Key expiry is on: this device is signed out on "))
        assertTrue(line, line.contains("(in 180 days)"))
        assertTrue(TailscaleSetup.expiryLine(now + 86_400L + 5, now, utc).contains("(in 1 day)"))
        assertTrue(TailscaleSetup.expiryLine(now + 60, now, utc).contains("today"))
        assertTrue(TailscaleSetup.expiryLine(now - 60, now, utc).startsWith("Key expired on"))
        assertEquals("15 Jan 2027", TailscaleSetup.expiryDate(1_800_000_000L, utc))
    }

    // ---- an older copy of this device (clear data / reinstall) ----

    private fun peer(name: String, host: String, online: Boolean, os: String = "android", ip: String = "100.65.153.68") =
        TailPeer(name, host, ip, os, online, sameUser = true)

    @Test fun findsTheOfflineOldCopyAfterAReSetup() {
        val peers = listOf(
            peer("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", online = false),
            peer("harsh.tail1234.ts.net", "harsh", online = true, os = "linux", ip = "100.70.0.1"),
            peer("gateway-sm-a556e.tail1234.ts.net", "gateway-sm-a556e", online = false, ip = "100.80.0.2"),
        )
        val stale = TailscaleSetup.staleCopies("gateway-sm-x616b-1.tail1234.ts.net.", "gateway-sm-x616b", peers)
        assertEquals(listOf("gateway-sm-x616b.tail1234.ts.net"), stale.map { it.name })
    }

    @Test fun anOnlineCopyIsNotStaleAndNeitherIsAnotherPhone() {
        val peers = listOf(
            peer("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", online = true),
            peer("gateway-sm-x616bx.tail1234.ts.net", "gateway-sm-x616bx", online = false),
        )
        assertTrue(TailscaleSetup.staleCopies("gateway-sm-x616b-1.tail1234.ts.net", "gateway-sm-x616b", peers).isEmpty())
    }

    @Test fun aRenamedOldCopyIsFoundByItsHostName() {
        // The machine was renamed in the admin page, its own host name is still the same.
        val peers = listOf(peer("old-tablet.tail1234.ts.net", "gateway-sm-x616b", online = false),
            peer("gateway-sm-x616b-2.tail1234.ts.net", "", online = false))
        val stale = TailscaleSetup.staleCopies("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", peers)
        assertEquals(2, stale.size)
    }

    @Test fun neverItself() {
        val me = peer("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", online = false)
        assertTrue(TailscaleSetup.staleCopies("GATEWAY-SM-X616B.tail1234.ts.net.", "gateway-sm-x616b", listOf(me)).isEmpty())
        assertTrue(TailscaleSetup.staleCopies("x", "", listOf(me)).isEmpty())
    }

    @Test fun staleLineSaysWhatHappened() {
        assertNull(TailscaleSetup.staleLine("gateway-sm-x616b-1", emptyList()))
        val one = TailscaleSetup.staleLine("gateway-sm-x616b-1",
            listOf(peer("gateway-sm-x616b.tail1234.ts.net", "gateway-sm-x616b", false, ip = "100.65.153.68")))!!
        assertTrue(one, one.contains("as a new device, gateway-sm-x616b-1"))
        assertTrue(one, one.contains("The old entry gateway-sm-x616b (100.65.153.68) is offline"))
        assertTrue(one, one.contains("remove it on the Machines page"))
        val two = TailscaleSetup.staleLine("gateway-sm-x616b-2", listOf(
            peer("gateway-sm-x616b.t.ts.net", "gateway-sm-x616b", false, ip = ""),
            peer("gateway-sm-x616b-1.t.ts.net", "gateway-sm-x616b", false, ip = "")))!!
        assertTrue(two, two.contains("The old entries gateway-sm-x616b, gateway-sm-x616b-1 are offline"))
        assertTrue(two, two.contains("remove them"))
    }

    @Test fun everyReturnHasItsWords() {
        Return.entries.forEach { r ->
            assertTrue(r.name, r.toast.isNotBlank() && r.title.isNotBlank() && r.text.startsWith("Tap to go back to Gateway"))
        }
        assertEquals("Signed in. Now approve this device.", Return.APPROVAL.toast)
    }
}
