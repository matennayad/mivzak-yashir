package il.mivzak.yashir.ui

import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.line.LineSession
import il.mivzak.yashir.line.LineSession.Phase
import il.mivzak.yashir.line.LineSession.Request
import kotlinx.coroutines.delay

/** On-demand news: call → request → hang up → wait (local countdown) → call again → download. */
@Composable
fun PrepareScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val ver by Store.version.collectAsState()
    val line by LineSession.status.collectAsState()
    val job = remember(ver, line.job) { Store.get(ctx).activeJob() }
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(1000); now = System.currentTimeMillis() } }
    Column(Modifier.fillMaxSize()) {
        TopBar("הכן לי חדשות", onBack = { nav.back() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Logo(64.dp)
            Spacer(Modifier.height(16.dp))
            when {
                job == null -> {
                    Text("עדכון חדשות קצר, לפי הנעשה עכשיו", color = p.text, style = MaterialTheme.typography.headlineMedium, textAlign = TextAlign.Center)
                    Spacer(Modifier.height(10.dp))
                    Text("הטלפון יתקשר לקו וישלח בקשה. השרת יאסוף ויערוך את החדשות האחרונות, וזה לוקח בדרך כלל כמה דקות. בינתיים אפשר לנתק ולהשתמש בטלפון כרגיל.",
                        color = p.sub, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
                }
                job.status == "ready" -> {
                    Text("המהדורה מוכנה בשרת", color = p.success, style = MaterialTheme.typography.headlineMedium)
                    Spacer(Modifier.height(8.dp))
                    Text("בקשה מספר ${job.num}. אפשר להוריד אותה עכשיו.", color = p.sub, style = MaterialTheme.typography.bodyLarge)
                }
                else -> {
                    val left = ((job.etaAt - now) / 1000).coerceAtLeast(0)
                    Text("בקשה ${job.num} בהכנה", color = p.text, style = MaterialTheme.typography.headlineMedium)
                    Spacer(Modifier.height(16.dp))
                    if (left > 0) {
                        Text("%d:%02d".format(left / 60, left % 60), color = p.action, style = MaterialTheme.typography.headlineLarge)
                        Text("זמן משוער שנותר (לפי הערכת השרת)", color = p.sub, style = MaterialTheme.typography.labelMedium)
                    } else Text("עבר זמן ההכנה המשוער. ניתן לבדוק אם המהדורה מוכנה.", color = p.text, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
                    Spacer(Modifier.height(10.dp))
                    Text("המצב האמיתי ידוע רק בשרת: בדיקה דורשת שיחה קצרה.", color = p.sub, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
                }
            }
            if (line.phase in setOf(Phase.DONE, Phase.FAILED) && line.request in setOf(Request.CREATE_JOB, Request.JOB_STATUS)) {
                Spacer(Modifier.height(14.dp))
                Text(line.message, color = if (line.phase == Phase.FAILED) p.error else p.text, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
            }
        }
        Column(Modifier.padding(20.dp)) {
            when {
                line.active -> { LinearProgressIndicator(Modifier.fillMaxWidth(), color = p.action); Spacer(Modifier.height(8.dp)); Text(line.message, color = p.sub) }
                job == null || job.status == "failed" -> PrimaryButton("שלח בקשה לשרת") { LineSession.start(ctx, Request.CREATE_JOB) }
                job.status == "ready" -> PrimaryButton("הורד את המהדורה") { LineSession.start(ctx, Request.JOB_DOWNLOAD, job.num); nav.go(Route.Receive) }
                else -> {
                    PrimaryButton("בדוק אם מוכן והורד") { LineSession.start(ctx, Request.JOB_DOWNLOAD, job.num); nav.go(Route.Receive) }
                    Spacer(Modifier.height(10.dp))
                    SecondaryButton("רק בדוק מצב") { LineSession.start(ctx, Request.JOB_STATUS, job.num) }
                }
            }
        }
    }
}

/** Receive screen with real numbers from the decoder, and a finish state that never claims success unless verified. */
@Composable
fun ReceiveScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val s by LineSession.status.collectAsState()
    var now by remember { mutableLongStateOf(System.currentTimeMillis()) }
    LaunchedEffect(Unit) { while (true) { delay(500); now = System.currentTimeMillis() } }
    val elapsed = ((now - (if (s.receiveStartedAt > 0) s.receiveStartedAt else now)) / 1000).coerceAtLeast(1)
    val speed = if (s.bytes > 0) s.bytes / elapsed else 0
    val eta = if (s.segmentsDone > 0 && s.segmentsTotal > s.segmentsDone) elapsed * (s.segmentsTotal - s.segmentsDone) / s.segmentsDone else -1
    Column(Modifier.fillMaxSize()) {
        TopBar("קבלת מהדורה", onBack = if (s.active) null else ({ LineSession.reset(); nav.back() }))
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(20.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            val title = when (s.phase) {
                Phase.IDLE -> "מוכן לקבלה"
                Phase.PREPARING -> "מכין את החיוג"
                Phase.DIALING, Phase.CONNECTING -> "מחייג לקו"
                Phase.REQUESTING -> "מתחבר לשרת"
                Phase.RECEIVING -> "מקבל את המהדורה"
                Phase.DONE -> if (s.verified) "המהדורה התקבלה" else "הסתיים"
                Phase.FAILED -> "הקבלה לא הושלמה"
                Phase.CANCELLED -> "הקבלה בוטלה"
            }
            Spacer(Modifier.height(8.dp))
            Text(title, color = when (s.phase) { Phase.FAILED -> p.error; Phase.DONE -> if (s.verified) p.success else p.text; else -> p.text },
                style = MaterialTheme.typography.headlineMedium)
            Spacer(Modifier.height(8.dp))
            Text(s.message, color = p.sub, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
            Spacer(Modifier.height(8.dp))
            EntryPanel()
            Spacer(Modifier.height(8.dp))
            if (s.segmentsTotal > 0) {
                LinearProgressIndicator({ (s.segmentsDone.toFloat() / s.segmentsTotal).coerceIn(0f, 1f) }, Modifier.fillMaxWidth().height(8.dp), color = p.action, trackColor = p.divider)
                Spacer(Modifier.height(16.dp))
            } else if (s.active) { LinearProgressIndicator(Modifier.fillMaxWidth(), color = p.action, trackColor = p.divider); Spacer(Modifier.height(16.dp)) }
            Card {
                Stat("מקטעים", if (s.segmentsTotal > 0) "${s.segmentsDone} מתוך ${s.segmentsTotal}" else "${s.segmentsDone}")
                Stat("המקטע הנוכחי", if (s.blocksTotal > 0) "${s.blocksHave} מתוך ${s.blocksTotal} חלקים" else "—")
                Stat("נתונים שהתקבלו", "%.1f ק״ב".format(s.bytes / 1024f))
                Stat("מהירות", if (speed > 0) "$speed בתים לשנייה" else "—")
                Stat("זמן משוער לסיום", if (eta >= 0 && s.active) "%d:%02d".format(eta / 60, eta % 60) else "—")
                Stat("חלקים שנפגמו ונשלחו שוב", "${s.corrected}")
                Stat("מצב קבלה", if (s.silent) "שקט (ישירות מהשיחה)" else "דרך הרמקול")
            }
            if (!s.silent && s.active && s.entry == 0) {
                Spacer(Modifier.height(12.dp))
                Text("הצלילים נשמעים ברמקול כי לאפליקציה אין הרשאת מערכת לשמוע את השיחה. כדאי להניח את הטלפון בשקט עד הסיום.",
                    color = p.sub, style = MaterialTheme.typography.bodyMedium, textAlign = TextAlign.Center)
            }
        }
        Column(Modifier.padding(20.dp)) {
            when {
                s.active -> SecondaryButton("ביטול") { LineSession.cancel() }
                s.phase == Phase.DONE && s.verified -> PrimaryButton("לקריאה") { LineSession.reset(); nav.go(Route.Home) }
                s.action == "settings" -> PrimaryButton("להגדרות") { LineSession.reset(); nav.go(Route.Settings) }
                s.action == "setup" -> PrimaryButton("למסך ההגדרה") { LineSession.reset(); nav.go(Route.Setup) }
                s.phase == Phase.FAILED || s.phase == Phase.CANCELLED -> {
                    PrimaryButton(if (s.segmentsDone > 0) "המשך קבלה" else "נסה שוב") { LineSession.start(ctx, s.request ?: Request.DAILY) }
                    Spacer(Modifier.height(10.dp))
                    SecondaryButton("שליחת השיחה לבדיקה") { il.mivzak.yashir.line.CallDiag.share(ctx) }
                    Spacer(Modifier.height(8.dp))
                    SecondaryButton("חזרה לבית") { LineSession.reset(); nav.go(Route.Home) }
                }
                else -> PrimaryButton("חזרה לבית") { LineSession.reset(); nav.go(Route.Home) }
            }
        }
    }
}

/** Entering the line by hand (ads at the line or at the extension), as in Maane Yashir. Shown while status.entry > 0. */
@Composable
fun EntryPanel() {
    val p = LocalPalette.current
    val s by LineSession.status.collectAsState()
    if (!s.active || s.entry == 0) return
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
        Text(if (s.entry == 1) "יש פרסומת בכניסה לקו?" else "יש פרסומת בשלוחה?", color = p.text,
            style = MaterialTheme.typography.titleMedium, modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center)
        Spacer(Modifier.height(4.dp))
        Text(if (s.adWaiting) "כשהפרסומת תיגמר לחצו \"המשך\"" else if (s.entry == 2) "כשתשמעו \"מבזק ישיר\", אין יותר פרסומות. לחצו \"המשך\"" else "אם אין פרסומת, או שהיא נגמרה, לחצו \"המשך\"",
            color = if (s.entryFailed) p.error else p.sub, style = MaterialTheme.typography.bodyMedium,
            modifier = Modifier.fillMaxWidth(), textAlign = TextAlign.Center)
        Spacer(Modifier.height(10.dp))
        PrimaryButton(if (s.entry == 1) "המשך – כניסה לשלוחה" else "המשך – התחברות") { LineSession.entryContinue() }
        Spacer(Modifier.height(8.dp))
        Row(Modifier.fillMaxWidth()) {
            SecondaryButton("יש פרסומת", Modifier.weight(1f), enabled = !s.adWaiting) { LineSession.entryAd() }
            Spacer(Modifier.width(8.dp))
            SecondaryButton("הקש 1", Modifier.weight(1f)) { LineSession.entryPressOne() }
        }
    }
}

@Composable
private fun Stat(label: String, value: String) {
    val p = LocalPalette.current
    Row(Modifier.fillMaxWidth().padding(vertical = 5.dp)) {
        Text(label, Modifier.weight(1f), color = p.sub, style = MaterialTheme.typography.bodyMedium)
        Text(value, color = p.text, style = MaterialTheme.typography.bodyMedium)
    }
}
