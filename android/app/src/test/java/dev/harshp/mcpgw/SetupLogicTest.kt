package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.SetupLogic
import dev.harshp.mcpgw.core.SetupLogic.NotifyAction
import dev.harshp.mcpgw.core.SetupLogic.SignInGate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class SetupLogicTest {

    @Test fun notificationsAlreadyOn() {
        assertEquals(NotifyAction.NONE, SetupLogic.notifyAction(granted = true, sdk = 36, askedBefore = true, showRationale = false))
        assertEquals(NotifyAction.NONE, SetupLogic.notifyAction(granted = true, sdk = 29, askedBefore = false, showRationale = false))
    }

    @Test fun firstAskShowsTheDialog() {
        assertEquals(NotifyAction.ASK, SetupLogic.notifyAction(granted = false, sdk = 36, askedBefore = false, showRationale = false))
        assertEquals(NotifyAction.ASK, SetupLogic.notifyAction(granted = false, sdk = 33, askedBefore = false, showRationale = false))
    }

    @Test fun refusedOnceStillAsks() {
        assertEquals(NotifyAction.ASK, SetupLogic.notifyAction(granted = false, sdk = 36, askedBefore = true, showRationale = true))
    }

    @Test fun refusedTwiceOpensSettings() {
        // The dialog no longer shows: the button must not look dead.
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.notifyAction(granted = false, sdk = 36, askedBefore = true, showRationale = false))
    }

    @Test fun beforeAndroid13OnlySettings() {
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.notifyAction(granted = false, sdk = 32, askedBefore = false, showRationale = false))
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.notifyAction(granted = false, sdk = 29, askedBefore = true, showRationale = true))
    }

    @Test fun signInGate() {
        assertEquals(SignInGate.GO, SetupLogic.signInGate(online = true, busy = false, connected = false))
        assertEquals(SignInGate.OFFLINE, SetupLogic.signInGate(online = false, busy = false, connected = false))
        assertEquals(SignInGate.BUSY, SetupLogic.signInGate(online = true, busy = true, connected = false))
        // A second tap while offline and busy is still "busy": one wait at a time.
        assertEquals(SignInGate.BUSY, SetupLogic.signInGate(online = false, busy = true, connected = false))
        assertEquals(SignInGate.ALREADY, SetupLogic.signInGate(online = true, busy = true, connected = true))
        assertEquals(SignInGate.ALREADY, SetupLogic.signInGate(online = false, busy = false, connected = true))
    }

    @Test fun offlineTextHasNoLink() {
        assertEquals(false, SetupLogic.OFFLINE_TEXT.contains("http"))
    }

    @Test fun skipHiddenOnLastStep() {
        assertEquals("Skip", SetupLogic.skipLabel(0, 7))
        assertEquals("Skip", SetupLogic.skipLabel(5, 7))
        assertNull(SetupLogic.skipLabel(6, 7))
    }
}
