package dev.harshp.mcpgw

import dev.harshp.mcpgw.core.Markdown
import dev.harshp.mcpgw.core.Markdown.Block
import dev.harshp.mcpgw.core.Markdown.Run
import dev.harshp.mcpgw.core.UpdateLogic
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The release-notes model: what GitHub Markdown becomes on the App updates screen, and what it never becomes. */
class MarkdownTest {
    private fun runs(b: Block) = when (b) {
        is Block.Paragraph -> b.runs
        is Block.Heading -> b.runs
        else -> error("no runs in $b")
    }
    private fun text(rs: List<Run>) = rs.joinToString("") { it.text }

    /** The shape of the real v0.7.2 notes: headings, a wrapped paragraph, bold, code, a link, a fence, a table. */
    @Test fun aReleaseBody() {
        val blocks = Markdown.parse(NOTES_SAMPLE)
        assertEquals("mcp-gateway 0.7.2", text(runs(blocks[0])))
        assertEquals(2, (blocks[1] as Block.Heading).level)
        val para = runs(blocks[2])
        assertTrue(para.contains(Run("sudo_run", code = true)))
        assertEquals("https://github.com/harshp2008/mcp-gateway/blob/v0.7.2/docs/REBOOT.md", para.single { it.text == "docs/REBOOT.md" }.link)
        assertFalse("a wrapped source line joins with a space", text(para).contains('\n'))

        val list = blocks.filterIsInstance<Block.Items>().first()
        assertNull(list.start)
        assertEquals(3, list.items.size)
        assertEquals(Run("By itself:", bold = true), runs(list.items[0][0]).first())
        assertTrue("the fence inside an item", list.items[1].any { it is Block.CodeText && it.text.lines().size == 2 })
        assertTrue("the nested list", list.items[2].any { it is Block.Items })

        val table = blocks.filterIsInstance<Block.Table>().single()
        assertEquals(listOf("System", "Release file", "Status"), table.header.map { text(it) })
        assertEquals(3, table.rows.size)
        assertEquals(Run("mcp-gateway-0.7.2-linux-amd64.tar.gz", code = true), table.rows[0][1].single())
        // nothing of the raw syntax is left in any text
        assertFalse(table.rows.flatten().flatten().any { '|' in it.text || '`' in it.text })
    }

    @Test fun orderedListsKeepTheirFirstNumber() {
        val l = Markdown.parse("3. three\n4. four").single() as Block.Items
        assertEquals(3, l.start)
        assertEquals(2, l.items.size)
    }

    @Test fun quoteRuleAndEmphasis() {
        val b = Markdown.parse("> *quiet* and ***both***\n\n---")
        val q = b[0] as Block.Quote
        assertEquals(Run("quiet", italic = true), runs(q.blocks[0]).first())
        assertTrue(runs(q.blocks[0]).contains(Run("both", bold = true, italic = true)))
        assertEquals(Block.Rule, b[1])
    }

    @Test fun onlyFullWebAddressesAreLinks() {
        assertEquals("https://github.com/a", Markdown.safeLink("https://github.com/a"))
        assertEquals("http://example.org/x", Markdown.safeLink(" http://example.org/x "))
        for (bad in listOf("../REBOOT.md", "#top", "javascript:alert(1)", "intent://x#Intent;end", "file:///sdcard/a",
            "content://x/y", "data:text/html,hi", "https:/nohost", "mailto:a@b.c", "not a url", "", null)) {
            assertNull("$bad", Markdown.safeLink(bad))
        }
        val p = runs(Markdown.parse("[a](javascript:alert(1)) [b](../x.md) <https://ok.example/>").single())
        assertEquals(listOf("https://ok.example/"), p.mapNotNull { it.link })
        assertTrue("the words stay", text(p).startsWith("a b "))
    }

    @Test fun imagesAndHtmlCarryNothingToLoad() {
        val p = runs(Markdown.parse("![a diagram](https://evil.example/x.png) x<br>y <img src=https://e.example/t.gif>z").single())
        assertEquals("a diagram x\ny z", text(p))
        assertTrue(p.all { it.link == null })
        val html = Markdown.parse("<!-- hidden -->\n\n<script>alert(1)</script>\n\n<details>\nmore\n</details>")
        assertEquals(listOf("more"), html.map { text(runs(it)) })
    }

