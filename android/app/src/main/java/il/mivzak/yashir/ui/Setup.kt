package il.mivzak.yashir.ui

import android.Manifest
import android.app.role.RoleManager
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.line.Module
import il.mivzak.yashir.line.Root
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val PAGES = listOf(
    "החדשות מגיעות אליך" to "קבל עיתון יומי מסודר, ברור ומותאם לתחומי העניין שלך — גם בלי אינטרנט.",
    "מעבר לכותרות" to "סיפורים יוצאי דופן, טכנולוגיה, תעופה, עובדות מפתיעות ופינות קלילות — במגזין יומי נפרד.",
    "שיחת טלפון אחת" to "מבזק ישיר משתמש בשיחה רגילה כדי לקבל את המהדורה ולשמור אותה במכשיר.",
)

@Composable
fun Onboarding(done: () -> Unit) {
    val p = LocalPalette.current
    var page by remember { mutableIntStateOf(0) }
    Column(Modifier.fillMaxSize().systemBarsPadding().padding(24.dp)) {
        Row(Modifier.fillMaxWidth()) {
            Spacer(Modifier.weight(1f))
            TextButton(done) { Text("דילוג", color = p.sub) }
        }
        Column(Modifier.weight(1f).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.Center) {
            Logo(96.dp)
            Spacer(Modifier.height(32.dp))
            Text(PAGES[page].first, color = p.text, style = MaterialTheme.typography.headlineLarge, textAlign = TextAlign.Center)
            Spacer(Modifier.height(12.dp))
            Text(PAGES[page].second, color = p.sub, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
        }
        Row(Modifier.fillMaxWidth().padding(bottom = 16.dp), horizontalArrangement = Arrangement.Center) {
            PAGES.indices.forEach { i ->
                Surface(Modifier.padding(4.dp).size(if (i == page) 22.dp else 8.dp, 8.dp), shape = MaterialTheme.shapes.small,
                    color = if (i == page) p.action else p.divider) {}
            }
        }
        PrimaryButton(if (page < PAGES.lastIndex) "הבא" else "מתחילים") { if (page < PAGES.lastIndex) page++ else done() }
    }
}

private fun granted(ctx: Context, perm: String) = ctx.checkSelfPermission(perm) == PackageManager.PERMISSION_GRANTED

/** Setup: line number, device key, permissions, phone-app role, and (optionally) silent receive with root. */
@Composable
fun SetupScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val prefs = remember { Prefs(ctx) }
    val scope = rememberCoroutineScope()
    var refresh by remember { mutableIntStateOf(0) }
    var number by remember { mutableStateOf(prefs.number) }
    var key by remember { mutableStateOf(prefs.deviceKey) }
    var rootMsg by remember { mutableStateOf("") }
    var hasRoot by remember { mutableStateOf<Boolean?>(null) }
    val perms = buildList {
        add(Manifest.permission.CALL_PHONE); add(Manifest.permission.RECORD_AUDIO)
        if (Build.VERSION.SDK_INT >= 33) add(Manifest.permission.POST_NOTIFICATIONS)
    }
    val permLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestMultiplePermissions()) { refresh++ }
    val roleLauncher = rememberLauncherForActivityResult(ActivityResultContracts.StartActivityForResult()) { refresh++ }
    LaunchedEffect(Unit) { hasRoot = withContext(Dispatchers.IO) { Root.check() } }
    val permsOk = remember(refresh) { perms.all { granted(ctx, it) } }
    val dialerOk = remember(refresh) { Root.isOurDialer(ctx) }
    val hear = remember(refresh) { Module.canHear(ctx) }

    Column(Modifier.fillMaxSize()) {
        TopBar("הגדרה ראשונית", onBack = if (nav.stack.size > 1) ({ nav.back() }) else null)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 20.dp)) {
            Step(1, "מספר הקו", "המספר שאליו מבזק ישיר מתקשר. אם צריך להקיש שלוחה אחרי המענה, כתבו אותה אחרי פסיק, למשל 0771234567,7.", number.isNotBlank()) {
                OutlinedTextField(number, { number = it }, Modifier.fillMaxWidth(), singleLine = true, label = { Text("מספר הקו") },
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone))
            }
            Step(2, "קוד המכשיר", "6 עד 12 ספרות, כפי שהוגדר בממשק הניהול של השרת. הקוד מזהה את המכשיר מול השרת.", key.length >= 6) {
                OutlinedTextField(key, { key = it.filter(Char::isDigit).take(12) }, Modifier.fillMaxWidth(), singleLine = true,
                    label = { Text("קוד מכשיר") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.NumberPassword))
            }
            Step(3, "הרשאות", "חיוג לקו, האזנה לצלילי הנתונים בשיחה, והתראה כשעבר זמן ההכנה.", permsOk) {
                if (!permsOk) SecondaryButton("אישור הרשאות") { permLauncher.launch(perms.toTypedArray()) }
            }
            Step(4, "אפליקציית טלפון זמנית", if (hasRoot == true) "עם רוט, מבזק ישיר הופך לאפליקציית הטלפון רק בזמן השיחה לקו, ומחזיר את הקודמת מיד בסיומה."
                else "כדי לשלוח פקודות לקו בזמן השיחה, מבזק ישיר צריך להיות אפליקציית הטלפון. אפשר להחזיר את הקודמת בהגדרות המכשיר.",
                dialerOk || hasRoot == true) {
                if (!dialerOk && hasRoot != true && Build.VERSION.SDK_INT >= 29) SecondaryButton("הגדרה כאפליקציית טלפון") {
                    val rm = ctx.getSystemService(RoleManager::class.java)
                    roleLauncher.launch(rm.createRequestRoleIntent(RoleManager.ROLE_DIALER))
                }
            }
            Step(5, "קבלה שקטה (לא חובה)", when {
                hear -> "פעיל: הנתונים מתקבלים ישירות מהשיחה, בלי רעש."
                hasRoot == true -> "אפשר לתת לאפליקציה הרשאת מערכת כדי לקבל את הנתונים בשקט. אחרי ההתקנה צריך להפעיל מחדש את הטלפון."
                else -> "בלי רוט, הנתונים נקלטים דרך המיקרופון כשהרמקול פועל, ולכן הצלילים יישמעו בזמן הקבלה. כדאי להניח את הטלפון במקום שקט."
            }, hear) {
                if (!hear && hasRoot == true) SecondaryButton("התקנת הרשאת מערכת") {
                    scope.launch { rootMsg = withContext(Dispatchers.IO) { Module.installModule(ctx) } }
                }
                if (rootMsg.isNotEmpty()) Text(rootMsg, color = p.sub, style = MaterialTheme.typography.bodyMedium)
            }
            Spacer(Modifier.height(24.dp))
        }
        Column(Modifier.padding(20.dp)) {
            PrimaryButton("שמירה והמשך", enabled = number.isNotBlank() && key.length >= 6) {
                prefs.number = number; prefs.deviceKey = key; prefs.setupDone = true
                nav.stack.clear(); nav.stack.add(Route.Home)
            }
        }
    }
}

@Composable
private fun Step(n: Int, title: String, text: String, ok: Boolean, content: @Composable ColumnScope.() -> Unit) {
    val p = LocalPalette.current
    Card(Modifier.padding(vertical = 6.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Surface(Modifier.size(28.dp), shape = MaterialTheme.shapes.extraLarge, color = if (ok) p.success else p.action.copy(alpha = 0.15f)) {
                Box(contentAlignment = Alignment.Center) { Text(if (ok) "✓" else "$n", color = if (ok) androidx.compose.ui.graphics.Color.White else p.action) }
            }
            Spacer(Modifier.width(10.dp))
            Text(title, color = p.text, style = MaterialTheme.typography.titleMedium)
        }
        Spacer(Modifier.height(6.dp))
        Text(text, color = p.sub, style = MaterialTheme.typography.bodyMedium)
        Spacer(Modifier.height(8.dp))
        content()
    }
}
