package dev.harshp.mcpgw

import android.app.Application
import android.app.NotificationManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.ActivityInfo
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.net.ConnectivityManager
import android.net.NetworkInfo
import android.os.Looper
import androidx.activity.ComponentActivity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.junit4.createAndroidComposeRule
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.performScrollTo
import androidx.lifecycle.Lifecycle
import androidx.test.core.app.ApplicationProvider
import dev.harshp.mcpgw.core.UpdateLogic
import dev.harshp.mcpgw.core.Updater
import dev.harshp.mcpgw.core.Updater.Phase
import dev.harshp.mcpgw.features.update.InstallReceiver
import dev.harshp.mcpgw.features.update.UpdateScreen
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.Live
import dev.harshp.mcpgw.ui.Nav
import dev.harshp.mcpgw.ui.Route
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowNetworkInfo

/**
 * The App updates screen over the real Updater state and InstallReceiver. Harsh, 26 Dec 11:34: "I quit and now I
 * can't update": Download and install and the refresh icon stayed off after an install Android never answered.
 * One test per way it can be interrupted; each ends with a working button. Phone size (SM-A556E).
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [34], qualifiers = "w384dp-h832dp-450dpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class UpdateScreenTest {
    @get:Rule val compose = createAndroidComposeRule<ComponentActivity>()

    private val app: Context = ApplicationProvider.getApplicationContext()
    private val state get() = Updater.State
    // hosts the app refuses: an attempt fails at once, with no network
    private val release = UpdateLogic.Release(
        "v9.0.0", "Gateway 9.0.0", NOTES_SAMPLE, "9.0.0", "mcp-gateway-android-9.0.0.apk",
        "https://refused.invalid/a.apk", 46_000_000, "https://refused.invalid/SHA256SUMS",
    )

    @Before fun setUp() {
        state.reset()
        state.release = release
        state.phase = Phase.AVAILABLE
        shadowOf(app.packageManager).setCanRequestPackageInstalls(true)
        metered(false)
        // a check must not reach GitHub from a test
        Updater.latest = { release }
    }

    private fun metered(yes: Boolean) =
        shadowOf(app.getSystemService(ConnectivityManager::class.java)).setDefaultNetworkActive(true).also {
            shadowOf(app.getSystemService(ConnectivityManager::class.java)).setActiveNetworkInfo(ShadowNetworkInfo.newInstance(
                NetworkInfo.DetailedState.CONNECTED, if (yes) ConnectivityManager.TYPE_MOBILE else ConnectivityManager.TYPE_WIFI,
                0, true, NetworkInfo.State.CONNECTED))
        }

    @After fun tearDown() = state.reset()

    private fun show() = compose.setContent { GatewayTheme(false) { UpdateScreen(Nav(mutableListOf(Route.Home, Route.Updates))) } }

    private fun install() = compose.onNodeWithTag("update:install")
    private fun refresh() = compose.onNodeWithContentDescription("Check for updates")

    /** A committed session, as install() leaves it: the screen is now waiting for Android. */
    private fun handOver(): Int {
        val id = app.packageManager.packageInstaller.createSession(
            PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply { setAppPackageName(app.packageName) })
        state.phase = Phase.INSTALLING
        state.message = Updater.CONFIRM_MESSAGE
        state.sessionId = id
        state.handedOver = true
        return id
    }

    private fun report(status: Int, id: Int, confirm: Intent? = null) {
        val i = Intent(InstallReceiver.ACTION).putExtra(PackageInstaller.EXTRA_STATUS, status)
            .putExtra(PackageInstaller.EXTRA_SESSION_ID, id)
        if (confirm != null) i.putExtra(Intent.EXTRA_INTENT, confirm)
        compose.runOnUiThread { InstallReceiver().onReceive(app, i) }
        shadowOf(Looper.getMainLooper()).idle()
        compose.waitForIdle()
    }

    private fun passTime(ms: Long = Updater.ANSWER_GRACE_MS + 500) {
        compose.waitForIdle()          // the screen has seen the new state before its clock moves
        compose.mainClock.advanceTimeBy(ms)
        compose.waitForIdle()
    }

    private fun assertCanRetry() {
        install().assertIsDisplayed().assertIsEnabled()
        refresh().assertIsEnabled()
    }

    @Test fun theButtonIsPinnedAndTheNotesAreDrawn() {
        show()
        // on screen without any scrolling, although the notes are far longer than the screen
        install().assertIsDisplayed().assertIsEnabled()
        compose.onNodeWithText("## New", substring = true).assertDoesNotExist()
        compose.onNodeWithText("**", substring = true).assertDoesNotExist()
        compose.onNodeWithText("System").assertExists()
        compose.onNodeWithTag("md:table").assertExists()
        // the last line above the bar can be scrolled into view, and stays clear of the bar
        compose.onNodeWithText("Check once a day").performScrollTo().assertIsDisplayed()
        val last = compose.onNodeWithText("Check once a day").fetchSemanticsNode().boundsInRoot
        val bar = compose.onNodeWithTag("update:bar").fetchSemanticsNode().boundsInRoot
        assertTrue("$last above $bar", last.bottom <= bar.top)
    }

    @Test fun whileAndroidHasNotBeenGivenTheFileNothingCanInterrupt() {
        show()
        compose.runOnUiThread { state.phase = Phase.INSTALLING; state.message = Updater.CONFIRM_MESSAGE }
        passTime(30_000)
        install().assertIsNotEnabled()
        refresh().assertIsNotEnabled()
    }

    @Test fun cancelOnAndroidsDialog() {
        var id = 0
        show()
        compose.runOnUiThread { id = handOver() }
        compose.waitForIdle()
        report(PackageInstaller.STATUS_FAILURE_ABORTED, id)
        assertEquals(Phase.ERROR, state.phase)
        compose.onNodeWithText("Update cancelled.").assertIsDisplayed()
        assertCanRetry()
    }

    @Test fun anInstallAndroidRefuses() {
        var id = 0
        show()
        compose.runOnUiThread { id = handOver() }
        report(PackageInstaller.STATUS_FAILURE_STORAGE, id)
        compose.onNodeWithText("Android didn't install it.").assertIsDisplayed()
        assertCanRetry()
    }

    /** The dialog left with Home, or the app swiped from recents over it: Android sends nothing at all. */
    @Test fun theDialogGoesAwayWithoutAnAnswer() {
        show()
        compose.runOnUiThread { handOver() }
        compose.waitForIdle()
        install().assertIsNotEnabled()
        passTime()
        assertTrue(state.retryOffered)
        compose.onNodeWithText(Updater.NO_ANSWER_MESSAGE).assertIsDisplayed()
        assertCanRetry()
    }

    /** Harsh's case: the app quit mid-download, the dialog blocked in the background, then the screen opened again. */
    @Test fun openedAgainAfterQuittingMidInstall() {
        handOver()      // happened while no screen was up
        show()
        passTime()
        assertCanRetry()
    }

    /** While Android's dialog is in front the screen is not resumed: no offer is made behind it. */
    @Test fun nothingIsOfferedWhileTheDialogIsInFront() {
        show()
        compose.activityRule.scenario.moveToState(Lifecycle.State.STARTED)
        handOver()
        compose.mainClock.advanceTimeBy(30_000)
        assertFalse(state.retryOffered)
        compose.activityRule.scenario.moveToState(Lifecycle.State.RESUMED)
        passTime()
        assertTrue(state.retryOffered)
    }

    /** Swiped away mid-download: the watcher keeps the process, the download goes on, and the screen shows it. */
    @Test fun openedAgainMidDownload() {
        state.phase = Phase.DOWNLOADING
        state.progress = 0.4f
        show()
        compose.onNodeWithText("Downloading...").assertIsDisplayed()
        install().assertIsNotEnabled()
        compose.runOnUiThread { Updater.downloadAndInstall(app) }      // a second tap starts nothing
        assertEquals(Phase.DOWNLOADING, state.phase)
    }

    @Test fun aFailedDownloadCanBeRetried() {
        show()
        install().performClick()
        compose.waitUntil(5_000) { shadowOf(Looper.getMainLooper()).idle(); state.phase == Phase.ERROR }
        assertTrue(state.message!!, state.message!!.startsWith("Download failed: Refused download address"))
        assertCanRetry()
    }

    @Test fun retryGivesUpTheOldSessionAndIgnoresItsLateAnswer() {
        var id = 0
        show()
        compose.runOnUiThread { id = handOver() }
        passTime()
        install().performClick()
        compose.waitUntil(5_000) { shadowOf(Looper.getMainLooper()).idle(); state.phase == Phase.ERROR }
        assertTrue(app.packageManager.packageInstaller.mySessions.isEmpty())
        val before = state.message
        report(PackageInstaller.STATUS_FAILURE_ABORTED, id)
        assertEquals("the old answer changes nothing", before, state.message)
        report(PackageInstaller.STATUS_PENDING_USER_ACTION, id, Intent("x.CONFIRM"))
        assertEquals(before, state.message)
    }

    @Test fun aLateAnswerForTheCurrentSessionStillCounts() {
        var id = 0
        show()
        compose.runOnUiThread { id = handOver() }
        passTime()
        report(PackageInstaller.STATUS_FAILURE_ABORTED, id)
        compose.onNodeWithText("Update cancelled.").assertIsDisplayed()
        assertFalse(state.retryOffered)
    }

    /**
     * Found on an emulator: a dialog left from an earlier attempt keeps the installer's task alive, a plain
     * NEW_TASK start only brings it forward, and its "Update" approves the abandoned session. Both ways of
     * opening the dialog (at once, and from the notification) must replace that task.
     */
    @Test fun theConfirmDialogReplacesOneLeftFromAnEarlierAttempt() {
        val dialog = ComponentName("com.android.packageinstaller", "com.android.packageinstaller.Confirm")
        shadowOf(app.packageManager).installPackage(PackageInfo().apply {
            packageName = dialog.packageName
            applicationInfo = ApplicationInfo().apply { packageName = dialog.packageName; flags = ApplicationInfo.FLAG_SYSTEM }
            activities = arrayOf(ActivityInfo().also { it.packageName = dialog.packageName; it.name = dialog.className; it.applicationInfo = applicationInfo })
        })
        var id = 0
        show()
        compose.runOnUiThread { id = handOver() }
        report(PackageInstaller.STATUS_PENDING_USER_ACTION, id, Intent("x.CONFIRM").setComponent(dialog))
        val want = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        val opened = shadowOf(app as Application).nextStartedActivity
        assertEquals(dialog, opened.component)
        assertEquals(want, opened.flags and want)
        val notice = shadowOf(app.getSystemService(NotificationManager::class.java)).allNotifications.single()
        assertEquals(want, shadowOf(notice.contentIntent).savedIntent.flags and want)
    }

    @Test fun refreshAfterNoAnswerStartsClean() {
        show()
        compose.runOnUiThread { handOver() }
        passTime()
        refresh().performClick()
        compose.waitForIdle()
        assertEquals("sessions left", emptyList<Int>(), app.packageManager.packageInstaller.mySessions.map { it.sessionId })
        assertFalse("still handed over", state.handedOver)
        assertEquals(-1, state.sessionId)
    }

    /** On mobile data the question is asked in the pinned area; "Update now" then starts the download. */
    @Test fun mobileDataIsAskedInThePinnedArea() {
        metered(true)
        show()
        install().performClick()
        compose.onNodeWithText("You are on mobile data", substring = true).assertIsDisplayed()
        compose.onNodeWithText("On Wi-Fi").assertIsDisplayed()
        compose.onNodeWithText("Update now").performClick()
        compose.waitUntil(5_000) { shadowOf(Looper.getMainLooper()).idle(); state.phase == Phase.ERROR }
        assertCanRetry()
    }

    /** Install permission denied: the pinned button leads to the setting instead of sitting greyed out. */
    @Test fun permissionDeniedThenAllowed() {
        shadowOf(app.packageManager).setCanRequestPackageInstalls(false)
        show()
        compose.onNodeWithTag("update:allow").assertIsDisplayed().assertIsEnabled()
        install().assertDoesNotExist()
        refresh().assertIsEnabled()
        // back from Settings, still denied: the same button
        compose.runOnUiThread { Live.bump() }
        compose.onNodeWithTag("update:allow").assertIsEnabled()
        shadowOf(app.packageManager).setCanRequestPackageInstalls(true)
        compose.runOnUiThread { Live.bump() }
        compose.waitForIdle()
        assertCanRetry()
    }
}
