package dev.harshp.mcpgw.features.sudo

import android.app.NotificationManager
import android.content.Context
import android.content.Intent
import android.graphics.BitmapFactory
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.view.WindowManager
import android.widget.Toast
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import dev.harshp.mcpgw.core.DeviceStore
import dev.harshp.mcpgw.core.Discovery
import dev.harshp.mcpgw.core.Notifications
import dev.harshp.mcpgw.ui.GatewayTheme
import dev.harshp.mcpgw.ui.Mono
import dev.harshp.mcpgw.ui.SectionCard
import dev.harshp.mcpgw.ui.nowSec
import dev.harshp.mcpgw.ui.readingWidth
import kotlinx.coroutines.delay

/** What the crash screen shows; the activity fills it, the UI test builds it by hand. */
data class CrashScreenState(
    val laptop: String,
    val crash: CrashInfo?,
    val mode: String?,
    val requestedAt: Double,
    val expiresAt: Double,
    val now: Double,
    val camera: Boolean,
    /** This phone has its key for this laptop (else the screen offers "Set up this phone"). */
    val hasKey: Boolean,
    val busy: Boolean = false,
    val gone: Boolean = false,
    val status: String? = null,
)

/**
 * "Log back in after a crash" (broker 0.1.4, docs/REBOOT.md). Opened from the notification or the Home card.
 * - The password is typed every time: a saved or bypass password is never used for this.
 * - The answer (yes or no) is signed by this phone's Keystore key after a fingerprint ([CrashKey]).
 * - The camera picture lives in memory only while this screen is open; FLAG_SECURE keeps it out of screenshots
 *   and the recents list.
 */
class CrashLoginActivity : ComponentActivity() {

