package il.mivzak.yashir.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Star
import androidx.compose.material.icons.outlined.ContentCopy
import androidx.compose.material.icons.outlined.Share
import androidx.compose.material.icons.outlined.StarOutline
import androidx.compose.material.icons.outlined.TextFields
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.data.Store
import kotlinx.coroutines.flow.distinctUntilChanged

@Composable
fun ReaderScreen(nav: Nav, id: String, list: List<String>) {
    val ctx = LocalContext.current
    val store = remember { Store.get(ctx) }
    val ver by Store.version.collectAsState()
    val prefsVer by Prefs.changed.collectAsState()
    val prefs = remember(prefsVer) { Prefs(ctx) }
    val item = remember(id, ver) { store.item(id) } ?: run { nav.back(); return }
    val base = LocalPalette.current
    val p = if (prefs.paperMode && !base.dark) base.copy(article = base.paper, bg = base.paper) else base
    val isMag = item.kind == "mag"
    val family = if (isMag) Serif else Sans
    val scroll = rememberScrollState()
    var showText by remember { mutableStateOf(false) }

    // restore and save the reading position
    LaunchedEffect(id) {
        val start = store.item(id)?.readPos ?: 0f
        if (start in 0.02f..0.97f) { snapshotFlow { scroll.maxValue }.distinctUntilChanged().collect { if (it > 0) { scroll.scrollTo((it * start).toInt()); return@collect } } }
    }
    val progress = if (scroll.maxValue > 0) scroll.value.toFloat() / scroll.maxValue else 0f
    LaunchedEffect(id) {
        snapshotFlow { if (scroll.maxValue > 0) scroll.value.toFloat() / scroll.maxValue else 0f }.distinctUntilChanged().collect { pos ->
            if (pos > 0f) store.setReadPos(id, if (prefs.autoMarkRead) pos else minOf(pos, 0.96f))
        }
    }
    val idx = list.indexOf(id)
    val bodySize = 18.sp * prefs.fontScale
    val bodyStyle = TextStyle(fontFamily = family, fontSize = bodySize, lineHeight = bodySize * prefs.lineSpacing, color = p.text)

    Column(Modifier.fillMaxSize().background(p.article)) {
        TopBar(if (isMag) item.sectionTitle.ifEmpty { "מחוץ לכותרות" } else item.categoryHe.ifEmpty { "חדשות" }, onBack = { nav.back() }) {
            IconButton({ showText = !showText }) { Icon(Icons.Outlined.TextFields, "גודל טקסט", tint = p.text) }
            IconButton({ store.setFavorite(id, !item.favorite) }) {
                Icon(if (item.favorite) Icons.Filled.Star else Icons.Outlined.StarOutline, if (item.favorite) "הסרה ממועדפים" else "הוספה למועדפים",
                    tint = if (item.favorite) p.magazine else p.text)
            }
            IconButton({ copy(ctx, plain(item.title, item.body)) }) { Icon(Icons.Outlined.ContentCopy, "העתקה", tint = p.text) }
            IconButton({ share(ctx, plain(item.title, item.body)) }) { Icon(Icons.Outlined.Share, "שיתוף", tint = p.text) }
        }
        LinearProgressIndicator({ progress }, Modifier.fillMaxWidth().height(3.dp), color = if (isMag) p.magazine else p.action, trackColor = p.divider)
        if (showText) Row(Modifier.fillMaxWidth().padding(horizontal = 16.dp, vertical = 4.dp)) {
            TextButton({ prefs.fontScale = prefs.fontScale - 0.1f }) { Text("א-", color = p.text) }
            TextButton({ prefs.fontScale = prefs.fontScale + 0.1f }) { Text("א+", color = p.text) }
            TextButton({ prefs.lineSpacing = if (prefs.lineSpacing >= 1.9f) 1.4f else prefs.lineSpacing + 0.15f }) { Text("ריווח", color = p.text) }
            TextButton({ prefs.paperMode = !prefs.paperMode }) { Text(if (prefs.paperMode) "רגיל" else "מצב נייר", color = p.text) }
        }
        Column(Modifier.weight(1f).verticalScroll(scroll).padding(horizontal = 22.dp, vertical = 12.dp).widthIn(max = 720.dp)) {
            if (item.isUpdate) { Chip("עדכון לידיעה קודמת", p.warning); Spacer(Modifier.height(8.dp)) }
            Text(item.title, color = p.text, style = MaterialTheme.typography.headlineLarge.copy(fontFamily = family, fontSize = 26.sp * prefs.fontScale, lineHeight = 34.sp * prefs.fontScale))
            if (item.subtitle.isNotEmpty()) { Spacer(Modifier.height(8.dp)); Text(item.subtitle, color = p.sub, style = bodyStyle.copy(color = p.sub)) }
            Spacer(Modifier.height(6.dp))
            Text(buildString { if (item.minutes > 0) append("${item.minutes} דקות קריאה"); if (item.words > 0) append(" · ${item.words} מילים") }, color = p.sub, style = MaterialTheme.typography.labelSmall)
            HorizontalDivider(Modifier.padding(vertical = 14.dp), color = p.divider)
            item.body.forEach { para ->
                if (para.startsWith("## ")) Text(para.removePrefix("## "), Modifier.padding(top = 10.dp, bottom = 6.dp), color = p.text,
                    style = MaterialTheme.typography.titleLarge.copy(fontFamily = family))
                else Text(para, Modifier.padding(bottom = 14.dp), style = bodyStyle)
            }
            if (!item.complete) Text("חלק מהכתבה עדיין לא התקבל. הוא יופיע כשהקבלה תושלם.", color = p.warning, style = MaterialTheme.typography.bodyMedium)
            if (item.unknown.isNotEmpty()) {
                Spacer(Modifier.height(6.dp))
                Column(Modifier.fillMaxWidth().background(p.bg, MaterialTheme.shapes.medium).padding(14.dp)) {
                    Text("מה עדיין לא ידוע", color = p.text, style = MaterialTheme.typography.titleMedium)
                    Text(item.unknown, color = p.sub, style = MaterialTheme.typography.bodyMedium)
                }
            }
            if (item.sources.isNotEmpty()) {
                Spacer(Modifier.height(16.dp))
                Text("מקורות", color = p.text, style = MaterialTheme.typography.titleMedium)
                item.sources.forEach { Text("• ${it.name}", color = p.sub, style = MaterialTheme.typography.bodyMedium) }
            }
            Spacer(Modifier.height(16.dp))
            Row {
                if (idx > 0) SecondaryButton("לכתבה הקודמת", Modifier.weight(1f)) { nav.stack[nav.stack.lastIndex] = Route.Reader(list[idx - 1], list) }
                if (idx > 0 && idx in 0 until list.lastIndex) Spacer(Modifier.width(10.dp))
                if (idx in 0 until list.lastIndex) PrimaryButton("לכתבה הבאה", Modifier.weight(1f)) {
                    store.setRead(id, true); nav.stack[nav.stack.lastIndex] = Route.Reader(list[idx + 1], list)
                }
            }
            TextButton({ store.setRead(id, !item.read) }) { Text(if (item.read) "סימון כלא נקרא" else "סימון כנקרא", color = p.action) }
            Spacer(Modifier.height(30.dp))
        }
    }
}

private fun plain(title: String, body: List<String>) = title + "\n\n" + body.joinToString("\n\n") { it.removePrefix("## ") } + "\n\n— מבזק ישיר"

private fun copy(ctx: Context, text: String) {
    ctx.getSystemService(ClipboardManager::class.java)?.setPrimaryClip(ClipData.newPlainText("מבזק ישיר", text))
    android.widget.Toast.makeText(ctx, "הועתק", android.widget.Toast.LENGTH_SHORT).show()
}

private fun share(ctx: Context, text: String) {
    ctx.startActivity(Intent.createChooser(Intent(Intent.ACTION_SEND).setType("text/plain").putExtra(Intent.EXTRA_TEXT, text), "שיתוף")
        .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
}
