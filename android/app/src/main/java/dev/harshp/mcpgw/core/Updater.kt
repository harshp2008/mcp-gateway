package dev.harshp.mcpgw.core

import android.app.PendingIntent
import android.app.job.JobInfo
import android.app.job.JobScheduler
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageInfo
import android.content.pm.PackageInstaller
import android.content.pm.PackageManager
import android.content.pm.Signature
import android.net.ConnectivityManager
import android.net.Uri
import android.os.PersistableBundle
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.provider.Settings
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import dev.harshp.mcpgw.features.sudo.PendingStore
import dev.harshp.mcpgw.features.update.InstallReceiver
import dev.harshp.mcpgw.features.update.UpdateJob
import dev.harshp.mcpgw.features.update.UpdateNotices
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.io.InputStream
import java.net.URL
import java.security.MessageDigest
import javax.net.ssl.HttpsURLConnection

/**
 * v0.4 self-update from GitHub Releases (works on Wi-Fi and mobile data; nothing goes through
 * the tailnet).
 *
 * Check: `releases/latest`; if that release has no `mcp-gateway-android-<version>.apk` (a
 * gateway-only release), the newest of the last 15 non-draft, non-prerelease releases that has
 * one. Download only when the user taps it. Before the install session is even created:
 *   1. SHA-256 of the file == its line in the release's SHA256SUMS asset (missing = refused),
 *   2. the APK's package name is this app's,
 *   3. its versionCode is higher than the installed one,
 *   4. its signing certificates (SHA-256) are exactly the installed app's, read from
 *      PackageManager at run time (nothing hardcoded).
 * Then PackageInstaller (session API) with USER_ACTION_REQUIRED: Android's own install prompt is
 * the user's confirmation. The bytes are hashed again while copied into the session.
 * https only, every redirect checked against [UpdateLogic.hostAllowed]; plain http is never used.
 */
object Updater {
    private const val TAG = "mcpgw.update"
    private const val PREFS = "updates"
    const val JOB_ID = 4108
    /** 0.5.0: "On Wi-Fi": a one-off job that runs once the phone is on an unmetered network. */
    const val WIFI_JOB_ID = 4111
    private const val DAY_MS = 24 * 60 * 60 * 1000L
    private val main = Handler(Looper.getMainLooper())

    /** Where an app update stands. */
    enum class Phase { IDLE, CHECKING, UP_TO_DATE, AVAILABLE, DOWNLOADING, VERIFYING, INSTALLING, ERROR }

    /** Screen state (Compose), written on the main thread. */
    object State {
        var phase by mutableStateOf(Phase.IDLE)
        var release by mutableStateOf<UpdateLogic.Release?>(null)
        /** 0.5.0: the release's app.json (null on older releases). */
        var meta by mutableStateOf<UpdateLogic.AppMeta?>(null)
        /** 0.5.0: Download was tapped on mobile data: ask "Update now / On Wi-Fi" first. */
        var askMetered by mutableStateOf(false)
        var message by mutableStateOf<String?>(null)
        var progress by mutableStateOf(0f)
        /** The install session of the current attempt, -1 when there is none. */
        var sessionId by mutableIntStateOf(-1)
        /** The session is committed: from here only Android answers, if it answers at all. */
        var handedOver by mutableStateOf(false)
        /** The user is back on the screen and Android has not answered: the buttons work again. */
        var retryOffered by mutableStateOf(false)

        /** Something is running that another tap must not interrupt. */
        val busy: Boolean
            get() = phase == Phase.CHECKING || phase == Phase.DOWNLOADING || phase == Phase.VERIFYING ||
                (phase == Phase.INSTALLING && !retryOffered)

        /** Back to a fresh process (unit tests: this object outlives a test). */
        internal fun reset() {
            phase = Phase.IDLE; release = null; meta = null; askMetered = false; message = null; progress = 0f
            sessionId = -1; handedOver = false; retryOffered = false
            abandoned.clear()
            latest = { fetchLatest() }
        }
    }

