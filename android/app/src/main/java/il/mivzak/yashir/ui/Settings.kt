package il.mivzak.yashir.ui

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import il.mivzak.yashir.admin.AdminState
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.line.Module

@Composable
fun SettingsScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val pv by Prefs.changed.collectAsState()
    val prefs = remember(pv) { Prefs(ctx) }
    val store = remember { Store.get(ctx) }
    val ver by Store.version.collectAsState()
    val storage = remember(ver) { store.storageBytes() }
    val editions = remember(ver) { store.editions().size }
    val av by AdminState.version.collectAsState()
    val isAdmin = remember(av) { AdminState.isAdmin(ctx) }
    Column(Modifier.fillMaxSize()) {
        TopBar("הגדרות", onBack = { nav.back() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 18.dp)) {
            if (isAdmin) {
                Group("ניהול")
                Row(Modifier.fillMaxWidth().clickable { nav.go(Route.Admin) }.padding(vertical = 12.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text("מסך ניהול", color = p.text, style = MaterialTheme.typography.titleMedium)
                        Text("מצב השרת, הכנה ידנית, מכשירים ושיתוף לחבר", color = p.sub, style = MaterialTheme.typography.bodyMedium)
                    }
                    Text("פתיחה", color = p.action)
                }
            }

            Group("תצוגה")
            Choice("ערכת צבעים", listOf("לפי המכשיר", "בהירה", "כהה"), prefs.theme) { prefs.theme = it }
            Choice("גודל טקסט", listOf("קטן", "רגיל", "גדול", "גדול מאוד"), listOf(0.9f, 1f, 1.15f, 1.3f).indexOfFirst { it >= prefs.fontScale - 0.01f }.coerceAtLeast(0)) {
                prefs.fontScale = listOf(0.9f, 1f, 1.15f, 1.3f)[it]
            }
            Toggle("מצב נייר בקריאה", "רקע חם ונעים לקריאה ארוכה", prefs.paperMode) { prefs.paperMode = it }

            Group("תוכן")
            Toggle("סימון אוטומטי כנקרא", "כתבה שנקראה עד הסוף מסומנת כנקראה", prefs.autoMarkRead) { prefs.autoMarkRead = it }

            Group("תקשורת")
            Row(Modifier.fillMaxWidth().clickable { nav.go(Route.Setup) }.padding(vertical = 12.dp)) {
                Column(Modifier.weight(1f)) {
                    Text("מספר הקו וקוד המכשיר", color = p.text, style = MaterialTheme.typography.titleMedium)
                    Text(prefs.number.ifEmpty { "לא הוגדר" }, color = p.sub, style = MaterialTheme.typography.bodyMedium)
                }
                Text("שינוי", color = p.action)
            }
            if (il.mivzak.yashir.line.CallDiag.has(ctx)) {
                Row(Modifier.fillMaxWidth().clickable { il.mivzak.yashir.line.CallDiag.share(ctx) }.padding(vertical = 12.dp)) {
                    Column(Modifier.weight(1f)) {
                        Text("שליחת השיחה האחרונה לבדיקה", color = p.text, style = MaterialTheme.typography.titleMedium)
                        Text("הצלילים כפי שהטלפון שמע אותם (" + il.mivzak.yashir.line.CallDiag.when_(ctx) + "). נשמרת רק השיחה האחרונה.", color = p.sub, style = MaterialTheme.typography.bodyMedium)
                    }
                    Text("שליחה", color = p.action)
                }
            }
            Toggle("קבלה שקטה", if (Module.canHear(ctx)) "זמין במכשיר הזה" else "דורש רוט והרשאת מערכת (במסך ההגדרה)", prefs.silent) { prefs.silent = it }

            Group("התראות")
            Toggle("התראה כשעבר זמן ההכנה", "תזכורת מקומית לבדוק אם החדשות שביקשת מוכנות", prefs.notifyReady) { prefs.notifyReady = it }

            Group("אחסון")
            Text("$editions מהדורות שמורות · %.1f ק״ב".format(storage / 1024f), color = p.sub, style = MaterialTheme.typography.bodyMedium)
            Choice("שמירת מהדורות", listOf("7 ימים", "30 יום", "90 יום"), listOf(7, 30, 90).indexOf(prefs.keepDays).coerceAtLeast(1)) {
                prefs.keepDays = listOf(7, 30, 90)[it]; store.cleanup(prefs.keepDays)
            }
            Text("מועדפים לא נמחקים לעולם.", color = p.sub, style = MaterialTheme.typography.labelMedium)

            Group("אודות")
            Row(verticalAlignment = Alignment.CenterVertically) {
                Logo(44.dp); Spacer(Modifier.width(12.dp))
                Column {
                    Text("מבזק ישיר 1.3.3", color = p.text, style = MaterialTheme.typography.titleMedium)
                    Text("העיתון שלך. בלי אינטרנט.", color = p.sub, style = MaterialTheme.typography.bodyMedium)
                }
            }
            Spacer(Modifier.height(8.dp))
            Text("מבוסס על טכנולוגיית התקשורת של מענה ישיר. האפליקציה אינה משתמשת באינטרנט. הגופנים Heebo ו-Noto Serif Hebrew מופצים ברישיון OFL.",
                color = p.sub, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(30.dp))
        }
    }
}

@Composable private fun Group(t: String) = SectionTitle(t, LocalPalette.current.action)

@Composable
private fun Toggle(title: String, sub: String, value: Boolean, onChange: (Boolean) -> Unit) {
    val p = LocalPalette.current
    Row(Modifier.fillMaxWidth().clickable { onChange(!value) }.padding(vertical = 10.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) {
            Text(title, color = p.text, style = MaterialTheme.typography.titleMedium)
            Text(sub, color = p.sub, style = MaterialTheme.typography.bodyMedium)
        }
        Switch(value, onChange)
    }
}

@Composable
private fun Choice(title: String, options: List<String>, selected: Int, onSelect: (Int) -> Unit) {
    val p = LocalPalette.current
    Text(title, Modifier.padding(top = 8.dp), color = p.text, style = MaterialTheme.typography.titleMedium)
    Row(Modifier.padding(vertical = 6.dp)) {
        options.forEachIndexed { i, o -> FilterChip(i == selected, { onSelect(i) }, { Text(o) }, Modifier.padding(end = 6.dp)) }
    }
}
