package il.mivzak.yashir.ui

import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import il.mivzak.yashir.line.LineSession
import il.mivzak.yashir.line.LineSession.Phase
import il.mivzak.yashir.weather.WeatherState
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import kotlin.math.PI
import kotlin.math.cos
import kotlin.math.sin

/** What the sky looks like, from the WMO weather code the server sends. */
private enum class Sky { CLEAR, PARTLY, CLOUDY, FOG, DRIZZLE, RAIN, SNOW, STORM }

private fun skyOf(code: Int): Sky = when (code) {
    0 -> Sky.CLEAR
    1, 2 -> Sky.PARTLY
    3 -> Sky.CLOUDY
    45, 48 -> Sky.FOG
    51, 53, 55, 56, 57 -> Sky.DRIZZLE
    61, 63, 65, 66, 67, 80, 81, 82 -> Sky.RAIN
    71, 73, 75, 77, 85, 86 -> Sky.SNOW
    95, 96, 99 -> Sky.STORM
    else -> Sky.CLOUDY
}

private fun conditionHe(code: Int, day: Boolean): String = when (code) {
    0 -> if (day) "שמשי ובהיר" else "שמיים בהירים"
    1 -> if (day) "בהיר ברובו" else "בהיר ברובו"
    2 -> "מעונן חלקית"
    3 -> "מעונן"
    45, 48 -> "ערפל"
    51, 53, 55 -> "טפטוף"
    56, 57 -> "טפטוף קפוא"
    61 -> "גשם קל"
    63 -> "גשם"
    65 -> "גשם חזק"
    66, 67 -> "גשם קפוא"
    71, 73, 75, 77 -> "שלג"
    80 -> "ממטרים קלים"
    81 -> "ממטרים"
    82 -> "ממטרים עזים"
    85, 86 -> "ממטרי שלג"
    95 -> "סופת רעמים"
    96, 99 -> "סופת רעמים וברד"
    else -> "מזג אוויר משתנה"
}

private val DAYS_HE = listOf("ראשון", "שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת")

private fun dayName(iso: String, index: Int): String {
    if (index == 0) return "היום"
    if (index == 1) return "מחר"
    return try {
        val d = SimpleDateFormat("yyyy-MM-dd", Locale.US).parse(iso) ?: return iso
        val c = java.util.Calendar.getInstance().apply { time = d }
        "יום " + DAYS_HE[c.get(java.util.Calendar.DAY_OF_WEEK) - 1]
    } catch (e: Exception) { iso }
}

@Composable
fun WeatherScreen(nav: Nav) {
    val ctx = LocalContext.current
    val p = LocalPalette.current
    val wv by WeatherState.version.collectAsState()
    val line by LineSession.status.collectAsState()
    val w = remember(wv) { WeatherState.last(ctx) }
    val at = remember(wv) { WeatherState.lastAt(ctx) }
    var city by remember { mutableStateOf(WeatherState.city(ctx)) }
    val busy = line.active
    val ask = { if (city.isNotBlank()) LineSession.startWeather(ctx, city) }

    Column(Modifier.fillMaxSize()) {
        TopBar("מזג אוויר", onBack = { nav.back() })
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 18.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                OutlinedTextField(city, { city = it.take(30) }, Modifier.weight(1f), singleLine = true, label = { Text("עיר") },
                    keyboardOptions = KeyboardOptions(imeAction = ImeAction.Search), keyboardActions = KeyboardActions(onSearch = { ask() }))
            }
            Spacer(Modifier.height(10.dp))
            PrimaryButton(if (busy && line.request == LineSession.Request.WEATHER) "מקבל..." else "קבל מזג אוויר", enabled = !busy && city.isNotBlank()) { ask() }
            if (line.request == LineSession.Request.WEATHER && line.phase != Phase.IDLE && line.phase != Phase.DONE) {
                Spacer(Modifier.height(8.dp))
                Text(line.message, color = if (line.phase == Phase.FAILED) p.error else p.sub, style = MaterialTheme.typography.bodyMedium)
                EntryPanel()
                if (line.active) { Spacer(Modifier.height(6.dp)); SecondaryButton("ביטול") { LineSession.cancel() } }
            }
            Spacer(Modifier.height(16.dp))
            if (w == null) {
                Text("כותבים שם של עיר, והטלפון מתקשר לקו לרגע ומביא את מזג האוויר שם.", color = p.sub, style = MaterialTheme.typography.bodyLarge)
            } else WeatherCard(w, at)
            Spacer(Modifier.height(24.dp))
        }
    }
}

