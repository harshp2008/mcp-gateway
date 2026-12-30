package dev.harshp.mcpgw.core

import org.commonmark.ext.gfm.tables.TableBlock
import org.commonmark.ext.gfm.tables.TableBody
import org.commonmark.ext.gfm.tables.TableCell
import org.commonmark.ext.gfm.tables.TableHead
import org.commonmark.ext.gfm.tables.TableRow
import org.commonmark.ext.gfm.tables.TablesExtension
import org.commonmark.node.BlockQuote
import org.commonmark.node.BulletList
import org.commonmark.node.Code
import org.commonmark.node.Emphasis
import org.commonmark.node.FencedCodeBlock
import org.commonmark.node.HardLineBreak
import org.commonmark.node.Heading
import org.commonmark.node.HtmlBlock
import org.commonmark.node.HtmlInline
import org.commonmark.node.Image
import org.commonmark.node.IndentedCodeBlock
import org.commonmark.node.Link
import org.commonmark.node.ListItem
import org.commonmark.node.Node
import org.commonmark.node.OrderedList
import org.commonmark.node.Paragraph
import org.commonmark.node.SoftLineBreak
import org.commonmark.node.StrongEmphasis
import org.commonmark.node.Text
import org.commonmark.node.ThematicBreak
import org.commonmark.parser.Parser
import java.net.URI

/**
 * Release notes (GitHub Markdown) as a small model the App updates screen draws. commonmark-java parses; nothing here
 * can fetch anything: an image is only its alt text, HTML tags are dropped, and a link is kept only when it is a
 * full http(s) address (the screen opens it on a tap, never by itself). No Android types, so the unit tests run it.
 */
object Markdown {
    /** A stretch of text with one style. */
    data class Run(
        val text: String,
        val bold: Boolean = false,
        val italic: Boolean = false,
        val code: Boolean = false,
        val link: String? = null,
    )

    /** A block of release notes. */
    sealed interface Block {
        data class Heading(val level: Int, val runs: List<Run>) : Block
        data class Paragraph(val runs: List<Run>) : Block
        /** [start] is the first number of an ordered list, null for bullets. */
        data class Items(val start: Int?, val items: List<List<Block>>) : Block
        data class CodeText(val text: String) : Block
        data class Quote(val blocks: List<Block>) : Block
        data class Table(val header: List<List<Run>>, val rows: List<List<List<Run>>>) : Block
        data object Rule : Block
    }

    /** Deeper nesting than this is flattened (a hostile or broken note must not overflow the stack). */
    private const val MAX_DEPTH = 12

    private val parser: Parser by lazy { Parser.builder().extensions(listOf(TablesExtension.create())).build() }

    /** Markdown into blocks. */
    fun parse(text: String): List<Block> = blocks(parser.parse(text), 0)

    /** The link to open for [destination], or null: only absolute http and https addresses with a host. */
    fun safeLink(destination: String?): String? = try {
        val u = URI(destination.orEmpty().trim())
        val scheme = u.scheme?.lowercase()
        if ((scheme == "https" || scheme == "http") && !u.host.isNullOrEmpty()) u.toString() else null
    } catch (e: Exception) {
        null
    }

    private fun Node.children(): List<Node> = buildList {
        var c = firstChild
        while (c != null) { add(c); c = c.next }
    }

    private fun blocks(parent: Node, depth: Int): List<Block> {
        if (depth > MAX_DEPTH) return listOf(Block.Paragraph(listOf(Run("…"))))
        return parent.children().mapNotNull { n ->
            when (n) {
                is Heading -> Block.Heading(n.level, runs(n))
                is Paragraph -> runs(n).takeIf { it.isNotEmpty() }?.let { Block.Paragraph(it) }
                is BulletList -> Block.Items(null, items(n, depth))
                is OrderedList -> Block.Items(n.markerStartNumber ?: 1, items(n, depth))
                is FencedCodeBlock -> Block.CodeText(n.literal.trimEnd('\n'))
                is IndentedCodeBlock -> Block.CodeText(n.literal.trimEnd('\n'))
                is BlockQuote -> Block.Quote(blocks(n, depth + 1))
                is ThematicBreak -> Block.Rule
                is TableBlock -> table(n)
                is HtmlBlock -> stripHtml(n.literal).takeIf { it.isNotEmpty() }?.let { Block.Paragraph(listOf(Run(it))) }
                else -> null                       // link reference definitions and the like: nothing to show
            }
        }
    }

