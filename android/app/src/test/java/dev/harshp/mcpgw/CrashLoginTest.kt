package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.sudo.CrashLogin
import dev.harshp.mcpgw.features.sudo.CrashStatus
import dev.harshp.mcpgw.features.sudo.SudoJson
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.security.KeyFactory
import java.security.Signature
import java.security.spec.X509EncodedKeySpec
import java.util.Base64

/** "Log back in after a crash": the bytes the phone signs must be the broker's, byte for byte. */
class CrashLoginTest {
    // The same vector as tests/unit_crash_login.py P256.test_java_signature (made with SHA256withECDSA).
    private val spki = Base64.getDecoder().decode(
        "MFkwEwYHKoZIzj0CAQYIKoZIzj0DAQcDQgAE5EcUctlMe/0tnlH53lPraMNCxX46sNsZe4PfAcKJzBluYBb4UCKUazsefUZcHVja8vH7hJMAPFwd7g9QDW8uxw==")
    private val sig = Base64.getDecoder().decode(
        "MEUCIALfxTlU1LnrRRKv+gaXyAfcsSwo4jDBv6cszF91aF3QAiEAlvIIcRtEzyrWnL/xtV55niMu68hY2xRXyGmIwuRQbcM=")

    @Test fun signedTextIsTheBrokers() {
        // gateway/crash_login.py signed_text("harsh", "r1", "ab"*32, "approve", 1766650000.9)
        assertEquals("mcpgw-crash-login-v1\nharsh\nr1\n" + "ab".repeat(32) + "\napprove\n1766650000",
            CrashLogin.signedText("harsh", "r1", "ab".repeat(32), "approve", 1766650000.9))
    }

    @Test fun javaSignatureOverSignedTextVerifies() {
        val pub = KeyFactory.getInstance("EC").generatePublic(X509EncodedKeySpec(spki))
        fun ok(decision: String) = Signature.getInstance("SHA256withECDSA").run {
            initVerify(pub); update(CrashLogin.signedText("Main laptop", "r42", "cd".repeat(32), decision, 1766650000.0).toByteArray()); verify(sig)
        }
        assertTrue(ok("approve"))
        assertFalse(ok("deny"))
    }

    @Test fun keyIdIsTheBrokers() {
        assertEquals("976f1c2f0e7d5c04", CrashLogin.keyId(spki))
        assertEquals("58d29459b2130a2e", CrashLogin.keyId(ByteArray(91) { it.toByte() }))
    }

    @Test fun answerBodyCarriesThePasswordOnlyForYes() {
        val yes = CrashLogin.answerBody("r1", true, "pw", "SIG", "kid")
        assertEquals("approve", yes.getString("decision")); assertEquals("pw", yes.getString("password"))
        assertEquals("SIG", yes.getString("signature")); assertEquals("kid", yes.getString("key_id"))
        val no = CrashLogin.answerBody("r1", false, "pw", "SIG", "kid")
        assertEquals("deny", no.getString("decision")); assertFalse(no.has("password"))
    }

    @Test fun pendingParsesACrashRequest() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"r9","cmd":"[log back in after a crash]","cwd":"",
            "requested_at":100,"expires_at":700,"needs_password":true,"action":"crash-login","chat":null,"grant_hours":0,
            "nonce":"${"ef".repeat(32)}","laptop":"harsh","camera":true,"mode":"relogin",
            "crash":{"kind":"session","at":90,"text":"org.gnome.Shell@wayland.service: Main process exited, code=dumped, status=5/TRAP"}}]}""")).single()
        assertTrue(r.isCrash); assertFalse(r.isReboot); assertFalse(r.grants)
        assertEquals("ef".repeat(32), r.nonce); assertEquals("harsh", r.laptop); assertTrue(r.camera)
        assertEquals("session", r.crash?.kind); assertEquals("relogin", r.mode)
        assertTrue(CrashLogin.whatHappened(r.crash, "Main laptop").contains("desktop on Main laptop crashed"))
    }

    @Test fun olderRequestsAreNotCrash() {
        val r = SudoJson.pending(JSONObject("""{"requests":[{"id":"a","cmd":"ls","cwd":"/","requested_at":1,"expires_at":2,"needs_password":true}]}""")).single()
        assertFalse(r.isCrash); assertNull(r.nonce); assertNull(r.crash)
    }

    @Test fun statusAndCardText() {
        val s = CrashLogin.status(JSONObject("""{"on":true,"camera":false,"mode":"relogin","key_id":"976f1c2f0e7d5c04","laptop":"harsh",
            "backend":{"supported":true,"level":"experimental","level_text":"Experimental / not tested","reason":""}}"""))
        assertEquals(CrashStatus(true, false, "relogin", "976f1c2f0e7d5c04", "harsh", true, "Experimental / not tested", ""), s)
        assertEquals("On. This phone can answer (fingerprint). Support: Experimental / not tested.", CrashLogin.cardText(s, "976f1c2f0e7d5c04"))
        assertTrue(CrashLogin.cardText(s, null).contains("not set up"))
        assertTrue(CrashLogin.cardText(s, "0000").contains("does not match"))
        val off = CrashLogin.status(JSONObject("""{"on":false,"key_id":null,"backend":{"supported":false,"reason":"no supported login screen found (sddm)"}}"""))
        assertNull(off.keyId)
        assertEquals("Not available on this laptop: no supported login screen found (sddm).", CrashLogin.cardText(off, null))
    }

    @Test fun errorTexts() {
        assertTrue(CrashLogin.errorText("bad_signature").contains("did not accept"))
        assertTrue(CrashLogin.errorText("wrong_password").startsWith("Wrong password"))
        assertEquals("something_new", CrashLogin.errorText("something_new"))
    }
}