    /** Where a check gets the newest release (GitHub); unit tests give their own. */
    internal var latest: () -> UpdateLogic.Release? = { fetchLatest() }

    const val CONFIRM_MESSAGE = "Android will ask you to confirm the update."
    const val NO_ANSWER_MESSAGE = "Android hasn't answered. You can try again."
    /** How long the screen waits for Android's answer before it offers to try again. */
    const val ANSWER_GRACE_MS = 3_000L

    /** Sessions this process gave up on: what Android still says about them is ignored. */
    private val abandoned = java.util.Collections.synchronizedSet(mutableSetOf<Int>())

    private fun post(block: () -> Unit) = if (Looper.myLooper() == Looper.getMainLooper()) block() else { main.post(block); Unit }

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    // ------------------------------------------------------------------ settings

    /** Is the daily check on? */
    fun autoCheck(ctx: Context): Boolean = prefs(ctx).getBoolean("auto", true)

    /** Turn it on or off. */
    fun setAutoCheck(ctx: Context, on: Boolean) {
        prefs(ctx).edit().putBoolean("auto", on).apply()
        if (on) schedule(ctx, replace = true) else ctx.getSystemService(JobScheduler::class.java)?.cancel(JOB_ID)
    }

    /** When releases were last checked. */
    fun lastCheck(ctx: Context): Long = prefs(ctx).getLong("last_check", 0)

    /** The version a "new version" notification was last posted for (one notification per version). */
    fun notifiedVersion(ctx: Context): String? = prefs(ctx).getString("notified", null)
    /** Remember that this version was announced. */
    fun setNotifiedVersion(ctx: Context, v: String) = prefs(ctx).edit().putString("notified", v).apply()

    /** Daily background check (JobScheduler, any network, survives reboots). Keeps an existing schedule. */
    fun schedule(ctx: Context, replace: Boolean = false) {
        if (!autoCheck(ctx)) return
        val js = ctx.getSystemService(JobScheduler::class.java) ?: return
        if (!replace && js.getPendingJob(JOB_ID) != null) return
        val job = JobInfo.Builder(JOB_ID, ComponentName(ctx, UpdateJob::class.java))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
            .setPeriodic(DAY_MS, 6 * 60 * 60 * 1000L)
            .setPersisted(true)
            .build()
        runCatching { js.schedule(job) }.onFailure { Log.w(TAG, "schedule failed: ${it.javaClass.simpleName}") }
    }

    // ------------------------------------------------------------------ versions and certificates

    @Suppress("DEPRECATION")
    private fun ownInfo(ctx: Context): PackageInfo =
        ctx.packageManager.getPackageInfo(ctx.packageName, PackageManager.GET_SIGNING_CERTIFICATES)

    /** The installed version. */
    fun currentVersionName(ctx: Context): String = runCatching { ownInfo(ctx).versionName }.getOrNull() ?: "?"
    /** Its version code. */
    fun currentVersionCode(ctx: Context): Long = runCatching { ownInfo(ctx).longVersionCode }.getOrDefault(0L)

    private fun certSha(sigs: Array<Signature>?): Set<String> =
        sigs.orEmpty().map { UpdateLogic.hex(MessageDigest.getInstance("SHA-256").digest(it.toByteArray())) }.toSet()

    /** SHA-256 of the installed app's current signing certificate(s). */
    fun ownSigners(ctx: Context): Set<String> = certSha(ownInfo(ctx).signingInfo?.apkContentsSigners)

    @Suppress("DEPRECATION")
    private fun archiveInfo(ctx: Context, path: String): PackageInfo? {
        val pm = ctx.packageManager
        val withCerts = if (Build.VERSION.SDK_INT >= 33)
            pm.getPackageArchiveInfo(path, PackageManager.PackageInfoFlags.of(PackageManager.GET_SIGNING_CERTIFICATES.toLong()))
        else pm.getPackageArchiveInfo(path, PackageManager.GET_SIGNING_CERTIFICATES)
        if (withCerts?.signingInfo != null) return withCerts
        // Some Android versions leave signingInfo empty for archives: the older flag still works there.
        return pm.getPackageArchiveInfo(path, PackageManager.GET_SIGNATURES) ?: withCerts
    }

