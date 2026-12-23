package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.Migrations
import dev.harshp.mcpgw.core.VaultAliases
import org.junit.Assert.assertEquals
import org.junit.Test

/** v0.4: the update from 0.3.1 (schema 2) or older must keep pairings, saved passwords and settings. */
class MigrationsTest {

    /** In-memory stand-in for the app's SharedPreferences files. */
    private class MapStore(val files: MutableMap<String, MutableMap<String, Any>>) : Migrations.Store {
        var writes = 0
        override fun getInt(file: String, key: String, def: Int) = (files[file]?.get(key) as? Int) ?: def
        override fun putInt(file: String, key: String, v: Int) {
            writes++
            files.getOrPut(file) { mutableMapOf() }[key] = v
        }
    }

    /** What a 0.3.1 phone has saved (values are made up, shapes are real). */
    private fun phone031(schema: Int?): MutableMap<String, MutableMap<String, Any>> = mutableMapOf(
        "app" to mutableMapOf<String, Any>("onboarded" to true).also { if (schema != null) it["schema"] = schema },
        "devices" to mutableMapOf<String, Any>(
            "list" to """[{"name":"main-laptop","url":"http://100.101.1.2:8768","token":"t1"},{"name":"old-laptop","url":"http://100.101.1.3:8768","token":"t2"}]""",
        ),
        "vault" to mutableMapOf<String, Any>(
            "pw:main-laptop" to "aXY=.Y3Q=", "bpw:main-laptop" to "aXY=.Y3Q=", "remember:main-laptop" to true, "rejected:old-laptop" to false,
        ),
        "state" to mutableMapOf<String, Any>("logmark:main-laptop" to "1766500000.0"),
        "pairing" to mutableMapOf<String, Any>("seeds" to "main-laptop.tail1234.ts.net"),
    )

    private fun deepCopy(m: Map<String, Map<String, Any>>) = m.mapValues { it.value.toMap() }

    @Test fun currentIsThree() = assertEquals(3, Migrations.CURRENT)

    @Test fun from031KeepsEverythingAndStoresSchema3() {
        val files = phone031(schema = 2)
        val before = deepCopy(files)
        val s = MapStore(files)
        assertEquals(3, Migrations.migrate(s))
        assertEquals(3, files["app"]!!["schema"])
        // Only the schema number changed.
        val after = deepCopy(files).toMutableMap()
        after["app"] = after["app"]!! - "schema"
        val expected = before.toMutableMap().also { it["app"] = it["app"]!! - "schema" }
        assertEquals(expected, after)
    }

    @Test fun from030WithNoSchemaGoesTo3() {
        val files = phone031(schema = null)
        val s = MapStore(files)
        assertEquals(3, Migrations.migrate(s))
        assertEquals(3, files["app"]!!["schema"])
        assertEquals(phone031(null)["devices"], files["devices"])
        assertEquals(phone031(null)["vault"], files["vault"])
    }

    @Test fun runningTwiceIsANoOp() {
        val s = MapStore(phone031(schema = 2))
        Migrations.migrate(s)
        val w = s.writes
        assertEquals(3, Migrations.migrate(s))
        assertEquals(w, s.writes)
    }

    @Test fun newerSchemaIsLeftAlone() {
        val files = phone031(schema = 9)
        val s = MapStore(files)
        assertEquals(9, Migrations.migrate(s))
        assertEquals(9, files["app"]!!["schema"])
        assertEquals(0, s.writes)
    }

    /** The Keystore aliases decide whether saved passwords are found after an update: pinned. */
    @Test fun keystoreAliasesUnchanged() {
        // Computed independently: "mcpgw_pw_" + sha256(name).hex[:24]
        assertEquals("mcpgw_pw_d31988f6751ef24a243902fb", VaultAliases.locked("main-laptop"))
        assertEquals("mcpgw_pw_1277fe8681ff8d6b592c1228", VaultAliases.locked("old-laptop"))
        assertEquals("mcpgw_pw_d31988f6751ef24a243902fb_b", VaultAliases.bypass("main-laptop"))
    }
}