    private val typed = mutableStateOf("")
    private val main = Handler(Looper.getMainLooper())

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.setFlags(WindowManager.LayoutParams.FLAG_SECURE, WindowManager.LayoutParams.FLAG_SECURE)
        enableEdgeToEdge()
        val device = intent.getStringExtra(EXTRA_DEVICE) ?: return finish()
        val id = intent.getStringExtra(EXTRA_ID) ?: return finish()
        val nonce = intent.getStringExtra(EXTRA_NONCE) ?: return finish()
        val laptopName = intent.getStringExtra(EXTRA_LAPTOP) ?: return finish()
        val crash = intent.getStringExtra(EXTRA_KIND)?.let { CrashInfo(it, null, intent.getStringExtra(EXTRA_TEXT) ?: "") }
        val mode = intent.getStringExtra(EXTRA_MODE)
        val requestedAt = intent.getDoubleExtra(EXTRA_REQUESTED, 0.0)
        val expiresAt = intent.getDoubleExtra(EXTRA_EXPIRES, 0.0)
        val camera = intent.getBooleanExtra(EXTRA_CAMERA, false)
        setContent {
            GatewayTheme {
                Surface(Modifier.fillMaxSize(), color = MaterialTheme.colorScheme.surface) {
                    Screen(device, id, nonce, laptopName, crash, mode, requestedAt, expiresAt, camera)
                }
            }
        }
    }

    override fun onStop() {
        super.onStop()
        typed.value = ""
    }

    override fun onDestroy() {
        typed.value = ""
        super.onDestroy()
    }

    private fun api(device: String): SudoApi? = DeviceStore.get(this, device)?.let { SudoApi(it.client()) }

    private fun background(work: () -> Unit) = Thread(work, "crash-login").start()

    @Composable
    private fun Screen(
        device: String, id: String, nonce: String, laptopName: String, crash: CrashInfo?, mode: String?,
        requestedAt: Double, expiresAt: Double, camera: Boolean,
    ) {
        var now by remember { mutableDoubleStateOf(nowSec()) }
        var busy by remember { mutableStateOf(false) }
        var gone by remember { mutableStateOf(false) }
        var status by remember { mutableStateOf<String?>(null) }
        var hasKey by remember { mutableStateOf(CrashKey.has(device)) }
        var picture by remember { mutableStateOf<ImageBitmap?>(null) }
        var peeking by remember { mutableStateOf(false) }
        var cameraNote by remember { mutableStateOf<String?>(null) }
        LaunchedEffect(Unit) { while (true) { now = nowSec(); delay(500) } }
        // Camera peek: one picture about every 1.5 s, only while asked for and on screen. Never written anywhere.
        LaunchedEffect(peeking) {
            while (peeking) {
                background {
                    val (jpeg, err) = try { api(device)?.crashCamera(id) ?: (null to "not_found") } catch (e: Exception) { null to (e.message ?: "network error") }
                    val bmp = jpeg?.let { BitmapFactory.decodeByteArray(it, 0, it.size)?.asImageBitmap() }
                    jpeg?.fill(0)
                    main.post {
                        if (bmp != null) { picture = bmp; cameraNote = null }
                        else cameraNote = when (err) {
                            "camera_off" -> "Camera peek is turned off on the laptop."
                            "not_found" -> "The request is gone."
                            "camera_busy" -> null
                            else -> "No picture (lid closed, or no camera access): $err"
                        }
                        if (err == "camera_off" || err == "not_found") peeking = false
                    }
                }
                delay(1500)
            }
        }
        DisposableEffect(Unit) { onDispose { picture = null } }
        val laptop = Discovery.friendly(device)

        fun finishWith(text: String) {
            getSystemService(NotificationManager::class.java).cancel(Notifications.requestNotifId(device, id))
            PendingStore.drop(device, id)
            Toast.makeText(this, text, Toast.LENGTH_LONG).show()
            finish()
        }

        fun answer(approve: Boolean) {
            if (busy || gone) return
            val pw = typed.value
            if (approve && pw.isEmpty()) { status = "Type the password first."; return }
            val keyId = CrashKey.keyId(device) ?: run { hasKey = false; status = CrashLogin.errorText("no_key"); return }
            status = null
            busy = true
            val decision = if (approve) "approve" else "deny"
            CrashKey.sign(this, device, CrashLogin.signedText(laptopName, id, nonce, decision, expiresAt),
                if (approve) "Log $laptop back in" else "Say no to $laptop",
                onSigned = { sig ->
                    typed.value = "" // cleared from the screen before the network call
                    status = if (approve) "Logging $laptop back in..." else null
                    background {
                        val r = try { api(device)?.crashAnswer(id, approve, if (approve) pw else null, sig, keyId) ?: AnswerResult(false, "This computer is no longer paired") }
                        catch (e: Exception) { AnswerResult(false, e.message ?: "network error") }
                        main.post {
                            busy = false
                            when {
                                r.ok -> finishWith(if (approve) "$laptop is logging back in" else "Left at the login screen")
                                else -> {
                                    if (r.error in listOf("expired", "not_found", "already_answered", "already_logged_in")) gone = true
                                    if (r.error == "bad_signature" || r.error == "no_key") hasKey = false
                                    status = CrashLogin.errorText(r.error)
                                }
                            }
                        }
                    }
                },
                onFail = { why -> busy = false; hasKey = CrashKey.has(device); if (why != "Cancelled") status = why })
        }

        fun setUp() {
            if (busy) return
            val pw = typed.value
            if (pw.isEmpty()) { status = "Type the password first: setting up needs it once."; return }
            CrashKey.biometricsReady(this)?.let { status = it; return }
            busy = true; status = "Setting up this phone..."
            background {
                val r = try {
                    val pub = CrashKey.create(device)
                    api(device)?.crashRegister(pub, pw) ?: AnswerResult(false, "This computer is no longer paired")
                } catch (e: Exception) { AnswerResult(false, e.message ?: "Keystore error") }
                main.post {
                    busy = false
                    if (r.ok) { hasKey = true; status = "This phone is set up. Now log back in." }
                    else { CrashKey.forget(device); hasKey = false; status = CrashLogin.errorText(r.error) }
                }
            }
        }

        CrashLoginContent(
            CrashScreenState(laptop, crash, mode, requestedAt, expiresAt, now, camera, hasKey, busy, gone, status),
            password = typed.value, onPassword = { typed.value = it },
            onApprove = { answer(true) }, onDeny = { answer(false) }, onSetUp = { setUp() },
            picture = picture, peeking = peeking, cameraNote = cameraNote, onPeek = { peeking = !peeking },
            onClose = { finish() },
        )
    }

    companion object {
        private const val EXTRA_DEVICE = "device"
        private const val EXTRA_ID = "id"
        private const val EXTRA_NONCE = "nonce"
        private const val EXTRA_LAPTOP = "laptop"
        private const val EXTRA_KIND = "kind"
        private const val EXTRA_TEXT = "text"
        private const val EXTRA_MODE = "mode"
        private const val EXTRA_REQUESTED = "requested_at"
        private const val EXTRA_EXPIRES = "expires_at"
        private const val EXTRA_CAMERA = "camera"

        fun intent(ctx: Context, device: String, r: PendingRequest): Intent =
            Intent(ctx, CrashLoginActivity::class.java)
                .setAction("dev.harshp.mcpgw.CRASH_LOGIN:$device:${r.id}")
                .putExtra(EXTRA_DEVICE, device)
                .putExtra(EXTRA_ID, r.id)
                .putExtra(EXTRA_NONCE, r.nonce)
                .putExtra(EXTRA_LAPTOP, r.laptop)
                .putExtra(EXTRA_KIND, r.crash?.kind)
                .putExtra(EXTRA_TEXT, r.crash?.text)
                .putExtra(EXTRA_MODE, r.mode)
                .putExtra(EXTRA_REQUESTED, r.requestedAt)
                .putExtra(EXTRA_EXPIRES, r.expiresAt)
                .putExtra(EXTRA_CAMERA, r.camera)
    }
}