    @Suppress("DEPRECATION")
    private fun archiveSigners(info: PackageInfo): Set<String> =
        info.signingInfo?.apkContentsSigners?.let { certSha(it) }?.takeIf { it.isNotEmpty() } ?: certSha(info.signatures)

    /** The archive's proof-of-rotation history (oldest first), empty when it has none or several signers. */
    private fun archiveHistory(info: PackageInfo): List<String> {
        val si = info.signingInfo ?: return emptyList()
        if (si.hasMultipleSigners()) return emptyList()
        return si.signingCertificateHistory.orEmpty().map {
            UpdateLogic.hex(MessageDigest.getInstance("SHA-256").digest(it.toByteArray()))
        }
    }

    // ------------------------------------------------------------------ network (https only)

    /** GET with manual redirects: every hop must be https on an allowed host. Caller closes the stream. */
    private fun open(url: String, accept: String, readTimeoutMs: Int = 20_000): Pair<HttpsURLConnection, InputStream> {
        var u = URL(url)
        for (hop in 0..5) {
            if (!UpdateLogic.urlAllowed(u.toString())) throw IOException("Refused download address (${u.protocol}://${u.host})")
            val c = u.openConnection() as HttpsURLConnection
            c.instanceFollowRedirects = false
            c.connectTimeout = 15_000
            c.readTimeout = readTimeoutMs
            c.useCaches = false
            c.setRequestProperty("Accept", accept)
            c.setRequestProperty("User-Agent", "mcpgw-android-updater")
            val code = c.responseCode
            if (code in 300..399) {
                val loc = c.getHeaderField("Location")
                c.disconnect()
                if (loc.isNullOrBlank()) throw IOException("Redirect without a target")
                u = URL(u, loc)
                continue
            }
            if (code != 200) {
                c.disconnect()
                throw IOException(if (code == 403 || code == 429) "GitHub rate limit (HTTP $code); try again later" else "HTTP $code")
            }
            return c to c.inputStream
        }
        throw IOException("Too many redirects")
    }

