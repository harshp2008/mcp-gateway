package dev.harshp.mcpgw.core

import android.app.Activity
import android.app.KeyguardManager
import android.content.Context
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.util.Base64
import android.util.Log
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * v0.3: a computer's sudo password, saved on the phone only if the user ticks
 * "Remember for this computer".
 *
 * - One AES-256-GCM key per computer in the Android Keystore (never leaves the secure hardware).
 * - The key needs the user every time: on Android 11+ `setUserAuthenticationParameters(0,
 *   BIOMETRIC_STRONG | DEVICE_CREDENTIAL)` (auth per use, bound to the cipher via CryptoObject);
 *   on Android 10 a 15 s validity window after the prompt (Android 10 can't bind a screen-lock
 *   prompt to a cipher).
 * - Only the ciphertext and IV are kept, in SharedPreferences "vault" (MODE_PRIVATE, no backup).
 * - Nothing here logs the password. The decrypted bytes are wiped after use (best effort: the
 *   JSON body still needs a String copy).
 * - Adding a fingerprint or removing the screen lock invalidates the key; the saved password is
 *   then dropped and the app asks for it again.
 */
/**
 * Keystore aliases of the saved passwords. NEVER change these: an update that computes another
 * alias can't find the old keys, so every saved password would be lost (pinned by
 * `VaultAliasesTest`).
 */
object VaultAliases {
    /** The keystore name of a computer's saved password (a hash, so names are not listed). */
    fun locked(device: String): String {
        val h = java.security.MessageDigest.getInstance("SHA-256").digest(device.toByteArray(Charsets.UTF_8))
        return "mcpgw_pw_" + h.take(12).joinToString("") { "%02x".format(it) }
    }
    /** The name of the copy kept while bypass is on. */
    fun bypass(device: String): String = locked(device) + "_b"
    /** 0.7.4: the no-prompt copy kept while "Log back in without asking" is on. */
    fun crash(device: String): String = locked(device) + "_c"
}

/** Sudo passwords saved on the phone, encrypted with Android Keystore keys. */
object PasswordVault {
    private const val TAG = "mcpgw"
    private const val PREFS = "vault"
    private const val STORE = "AndroidKeyStore"

    private fun prefs(ctx: Context) = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    private fun alias(device: String): String = VaultAliases.locked(device)

    /** A screen lock is needed for a key that requires the user. */
    fun canRemember(ctx: Context): Boolean =
        ctx.getSystemService(KeyguardManager::class.java)?.isDeviceSecure == true

    /** Any saved copy (fingerprint-locked or the bypass copy). */
    fun has(ctx: Context, device: String): Boolean = hasLocked(ctx, device) || hasBypass(ctx, device)

    /** The fingerprint / screen-lock copy (auth per use). */
    fun hasLocked(ctx: Context, device: String): Boolean = prefs(ctx).contains("pw:$device")

    /** Delete everything saved for a computer. */
    fun forget(ctx: Context, device: String) {
        prefs(ctx).edit().remove("pw:$device").remove("remember:$device").apply()
        runCatching { keyStore().deleteEntry(alias(device)) }
        forgetBypass(ctx, device)
        forgetCrash(ctx, device)
    }

    /** Drops only the fingerprint copy. */
    fun forgetLocked(ctx: Context, device: String) {
        prefs(ctx).edit().remove("pw:$device").apply()
        runCatching { keyStore().deleteEntry(alias(device)) }
    }

    /** Whether the user wants a fingerprint copy kept once bypass goes off ("Remember for this computer"). */
    fun wantsRemember(ctx: Context, device: String): Boolean = prefs(ctx).getBoolean("remember:$device", true)
    /** Whether the "remember" box is ticked for a computer. */
    fun setWantsRemember(ctx: Context, device: String, v: Boolean) = prefs(ctx).edit().putBoolean("remember:$device", v).apply()

