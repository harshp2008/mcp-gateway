package dev.harshp.mcpgw.features.sudo

import android.app.Activity
import android.hardware.biometrics.BiometricManager
import android.hardware.biometrics.BiometricPrompt
import android.os.Build
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import android.util.Base64
import android.util.Log
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * The phone's signing key for "log back in after a crash": one EC P-256 key per laptop in the Android
 * Keystore (StrongBox when the phone has it). The private key never leaves the secure hardware and signs
 * only right after a **fingerprint or face** (BIOMETRIC_STRONG, every use; the screen-lock PIN does not
 * count, so someone who saw the PIN still cannot answer). Adding a fingerprint invalidates it; the screen
 * then says to set the phone up again.
 *
 * Alias `mcpgw-crash:<device>`: never change it, or every set-up phone loses its key.
 */
object CrashKey {
    private const val TAG = "CrashKey"
    private const val STORE = "AndroidKeyStore"

    /** The keystore name of a computer's signing key. */
    fun alias(device: String) = "mcpgw-crash:$device"

    private fun store(): KeyStore = KeyStore.getInstance(STORE).apply { load(null) }

    /** Is there a key for this computer? */
    fun has(device: String): Boolean = try { store().containsAlias(alias(device)) } catch (e: Exception) { false }

    /** Delete it. */
    fun forget(device: String) {
        try { store().deleteEntry(alias(device)) } catch (e: Exception) { Log.w(TAG, "forget: ${e.javaClass.simpleName}") }
    }

    /** A new key (replacing any old one); returns its public key, base64 X.509 SubjectPublicKeyInfo. */
    fun create(device: String): String {
        forget(device)
        fun spec(strongBox: Boolean): KeyGenParameterSpec {
            val b = KeyGenParameterSpec.Builder(alias(device), KeyProperties.PURPOSE_SIGN)
                .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
                .setDigests(KeyProperties.DIGEST_SHA256)
                .setUserAuthenticationRequired(true)
                .setInvalidatedByBiometricEnrollment(true)
            if (Build.VERSION.SDK_INT >= 30) b.setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG)
            else @Suppress("DEPRECATION") b.setUserAuthenticationValidityDurationSeconds(-1) // -1: biometric, every use
            if (strongBox) b.setIsStrongBoxBacked(true)
            return b.build()
        }
        val g = KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, STORE)
        val pair = try {
            g.initialize(spec(true)); g.generateKeyPair()
        } catch (e: StrongBoxUnavailableException) {
            g.initialize(spec(false)); g.generateKeyPair()
        }
        return Base64.encodeToString(pair.public.encoded, Base64.NO_WRAP)
    }

    /** The laptop's id for this phone's key ([CrashLogin.keyId]); null = no key. */
    fun keyId(device: String): String? = try {
        store().getCertificate(alias(device))?.publicKey?.encoded?.let { CrashLogin.keyId(it) }
    } catch (e: Exception) { null }

    /** null = this phone has no fingerprint or face set up (the key could never be used). */
    fun biometricsReady(act: Activity): String? {
        val bm = act.getSystemService(BiometricManager::class.java) ?: return "This phone has no fingerprint reader."
        val r = if (Build.VERSION.SDK_INT >= 30) bm.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
        else @Suppress("DEPRECATION") bm.canAuthenticate()
        return when (r) {
            BiometricManager.BIOMETRIC_SUCCESS -> null
            BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> "Add a fingerprint in the phone's settings first."
            else -> "This phone's fingerprint reader is not available."
        }
    }

    /**
     * Sign [text] after a fingerprint. [onSigned] gets the base64 DER signature. Runs on the main thread.
     * A key made unusable (fingerprints changed) is deleted and reported.
     */
    fun sign(act: Activity, device: String, text: String, title: String, onSigned: (String) -> Unit, onFail: (String) -> Unit) {
        val sig = try {
            val key = store().getKey(alias(device), null) as? PrivateKey ?: return onFail("This phone is not set up for this laptop yet.")
            Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
        } catch (e: KeyPermanentlyInvalidatedException) {
            forget(device)
            return onFail("The phone's fingerprints changed, so its key was dropped. Set this phone up again.")
        } catch (e: Exception) {
            Log.w(TAG, "sign: ${e.javaClass.simpleName}")
            return onFail("Keystore error")
        }
        val b = BiometricPrompt.Builder(act).setTitle(title).setSubtitle("Fingerprint or face")
            .setNegativeButton("Cancel", act.mainExecutor) { _, _ -> onFail("Cancelled") }
        if (Build.VERSION.SDK_INT >= 30) b.setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG)
        b.build().authenticate(BiometricPrompt.CryptoObject(sig), CancellationSignal(), act.mainExecutor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    val s = result.cryptoObject?.signature ?: return onFail("No key after the fingerprint")
                    try {
                        s.update(text.toByteArray(Charsets.UTF_8))
                        onSigned(Base64.encodeToString(s.sign(), Base64.NO_WRAP))
                    } catch (e: Exception) {
                        Log.w(TAG, "sign: ${e.javaClass.simpleName}")
                        onFail("Keystore error")
                    }
                }
                override fun onAuthenticationError(errorCode: Int, errString: CharSequence) {
                    onFail(if (errorCode == BiometricPrompt.BIOMETRIC_ERROR_USER_CANCELED ||
                        errorCode == BiometricPrompt.BIOMETRIC_ERROR_CANCELED) "Cancelled" else errString.toString())
                }
            })
    }
}