    @Test fun veryDeepNestingIsFlattenedNotOverflowed() {
        assertTrue(Markdown.parse("> ".repeat(5000) + "deep").isNotEmpty())
        assertTrue(Markdown.parse("*a ".repeat(3000) + "b*".repeat(3000)).isNotEmpty())
    }

    @Test fun tableColumnsShareSpareRoom() {
        val w = Markdown.columnWidths(listOf(40, 40), listOf(100, 300), available = 800, floor = 48, cap = 480)
        assertEquals(800, w.sum())
        assertTrue(w[1] > w[0])
    }

    @Test fun tableColumnsWrapToFit() {
        val w = Markdown.columnWidths(listOf(80, 120, 60), listOf(90, 900, 400), available = 600, floor = 48, cap = 360)
        assertEquals("fills exactly, no sideways scroll", 600, w.sum())
        assertTrue(w[0] >= 80 && w[1] >= 120 && w[2] >= 60)
    }

    @Test fun tableWithLongWordsScrollsSideways() {
        val w = Markdown.columnWidths(listOf(300, 300, 700), listOf(300, 900, 700), available = 600, floor = 48, cap = 360)
        assertEquals(listOf(300, 360, 360), w)
        assertTrue(w.sum() > 600)
        assertEquals(emptyList<Int>(), Markdown.columnWidths(emptyList(), emptyList(), 600, 48, 360))
        assertEquals(listOf(48), Markdown.columnWidths(listOf(0), listOf(0), available = 40, floor = 48, cap = 24))
    }

    @Test fun longNotesAreCutAtALineEndAndSaySo() {
        val notes = "| a | b |\n|---|---|\n" + "| cell | [link](https://e.example/x) |\n".repeat(50)
        val cut = UpdateLogic.clipNotes(notes, max = 500)
        val rows = cut.lines().filter { it.startsWith("|") }
        assertTrue("whole rows only", rows.drop(2).all { it.endsWith("x) |") })
        assertTrue(cut.endsWith("on the release's GitHub page.*"))
        assertEquals("short", UpdateLogic.clipNotes("short"))
        assertTrue("real notes fit whole", NOTES_SAMPLE.length < UpdateLogic.MAX_NOTES_CHARS)
    }
}

/** The shape of the v0.7.2 release body (GitHub): scripts/release.sh appends the table to docs/release-notes. */
internal val NOTES_SAMPLE = """
mcp-gateway 0.7.2

## New: back to your desktop after a crash, from your phone (Experimental, off until you turn it on)

On Linux with GDM, when the desktop crashes to the login screen the laptop asks your phone. A fingerprint-signed yes
plus your password logs it back in once, without a reboot. Plain `sudo_run` can no longer reach the reboot helpers.
Run the manual test in [docs/REBOOT.md](https://github.com/harshp2008/mcp-gateway/blob/v0.7.2/docs/REBOOT.md) first.

## What updates by itself, and what you run

- **By itself:** the hub and then the laptops update within about 6 hours and restart their gateway. Phones:
  Menu > Check for updates.
- **By you, on each laptop:** the sudo broker (not in the updater; this restarts it):

  ```bash
  mcp-gateway-sudo self-update main
  mcp-gateway-sudo self-update main
  ```

- **Only if you want crash log-in:**
  - `sudo scripts/linux/reboot-once/install.sh USER` from a checkout of this release
  - `mcp-gateway-sudo features crash_login on`

| System | Release file | Status |
|---|---|---|
| Linux | `mcp-gateway-0.7.2-linux-amd64.tar.gz` | supported |
| Windows | not built yet | experimental, not run yet |
| Phone app (Gateway, Android 10+, arm64) | `mcp-gateway-android-0.7.2.apk` | built and signed on Main laptop, attached before the release is published |

Verify: `sha256sum -c SHA256SUMS`. Devices on an older version update by themselves (docs/UPDATES.md).
""".trimIndent()
