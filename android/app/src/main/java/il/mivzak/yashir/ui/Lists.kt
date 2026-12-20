package il.mivzak.yashir.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontStyle
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import il.mivzak.yashir.data.Item
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.line.LineSession

@Composable
fun NewsScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val ver by Store.version.collectAsState()
    val store = remember { Store.get(ctx) }
    val ed = remember(ver) { store.editions().firstOrNull { store.items(it.no, "news").isNotEmpty() } }
    val all = remember(ver, ed) { ed?.let { store.items(it.no, "news") }.orEmpty() }
    var cat by remember { mutableStateOf("") }
    val cats = remember(all) { all.map { it.categoryHe }.filter { it.isNotEmpty() }.distinct() }
    val shown = if (cat.isEmpty()) all else all.filter { it.categoryHe == cat }
    Column(Modifier.fillMaxSize()) {
        TopBar("חדשות")
        if (all.isEmpty()) {
            EmptyState("אין עדיין חדשות במכשיר", "אפשר לקבל את המהדורה היומית או לבקש עדכון חדשות.", "קבל מהדורה יומית") {
                LineSession.start(ctx, LineSession.Request.DAILY); nav.go(Route.Receive)
            }
            return
        }
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 14.dp, vertical = 6.dp)) {
            (listOf("") + cats).forEach { c ->
                val sel = c == cat
                Text(if (c.isEmpty()) "הכול" else c, Modifier.padding(4.dp).clip(RoundedCornerShape(20.dp))
                    .background(if (sel) p.action else p.article).clickable { cat = c }.padding(horizontal = 14.dp, vertical = 8.dp),
                    color = if (sel) androidx.compose.ui.graphics.Color.White else p.text, style = MaterialTheme.typography.labelMedium)
            }
        }
        if (ed != null) Text("${ed.title} · ${ed.date}", Modifier.padding(horizontal = 18.dp), color = p.sub, style = MaterialTheme.typography.labelMedium)
        LazyColumn(contentPadding = PaddingValues(horizontal = 18.dp, vertical = 6.dp)) {
            items(shown, key = { it.id }) { NewsRow(it) { nav.go(Route.Reader(it.id, shown.map { s -> s.id })) } }
            item { Spacer(Modifier.height(20.dp)) }
        }
    }
}