    private fun items(list: Node, depth: Int): List<List<Block>> =
        list.children().filterIsInstance<ListItem>().map { blocks(it, depth + 1) }

    private fun table(t: TableBlock): Block.Table {
        fun cells(row: Node) = row.children().filterIsInstance<TableCell>().map { runs(it) }
        fun rows(section: Node?) = section?.children()?.filterIsInstance<TableRow>()?.map { cells(it) }.orEmpty()
        val head = rows(t.children().firstOrNull { it is TableHead }).firstOrNull().orEmpty()
        val body = rows(t.children().firstOrNull { it is TableBody })
        return Block.Table(head, body)
    }

    private fun runs(parent: Node): List<Run> {
        val out = mutableListOf<Run>()
        fun add(r: Run) {
            if (r.text.isEmpty()) return
            val last = out.lastOrNull()
            if (last != null && last.copy(text = "") == r.copy(text = "")) out[out.lastIndex] = last.copy(text = last.text + r.text)
            else out.add(r)
        }
        fun walk(n: Node, style: Run, depth: Int) {
            if (depth > MAX_DEPTH * 2) return
            for (c in n.children()) when (c) {
                is Text -> add(style.copy(text = c.literal))
                is Code -> add(style.copy(text = c.literal, code = true))
                is SoftLineBreak -> add(style.copy(text = " "))
                is HardLineBreak -> add(style.copy(text = "\n"))
                is HtmlInline -> if (c.literal.trim().lowercase().startsWith("<br")) add(style.copy(text = "\n"))
                is StrongEmphasis -> walk(c, style.copy(bold = true), depth + 1)
                is Emphasis -> walk(c, style.copy(italic = true), depth + 1)
                is Link -> walk(c, style.copy(link = safeLink(c.destination)), depth + 1)
                // the picture is never fetched: its alt text stands in, inside a link too
                is Image -> walk(c, style, depth + 1)
                else -> walk(c, style, depth + 1)
            }
        }
        walk(parent, Run(""), 0)
        return out
    }

    private fun stripHtml(html: String): String =
        html.replace(Regex("(?s)<!--.*?-->"), "").replace(Regex("(?s)<(script|style)\\b.*?</\\1\\s*>"), "")
            .replace(Regex("<[^>]*>"), "").trim()

    /**
     * Column widths of a table in pixels. [min] is each column's longest word, [max] its widest cell unwrapped. All
     * fit unwrapped: the spare room is shared. They fit wrapped: every column gets its longest word and the rest goes
     * to the columns that wrap most. Otherwise the table is wider than [available] and scrolls sideways, each column
     * no wider than [cap]. [floor] is the narrowest column; a single word longer than [cap] is broken.
     */
    fun columnWidths(min: List<Int>, max: List<Int>, available: Int, floor: Int, cap: Int): List<Int> {
        val lo = min.map { it.coerceIn(floor, cap.coerceAtLeast(floor)) }
        val hi = max.mapIndexed { i, m -> m.coerceAtLeast(lo[i]) }
        fun share(base: List<Int>, weight: List<Int>, extra: Int): List<Int> {
            val total = weight.sum().toLong()
            if (total <= 0L) return base
            val out = base.mapIndexed { i, b -> b + (extra * weight[i].toLong() / total).toInt() }.toMutableList()
            var left = base.sum() + extra - out.sum()      // rounding: the first columns take the odd pixels
            var i = 0
            while (left > 0) { out[i % out.size] += 1; left--; i++ }
            return out
        }
        return when {
            hi.isEmpty() -> emptyList()
            hi.sum() <= available -> share(hi, hi, available - hi.sum())
            lo.sum() <= available -> share(lo, hi.mapIndexed { i, h -> h - lo[i] }, available - lo.sum())
            else -> hi.mapIndexed { i, h -> h.coerceAtMost(cap.coerceAtLeast(lo[i])) }
        }
    }
}
