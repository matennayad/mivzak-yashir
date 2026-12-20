package il.mivzak.yashir.ui

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import il.mivzak.yashir.admin.AdminState
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.line.LineSession
import il.mivzak.yashir.line.LineSession.Phase
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

private fun ago(at: Long): String = if (at == 0L) "" else "עודכן " + SimpleDateFormat("dd/MM HH:mm", Locale.US).format(Date(at))

/** Line status while an admin call runs, and its result when it ends. */
@Composable
private fun AdminLineStatus() {
    val p = LocalPalette.current
    val line by LineSession.status.collectAsState()
    if (line.request != LineSession.Request.ADMIN || line.phase == Phase.IDLE) return
    Card(Modifier.padding(vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            if (line.active) { CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp); Spacer(Modifier.width(10.dp)) }
            Text(line.message, Modifier.weight(1f), color = when (line.phase) { Phase.FAILED -> p.error; Phase.DONE -> p.success; else -> p.text },
                style = MaterialTheme.typography.bodyLarge)
        }
        EntryPanel()
        if (line.active) { Spacer(Modifier.height(8.dp)); SecondaryButton("ביטול") { LineSession.cancel() } }
    }
}

/** Admin screen: the web admin's main actions, over the phone line. Shown only on the admin phone. */
@Composable
fun AdminScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val av by AdminState.version.collectAsState()
    val line by LineSession.status.collectAsState()
    val st = remember(av) { AdminState.result(ctx, "status") }
    val stAt = remember(av) { AdminState.resultAt(ctx, "status") }
    val devices = remember(av) { AdminState.result(ctx, "devices") }
    val busy = line.active
    fun run(cmd: String) = LineSession.startAdmin(ctx, cmd)

    Column(Modifier.fillMaxSize()) {
        TopBar("ניהול", onBack = { nav.back() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 18.dp)) {
            Text("כל פעולה כאן היא שיחה קצרה לקו, כמו קבלת מהדורה.", color = p.sub, style = MaterialTheme.typography.bodyMedium)
            AdminLineStatus()

            SectionTitle("מצב השרת", p.action)
            if (st == null) Text("עוד לא נבדק. לחצו על \"בדיקת מצב\".", color = p.sub, style = MaterialTheme.typography.bodyMedium)
            else StatusCard(st, stAt)
            Spacer(Modifier.height(8.dp))
            PrimaryButton("בדיקת מצב", enabled = !busy) { run("01") }

            SectionTitle("הפעלה ידנית", p.action)
            SecondaryButton("הכן מהדורה יומית עכשיו", enabled = !busy) { run("02") }
            Spacer(Modifier.height(8.dp))
            SecondaryButton("הכן חדשות לפי דרישה", enabled = !busy) { run("03") }
            Spacer(Modifier.height(8.dp))
            SecondaryButton("אסוף מהמקורות עכשיו", enabled = !busy) { run("04") }
            Spacer(Modifier.height(8.dp))
            SecondaryButton("הרץ שוב הכנה שנכשלה", enabled = !busy) { run("05") }

            SectionTitle("מכשירים", p.action)
            if (devices == null) Text("הרשימה עוד לא נטענה.", color = p.sub, style = MaterialTheme.typography.bodyMedium)
            else DevicesList(devices, busy) { n, enable -> run((if (enable) "13" else "12") + "%02d".format(n)) }
            Spacer(Modifier.height(8.dp))
            SecondaryButton("טעינת רשימת המכשירים", enabled = !busy) { run("10") }

            SectionTitle("חברים", p.action)
            Text("החבר מקבל את האפליקציה וקוד מכשיר משלו. אצלו אין מסך ניהול.", color = p.sub, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(8.dp))
            PrimaryButton("הוספת חבר ושיתוף האפליקציה") { nav.go(Route.Share) }
            Spacer(Modifier.height(30.dp))
        }
    }
}

