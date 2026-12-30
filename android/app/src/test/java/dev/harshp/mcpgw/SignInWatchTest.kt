package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.AdvanceFlag
import dev.harshp.mcpgw.core.SignInWatch
import dev.harshp.mcpgw.core.SignInWatchLogic
import dev.harshp.mcpgw.core.SignInWatchLogic.Decision
import dev.harshp.mcpgw.core.SignInWatchLogic.Outcome
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** Waiting for the Tailscale sign-in: node states, the time limits and the notification. */
class SignInWatchTest {

    @Test fun nodeStates() {
        assertEquals(Outcome.CONNECTED, SignInWatchLogic.outcome("Running"))
        assertEquals(Outcome.APPROVAL, SignInWatchLogic.outcome("NeedsMachineAuth"))
        assertEquals(Outcome.WAITING, SignInWatchLogic.outcome("NeedsLogin"))
        assertEquals(Outcome.WAITING, SignInWatchLogic.outcome("Starting"))
        assertEquals(Outcome.WAITING, SignInWatchLogic.outcome(""))
        assertEquals(Outcome.WAITING, SignInWatchLogic.outcome(null))
    }

    @Test fun nothingPendingDoesNothing() {
        val w = SignInWatch()
        assertFalse(w.pending)
        assertEquals(Decision.NONE, w.onState(Outcome.CONNECTED, appInFront = false, now = 10))
    }

    @Test fun signedInBehindTheBrowserBringsTheAppBack() {
        val w = SignInWatch()
        w.opened(1_000)
        assertTrue(w.pending)
        assertEquals(Decision.NONE, w.onState(Outcome.WAITING, appInFront = false, now = 5_000))
        assertEquals(Decision(bringBack = true, advance = true, done = true), w.onState(Outcome.CONNECTED, false, 30_000))
        assertFalse(w.pending)
        // A later "Running" (reconnect) is not another sign-in.
        assertEquals(Decision.NONE, w.onState(Outcome.CONNECTED, false, 31_000))
    }

    @Test fun signedInWhileTheAppIsShowingOnlyMovesOn() {
        val w = SignInWatch()
        w.opened(0)
        assertEquals(Decision(bringBack = false, advance = true, done = true), w.onState(Outcome.CONNECTED, true, 2_000))
    }

    @Test fun approvalBringsBackOnceThenConnectedAgain() {
        val w = SignInWatch()
        w.opened(0)
        assertEquals(Decision(bringBack = true), w.onState(Outcome.APPROVAL, false, 20_000))
        assertTrue(w.pending)
        // The node repeats its state (refresh every few seconds): no second bring-back.
        assertEquals(Decision.NONE, w.onState(Outcome.APPROVAL, false, 23_000))
        assertEquals(Decision.NONE, w.onState(Outcome.APPROVAL, true, 26_000))
        // Approved in the browser on this same device: back again.
        assertEquals(Decision(bringBack = true, advance = true, done = true), w.onState(Outcome.CONNECTED, false, 90_000))
    }

    @Test fun approvalWhileShowingDoesNotRestart() {
        val w = SignInWatch()
        w.opened(0)
        assertEquals(Decision(bringBack = false), w.onState(Outcome.APPROVAL, true, 1_000))
        assertEquals(Decision(bringBack = false, advance = true, done = true), w.onState(Outcome.CONNECTED, true, 2_000))
    }

    @Test fun reopeningResetsTheApprovalNote() {
        val w = SignInWatch()
        w.opened(0)
        w.onState(Outcome.APPROVAL, false, 1_000)
        w.opened(2_000)
        assertEquals(Decision(bringBack = true), w.onState(Outcome.APPROVAL, false, 3_000))
    }

    @Test fun timesOut() {
        val w = SignInWatch(timeoutMs = 60_000)
        w.opened(0)
        assertEquals(Decision.NONE, w.onState(Outcome.WAITING, false, 60_000))
        assertEquals(Decision(done = true), w.onState(Outcome.CONNECTED, false, 60_001))
        assertFalse(w.pending)
        assertEquals(SignInWatchLogic.TIMEOUT_MS, 15 * 60_000L)
    }

    @Test fun clockBackwardsStops() {
        val w = SignInWatch()
        w.opened(10_000)
        assertEquals(Decision(done = true), w.onState(Outcome.CONNECTED, false, 5_000))
    }

    @Test fun cancel() {
        val w = SignInWatch()
        w.opened(0)
        w.cancel()
        assertEquals(Decision.NONE, w.onState(Outcome.CONNECTED, false, 1))
    }

    @Test fun customTabsBrowserChoice() {
        val tablet = listOf("com.brave.browser", "com.microsoft.emmx", "com.sec.android.app.sbrowser")
        // The default browser (its sign-ins) when it can do Custom Tabs.
        assertEquals("com.microsoft.emmx", SignInWatchLogic.chooseCustomTabsBrowser("com.microsoft.emmx", tablet))
        assertEquals("com.brave.browser", SignInWatchLogic.chooseCustomTabsBrowser("com.brave.browser", tablet))
        // No default ("android" = the chooser): a well-known one first.
        assertEquals("com.sec.android.app.sbrowser", SignInWatchLogic.chooseCustomTabsBrowser("android", tablet))
        assertEquals("com.sec.android.app.sbrowser", SignInWatchLogic.chooseCustomTabsBrowser(null, tablet))
        assertEquals("com.android.chrome", SignInWatchLogic.chooseCustomTabsBrowser(null, tablet + "com.android.chrome"))
        // Default browser without Custom Tabs: still a tab, in another browser.
        assertEquals("com.sec.android.app.sbrowser", SignInWatchLogic.chooseCustomTabsBrowser("org.example.plain", tablet))
        // Unknown providers only: the first.
        assertEquals("org.a", SignInWatchLogic.chooseCustomTabsBrowser(null, listOf("org.a", "org.b")))
        // None: plain browser intent.
        assertNull(SignInWatchLogic.chooseCustomTabsBrowser("com.microsoft.emmx", emptyList()))
    }

    @Test fun advanceFlagIsTakenOnceAndExpires() {
        val f = AdvanceFlag(ttlMs = 1_000)
        assertFalse(f.take(0))
        f.set(100)
        assertTrue(f.peek(500))
        assertTrue(f.take(500))
        assertFalse(f.take(600))
        f.set(100)
        assertFalse(f.take(1_101))
        f.set(100)
        assertFalse(f.take(50)) // clock backwards
    }
}