/**
 * The crash screen without Android services (CrashLoginUiTest draws it). Material 3 Expressive: the green
 * brand primary for the one main action, tonal cards, the wavy countdown; the error colour only for an error
 * message, never for a choice.
 */
@Composable
fun CrashLoginContent(
    s: CrashScreenState,
    password: String,
    onPassword: (String) -> Unit,
    onApprove: () -> Unit,
    onDeny: () -> Unit,
    onSetUp: () -> Unit,
    picture: ImageBitmap? = null,
    peeking: Boolean = false,
    cameraNote: String? = null,
    onPeek: () -> Unit = {},
    onClose: () -> Unit = {},
) {
    val left = if (s.expiresAt > 0) s.expiresAt - s.now else Double.MAX_VALUE
    val expired = s.expiresAt > 0 && left <= 0
    val total = if (s.expiresAt > 0 && s.requestedAt > 0) (s.expiresAt - s.requestedAt).coerceAtLeast(1.0) else 0.0
    val enabled = !s.busy && !expired && !s.gone
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().imePadding().verticalScroll(rememberScrollState()).readingWidth().padding(20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        Text("Log back in after a crash", style = MaterialTheme.typography.labelLarge, color = MaterialTheme.colorScheme.primary)
        Text("${s.laptop} is at the login screen", style = MaterialTheme.typography.headlineMedium)
        Text(CrashLogin.whatHappened(s.crash, s.laptop), style = MaterialTheme.typography.bodyLarge)
        if (!s.crash?.text.isNullOrBlank()) {
            Card(colors = CardDefaults.cardColors(containerColor = MaterialTheme.colorScheme.surfaceContainerHighest),
                modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Text("What the laptop saw", style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    Spacer(Modifier.height(8.dp))
                    Text(s.crash!!.text, fontFamily = Mono, style = MaterialTheme.typography.bodyMedium)
                }
            }
        }
        if (s.camera) {
            SectionCard {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Laptop camera", style = MaterialTheme.typography.titleMedium)
                    Text("Look before you log it in. The camera light comes on; nothing is saved on the laptop or here.",
                        style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    if (peeking && picture != null) {
                        Image(picture, "The laptop camera now", contentScale = ContentScale.Crop,
                            modifier = Modifier.fillMaxWidth().aspectRatio(4f / 3f).testTag("camera"))
                    }
                    cameraNote?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant) }
                    TextButton(onClick = onPeek, enabled = enabled, shapes = ButtonDefaults.shapes()) {
                        Text(if (peeking) "Stop the camera" else "Show the camera")
                    }
                }
            }
        }
        if (s.expiresAt > 0) {
            Column {
                Text(if (expired) "Expired. The laptop asks again if it is still at the login screen."
                    else "Answer within ${(left / 60).toInt()} min ${(left % 60).toInt()} s",
                    style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
                if (total > 0) {
                    Spacer(Modifier.height(8.dp))
                    LinearWavyProgressIndicator(progress = { (left / total).toFloat().coerceIn(0f, 1f) }, modifier = Modifier.fillMaxWidth())
                }
            }
        }
        OutlinedTextField(
            value = password, onValueChange = onPassword, singleLine = true,
            label = { Text("Password for ${s.laptop}") },
            supportingText = { Text("Typed every time for this; a saved password is never used.") },
            visualTransformation = PasswordVisualTransformation(),
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
            enabled = enabled,
            modifier = Modifier.fillMaxWidth().testTag("password"),
        )
        if (s.hasKey) {
            Text(CrashLogin.whatYesDoes(s.mode, s.laptop), style = MaterialTheme.typography.bodyLarge,
                color = MaterialTheme.colorScheme.onSurfaceVariant)
        } else {
            Text("This phone is not set up for ${s.laptop} yet. Setting up makes a key that only your fingerprint " +
                "can use and gives the laptop its public half (needs the password once).",
                style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        s.status?.let { Text(it, style = MaterialTheme.typography.bodyLarge, color = MaterialTheme.colorScheme.error) }
        if (s.hasKey) {
            Button(
                onClick = onApprove, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight),
            ) {
                Icon(Icons.Filled.Lock, null, Modifier.size(22.dp)); Spacer(Modifier.width(10.dp))
                Text(if (s.busy) "Working..." else "Log back in", style = MaterialTheme.typography.titleMedium)
            }
            OutlinedButton(
                onClick = onDeny, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight),
            ) { Text("Not now (stay at the login screen)") }
        } else {
            Button(
                onClick = onSetUp, enabled = enabled, shapes = ButtonDefaults.shapes(),
                modifier = Modifier.fillMaxWidth().heightIn(min = ButtonDefaults.MediumContainerHeight),
            ) { Text(if (s.busy) "Working..." else "Set up this phone", style = MaterialTheme.typography.titleMedium) }
        }
        if (s.gone || expired) {
            TextButton(onClick = onClose, shapes = ButtonDefaults.shapes(), modifier = Modifier.fillMaxWidth()) { Text("Close") }
        }
    }
}
