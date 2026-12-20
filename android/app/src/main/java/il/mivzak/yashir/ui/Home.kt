package il.mivzak.yashir.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import il.mivzak.yashir.data.Edition
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.line.LineSession
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale
import java.util.TimeZone

private val TZ = TimeZone.getTimeZone("Asia/Jerusalem")

/** Edition status computed only from data stored on the phone (never invented). */
fun editionStatus(e: Edition?): Pair<String, Int> {
    if (e == null) return "עדיין לא התקבלה מהדורה" to 2
    if (!e.complete) return "התקבלה חלקית · אפשר להמשיך את הקבלה" to 1
    val now = Calendar.getInstance(TZ)
    val got = Calendar.getInstance(TZ).apply { timeInMillis = e.receivedAt }
    val sameDay = now.get(Calendar.YEAR) == got.get(Calendar.YEAR) && now.get(Calendar.DAY_OF_YEAR) == got.get(Calendar.DAY_OF_YEAR)
    val time = SimpleDateFormat("HH:mm", Locale("he")).apply { timeZone = TZ }.format(Date(e.receivedAt))
    if (e.kind != "daily") return "עדכון חדשות התקבל ב-$time" to 0
    if (sameDay) return "המהדורה של היום שמורה במכשיר · התקבלה ב-$time" to 0
    val dailyReady = now.get(Calendar.HOUR_OF_DAY) > 13 || (now.get(Calendar.HOUR_OF_DAY) == 13 && now.get(Calendar.MINUTE) >= 0)
    return (if (dailyReady) "מהדורה חדשה אמורה להיות מוכנה בשרת" else "המהדורה הבאה תהיה מוכנה בסביבות 13:00") to 1
}

