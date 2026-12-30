package dev.harshp.mcpgw.ui

import android.content.Context
import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.ui.Modifier
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.Pairing
import dev.harshp.mcpgw.features.sudo.ComputerScreen
import dev.harshp.mcpgw.features.sudo.HistoryScreen
import dev.harshp.mcpgw.features.sudo.WatchService
import dev.harshp.mcpgw.features.sudo.Watchdog
import dev.harshp.mcpgw.features.update.UpdateScreen

/** Screens of the main window. A tiny back stack instead of a navigation library. */
sealed interface Route {
    /** The list of computers. */
    data object Home : Route
    /** First-run set-up. */
    data object Onboarding : Route
    /** Add a computer. */
    data class Add(val code: String? = null) : Route
    /** One computer's page. */
    data class Computer(val name: String) : Route
    /** v0.3.1: History of every computer; [name] preselects one computer's filter chip. */
    data class History(val name: String? = null, val quiet: Boolean = false) : Route
    /** v0.4: app updates from GitHub Releases. */
    data object Updates : Route
}

/** The stack of screens. */
class Nav(private val stack: MutableList<Route>) {
    val top: Route get() = stack.last()
    val canPop: Boolean get() = stack.size > 1
    /** Open a screen. */
    fun push(r: Route) { stack.add(r) }
    // removeAt, not removeLast(): List.removeLast is a Java 21 method missing before Android 15.
    fun pop() { if (stack.size > 1) stack.removeAt(stack.lastIndex) }
    /** Replace the whole stack. */
    fun reset(r: Route) { stack.clear(); stack.add(r) }
}

/** Home, onboarding, add computer, per-computer settings and log, all in Compose. */
class MainActivity : ComponentActivity() {

    private val stack = mutableStateListOf<Route>()
    private val nav = Nav(stack)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        val prefs = getSharedPreferences("app", MODE_PRIVATE)
        val hasDevices = DeviceStore.all(this).isNotEmpty()
        // Upgrade from 0.2.x with a computer already paired: no forced onboarding (Home shows
        // a "Finish setup" card for anything missing, e.g. the battery exemption).
        if (hasDevices && !prefs.getBoolean("onboarded", false)) prefs.edit().putBoolean("onboarded", true).apply()
        stack.add(Route.Home)
        if (!prefs.getBoolean("onboarded", false)) stack.add(Route.Onboarding)
        handleLink(intent)

        WatchService.start(this)
        Watchdog.schedule(this)

        setContent {
            GatewayTheme {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                    BackHandler(enabled = nav.canPop) { nav.pop() }
                    when (val r = nav.top) {
                        Route.Home -> HomeScreen(nav)
                        Route.Onboarding -> OnboardingScreen(nav, onDone = {
                            prefs.edit().putBoolean("onboarded", true).apply()
                            WatchService.start(this); Watchdog.schedule(this)
                            nav.reset(Route.Home)
                        })
                        is Route.Add -> AddComputerScreen(nav, r.code)
                        is Route.Computer -> ComputerScreen(nav, r.name)
                        is Route.History -> HistoryScreen(nav, r.name, r.quiet)
                        Route.Updates -> UpdateScreen(nav)
                    }
                }
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handleLink(intent)
    }

    override fun onResume() {
        super.onResume()
        SignInReturn.foreground(this, true)
        Live.bump() // permissions / battery exemption may have changed in Settings
    }

    override fun onPause() {
        SignInReturn.foreground(this, false)
        super.onPause()
    }

    /** Links only prefill: nothing is paired until the user confirms. */
    private fun handleLink(i: Intent?) {
        if (i?.hasExtra(SignInReturn.EXTRA_RETURN) == true) { SignInReturn.toastFor(i, this); return }
        if (i?.getBooleanExtra(EXTRA_UPDATES, false) == true) { if (nav.top != Route.Updates) nav.push(Route.Updates); return }
        i?.getStringExtra(EXTRA_LOG)?.let { if (DeviceStore.get(this, it) != null) nav.push(Route.History(it, quiet = true)); return }
        i?.getStringExtra(EXTRA_COMPUTER)?.let { if (DeviceStore.get(this, it) != null && nav.top != Route.Computer(it)) nav.push(Route.Computer(it)); return }
        val data = i?.data ?: return
        when (data.scheme) {
            Pairing.SCHEME -> nav.push(Route.Add(code = data.toString()))
            "mcpgw-pair" -> { data.host?.let { Discovery.addSeed(this, it) }; nav.push(Route.Add()) }
        }
    }

    companion object {
        private const val EXTRA_LOG = "log"
        private const val EXTRA_COMPUTER = "computer"
        private const val EXTRA_UPDATES = "updates"

        fun updatesIntent(ctx: Context): Intent =
            Intent(ctx, MainActivity::class.java)
                .setAction("dev.harshp.mcpgw.UPDATES")
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra(EXTRA_UPDATES, true)

        fun computerIntent(ctx: Context, device: String): Intent =
            Intent(ctx, MainActivity::class.java)
                .setAction("dev.harshp.mcpgw.COMPUTER:$device")
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra(EXTRA_COMPUTER, device)

        fun logIntent(ctx: Context, device: String): Intent =
            Intent(ctx, MainActivity::class.java)
                .setAction("dev.harshp.mcpgw.LOG:$device")
                .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP)
                .putExtra(EXTRA_LOG, device)
    }
}
