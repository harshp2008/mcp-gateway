package dev.harshp.mcpgw.ui

import android.Manifest
import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color
import android.os.Build
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.text.InputType
import android.text.SpannableStringBuilder
import android.text.style.ForegroundColorSpan
import android.widget.EditText
import android.widget.LinearLayout
import android.widget.TextView
import android.widget.Toast
import dev.harshp.mcpgw.core.Device
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.EmbeddedTailnet
import dev.harshp.mcpgw.core.GatewayClient
import org.json.JSONObject
import dev.harshp.mcpgw.core.Pairing
import dev.harshp.mcpgw.features.sudo.ApprovalActivity
import dev.harshp.mcpgw.features.sudo.ComputerSettingsActivity
import dev.harshp.mcpgw.features.sudo.LogActivity
import dev.harshp.mcpgw.features.sudo.PendingStore
import dev.harshp.mcpgw.features.sudo.SudoApi
import dev.harshp.mcpgw.features.sudo.SudoInfo
import dev.harshp.mcpgw.features.sudo.WatchService
import java.util.concurrent.ConcurrentHashMap

/** Paired computers (online dot, bypass, cached password), pending requests, Add computer, Log. */
class MainActivity : Activity() {

    private lateinit var pendingBox: LinearLayout
    private lateinit var devicesBox: LinearLayout
    private lateinit var tailnetRow: TextView
    private var lastTailnetPhase: EmbeddedTailnet.Phase? = null
    private val tailnetListener: () -> Unit = {
        runOnUiThread {
            val now = EmbeddedTailnet.phase
            // Just connected: the computers' dots may have been red only for lack of a route.
            if (now == EmbeddedTailnet.Phase.CONNECTED && lastTailnetPhase != now && lastTailnetPhase != null) refreshInfo()
            lastTailnetPhase = now
            renderTailnet()
        }
    }
    private val infos = ConcurrentHashMap<String, Result<SudoInfo>>()
    private val listener: () -> Unit = { render() }
    private val green = Color.rgb(0x27, 0xAE, 0x60)
    private val red = Color.rgb(0xC0, 0x39, 0x2B)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val col = column()
        tailnetRow = label("", 15f).apply {
            setPadding(dp(8), dp(8), dp(8), dp(8))
            setOnClickListener { showTailnetDialog() }
        }
        col.addView(tailnetRow)
        col.addView(label("Waiting for you", 18f, bold = true).apply { setPadding(0, dp(12), 0, dp(4)) })
        pendingBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(pendingBox)
        col.addView(label("Computers", 18f, bold = true).apply { setPadding(0, dp(16), 0, dp(4)) })
        devicesBox = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        col.addView(devicesBox)

