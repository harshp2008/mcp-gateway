package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.SetupLogic
import dev.harshp.mcpgw.core.SetupLogic.NotifyAction
import dev.harshp.mcpgw.core.SetupLogic.SignInGate
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Test

/** First-run set-up: the notification step on each Android version, the sign-in gate and Skip. */
class SetupLogicTest {

    @Test fun notificationsAlreadyOn() {
        assertEquals(NotifyAction.NONE, SetupLogic.notifyAction(granted = true, sdk = 36))
        assertEquals(NotifyAction.NONE, SetupLogic.notifyAction(granted = true, sdk = 29))
    }

    @Test fun android13AndLaterAsksAndroidFirst() {
        assertEquals(NotifyAction.ASK, SetupLogic.notifyAction(granted = false, sdk = 33))
        assertEquals(NotifyAction.ASK, SetupLogic.notifyAction(granted = false, sdk = 36))
    }

    @Test fun beforeAndroid13OnlySettings() {
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.notifyAction(granted = false, sdk = 32))
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.notifyAction(granted = false, sdk = 29))
    }

    @Test fun grantedInTheDialog() {
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = true, answeredInMs = 1800, showRationale = false))
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = true, answeredInMs = 50, showRationale = false))
    }

    @Test fun refusedInTheDialogStaysPut() {
        // A person tapped Don't allow (took a while): respect it, open nothing.
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = false, answeredInMs = 1500, showRationale = true))
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = false, answeredInMs = 1500, showRationale = false))
    }

    @Test fun noDialogOpensSettings() {
        // Refused twice before: Android answers at once without a dialog. The button must not look dead.
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.afterRequest(granted = false, answeredInMs = 120, showRationale = false))
        assertEquals(NotifyAction.OPEN_SETTINGS, SetupLogic.afterRequest(granted = false, answeredInMs = 0, showRationale = false))
        // Fast but Android would still explain: not the "don't ask again" state.
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = false, answeredInMs = 120, showRationale = true))
        // Clock went backwards (should not happen with elapsedRealtime): do nothing.
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = false, answeredInMs = -5, showRationale = false))
        assertEquals(NotifyAction.NONE, SetupLogic.afterRequest(granted = false, answeredInMs = SetupLogic.NO_DIALOG_MS, showRationale = false))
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
        assertFalse(SetupLogic.OFFLINE_TEXT.contains("http"))
    }

    @Test fun skipHiddenOnLastStep() {
        assertEquals("Skip", SetupLogic.skipLabel(0, 7))
        assertEquals("Skip", SetupLogic.skipLabel(5, 7))
        assertNull(SetupLogic.skipLabel(6, 7))
    }
}