    // ------------------------------------------------------------------ v0.3.1 bypass copy
    // While bypass is on for a computer, a second copy of its password is kept under a separate
    // hardware-backed AES-GCM key WITHOUT per-use authentication, so the watcher can hand it back to
    // the broker after a broker restart without asking (POST /v1/resupply). The key has
    // setUnlockedDeviceRequired(true): it only decrypts while the phone is unlocked, so a locked
    // phone can't be used to feed the password; the watcher retries when the phone is next unlocked.
    // Turning bypass off deletes this copy (the fingerprint copy is kept, or created, if "remember").

    /** The result of trying to read a saved password. */
    sealed interface Read {
        data class Ok(val password: String) : Read
        data object None : Read
        /** Phone is locked right now: try again after unlock. */
        data object Locked : Read
        data object Broken : Read
    }

    private fun bypassAlias(device: String) = VaultAliases.bypass(device)

    /** Set when the broker rejected the bypass copy: the watcher stops re-sending it (lockout!) until a new password is saved. */
    fun isRejected(ctx: Context, device: String): Boolean = prefs(ctx).getBoolean("rejected:$device", false)
    /** Note that the computer refused the saved password. */
    fun setRejected(ctx: Context, device: String, v: Boolean) = prefs(ctx).edit().putBoolean("rejected:$device", v).apply()

    /** Is there a bypass copy? */
    fun hasBypass(ctx: Context, device: String): Boolean = prefs(ctx).contains("bpw:$device")

    /** Delete it. */
    fun forgetBypass(ctx: Context, device: String) {
        prefs(ctx).edit().remove("bpw:$device").apply()
        runCatching { keyStore().deleteEntry(bypassAlias(device)) }
    }

    private fun bypassKey(device: String, create: Boolean): SecretKey? {
        val ks = keyStore()
        (ks.getKey(bypassAlias(device), null) as? SecretKey)?.let { return it }
        if (!create) return null
        val b = KeyGenParameterSpec.Builder(bypassAlias(device), KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUnlockedDeviceRequired(true)
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        g.init(b.build())
        return g.generateKey()
    }

    /** No prompt. Returns false if the keystore refused. */
    fun saveBypass(ctx: Context, device: String, password: String): Boolean {
        val plain = password.toByteArray(Charsets.UTF_8)
        return try {
            val k = bypassKey(device, create = true) ?: return false
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.ENCRYPT_MODE, k)
            val ct = c.doFinal(plain)
            val v = Base64.encodeToString(c.iv, Base64.NO_WRAP) + "." + Base64.encodeToString(ct, Base64.NO_WRAP)
            prefs(ctx).edit().putString("bpw:$device", v).putBoolean("rejected:$device", false).apply()
            true
        } catch (e: Exception) {
            Log.w(TAG, "vault: bypass save failed (${e.javaClass.simpleName})")
            false
        } finally {
            plain.fill(0)
        }
    }

    /** No prompt. Never drops the copy just because the phone is locked. */
    fun readBypass(ctx: Context, device: String): Read {
        val stored = prefs(ctx).getString("bpw:$device", null) ?: return Read.None
        if (ctx.getSystemService(KeyguardManager::class.java)?.isDeviceLocked == true) return Read.Locked
        val parts = stored.split('.')
        if (parts.size != 2) { forgetBypass(ctx, device); return Read.Broken }
        return try {
            val k = bypassKey(device, create = false) ?: run { forgetBypass(ctx, device); return Read.Broken }
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, k, GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            val plain = c.doFinal(Base64.decode(parts[1], Base64.NO_WRAP))
            val s = String(plain, Charsets.UTF_8)
            plain.fill(0)
            Read.Ok(s)
        } catch (e: KeyPermanentlyInvalidatedException) {
            forgetBypass(ctx, device); Read.Broken
        } catch (e: Exception) {
            // Most likely locked between the check and the call (UserNotAuthenticated / KeyStore error).
            Log.w(TAG, "vault: bypass read failed (${e.javaClass.simpleName})")
            Read.Locked
        }
    }

    // ------------------------------------------------------------------ 0.7.4 crash copy
    // While "Log back in without asking" is on for a computer (broker 0.1.6), a third copy of its password is kept
    // under its own hardware-backed AES-GCM key WITHOUT per-use authentication, like the bypass copy: the watcher sends
    // it, with no fingerprint, only when an AI agent asked the laptop to log back in after a crash and the laptop marked
    // the request for it (docs/plans/safe-login.md 3.8). setUnlockedDeviceRequired(true): a locked phone cannot send
    // it. Saved when the timer is turned on in the app; dropped when the watcher sees the timer off.

