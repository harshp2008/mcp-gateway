package dev.harshp.mcpgw

import dev.harshp.mcpgw.features.adb.AdbStatus
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

/** 0.5.0: the answers a laptop reads over adb (gateway/app_install.py parses them). */
class AdbStatusTest {
    @Test
    fun statusFormatIsWhatTheLaptopParses() {
        assertEquals("pending=0;version=0.5.0;code=500900;schema=3", AdbStatus.format(0, "0.5.0", 500900, 3))
        assertEquals("pending=2;version=0.5.1-dev.3+abc1234.dirty;code=501003;schema=3",
            AdbStatus.format(2, "0.5.1-dev.3+abc1234.dirty", 501003, 3))
        // nothing in the version can break the key=value;... format or adb's data="..." quoting
        assertEquals("pending=0;version=0.5.0x;code=1;schema=3", AdbStatus.format(0, "0.5.0\";x", 1, 3))
    }

    @Test
    fun identifyTextIsCleaned() {
        val (t, x) = AdbStatus.identifyText("Pixel 8", "harsh")
        assertEquals("Gateway: Pixel 8", t)
        assertEquals("harsh is talking to this phone.", x)
        val (t2, x2) = AdbStatus.identifyText("A\u0007B" + "c".repeat(100), null)
        assertTrue(t2.length <= "Gateway: ".length + 60)
        assertTrue(!t2.contains('\u0007'))
        assertEquals("This is the phone your computer is talking to.", x2)
    }
}