@Composable
private fun StatusCard(st: JSONObject, at: Long) {
    val p = LocalPalette.current
    Card {
        val last = st.optJSONObject("last_daily")
        InfoRow("מהדורה יומית אחרונה", if (last != null) "#${last.optLong("no")} · ${last.optString("date")}" else "אין")
        InfoRow("מהדורה יומית הבאה", st.optString("next_daily"))
        InfoRow("עלות AI היום", "$${st.optDouble("ai_today")} מתוך $${st.optDouble("ai_day_budget")}")
        InfoRow("עלות AI החודש", "$${st.optDouble("ai_month")} מתוך $${st.optDouble("ai_month_budget")}")
        val bad = st.optJSONArray("sources_bad")
        InfoRow("מקורות תקינים", "${st.optInt("sources_ok")}" + if (bad != null && bad.length() > 0) " · בתקלה: ${(0 until bad.length()).joinToString(", ") { bad.getString(it) }}" else "")
        val jobs = st.optJSONArray("jobs")
        if (jobs != null && jobs.length() > 0) {
            Spacer(Modifier.height(10.dp))
            Text("הכנות אחרונות", color = p.text, style = MaterialTheme.typography.titleMedium)
            for (i in 0 until jobs.length()) {
                val j = jobs.getJSONObject(i)
                val failed = j.optString("status") == "נכשלה"
                Text("${j.optString("at")} · ${j.optString("kind")} · ${j.optString("status")}" +
                        j.optString("error").let { if (it.isNotEmpty()) " · $it" else "" },
                    color = if (failed) p.error else p.sub, style = MaterialTheme.typography.bodyMedium)
            }
        }
        val errs = st.optJSONArray("errors")
        if (errs != null && errs.length() > 0) {
            Spacer(Modifier.height(10.dp))
            Text("שגיאות אחרונות", color = p.text, style = MaterialTheme.typography.titleMedium)
            for (i in 0 until errs.length()) {
                val e = errs.getJSONObject(i)
                Text("${e.optString("at")} · ${e.optString("msg")}", color = p.sub, style = MaterialTheme.typography.bodySmall)
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(ago(at), color = p.sub, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
private fun InfoRow(k: String, v: String) {
    val p = LocalPalette.current
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp)) {
        Text(k, Modifier.weight(1f), color = p.sub, style = MaterialTheme.typography.bodyMedium)
        Text(v, color = p.text, style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.Medium)
    }
}

@Composable
private fun DevicesList(o: JSONObject, busy: Boolean, toggle: (Int, Boolean) -> Unit) {
    val p = LocalPalette.current
    val arr = o.optJSONArray("devices") ?: return
    Card {
        for (i in 0 until arr.length()) {
            val d = arr.getJSONObject(i)
            Row(Modifier.fillMaxWidth().padding(vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
                Column(Modifier.weight(1f)) {
                    Text(d.optString("id") + if (d.optBoolean("admin")) " · מנהל" else "", color = p.text, style = MaterialTheme.typography.titleMedium)
                    Text((if (d.optBoolean("on")) "פעיל" else "מושבת") + d.optString("seen").let { if (it.isNotEmpty()) " · נראה $it" else "" },
                        color = p.sub, style = MaterialTheme.typography.bodySmall)
                }
                if (!d.optBoolean("admin")) TextButton({ toggle(d.optInt("n"), !d.optBoolean("on")) }, enabled = !busy) {
                    Text(if (d.optBoolean("on")) "השבתה" else "הפעלה", color = p.action)
                }
            }
        }
    }
}

/** Share with a friend: add the friend's phone over the line (name, phone, code), then send the APK and the details. */
@Composable
fun ShareScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val av by AdminState.version.collectAsState()
    val line by LineSession.status.collectAsState()
    val friend = remember(av) { AdminState.result(ctx, "friend")?.takeIf { it.optBoolean("ok") && it.optString("code").isNotEmpty() } }
    val number = remember { Prefs(ctx).number }
    val details = friend?.let { shareText(number, it.optString("code")) }
    var name by remember { mutableStateOf("") }
    var phone by remember { mutableStateOf("") }
    var code by remember { mutableStateOf((1..8).map { (0..9).random() }.joinToString("")) }
    val phoneOk = phone.isEmpty() || phone.length in 9..10
    val codeOk = code.length in 6..12

    Column(Modifier.fillMaxSize()) {
        TopBar("הוספת חבר ושיתוף", onBack = { nav.back() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 18.dp)) {
            Step(1, "פרטי החבר", "הטלפון יתקשר לקו וירשום את החבר בשרת. אם תכתבו פלאפון, הקוד יעבוד רק ממנו.")
            OutlinedTextField(name, { name = it.take(20) }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("שם") })
            Spacer(Modifier.height(6.dp))
            OutlinedTextField(phone, { phone = it.filter(Char::isDigit).take(10) }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text("פלאפון (לא חובה)") }, isError = !phoneOk,
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Phone))
            Spacer(Modifier.height(6.dp))
            OutlinedTextField(code, { code = it.filter(Char::isDigit).take(12) }, Modifier.fillMaxWidth(), singleLine = true,
                label = { Text("קוד (6 עד 12 ספרות)") }, isError = !codeOk,
                keyboardOptions = androidx.compose.foundation.text.KeyboardOptions(keyboardType = androidx.compose.ui.text.input.KeyboardType.Number))
            Spacer(Modifier.height(10.dp))
            PrimaryButton("הוספה בחיוג", enabled = !line.active && phoneOk && codeOk) { LineSession.startAddDevice(ctx, name, phone, code) }
            AdminLineStatus()
            if (friend != null) {
                Card {
                    Text("נרשם: ${friend.optString("id")}" + friend.optString("phone").let { if (it.isNotEmpty()) ", פלאפון $it" else "" },
                        color = p.sub, style = MaterialTheme.typography.bodyMedium)
                    Text("קוד: " + friend.optString("code"), color = p.text, style = MaterialTheme.typography.titleLarge)
                }
            }

            Spacer(Modifier.height(18.dp))
            Step(2, "שליחה", "האפליקציה והפרטים, מספר הקו והקוד, נשלחים יחד בכל דרך שיש בטלפון, למשל בלוטות׳.")
            PrimaryButton("שליחת האפליקציה והפרטים", enabled = details != null) { shareApk(ctx, details ?: "") }
            Spacer(Modifier.height(8.dp))
            SecondaryButton("העתקת הפרטים בלבד", enabled = details != null) {
                (ctx.getSystemService(Context.CLIPBOARD_SERVICE) as ClipboardManager).setPrimaryClip(ClipData.newPlainText("מבזק ישיר", details))
                Toast.makeText(ctx, "הפרטים הועתקו", Toast.LENGTH_SHORT).show()
            }
            Spacer(Modifier.height(18.dp))
            Text("אצל החבר: מתקינים את האפליקציה, ובהגדרה הראשונית כותבים את מספר הקו ואת הקוד. אצלו אין מסך ניהול ואין בקשות הכנה, רק המהדורה המוכנה, המגזין ומזג האוויר.",
                color = p.sub, style = MaterialTheme.typography.bodyMedium)
            Spacer(Modifier.height(30.dp))
        }
    }
}

