package dev.harshp.mcpgw.ui

import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.IntrinsicSize
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.layout.Layout
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.testTag
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.LinkAnnotation
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.TextLinkStyles
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.text.withLink
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.Constraints
import androidx.compose.ui.unit.dp
import androidx.core.net.toUri
import dev.harshp.mcpgw.core.Markdown

/** Opens a tapped link in the browser. Only http(s) gets here ([Markdown.safeLink]). */
fun openLink(ctx: Context, url: String) {
    try {
        ctx.startActivity(Intent(Intent.ACTION_VIEW, url.toUri()).addCategory(Intent.CATEGORY_BROWSABLE)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) {
        Toast.makeText(ctx, "No app can open that link.", Toast.LENGTH_SHORT).show()
    }
}

/**
 * Markdown drawn with the theme's type roles: headings, paragraphs, lists, bold, italic, inline code, code blocks,
 * quotes, links and tables. A table wraps its cells to fit the width and scrolls sideways only when its longest words
 * do not fit side by side.
 */
@Composable
fun MarkdownText(source: String, modifier: Modifier = Modifier, onLink: ((String) -> Unit)? = null) {
    val ctx = LocalContext.current
    val blocks = remember(source) { Markdown.parse(source) }
    val open: (String) -> Unit = onLink ?: { openLink(ctx, it) }
    Column(modifier, verticalArrangement = Arrangement.spacedBy(8.dp)) { Blocks(blocks, open) }
}

@Composable
private fun Blocks(blocks: List<Markdown.Block>, open: (String) -> Unit, depth: Int = 0) {
    val type = MaterialTheme.typography
    val colors = MaterialTheme.colorScheme
    blocks.forEach { block ->
        when (block) {
            is Markdown.Block.Heading -> Text(
                annotated(block.runs, open),
                style = when (block.level) {
                    1 -> type.headlineSmall
                    2 -> type.titleLarge
                    3 -> type.titleMedium
                    else -> type.titleSmall
                },
                modifier = Modifier.padding(top = if (block.level <= 2) 12.dp else 4.dp).semantics { heading() },
            )
            is Markdown.Block.Paragraph -> Text(annotated(block.runs, open), style = type.bodyLarge)
            is Markdown.Block.Items -> Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                block.items.forEachIndexed { i, item ->
                    Row {
                        val marker = block.start?.let { "${it + i}." } ?: if (depth == 0) "•" else "◦"
                        Text(marker, style = type.bodyLarge, modifier = Modifier.widthIn(min = 20.dp).padding(end = 8.dp))
                        Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(4.dp)) {
                            Blocks(item, open, depth + 1)
                        }
                    }
                }
            }
            // a command stays on its own lines; a long one scrolls sideways
            is Markdown.Block.CodeText -> Box(
                Modifier.fillMaxWidth().clip(MaterialTheme.shapes.medium).background(colors.surfaceContainerHigh)
                    .horizontalScroll(rememberScrollState()).testTag("md:code"),
            ) {
                Text(block.text, style = type.bodyMedium, fontFamily = Mono, softWrap = false, modifier = Modifier.padding(12.dp))
            }
            is Markdown.Block.Quote -> Row(Modifier.height(IntrinsicSize.Min)) {
                Box(Modifier.width(4.dp).fillMaxHeight().background(colors.primary, MaterialTheme.shapes.small))
                Column(Modifier.padding(start = 12.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Blocks(block.blocks, open, depth)
                }
            }
            is Markdown.Block.Table -> Table(block, open)
            Markdown.Block.Rule -> HorizontalDivider()
        }
    }
}

@Composable
private fun annotated(runs: List<Markdown.Run>, open: (String) -> Unit): AnnotatedString {
    val colors = MaterialTheme.colorScheme
    val code = SpanStyle(fontFamily = Mono, background = colors.surfaceContainerHighest)
    val link = TextLinkStyles(SpanStyle(color = colors.primary, textDecoration = TextDecoration.Underline))
    return buildAnnotatedString {
        runs.forEach { r ->
            var style = if (r.code) code else SpanStyle()
            if (r.bold) style = style.copy(fontWeight = FontWeight.Bold)
            if (r.italic) style = style.copy(fontStyle = FontStyle.Italic)
            val url = r.link
            if (url == null) withStyle(style) { append(r.text) }
            else withLink(LinkAnnotation.Url(url, link) { open(url) }) { withStyle(style) { append(r.text) } }
        }
    }
}

@Composable
private fun Table(table: Markdown.Block.Table, open: (String) -> Unit) {
    val columns = maxOf(table.header.size, table.rows.maxOfOrNull { it.size } ?: 0)
    if (columns == 0) return
    val colors = MaterialTheme.colorScheme
    val line = colors.outlineVariant
    val rows = listOf(table.header) + table.rows
    BoxWithConstraints(Modifier.fillMaxWidth()) {
        val available = constraints.maxWidth
        val shape = MaterialTheme.shapes.medium
        Box(Modifier.horizontalScroll(rememberScrollState()).testTag("md:table-scroll")) {
            Layout(
                modifier = Modifier.clip(shape).border(1.dp, line, shape).testTag("md:table"),
                content = {
                    rows.forEachIndexed { r, row ->
                        repeat(columns) { c ->
                            val head: TextStyle = MaterialTheme.typography.labelLarge
                            Box(
                                Modifier
                                    .background(if (r == 0) colors.surfaceContainerHigh else colors.surface)
                                    .drawBehind {
                                        if (r > 0) drawLine(line, Offset.Zero, Offset(size.width, 0f), 1.dp.toPx())
                                    }
                                    .padding(horizontal = 8.dp, vertical = 8.dp),
                            ) {
                                Text(
                                    annotated(row.getOrElse(c) { emptyList() }, open),
                                    style = if (r == 0) head else MaterialTheme.typography.bodyMedium,
                                )
                            }
                        }
                    }
                },
            ) { cells, _ ->
                fun column(c: Int) = rows.indices.map { r -> cells[r * columns + c] }
                val min = (0 until columns).map { c -> column(c).maxOf { it.minIntrinsicWidth(Constraints.Infinity) } }
                val max = (0 until columns).map { c -> column(c).maxOf { it.maxIntrinsicWidth(Constraints.Infinity) } }
                val widths = Markdown.columnWidths(min, max, available, floor = 48.dp.roundToPx(), cap = (available * 0.6f).toInt())
                val heights = rows.indices.map { r -> (0 until columns).maxOf { c -> cells[r * columns + c].minIntrinsicHeight(widths[c]) } }
                val placed = cells.mapIndexed { i, m -> m.measure(Constraints.fixed(widths[i % columns], heights[i / columns])) }
                layout(widths.sum(), heights.sum()) {
                    var y = 0
                    for (r in rows.indices) {
                        var x = 0
                        for (c in 0 until columns) { placed[r * columns + c].place(x, y); x += widths[c] }
                        y += heights[r]
                    }
                }
            }
        }
    }
}