/** Magazine "Out of the headlines": a cover, then each section with its own look. */
@Composable
fun MagazineScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val ver by Store.version.collectAsState()
    val store = remember { Store.get(ctx) }
    val ed = remember(ver) { store.editions().firstOrNull { store.items(it.no, "mag").isNotEmpty() } }
    val items = remember(ver, ed) { ed?.let { store.items(it.no, "mag") }.orEmpty() }
    val sections = items.groupBy { it.section }
    val order = listOf("feature", "unbelievable", "viral", "did_you_know", "aviation", "invention", "jokes", "on_this_day")
    val readable = items.filter { it.section in setOf("feature", "unbelievable", "viral", "aviation", "invention") }.map { it.id }
    Column(Modifier.fillMaxSize().background(p.magazineBg)) {
        if (items.isEmpty()) {
            TopBar("מגזין")
            EmptyState("המגזין עדיין לא התקבל", "מחוץ לכותרות מגיע יחד עם המהדורה היומית, או בנפרד.", "קבל מגזין") {
                LineSession.start(ctx, LineSession.Request.MAGAZINE); nav.go(Route.Receive)
            }
            return
        }
        LazyColumn(contentPadding = PaddingValues(18.dp)) {
            item {
                Column(Modifier.fillMaxWidth().statusBarsPadding().padding(vertical = 18.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("מחוץ לכותרות", color = p.magazine, style = MaterialTheme.typography.headlineLarge.copy(fontFamily = Serif))
                    Text(ed?.date ?: "", color = p.sub, style = MaterialTheme.typography.labelMedium)
                    HorizontalDivider(Modifier.padding(top = 12.dp), color = p.magazine.copy(alpha = 0.4f))
                }
            }
            order.forEach { key ->
                val list = sections[key] ?: return@forEach
                item(key = "h$key") { SectionTitle(list.first().sectionTitle, p.magazine) }
                when (key) {
                    "feature" -> items(list, key = { it.id }) { it ->
                        Card(bg = p.article, onClick = { nav.go(Route.Reader(it.id, readable)) }) {
                            Text(it.title, color = p.text, style = MaterialTheme.typography.headlineMedium.copy(fontFamily = Serif))
                            if (it.subtitle.isNotEmpty()) { Spacer(Modifier.height(6.dp)); Text(it.subtitle, color = p.sub, style = MaterialTheme.typography.bodyLarge.copy(fontFamily = Serif)) }
                            Spacer(Modifier.height(8.dp)); Text("${it.minutes} דקות קריאה", color = p.magazine, style = MaterialTheme.typography.labelSmall)
                        }
                    }
                    "did_you_know" -> items(list, key = { it.id }) { it ->
                        Row(Modifier.padding(vertical = 6.dp)) {
                            Text("?", Modifier.width(28.dp), color = p.magazine, style = MaterialTheme.typography.headlineMedium.copy(fontFamily = Serif))
                            Column { Text(it.title, color = p.text, style = MaterialTheme.typography.titleMedium.copy(fontFamily = Serif))
                                Text(it.body.joinToString(" "), color = p.sub, style = MaterialTheme.typography.bodyMedium) }
                        }
                    }
                    "jokes" -> items(list, key = { it.id }) { it ->
                        Text(it.body.joinToString("\n"), Modifier.fillMaxWidth().padding(vertical = 6.dp).clip(RoundedCornerShape(12.dp))
                            .background(p.article).padding(14.dp), color = p.text, style = MaterialTheme.typography.bodyLarge, fontStyle = FontStyle.Italic)
                    }
                    "on_this_day" -> items(list, key = { it.id }) { it ->
                        Row(Modifier.padding(vertical = 6.dp)) {
                            Text(it.year, Modifier.width(64.dp), color = p.magazine, style = MaterialTheme.typography.titleLarge.copy(fontFamily = Serif), textAlign = TextAlign.Start)
                            Column { if (it.title.isNotEmpty()) Text(it.title, color = p.text, style = MaterialTheme.typography.titleMedium)
                                Text(it.body.joinToString(" "), color = p.sub, style = MaterialTheme.typography.bodyMedium) }
                        }
                    }
                    else -> items(list, key = { it.id }) { it ->
                        Column(Modifier.fillMaxWidth().clickable { nav.go(Route.Reader(it.id, readable)) }.padding(vertical = 10.dp)) {
                            Text(it.title, color = p.text, style = MaterialTheme.typography.titleLarge.copy(fontFamily = Serif))
                            if (it.subtitle.isNotEmpty()) Text(it.subtitle, color = p.sub, style = MaterialTheme.typography.bodyMedium, maxLines = 2)
                        }
                        HorizontalDivider(color = p.divider)
                    }
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}

@Composable
fun LibraryScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val ver by Store.version.collectAsState()
    val store = remember { Store.get(ctx) }
    var q by remember { mutableStateOf("") }
    var filter by remember { mutableIntStateOf(0) }  // 0 all, 1 news, 2 magazine, 3 favourites, 4 unread
    val results: List<Item> = remember(ver, q, filter) {
        if (q.isBlank()) emptyList() else store.search(q, when (filter) { 1 -> "news"; 2 -> "mag"; else -> null }, filter == 3, filter == 4)
    }
    val favs = remember(ver) { store.favorites() }
    val editions = remember(ver) { store.editions() }
    Column(Modifier.fillMaxSize()) {
        TopBar("הספרייה שלי")
        OutlinedTextField(q, { q = it }, Modifier.fillMaxWidth().padding(horizontal = 18.dp), singleLine = true,
            placeholder = { Text("חיפוש בכל המהדורות השמורות") })
        Row(Modifier.horizontalScroll(rememberScrollState()).padding(horizontal = 14.dp, vertical = 6.dp)) {
            listOf("הכול", "חדשות", "מגזין", "מועדפים", "לא נקראו").forEachIndexed { i, s ->
                FilterChip(filter == i, { filter = i }, { Text(s) }, Modifier.padding(4.dp))
            }
        }
        LazyColumn(contentPadding = PaddingValues(horizontal = 18.dp)) {
            if (q.isNotBlank()) {
                item { Text("${results.size} תוצאות", color = p.sub, style = MaterialTheme.typography.labelMedium) }
                items(results, key = { "r" + it.id }) { NewsRow(it) { nav.go(Route.Reader(it.id, results.map { r -> r.id })) } }
            } else {
                if (favs.isNotEmpty()) {
                    item { SectionTitle("מועדפים") }
                    items(favs, key = { "f" + it.id }) { NewsRow(it) { nav.go(Route.Reader(it.id, favs.map { f -> f.id })) } }
                }
                item { SectionTitle("מהדורות שמורות") }
                if (editions.isEmpty()) item { Text("אין עדיין מהדורות שמורות.", color = p.sub) }
                items(editions, key = { "e${it.no}" }) { e ->
                    Row(Modifier.fillMaxWidth().padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("${e.title.ifEmpty { "מהדורה" }} #${e.no}", color = p.text, style = MaterialTheme.typography.titleMedium)
                            Text(e.date, color = p.sub, style = MaterialTheme.typography.labelMedium)
                        }
                        if (e.complete) Chip("שלמה", p.success) else Chip("${e.segHave}/${e.segCount} מקטעים", p.warning)
                    }
                    HorizontalDivider(color = p.divider)
                }
            }
            item { Spacer(Modifier.height(24.dp)) }
        }
    }
}