        val row = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; setPadding(0, dp(12), 0, 0) }
        row.addView(button("Pair") { showComputerPicker(null) }, weighted())
        row.addView(button("Paste code") { showAddDialog(null) }, weighted())
        row.addView(button("Log") { openLog() }, weighted())
        row.addView(button("Refresh") { refreshInfo() }, weighted())
        col.addView(row)
        col.addView(button("Keep running in background (battery settings)") {
            startActivity(Intent(Settings.ACTION_IGNORE_BATTERY_OPTIMIZATION_SETTINGS))
        })
        setContentView(scroll(col))

        askNotificationPermission()
        WatchService.start(this)
        handlePairingLink(intent)
    }

    private fun weighted() = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handlePairingLink(intent)
    }

    override fun onResume() {
        super.onResume()
        PendingStore.addListener(listener)
        EmbeddedTailnet.addListener(tailnetListener)
        renderTailnet()
        render()
        refreshInfo()
    }

    override fun onPause() {
        PendingStore.removeListener(listener)
        EmbeddedTailnet.removeListener(tailnetListener)
        super.onPause()
    }

    /** "Tailscale (built in): signed in as ..." / "Not signed in. Tap to sign in." */
    private fun renderTailnet() {
        val phase = EmbeddedTailnet.phase
        val sb = SpannableStringBuilder("● ")
        val color = when (phase) {
            EmbeddedTailnet.Phase.CONNECTED -> green
            EmbeddedTailnet.Phase.OFF, EmbeddedTailnet.Phase.STARTING -> Color.GRAY
            else -> red
        }
        sb.setSpan(ForegroundColorSpan(color), 0, 1, 0)
        sb.append("Tailscale (built in): ").append(EmbeddedTailnet.summary())
        tailnetRow.text = sb
        tailnetRow.setBackgroundColor(if (phase == EmbeddedTailnet.Phase.NEEDS_SIGN_IN) 0x22C0392B else 0x11000000)
    }

    private fun showTailnetDialog() {
        val phase = EmbeddedTailnet.phase
        val options = ArrayList<Pair<String, () -> Unit>>()
        when (phase) {
            EmbeddedTailnet.Phase.CONNECTED -> options += "Sign out and forget this phone" to { confirmSignOut() }
            EmbeddedTailnet.Phase.UNAVAILABLE -> {}
            EmbeddedTailnet.Phase.OFF -> options += "Turn on" to { EmbeddedTailnet.enabled = true }
            else -> options += "Sign in (opens the browser)" to { startSignIn() }
        }
        if (phase != EmbeddedTailnet.Phase.OFF && phase != EmbeddedTailnet.Phase.UNAVAILABLE) {
            options += "Turn off (use only the Tailscale app)" to { EmbeddedTailnet.enabled = false }
        }
        val s = EmbeddedTailnet.status
        val msg = buildString {
            append(EmbeddedTailnet.summary())
            if (s != null && s.keyExpiry > 0) append("\nKey expires ").append(fmtTime(s.keyExpiry.toDouble()))
            append("\n\nThis app runs its own Tailscale node, so sudo requests reach the phone even when the ")
            append("Tailscale app is off. If both are on, the built-in one is tried first.")
        }
        AlertDialog.Builder(this)
            .setTitle("Tailscale (built in)")
            .setMessage(msg)
            .apply {
                options.getOrNull(0)?.let { (t, f) -> setPositiveButton(t) { _, _ -> f() } }
                options.getOrNull(1)?.let { (t, f) -> setNeutralButton(t) { _, _ -> f() } }
            }
            .setNegativeButton("Close", null)
            .show()
    }

    private fun startSignIn() {
        Toast.makeText(this, "Getting the Tailscale sign-in page...", Toast.LENGTH_SHORT).show()
        EmbeddedTailnet.signIn(
            onUrl = { url ->
                runOnUiThread {
                    try {
                        startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                    } catch (e: Exception) {
                        Toast.makeText(this, "No browser found to open the sign-in page", Toast.LENGTH_LONG).show()
                    }
                }
            },
            onFail = { why -> runOnUiThread { Toast.makeText(this, "Sign-in: $why", Toast.LENGTH_LONG).show() } },
        )
    }

    private fun confirmSignOut() {
        AlertDialog.Builder(this)
            .setTitle("Sign out?")
            .setMessage("Removes this phone's built-in node from your tailnet and forgets its keys. You can sign in again later.")
            .setPositiveButton("Sign out") { _, _ -> EmbeddedTailnet.signOut() }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun askNotificationPermission() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.POST_NOTIFICATIONS), 1)
        }
    }

    /** A tapped mcpgw-sudo:// link only prefills the dialog; nothing is saved until "Add". */
    private fun handlePairingLink(i: Intent?) {
        val data = i?.data ?: return
        if (data.scheme == Pairing.SCHEME) showAddDialog(data.toString())
        if (data.scheme == "mcpgw-pair") showComputerPicker(data.host)
    }

    /**
     * Pair by password (2026-12-23, Harsh's rule): over Tailscale, type the computer's name and its sudo
     * password once. The computer checks the password with sudo and that the phone is the same Tailscale
     * user, then hands back a token. The password is sent once and not kept by this screen.
     */
    /** Hosts the app knows to ask "which gateway computers are there?" (from links, pairings). */
    private fun seeds(): MutableSet<String> {
        val p = getSharedPreferences("pairing", MODE_PRIVATE)
        val set = (p.getStringSet("seeds", emptySet()) ?: emptySet()).toMutableSet()
        DeviceStore.all(this).forEach { set.add(android.net.Uri.parse(it.baseUrl).host ?: "") }
        set.remove("")
        return set
    }

    private fun addSeed(h: String) {
        val p = getSharedPreferences("pairing", MODE_PRIVATE)
        p.edit().putStringSet("seeds", seeds().apply { add(h) }).apply()
    }

    private fun friendly(n: String) = n.replace('-', ' ').replace('_', ' ').replaceFirstChar { it.uppercase() }

    /** Tap a computer, then type its password. Computers are found by asking any known one. */
    private fun showComputerPicker(prefillHost: String?) {
        if (prefillHost != null) addSeed(prefillHost)
        val wait = Toast.makeText(this, "Looking for your computers...", Toast.LENGTH_SHORT); wait.show()
        Thread {
            // Right after the app starts the built-in Tailscale node may still be connecting: wait for it.
            var w = 0
            while (EmbeddedTailnet.enabled && EmbeddedTailnet.phase != EmbeddedTailnet.Phase.CONNECTED && w < 30) {
                Thread.sleep(500); w++
            }
            val found = LinkedHashMap<String, String>()   // host -> friendly name
            for (h in seeds()) {
                try {
                    val r = GatewayClient("http://$h:8768", "").get("/v1/hello?computers=1", 25_000)
                    val arr = r.optJSONArray("computers")
                    if (arr != null) for (i in 0 until arr.length()) {
                        val o = arr.getJSONObject(i)
                        found[o.optString("host")] = friendly(o.optString("name"))
                    }
                    if (r.optString("service") == "mcpgw-sudo") found.putIfAbsent(h, friendly(r.optString("device", h)))
                } catch (e: Exception) {
                    android.util.Log.w("mcpgw", "hello $h failed: ${e.message}")
                }
            }
            val paired = DeviceStore.all(this).map { android.net.Uri.parse(it.baseUrl).host }.toSet()
            runOnUiThread {
                if (found.isEmpty()) { showPasswordPair(null); return@runOnUiThread }
                val hosts = found.keys.toList()
                val labels = hosts.map { found[it] + if (it in paired) "  (paired)" else "" }.toTypedArray()
                AlertDialog.Builder(this)
                    .setTitle("Pair which computer?")
                    .setItems(labels) { _, i -> showPasswordPair(hosts[i], found[hosts[i]]) }
                    .setNeutralButton("Type a name") { _, _ -> showPasswordPair(null) }
                    .setNegativeButton("Cancel", null)
                    .show()
            }
        }.start()
    }

    private fun showPasswordPair(prefillHost: String?, title: String? = null) {
        val host = EditText(this).apply {
            hint = "computer name, e.g. mylaptop.tailnet-name.ts.net"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
            if (prefillHost != null) setText(prefillHost)
        }
        val pw = EditText(this).apply {
            hint = "that computer's sudo password"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
            importantForAutofill = android.view.View.IMPORTANT_FOR_AUTOFILL_NO
        }
        val box = column().apply {
            addView(label("Type this computer's sudo password. The computer checks it itself.", 14f))
            if (prefillHost == null) addView(host)
            addView(pw)
        }
        AlertDialog.Builder(this)
            .setTitle(title?.let { "Pair $it" } ?: "Pair a computer")
            .setView(box)
            .setPositiveButton("Pair") { _, _ ->
                val h = host.text.toString().trim().removePrefix("http://").substringBefore('/').substringBefore(':')
                val p = pw.text.toString()
                pw.text.clear()
                if (h.isEmpty() || p.isEmpty()) {
                    Toast.makeText(this, "Type the computer name and its password", Toast.LENGTH_LONG).show()
                    return@setPositiveButton
                }
                Thread {
                    val msg = try {
                        val base = "http://$h:8768"
                        val r = GatewayClient(base, "").post("/v1/pair",
                            JSONObject().put("password", p).put("phone", Build.MODEL ?: "phone"), 30_000)
                        if (r.optBoolean("ok") && r.optString("token").isNotEmpty()) {
                            val name = r.optString("device").ifEmpty { h }
                            DeviceStore.put(this, Device(name, base, r.optString("token")))
                            addSeed(h)
                            "Paired with " + friendly(name)
                        } else when (r.optString("error")) {
                            "wrong_password" -> "Wrong password (" + r.optInt("tries_left") + " tries left)"
                            "locked" -> "Too many wrong passwords. Try again in " + (r.optInt("retry_after") / 60 + 1) + " min"
                            "not_your_tailnet" -> "This phone is not signed in to the same Tailscale account"
                            else -> "Pairing failed: " + r.optString("error")
                        }
                    } catch (e: Exception) {
                        "Could not reach $h: ${e.message}"
                    }
                    runOnUiThread {
                        Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
                        WatchService.start(this); render(); refreshInfo()
                    }
                }.start()
            }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun showAddDialog(prefill: String?) {
        val field = EditText(this).apply {
            hint = "mcpgw-sudo://HOST:8768?device=NAME&token=TOKEN"
            inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS or
                InputType.TYPE_TEXT_FLAG_MULTI_LINE
            if (prefill != null) setText(prefill)
        }
        val box = column().apply {
            addView(label("Paste the pairing string the computer printed.", 14f))
            addView(field)
        }
        AlertDialog.Builder(this)
            .setTitle("Add computer")
            .setView(box)
            .setPositiveButton("Add") { _, _ -> addFromString(field.text.toString()) }
            .setNegativeButton("Cancel", null)
            .show()
    }

    private fun addFromString(s: String) {
        val d: Device = try {
            Pairing.parse(s)
        } catch (e: Exception) {
            Toast.makeText(this, e.message ?: "Bad pairing string", Toast.LENGTH_LONG).show()
            return
        }
        val replacing = DeviceStore.get(this, d.name) != null
        DeviceStore.put(this, d)
        Toast.makeText(this, (if (replacing) "Updated " else "Added ") + d.name, Toast.LENGTH_SHORT).show()
        infos.remove(d.name)
        WatchService.start(this)
        render()
        refreshInfo()
    }

    private fun openLog() {
        val devices = DeviceStore.all(this)
        when (devices.size) {
            0 -> Toast.makeText(this, "No computers yet", Toast.LENGTH_SHORT).show()
            1 -> startActivity(LogActivity.intent(this, devices[0].name))
            else -> AlertDialog.Builder(this)
                .setTitle("Log of which computer?")
                .setItems(devices.map { it.name }.toTypedArray()) { _, which ->
                    startActivity(LogActivity.intent(this, devices[which].name))
                }
                .show()
        }
    }

    private fun refreshInfo() {
        for (d in DeviceStore.all(this)) {
            Thread {
                val r = try {
                    Result.success(SudoApi(d.client()).info())
                } catch (e: Exception) {
                    Result.failure<SudoInfo>(e)
                }
                infos[d.name] = r
                runOnUiThread { render() }
            }.start()
        }
    }

    private fun render() {
        pendingBox.removeAllViews()
        val pending = PendingStore.all()
        if (pending.isEmpty()) {
            pendingBox.addView(label("Nothing waiting.", 14f).apply { setTextColor(Color.GRAY) })
        }
        for ((device, r) in pending) {
            pendingBox.addView(label("$device: ${r.cmd}", 15f, mono = true).apply {
                setPadding(dp(8), dp(10), dp(8), dp(10))
                setBackgroundColor(0x22F2994A)
                setOnClickListener { startActivity(ApprovalActivity.intent(this@MainActivity, device, r)) }
            })
        }

        devicesBox.removeAllViews()
        val devices = DeviceStore.all(this)
        if (devices.isEmpty()) {
            devicesBox.addView(label("No computers paired. Tap Add computer.", 14f).apply { setTextColor(Color.GRAY) })
        }
        for (d in devices) devicesBox.addView(deviceRow(d))
    }

    private fun deviceRow(d: Device): TextView {
        val r = infos[d.name]
        val watch = PendingStore.status(d.name)
        val info = r?.getOrNull()
        val dotColor = when {
            info != null -> green
            watch?.online == true -> green
            r == null && watch == null -> Color.GRAY
            else -> red
        }
        val line2 = when {
            info != null -> buildString {
                append(if (info.bypassOn) "BYPASS ON" else "asks for every sudo")
                append(" · ")
                append(if (info.cached) "password cached (${info.cacheExpiresIn / 60} min left)" else "no cached password")
            }
            r != null -> "offline: ${r.exceptionOrNull()?.message ?: "?"}"
            watch?.online == false -> "offline: ${watch.error ?: "?"}"
            else -> "checking..."
        }
        val sb = SpannableStringBuilder()
        sb.append("● ")
        sb.setSpan(ForegroundColorSpan(dotColor), 0, 1, 0)
        sb.append(d.name)
        sb.append("\n")
        val start = sb.length
        sb.append(line2)
        if (info?.bypassOn == true) sb.setSpan(ForegroundColorSpan(red), start, sb.length, 0)
        return label(sb, 16f).apply {
            setPadding(0, dp(8), 0, dp(8))
            setOnClickListener { startActivity(ComputerSettingsActivity.intent(this@MainActivity, d.name)) }
        }
    }
}