@Composable
private fun Step(n: Int, title: String, text: String) {
    val p = LocalPalette.current
    Text("$n. $title", Modifier.padding(top = 12.dp), color = p.text, style = MaterialTheme.typography.titleLarge)
    Text(text, Modifier.padding(vertical = 6.dp), color = p.sub, style = MaterialTheme.typography.bodyMedium)
}

private fun shareText(number: String, code: String) =
    "מבזק ישיר, העיתון בלי אינטרנט.\nמספר הקו: $number\nקוד המכשיר: $code\nמתקינים את הקובץ המצורף, ובהגדרה הראשונית כותבים את מספר הקו ואת הקוד."

/** Copies the installed APK to the cache and opens the share sheet with it and the details. */
private fun shareApk(ctx: Context, text: String) {
    try {
        val dir = File(ctx.cacheDir, "share").apply { mkdirs() }
        val apk = File(dir, "mivzak-yashir.apk")
        File(ctx.applicationInfo.sourceDir).copyTo(apk, overwrite = true)
        val uri = FileProvider.getUriForFile(ctx, ctx.packageName + ".share", apk)
        val send = Intent(Intent.ACTION_SEND).apply {
            type = "application/vnd.android.package-archive"
            putExtra(Intent.EXTRA_STREAM, uri)
            putExtra(Intent.EXTRA_TEXT, text)
            clipData = ClipData.newRawUri("", uri)
            addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        }
        ctx.startActivity(Intent.createChooser(send, "שליחת מבזק ישיר").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    } catch (e: Exception) {
        Toast.makeText(ctx, "השליחה לא נפתחה: ${e.message}", Toast.LENGTH_LONG).show()
    }
}
