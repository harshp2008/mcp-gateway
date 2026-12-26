package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.AnswerResult
import dev.harshp.mcpgw.features.sudo.CrashAnswer
import dev.harshp.mcpgw.features.sudo.CrashLogin
import dev.harshp.mcpgw.features.sudo.CrashSetUp
import dev.harshp.mcpgw.features.sudo.PasswordStore
import dev.harshp.mcpgw.features.sudo.SavedKind
import dev.harshp.mcpgw.features.sudo.SavedPassword
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.KeyPairGenerator
import java.security.Signature
import java.security.spec.ECGenParameterSpec
import java.util.Base64

/**
 * 0.7.4: the saved password is filled in after a fingerprint on the crash log-in screen and its set-up (Harsh,
 * 26 Dec). The Keystore and both prompts are fakes; the signature is a real P-256 one over the exact text.
 */
class CrashAnswerTest {
    private val calls = mutableListOf<String>()

    /** A fake vault: [kind], the saved [password], and what its prompt does ([unlockFails] = the prompt's error). */
    private inner class FakeStore(var kind: SavedKind, val password: String = "saved-pw", var unlockFails: String? = null) : PasswordStore {
        var dropped = false
        override fun kind() = kind
        override fun unlock(title: String, onPassword: (String) -> Unit, onFail: (String) -> Unit) {
            calls += "unlock:$title"
            unlockFails?.let { return onFail(it) }
            onPassword(password)
        }
        override fun dropUsed() { dropped = true; kind = SavedKind.NONE; calls += "drop" }
    }

    private val pair = KeyPairGenerator.getInstance("EC").apply { initialize(ECGenParameterSpec("secp256r1")) }.generateKeyPair()
    private var signFails: String? = null
    private var reply = AnswerResult(true, null)
    private val sent = mutableListOf<Triple<Boolean, String?, String>>()
    private val text = CrashLogin.signedText("harsh", "req1", "ab".repeat(32), "approve", 1766643938.0)

    private val sign: (String, String, (String) -> Unit, (String) -> Unit) -> Unit = { t, title, ok, fail ->
        calls += "sign:$title"
        signFails?.let { fail(it) } ?: run {
            val s = Signature.getInstance("SHA256withECDSA").apply { initSign(pair.private); update(t.toByteArray()) }.sign()
            ok(Base64.getEncoder().encodeToString(s))
        }
    }
    private val send: (Boolean, String?, String, (AnswerResult) -> Unit) -> Unit = { yes, pw, sig, done ->
        calls += "send"; sent += Triple(yes, pw, sig); done(reply)
    }

    private fun approve(store: PasswordStore, typed: String = ""): CrashAnswer.Outcome {
        var out: CrashAnswer.Outcome? = null
        CrashAnswer(store, sign, send).approve(typed, "Main laptop", text, onSending = { calls += "sending" }) { out = it }
        return out!!
    }

    private fun verifies(sigB64: String, signed: String): Boolean =
        Signature.getInstance("SHA256withECDSA").apply { initVerify(pair.public); update(signed.toByteArray()) }
            .verify(Base64.getDecoder().decode(sigB64))

    @Test fun savedPasswordAndFingerprintFillAndLogIn() {
        val o = approve(FakeStore(SavedKind.FINGERPRINT))
        assertTrue(o.sent); assertTrue(o.result!!.ok); assertTrue(o.fromSaved); assertNull(o.message)
        assertEquals(listOf("unlock:Fill the saved password for Main laptop", "sign:Log Main laptop back in", "sending", "send"), calls)
        val (yes, pw, sig) = sent.single()
        assertTrue(yes); assertEquals("saved-pw", pw)
        assertTrue("the answer is still signed over the exact text", verifies(sig, text))
    }

    @Test fun noPromptCopyStillNeedsTheSigningFingerprint() {
        val o = approve(FakeStore(SavedKind.NO_PROMPT))
        assertTrue(o.sent)
        assertTrue(calls.any { it.startsWith("sign:") })
        assertEquals("saved-pw", sent.single().second)
    }

    @Test fun fingerprintCancelledAtTheSavedPasswordSendsNothing() {
        val o = approve(FakeStore(SavedKind.FINGERPRINT, unlockFails = SavedPassword.CANCELLED))
        assertFalse(o.sent); assertNull(o.message)                 // cancelled: nothing is said either
        assertTrue(sent.isEmpty())
        assertFalse(calls.any { it.startsWith("sign:") })
    }

    @Test fun fingerprintCancelledAtTheSignatureSendsNothing() {
        signFails = SavedPassword.CANCELLED
        val o = approve(FakeStore(SavedKind.FINGERPRINT))
        assertFalse(o.sent); assertNull(o.message)
        assertTrue(sent.isEmpty())
        assertFalse("sending" in calls)
    }

    @Test fun aKeystoreErrorIsSaidAndSendsNothing() {
        val why = "The screen lock or fingerprints changed, so the saved password was dropped. Type it again."
        val o = approve(FakeStore(SavedKind.FINGERPRINT, unlockFails = why))
        assertFalse(o.sent); assertEquals(why, o.message)
        assertTrue(sent.isEmpty())
    }