@Composable
private fun WeatherCard(w: JSONObject, at: Long) {
    val code = w.optInt("code")
    val day = w.optBoolean("day", true)
    val sky = skyOf(code)
    Box(Modifier.fillMaxWidth().height(260.dp).clip(RoundedCornerShape(20.dp))) {
        SkyCanvas(sky, day, Modifier.matchParentSize())
        Column(Modifier.fillMaxSize().padding(18.dp)) {
            Text(w.optString("city"), color = Color.White, style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
            Text(conditionHe(code, day), color = Color.White.copy(alpha = 0.9f), style = MaterialTheme.typography.titleMedium)
            Spacer(Modifier.weight(1f))
            Text("${w.optInt("temp")}°", color = Color.White, fontSize = 64.sp, fontWeight = FontWeight.Light)
            Text("מרגיש כמו ${w.optInt("feels")}° · רוח ${w.optInt("wind")} קמ״ש · לחות ${w.optInt("hum")}%",
                color = Color.White.copy(alpha = 0.9f), style = MaterialTheme.typography.bodyMedium)
        }
    }
    val p = LocalPalette.current
    Spacer(Modifier.height(8.dp))
    val sr = w.optString("sunrise"); val ss = w.optString("sunset")
    Text((if (sr.isNotEmpty()) "זריחה $sr · שקיעה $ss · " else "") + "נכון ל-${w.optString("at")} שם" +
            " · התקבל " + SimpleDateFormat("dd/MM HH:mm", Locale.US).format(Date(at)), color = p.sub, style = MaterialTheme.typography.labelMedium)
    val days = w.optJSONArray("days") ?: return
    Spacer(Modifier.height(12.dp))
    Card {
        for (i in 0 until days.length()) {
            val d = days.getJSONObject(i)
            Row(Modifier.fillMaxWidth().padding(vertical = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(dayName(d.optString("d"), i), Modifier.width(92.dp), color = p.text, style = MaterialTheme.typography.titleMedium)
                SkyIcon(skyOf(d.optInt("c")), Modifier.size(28.dp))
                Spacer(Modifier.width(10.dp))
                Text(conditionHe(d.optInt("c"), true), Modifier.weight(1f), color = p.sub, style = MaterialTheme.typography.bodyMedium)
                if (d.optInt("p") >= 20) Text("${d.optInt("p")}% גשם  ", color = p.action, style = MaterialTheme.typography.labelMedium)
                Text("${d.optInt("lo")}°–${d.optInt("hi")}°", color = p.text, style = MaterialTheme.typography.titleMedium)
            }
        }
    }
}

/** The whole sky drawn on the phone: gradient, sun or moon and stars, clouds, rain, snow, fog, lightning. */
@Composable
private fun SkyCanvas(sky: Sky, day: Boolean, modifier: Modifier) {
    val still = reducedMotion()
    val tr = rememberInfiniteTransition(label = "sky")
    val t by tr.animateFloat(0f, 1f, infiniteRepeatable(tween(if (still) 1_000_000 else 9000, easing = LinearEasing)), label = "t")
    val fall by tr.animateFloat(0f, 1f, infiniteRepeatable(tween(if (still) 1_000_000 else 1100, easing = LinearEasing)), label = "fall")
    val flash by tr.animateFloat(0f, 1f, infiniteRepeatable(tween(4200, easing = LinearEasing), RepeatMode.Restart), label = "flash")
    val top: Color; val bottom: Color
    when {
        sky == Sky.STORM -> { top = Color(0xFF1B2230); bottom = Color(0xFF3A4352) }
        sky in setOf(Sky.RAIN, Sky.DRIZZLE) -> if (day) { top = Color(0xFF4B5B6E); bottom = Color(0xFF8295A8) } else { top = Color(0xFF151C28); bottom = Color(0xFF2E3A4A) }
        sky in setOf(Sky.CLOUDY, Sky.FOG, Sky.SNOW) -> if (day) { top = Color(0xFF7C8A99); bottom = Color(0xFFB9C3CC) } else { top = Color(0xFF1C2330); bottom = Color(0xFF3B4555) }
        else -> if (day) { top = Color(0xFF2F7FD8); bottom = Color(0xFF8CC4F2) } else { top = Color(0xFF0B1630); bottom = Color(0xFF26355C) }
    }
    Canvas(modifier.background(Brush.verticalGradient(listOf(top, bottom)))) {
        val w = size.width; val h = size.height
        if (sky in setOf(Sky.CLEAR, Sky.PARTLY)) {
            if (day) sun(Offset(w * 0.78f, h * 0.28f), h * 0.13f, t)
            else { stars(t); moon(Offset(w * 0.78f, h * 0.26f), h * 0.11f) }
        }
        val clouds = when (sky) { Sky.CLEAR -> 0; Sky.PARTLY -> 2; Sky.FOG -> 0; else -> 4 }
        val cloudColor = if (sky in setOf(Sky.RAIN, Sky.STORM)) Color(0xFF5A6573) else if (day) Color.White else Color(0xFF8A95A6)
        for (i in 0 until clouds) {
            val x = ((i * 0.31f + t * (0.4f + i * 0.08f)) % 1.3f) * w * 1.1f - w * 0.25f
            cloud(Offset(x, h * (0.18f + 0.12f * (i % 3))), h * (0.09f + 0.02f * (i % 2)), cloudColor.copy(alpha = 0.92f - i * 0.08f))
        }
        when (sky) {
            Sky.RAIN, Sky.STORM, Sky.DRIZZLE -> rain(fall, if (sky == Sky.DRIZZLE) 40 else 90, if (sky == Sky.DRIZZLE) 0.5f else 1f)
            Sky.SNOW -> snow(t)
            Sky.FOG -> for (k in 0 until 5) drawRect(Color.White.copy(alpha = 0.18f), Offset(-w * 0.2f + (t * w * 0.3f * (k % 2 * 2 - 1)), h * (0.25f + k * 0.14f)), Size(w * 1.4f, h * 0.06f))
            else -> {}
        }
        if (sky == Sky.STORM && flash > 0.93f && !still) drawRect(Color.White.copy(alpha = (1f - flash) * 8f))
    }
}

private fun DrawScope.sun(c: Offset, r: Float, t: Float) {
    drawCircle(Color(0x33FFE58A), r * 2.0f, c)
    drawCircle(Color(0x55FFD54F), r * 1.45f, c)
    for (k in 0 until 12) {
        val a = (k / 12f + t * 0.1f) * 2 * PI.toFloat()
        drawLine(Color(0xAAFFD54F), Offset(c.x + cos(a) * r * 1.25f, c.y + sin(a) * r * 1.25f),
            Offset(c.x + cos(a) * r * 1.6f, c.y + sin(a) * r * 1.6f), r * 0.08f, StrokeCap.Round)
    }
    drawCircle(Color(0xFFFFD54F), r, c)
}

private fun DrawScope.moon(c: Offset, r: Float) {
    drawCircle(Color(0x22FFFFFF), r * 1.8f, c)
    drawCircle(Color(0xFFF3EFD8), r, c)
    drawCircle(Color(0xFF16244A), r * 0.92f, Offset(c.x + r * 0.42f, c.y - r * 0.18f))
}

private fun DrawScope.stars(t: Float) {
    val w = size.width; val h = size.height
    for (k in 0 until 40) {
        val x = ((k * 73) % 100) / 100f * w
        val y = ((k * 37) % 60) / 100f * h
        val tw = 0.5f + 0.5f * sin((t * 6 + k) * 1.7f)
        drawCircle(Color.White.copy(alpha = 0.35f + 0.5f * tw), 1.2f + (k % 3), Offset(x, y))
    }
}

private fun DrawScope.cloud(c: Offset, r: Float, color: Color) {
    drawCircle(color, r, Offset(c.x, c.y))
    drawCircle(color, r * 1.25f, Offset(c.x + r * 1.1f, c.y - r * 0.35f))
    drawCircle(color, r * 0.95f, Offset(c.x + r * 2.2f, c.y))
    drawRect(color, Offset(c.x, c.y), Size(r * 2.2f, r * 0.95f))
}

private fun DrawScope.rain(fall: Float, n: Int, strength: Float) {
    val w = size.width; val h = size.height
    for (k in 0 until n) {
        val x = ((k * 61) % 100) / 100f * w
        val y = (((k * 29) % 100) / 100f + fall) % 1f * h * 1.1f - h * 0.05f
        drawLine(Color(0xAAD6E6FF), Offset(x, y), Offset(x - 4f, y + 26f * strength), 2.2f, StrokeCap.Round)
    }
}

private fun DrawScope.snow(t: Float) {
    val w = size.width; val h = size.height
    for (k in 0 until 60) {
        val x = ((k * 61) % 100) / 100f * w + sin((t * 8 + k) * 1.3f) * 8f
        val y = (((k * 29) % 100) / 100f + t * 2f) % 1f * h
        drawCircle(Color.White.copy(alpha = 0.85f), 2.5f + (k % 3), Offset(x, y))
    }
}

/** Small forecast icon, drawn too (no pictures go over the line). */
@Composable
private fun SkyIcon(sky: Sky, modifier: Modifier) {
    Canvas(modifier) {
        val s = size.minDimension
        val c = Offset(s / 2, s / 2)
        when (sky) {
            Sky.CLEAR -> drawCircle(Color(0xFFFFC107), s * 0.3f, c)
            Sky.PARTLY -> { drawCircle(Color(0xFFFFC107), s * 0.22f, Offset(s * 0.62f, s * 0.36f)); cloud(Offset(s * 0.12f, s * 0.6f), s * 0.16f, Color(0xFFB0BEC5)) }
            Sky.SNOW -> { cloud(Offset(s * 0.12f, s * 0.42f), s * 0.16f, Color(0xFF90A4AE)); for (k in 0..2) drawCircle(Color(0xFF90CAF9), s * 0.05f, Offset(s * (0.25f + k * 0.22f), s * 0.85f)) }
            Sky.RAIN, Sky.DRIZZLE, Sky.STORM -> {
                cloud(Offset(s * 0.12f, s * 0.42f), s * 0.16f, Color(0xFF78909C))
                for (k in 0..2) drawLine(Color(0xFF42A5F5), Offset(s * (0.28f + k * 0.2f), s * 0.72f), Offset(s * (0.24f + k * 0.2f), s * 0.92f), s * 0.06f, StrokeCap.Round)
            }
            else -> cloud(Offset(s * 0.12f, s * 0.5f), s * 0.17f, Color(0xFF90A4AE))
        }
    }
}