    /** Is there a crash log-in copy? */
    fun hasCrash(ctx: Context, device: String): Boolean = prefs(ctx).contains("cpw:$device")

    /** Delete it. */
    fun forgetCrash(ctx: Context, device: String) {
        prefs(ctx).edit().remove("cpw:$device").apply()
        runCatching { keyStore().deleteEntry(VaultAliases.crash(device)) }
    }

    private fun noPromptKey(alias: String, create: Boolean): SecretKey? {
        val ks = keyStore()
        (ks.getKey(alias, null) as? SecretKey)?.let { return it }
        if (!create) return null
        val b = KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUnlockedDeviceRequired(true)
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        g.init(b.build())
        return g.generateKey()
    }

    /** No prompt. Returns false if the keystore refused. */
    fun saveCrash(ctx: Context, device: String, password: String): Boolean {
        val plain = password.toByteArray(Charsets.UTF_8)
        return try {
            val k = noPromptKey(VaultAliases.crash(device), create = true) ?: return false
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.ENCRYPT_MODE, k)
            val ct = c.doFinal(plain)
            prefs(ctx).edit().putString("cpw:$device", Base64.encodeToString(c.iv, Base64.NO_WRAP) + "." +
                Base64.encodeToString(ct, Base64.NO_WRAP)).apply()
            true
        } catch (e: Exception) {
            Log.w(TAG, "vault: crash copy save failed (${e.javaClass.simpleName})")
            false
        } finally {
            plain.fill(0)
        }
    }

    /** No prompt; [Read.Locked] while the phone is locked (the copy is kept). */
    fun readCrash(ctx: Context, device: String): Read {
        val stored = prefs(ctx).getString("cpw:$device", null) ?: return Read.None
        if (ctx.getSystemService(KeyguardManager::class.java)?.isDeviceLocked == true) return Read.Locked
        val parts = stored.split('.')
        if (parts.size != 2) { forgetCrash(ctx, device); return Read.Broken }
        return try {
            val k = noPromptKey(VaultAliases.crash(device), create = false) ?: run { forgetCrash(ctx, device); return Read.Broken }
            val c = Cipher.getInstance("AES/GCM/NoPadding")
            c.init(Cipher.DECRYPT_MODE, k, GCMParameterSpec(128, Base64.decode(parts[0], Base64.NO_WRAP)))
            val plain = c.doFinal(Base64.decode(parts[1], Base64.NO_WRAP))
            val s = String(plain, Charsets.UTF_8)
            plain.fill(0)
            Read.Ok(s)
        } catch (e: KeyPermanentlyInvalidatedException) {
            forgetCrash(ctx, device); Read.Broken
        } catch (e: Exception) {
            Log.w(TAG, "vault: crash copy read failed (${e.javaClass.simpleName})")
            Read.Locked
        }
    }

    private fun keyStore() = KeyStore.getInstance(STORE).apply { load(null) }

    private fun key(device: String, create: Boolean): SecretKey? {
        val ks = keyStore()
        (ks.getKey(alias(device), null) as? SecretKey)?.let { return it }
        if (!create) return null
        val b = KeyGenParameterSpec.Builder(alias(device), KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .setUserAuthenticationRequired(true)
        if (Build.VERSION.SDK_INT >= 30) {
            b.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
        } else {
            @Suppress("DEPRECATION")
            b.setUserAuthenticationValidityDurationSeconds(15)
        }
        val g = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, STORE)
        g.init(b.build())
        return g.generateKey()
    }

    /** Encrypt [password] for [device] behind a fingerprint / screen-lock prompt. */
    fun save(act: Activity, device: String, password: String, onDone: (Boolean, String?) -> Unit) {
        val plain = password.toByteArray(Charsets.UTF_8)
        withCipher(act, device, encrypt = true, iv = null,
            title = "Save the password for $device",
            onReady = { c ->
                try {
                    val ct = c.doFinal(plain)
                    val v = Base64.encodeToString(c.iv, Base64.NO_WRAP) + "." + Base64.encodeToString(ct, Base64.NO_WRAP)
                    prefs(act).edit().putString("pw:$device", v).apply()
                    onDone(true, null)
                } catch (e: Exception) {
                    Log.w(TAG, "vault: save failed (${e.javaClass.simpleName})")
                    onDone(false, "Couldn't save the password")
                } finally {
                    plain.fill(0)
                }
            },
            onFail = { why -> plain.fill(0); onDone(false, why) })
    }

    /** Ask for the fingerprint / screen lock, then hand the saved password to [onPassword]. */
    fun unlock(
        act: Activity, device: String, onPassword: (String) -> Unit, onFail: (String) -> Unit,
        title: String = "Approve sudo on $device",
    ) {
        val stored = prefs(act).getString("pw:$device", null) ?: return onFail("No saved password")
        val parts = stored.split('.')
        if (parts.size != 2) { forgetLocked(act, device); return onFail("Saved password was unreadable; type it again") }
        val iv = Base64.decode(parts[0], Base64.NO_WRAP)
        val ct = Base64.decode(parts[1], Base64.NO_WRAP)
        withCipher(act, device, encrypt = false, iv = iv,
            title = title,
            onReady = { c ->
                val plain = try { c.doFinal(ct) } catch (e: Exception) { null }
                if (plain == null) {
                    forgetLocked(act, device); onFail("Saved password could not be unlocked; type it again")
                } else {
                    val s = String(plain, Charsets.UTF_8)
                    plain.fill(0)
                    onPassword(s)
                }
            },
            onFail = onFail)
    }

    private fun initCipher(device: String, encrypt: Boolean, iv: ByteArray?): Cipher {
        val k = key(device, create = encrypt) ?: throw IllegalStateException("no key")
        val c = Cipher.getInstance("AES/GCM/NoPadding")
        if (encrypt) c.init(Cipher.ENCRYPT_MODE, k) else c.init(Cipher.DECRYPT_MODE, k, GCMParameterSpec(128, iv))
        return c
    }

    private fun withCipher(
        act: Activity, device: String, encrypt: Boolean, iv: ByteArray?, title: String,
        onReady: (Cipher) -> Unit, onFail: (String) -> Unit,
    ) {
        val main = act.mainExecutor
        val cancel = CancellationSignal()
        val builder = BiometricPrompt.Builder(act)
            .setTitle(title)
            .setSubtitle("Fingerprint, face or screen lock")
        val cb = object : BiometricPrompt.AuthenticationCallback() {
            override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                if (Build.VERSION.SDK_INT >= 30) {
                    val c = result.cryptoObject?.cipher ?: return onFail("No key after unlock")
                    onReady(c)
                } else {
                    try { onReady(initCipher(device, encrypt, iv)) } catch (e: Exception) { invalidated(e) }
                }
            }
            override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                onFail(if (errorCode == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED ||
                    errorCode == BiometricPrompt.BIOMETRIC_ERROR_CANCELED) "Cancelled" else errString.toString())
            }
            fun invalidated(e: Exception) {
                if (e is KeyPermanentlyInvalidatedException) {
                    forgetLocked(act, device)
                    onFail("The screen lock or fingerprints changed, so the saved password was dropped. Type it again.")
                } else {
                    Log.w(TAG, "vault: key error (${e.javaClass.simpleName})")
                    onFail("Keystore error")
                }
            }
        }
        try {
            if (Build.VERSION.SDK_INT >= 30) {
                builder.setAllowedAuthenticators(
                    BiometricManager.Authenticators.BIOMETRIC_STRONG or BiometricManager.Authenticators.DEVICE_CREDENTIAL
                )
                val c = initCipher(device, encrypt, iv)
                builder.build().authenticate(BiometricPrompt.CryptoObject(c), cancel, main, cb)
            } else {
                @Suppress("DEPRECATION")
                builder.setDeviceCredentialAllowed(true)
                builder.build().authenticate(cancel, main, cb)
            }
        } catch (e: Exception) {
            cb.invalidated(e)
        }
    }
}