    private fun getText(url: String, accept: String, max: Int = 2 * 1024 * 1024): String {
        val (c, input) = open(url, accept)
        try {
            val out = java.io.ByteArrayOutputStream()
            val buf = ByteArray(16 * 1024)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                out.write(buf, 0, n)
                if (out.size() > max) throw IOException("Reply too large")
            }
            return out.toString("UTF-8")
        } finally {
            input.close(); c.disconnect()
        }
    }

    /**
     * Blocking. app.json of [r], checked against the release's SHA256SUMS (a file not listed there is refused). null
     * when the release has none (older than 0.5.0).
     */
    fun fetchMeta(r: UpdateLogic.Release): UpdateLogic.AppMeta? {
        val url = r.appJsonUrl ?: return null
        val sumsUrl = r.sumsUrl ?: throw SecurityException("The release has no SHA256SUMS file")
        val want = UpdateLogic.sumFor(getText(sumsUrl, "application/octet-stream", 64 * 1024), UpdateLogic.APP_JSON)
            ?: throw SecurityException("SHA256SUMS has no line for app.json")
        val text = getText(url, "application/octet-stream", 64 * 1024)
        val got = UpdateLogic.hex(MessageDigest.getInstance("SHA-256").digest(text.toByteArray(Charsets.UTF_8)))
        if (got != want) throw SecurityException("app.json doesn't match SHA256SUMS")
        return UpdateLogic.parseAppJson(text, r) ?: throw SecurityException("app.json doesn't describe this release's APK")
    }

    /** The active network costs money per byte (mobile data, a metered hotspot). */
    fun isMetered(ctx: Context): Boolean =
        runCatching { ctx.getSystemService(ConnectivityManager::class.java)?.isActiveNetworkMetered }.getOrNull() ?: false

    /** "On Wi-Fi": remind (notification) once the phone is on an unmetered network. */
    fun remindOnWifi(ctx: Context, version: String) {
        val js = ctx.getSystemService(JobScheduler::class.java) ?: return
        val job = JobInfo.Builder(WIFI_JOB_ID, ComponentName(ctx, UpdateJob::class.java))
            .setRequiredNetworkType(JobInfo.NETWORK_TYPE_UNMETERED)
            .setExtras(PersistableBundle().apply { putString("mode", "wifi"); putString("version", version) })
            .setPersisted(true)
            .build()
        runCatching { js.schedule(job) }.onFailure { Log.w(TAG, "wifi reminder failed: ${it.javaClass.simpleName}") }
    }

    /** 0.5.0: a sudo request waiting on this phone: an app update would close it, so it waits. */
    fun sudoWaiting(): Boolean = PendingStore.all().isNotEmpty()

    /** Blocking. The newest release that carries an app APK, or null. */
    fun fetchLatest(): UpdateLogic.Release? {
        val gh = "application/vnd.github+json"
        UpdateLogic.parseRelease(JSONObject(getText(UpdateLogic.LATEST_URL, gh)))?.let { return it }
        return UpdateLogic.pickNewest(JSONArray(getText(UpdateLogic.LIST_URL, gh)))
    }

    // ------------------------------------------------------------------ actions

    /** Blocking check, for the background job: returns a newer release or null. Never downloads. */
    fun checkBlocking(ctx: Context): UpdateLogic.Release? {
        val r = fetchLatest()
        prefs(ctx).edit().putLong("last_check", System.currentTimeMillis()).apply()
        if (r == null) return null
        val meta = fetchMeta(r)
        return r.takeIf { UpdateLogic.isNewer(meta, it, currentVersionCode(ctx), currentVersionName(ctx)) }
    }

    /** "Check for updates" (UI). */
    fun check(ctx: Context) {
        if (State.busy) return
        dropInstall(ctx.applicationContext)
        State.phase = Phase.CHECKING; State.message = null
        val app = ctx.applicationContext
        Thread {
            try {
                val r = latest()
                prefs(app).edit().putLong("last_check", System.currentTimeMillis()).apply()
                val meta = r?.let { fetchMeta(it) }
                val newer = r != null && UpdateLogic.isNewer(meta, r, currentVersionCode(app), currentVersionName(app))
                post {
                    State.release = r
                    State.meta = meta
                    State.askMetered = false
                    State.phase = if (newer) Phase.AVAILABLE else Phase.UP_TO_DATE
                    if (!newer) cleanup(app)
                    State.message = when {
                        r == null -> "No app release found on GitHub."
                        newer -> null
                        else -> "You have the newest version (${currentVersionName(app)})."
                    }
                }
            } catch (e: Exception) {
                Log.w(TAG, "check failed: ${e.javaClass.simpleName}: ${e.message}")
                post { State.phase = Phase.ERROR; State.message = "Couldn't check: ${e.message ?: e.javaClass.simpleName}" }
            }
        }.start()
    }

    /** May this app install updates? */
    fun canInstall(ctx: Context): Boolean = ctx.packageManager.canRequestPackageInstalls()

    /** Settings > Install unknown apps, for this app only. */
    fun installPermissionIntent(ctx: Context): Intent =
        Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES, Uri.parse("package:${ctx.packageName}"))

    private fun dir(ctx: Context) = File(ctx.cacheDir, "updates").apply { mkdirs() }

    /** Delete downloaded files. */
    fun cleanup(ctx: Context) { dir(ctx).listFiles()?.forEach { it.delete() } }

    /**
     * Download, verify (sum, app.json, package, version, signer), then hand to PackageInstaller. On mobile data it
     * first asks ("Update now / On Wi-Fi") unless [allowMetered]. Never while a sudo request waits on this phone.
     */
    fun downloadAndInstall(ctx: Context, allowMetered: Boolean = false) {
        val r = State.release ?: return
        if (State.busy) return
        val app = ctx.applicationContext
        if (sudoWaiting()) {
            State.phase = Phase.ERROR
            State.message = "A sudo request is waiting on this phone. Answer it first, then update (the update would close it)."
            return
        }
        // A file kept from an attempt Android never answered needs no second download.
        val kept = File(dir(app), "update.apk")
        if (!allowMetered && !kept.exists() && isMetered(app)) {
            State.askMetered = true
            return
        }
        State.askMetered = false
        dropInstall(app)
        val meta = State.meta
        State.phase = Phase.DOWNLOADING; State.progress = 0f; State.message = null
        Thread {
            var file: File? = null
            try {
                val sumsUrl = r.sumsUrl ?: throw SecurityException("The release has no SHA256SUMS file, so the APK can't be checked")
                val expected = UpdateLogic.sumFor(getText(sumsUrl, "application/octet-stream", 64 * 1024), r.apkName)
                    ?: throw SecurityException("SHA256SUMS has no line for ${r.apkName}")
                if (meta != null && meta.sha256 != expected) throw SecurityException("app.json and SHA256SUMS disagree about the APK")
                val f = File(dir(app), "update.apk"); file = f
                val got = if (f.isFile && sha256(f) == expected) expected else {
                    cleanup(app)
                    download(r.apkUrl, f, r.apkSize)
                }
                post { State.phase = Phase.VERIFYING }
                if (got != expected) throw SecurityException("SHA-256 doesn't match SHA256SUMS")
                val info = archiveInfo(app, f.path) ?: throw SecurityException("Not a readable APK")
                if (info.packageName != app.packageName) throw SecurityException("The APK is for another app (${info.packageName})")
                val own = currentVersionCode(app)
                if (info.longVersionCode <= own) throw SecurityException("The APK is not newer (versionCode ${info.longVersionCode}, installed $own)")
                if (meta != null && info.longVersionCode != meta.versionCode) throw SecurityException("The APK's versionCode is not the one app.json names")
                if (!UpdateLogic.signersMatch(ownSigners(app), archiveSigners(info), archiveHistory(info)))
                    throw SecurityException("The APK is signed with a different key than this app")
                if (sudoWaiting()) throw IOException("A sudo request arrived; answer it first, then update")
                post { State.phase = Phase.INSTALLING; State.message = CONFIRM_MESSAGE }
                install(app, f, expected)
            } catch (e: Throwable) {   // also an Error (out of memory): a dead thread must not leave the screen busy
                Log.w(TAG, "update failed: ${e.javaClass.simpleName}: ${e.message}")
                file?.delete()
                post {
                    State.phase = Phase.ERROR
                    State.message = (if (e is SecurityException) "Not installed: " else "Download failed: ") + (e.message ?: e.javaClass.simpleName)
                }
            }
        }.start()
    }

    /** Streams to [f], returns the SHA-256 hex. Refuses anything over the cap or the advertised size. */
    private fun download(url: String, f: File, size: Long): String {
        val cap = if (size in 1..UpdateLogic.MAX_APK_BYTES) size else UpdateLogic.MAX_APK_BYTES
        val (c, input) = open(url, "application/octet-stream", readTimeoutMs = 60_000)
        val md = MessageDigest.getInstance("SHA-256")
        try {
            val total = c.contentLengthLong.takeIf { it > 0 } ?: size
            if (total > cap) throw IOException("File is larger than expected")
            var done = 0L
            var lastPost = 0L
            f.outputStream().use { out ->
                val buf = ByteArray(64 * 1024)
                while (true) {
                    val n = input.read(buf)
                    if (n < 0) break
                    done += n
                    if (done > cap) throw IOException("File is larger than expected")
                    md.update(buf, 0, n)
                    out.write(buf, 0, n)
                    if (total > 0 && done - lastPost > 256 * 1024) {
                        lastPost = done
                        val p = (done.toFloat() / total).coerceIn(0f, 1f)
                        post { State.progress = p }
                    }
                }
            }
        } finally {
            input.close(); c.disconnect()
        }
        return UpdateLogic.hex(md.digest())
    }

    private fun install(ctx: Context, f: File, sha: String) {
        val pi = ctx.packageManager.packageInstaller
        val params = PackageInstaller.SessionParams(PackageInstaller.SessionParams.MODE_FULL_INSTALL).apply {
            setAppPackageName(ctx.packageName)
            setSize(f.length())
            // Always show Android's confirmation, even where the system would allow a silent update.
            if (Build.VERSION.SDK_INT >= 31) setRequireUserAction(PackageInstaller.SessionParams.USER_ACTION_REQUIRED)
        }
        val id = pi.createSession(params)
        post { State.sessionId = id }
        val session = pi.openSession(id)
        try {
            val md = MessageDigest.getInstance("SHA-256")
            session.openWrite("base.apk", 0, f.length()).use { out ->
                f.inputStream().use { input ->
                    val buf = ByteArray(64 * 1024)
                    while (true) {
                        val n = input.read(buf)
                        if (n < 0) break
                        md.update(buf, 0, n)
                        out.write(buf, 0, n)
                    }
                }
                session.fsync(out)
            }
            // The file is app-private, but check that what went into the session is what was verified.
            if (UpdateLogic.hex(md.digest()) != sha) throw SecurityException("The file changed after it was checked")
            val intent = Intent(ctx, InstallReceiver::class.java).setAction(InstallReceiver.ACTION)
            // MUTABLE: the installer fills in the status extras. Explicit intent to a non-exported receiver.
            val flags = PendingIntent.FLAG_UPDATE_CURRENT or (if (Build.VERSION.SDK_INT >= 31) PendingIntent.FLAG_MUTABLE else 0)
            session.commit(PendingIntent.getBroadcast(ctx, id, intent, flags).intentSender)
            session.close()
            post { if (State.sessionId == id) State.handedOver = true }
        } catch (e: Throwable) {
            runCatching { session.abandon() }
            throw e
        }
        // The verified file stays until the update is in (or the next check finds nothing newer): a retry after a
        // closed install screen then starts at once.
    }

    private fun sha256(f: File): String {
        val md = MessageDigest.getInstance("SHA-256")
        f.inputStream().use { input ->
            val buf = ByteArray(64 * 1024)
            while (true) {
                val n = input.read(buf)
                if (n < 0) break
                md.update(buf, 0, n)
            }
        }
        return UpdateLogic.hex(md.digest())
    }

    /**
     * Gives up on every install session this app still has (the current one and any an earlier process left): a new
     * attempt, or a new check, starts clean.
     */
    private fun dropInstall(ctx: Context) {
        val pi = ctx.packageManager.packageInstaller
        val ids = runCatching { pi.mySessions.map { it.sessionId } }.getOrDefault(emptyList()) +
            listOfNotNull(State.sessionId.takeIf { it >= 0 })
        for (id in ids.distinct()) {
            abandoned.add(id)
            runCatching { pi.abandonSession(id) }
        }
        if (ids.isNotEmpty()) UpdateNotices.clearConfirm(ctx)
        State.sessionId = -1; State.handedOver = false; State.retryOffered = false
    }

    /**
     * The screen has been in front for [ANSWER_GRACE_MS] with session [id] unanswered. Android reports a tap on its
     * Cancel button, but not a confirmation that was swiped away, left with Home, or never shown because the app was
     * in the background. So the buttons work again; an answer that still comes is honoured.
     */
    fun noAnswer(id: Int) = post {
        if (State.phase == Phase.INSTALLING && State.handedOver && State.sessionId == id) {
            State.retryOffered = true
            State.message = NO_ANSWER_MESSAGE
        }
    }

    /** Is what Android says about session [id] about the attempt on screen? */
    fun isCurrent(id: Int): Boolean = id !in abandoned && (id < 0 || State.sessionId < 0 || id == State.sessionId)

    /** From [InstallReceiver]; [id] is the install session (-1 = unknown). */
    fun onInstallResult(id: Int, ok: Boolean, message: String?) = post {
        if (!isCurrent(id)) return@post
        State.sessionId = -1; State.handedOver = false; State.retryOffered = false
        State.phase = if (ok) Phase.UP_TO_DATE else Phase.ERROR
        State.message = message
    }
}