@Composable
fun HomeScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val ver by Store.version.collectAsState()
    val store = remember { Store.get(ctx) }
    val latest = remember(ver) { store.latestEdition() }
    val daily = remember(ver) { store.latestEdition("daily") }
    val news = remember(ver, latest) { latest?.let { store.items(it.no, "news") }.orEmpty() }
    val mag = remember(ver, daily) { daily?.let { store.items(it.no, "mag") }.orEmpty() }
    val cont = remember(ver) { store.continueReading() }
    val job = remember(ver) { store.activeJob() }
    val (statusText, level) = editionStatus(latest)
    val hour = Calendar.getInstance(TZ).get(Calendar.HOUR_OF_DAY)
    val greet = when (hour) { in 5..11 -> "בוקר טוב"; in 12..16 -> "צהריים טובים"; in 17..20 -> "ערב טוב"; else -> "לילה טוב" }
    val dateHe = remember { SimpleDateFormat("EEEE, d בMMMM yyyy", Locale("he")).apply { timeZone = TZ }.format(Date()) }

    LazyColumn(Modifier.fillMaxSize(), contentPadding = PaddingValues(horizontal = 18.dp, vertical = 8.dp)) {
        item {
            Row(Modifier.fillMaxWidth().statusBarsPadding().padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Logo(40.dp)
                Spacer(Modifier.width(12.dp))
                Column(Modifier.weight(1f)) {
                    Text("מבזק ישיר", color = p.text, style = MaterialTheme.typography.headlineMedium)
                    Text("$greet · $dateHe", color = p.sub, style = MaterialTheme.typography.labelMedium)
                }
                IconButton({ nav.go(Route.Settings) }) { Icon(Icons.Outlined.Settings, "הגדרות", tint = p.sub) }
            }
            Spacer(Modifier.height(14.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.size(10.dp).background(listOf(p.success, p.warning, p.sub)[level], MaterialTheme.shapes.extraLarge))
                Spacer(Modifier.width(8.dp))
                Text(statusText, color = p.text, style = MaterialTheme.typography.bodyMedium)
            }
            Spacer(Modifier.height(14.dp))
        }
        item {
            // Hero card
            val hero = news.firstOrNull()
            Card(bg = p.primary, onClick = hero?.let { h -> { nav.go(Route.Reader(h.id, news.map { it.id })) } }) {
                if (latest != null && hero != null) {
                    Text(latest.title.ifEmpty { "המהדורה" } + (if (latest.date.isNotEmpty()) " · ${latest.date}" else ""), color = Color.White.copy(alpha = 0.75f),
                        style = MaterialTheme.typography.labelMedium)
                    Spacer(Modifier.height(8.dp))
                    Text(latest.briefTitle.ifEmpty { hero.title }, color = Color.White, style = MaterialTheme.typography.headlineMedium)
                    Spacer(Modifier.height(8.dp))
                    Text(latest.briefText.ifEmpty { hero.summary }, color = Color.White.copy(alpha = 0.9f), style = MaterialTheme.typography.bodyMedium, maxLines = 4)
                    Spacer(Modifier.height(10.dp))
                    Text("${news.size} כתבות · ${mag.size} פריטי מגזין · כ-${maxOf(1, latest.minutes)} דקות קריאה", color = Color.White.copy(alpha = 0.75f),
                        style = MaterialTheme.typography.labelSmall)
                } else {
                    Text("העיתון שלך. בלי אינטרנט.", color = Color.White, style = MaterialTheme.typography.headlineMedium)
                    Spacer(Modifier.height(6.dp))
                    Text("כל החדשות. כל הסיפורים. בשיחת טלפון אחת.", color = Color.White.copy(alpha = 0.85f), style = MaterialTheme.typography.bodyMedium)
                }
            }
            Spacer(Modifier.height(14.dp))
            PrimaryButton(if (latest != null && !latest.complete) "המשך קבלת המהדורה" else "קבל מהדורה יומית") {
                LineSession.start(ctx, LineSession.Request.DAILY); nav.go(Route.Receive)
            }
            Spacer(Modifier.height(10.dp))
            // Preparing news on request is the admin phone's; friends get the ready edition, the magazine and the weather.
            if (il.mivzak.yashir.admin.AdminState.isAdmin(ctx)) Row {
                SecondaryButton(if (job != null && job.status != "ready") "מעקב אחר ההכנה" else "הכן לי חדשות", Modifier.weight(1f)) { nav.go(Route.Prepare) }
                Spacer(Modifier.width(10.dp))
                SecondaryButton("קבל מגזין", Modifier.weight(1f)) { LineSession.start(ctx, LineSession.Request.MAGAZINE); nav.go(Route.Receive) }
            } else SecondaryButton("קבל מגזין") { LineSession.start(ctx, LineSession.Request.MAGAZINE); nav.go(Route.Receive) }
            Spacer(Modifier.height(10.dp))
            SecondaryButton("מזג אוויר") { nav.go(Route.Weather) }
        }
        if (cont != null) item {
            SectionTitle("המשך קריאה")
            Card(onClick = { nav.go(Route.Reader(cont.id, listOf(cont.id))) }) {
                Text(cont.title, color = p.text, style = MaterialTheme.typography.titleMedium, maxLines = 2)
                Spacer(Modifier.height(8.dp))
                LinearProgressIndicator({ cont.readPos }, Modifier.fillMaxWidth(), color = p.action, trackColor = p.divider)
            }
        }
        if (news.size > 1) {
            item { SectionTitle("חדשות אחרונות") }
            items(news.drop(1).take(6).size) { i -> val it = news.drop(1)[i]; NewsRow(it) { nav.go(Route.Reader(it.id, news.map { n -> n.id })) } }
            item { TextButton({ nav.go(Route.News) }) { Text("לכל החדשות", color = p.action) } }
        }
        if (mag.isNotEmpty()) item {
            SectionTitle("מחוץ לכותרות", p.magazine)
            val feat = mag.first()
            Card(bg = p.magazineBg, onClick = { nav.go(Route.Magazine) }) {
                Text(feat.sectionTitle.ifEmpty { "המגזין היומי" }, color = p.magazine, style = MaterialTheme.typography.labelMedium)
                Spacer(Modifier.height(6.dp))
                Text(feat.title, color = p.text, style = MaterialTheme.typography.titleLarge.copy(fontFamily = Serif))
                if (feat.subtitle.isNotEmpty()) Text(feat.subtitle, color = p.sub, style = MaterialTheme.typography.bodyMedium.copy(fontFamily = Serif), maxLines = 2)
            }
        }
        item { Spacer(Modifier.height(24.dp)) }
    }
}