    @Test fun noSavedPasswordFallsBackToTyping() {
        val nothing = approve(FakeStore(SavedKind.NONE))
        assertFalse(nothing.sent); assertEquals("Type the password first.", nothing.message)
        assertTrue(calls.isEmpty())                                  // no prompt at all
        val typed = approve(FakeStore(SavedKind.NONE), typed = "typed-pw")
        assertTrue(typed.sent); assertFalse(typed.fromSaved)
        assertEquals("typed-pw", sent.single().second)
        assertEquals(listOf("sign:Log Main laptop back in", "sending", "send"), calls)
    }

    @Test fun aTypedPasswordWinsOverTheSavedOne() {
        approve(FakeStore(SavedKind.FINGERPRINT), typed = "new-pw")
        assertFalse(calls.any { it.startsWith("unlock:") })
        assertEquals("new-pw", sent.single().second)
    }

    @Test fun aRefusedSavedPasswordIsDroppedAndHeTypes() {
        reply = AnswerResult(false, "wrong_password")
        val store = FakeStore(SavedKind.FINGERPRINT)
        val o = approve(store)
        assertTrue(o.sent); assertTrue(store.dropped)
        assertEquals(SavedPassword.refused("Main laptop"), o.message)
        assertEquals(SavedKind.NONE, store.kind())
    }

    @Test fun aRefusedTypedPasswordDropsNothing() {
        reply = AnswerResult(false, "wrong_password")
        val store = FakeStore(SavedKind.FINGERPRINT)
        val o = approve(store, typed = "typo")
        assertFalse(store.dropped); assertNull(o.message)
    }

    @Test fun notNowIsSignedAndNeverCarriesAPassword() {
        val store = FakeStore(SavedKind.FINGERPRINT)
        var out: CrashAnswer.Outcome? = null
        CrashAnswer(store, sign, send).deny("Main laptop", text, onSending = {}) { out = it }
        assertTrue(out!!.sent)
        assertEquals(listOf("sign:Say no to Main laptop", "send"), calls)  // no unlock of the saved password
        assertEquals(false to null, sent.single().let { it.first to it.second })
    }

    @Test fun setUpUsesTheSavedPasswordAfterAFingerprint() {
        val registered = mutableListOf<String>()
        var out: CrashAnswer.Outcome? = null
        CrashSetUp(FakeStore(SavedKind.FINGERPRINT)) { pw, done -> registered += pw; done(AnswerResult(true, null)) }
            .run("", "Main laptop", onSending = {}) { out = it }
        assertEquals(listOf("saved-pw"), registered)
        assertTrue(out!!.sent); assertTrue(out!!.fromSaved)
        assertEquals(listOf("unlock:Fill the saved password for Main laptop"), calls)
    }

    @Test fun setUpCancelledRegistersNothing() {
        val registered = mutableListOf<String>()
        var out: CrashAnswer.Outcome? = null
        CrashSetUp(FakeStore(SavedKind.FINGERPRINT, unlockFails = SavedPassword.CANCELLED)) { pw, done ->
            registered += pw; done(AnswerResult(true, null))
        }.run("", "Main laptop", onSending = {}) { out = it }
        assertTrue(registered.isEmpty()); assertFalse(out!!.sent)
    }

    @Test fun setUpWithNothingSavedNeedsTheTypedPassword() {
        val registered = mutableListOf<String>()
        var out: CrashAnswer.Outcome? = null
        val up = CrashSetUp(FakeStore(SavedKind.NONE)) { pw, done -> registered += pw; done(AnswerResult(true, null)) }
        up.run("", "Main laptop", onSending = {}) { out = it }
        assertFalse(out!!.sent); assertEquals("Type the password first.", out!!.message)
        up.run("typed-pw", "Main laptop", onSending = {}) { out = it }
        assertEquals(listOf("typed-pw"), registered); assertFalse(out!!.fromSaved)
    }

    @Test fun setUpWithARefusedSavedPasswordDropsIt() {
        val store = FakeStore(SavedKind.FINGERPRINT)
        var out: CrashAnswer.Outcome? = null
        CrashSetUp(store) { _, done -> done(AnswerResult(false, "wrong_password")) }.run("", "Main laptop", onSending = {}) { out = it }
        assertTrue(store.dropped); assertEquals(SavedPassword.refused("Main laptop"), out!!.message)
    }

    @Test fun theTextSaysWhatHappens() {
        assertTrue(SavedPassword.line(SavedKind.FINGERPRINT, "Main laptop").contains("after your fingerprint"))
        assertTrue(SavedPassword.line(SavedKind.NO_PROMPT, "Main laptop").contains("no prompt"))
        assertTrue(CrashLogin.promptsForYes(SavedKind.FINGERPRINT, showsField = false).startsWith("Two fingerprint prompts"))
        assertEquals("Your fingerprint then signs the answer.", CrashLogin.promptsForYes(SavedKind.NONE, showsField = true))
        assertEquals("Set up with fingerprint", CrashLogin.setUpButton(SavedKind.FINGERPRINT, showsField = false))
        assertEquals("Set up", CrashLogin.setUpButton(SavedKind.FINGERPRINT, showsField = true))
        assertTrue(CrashLogin.setUpText("Main laptop", SavedKind.NONE, showsField = true).endsWith("type it above."))
        assertTrue(CrashLogin.setUpText("Main laptop", SavedKind.FINGERPRINT, showsField = false).contains("after your fingerprint"))
        assertFalse(CrashLogin.fieldHint(SavedKind.NONE, hasKey = true).contains("never"))
    }
}
