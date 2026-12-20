package il.mivzak.yashir.ui
import androidx.compose.material.icons.automirrored.filled.ArrowBack

import android.provider.Settings
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import il.mivzak.yashir.data.Item

/** The logo: dark-blue rounded square, a minimal white newspaper and two quiet signal waves. No text. */
@Composable
fun Logo(size: Dp, modifier: Modifier = Modifier) {
    Canvas(modifier.size(size)) {
        val s = this.size.minDimension
        drawRoundRect(Color(0xFF16304E), size = Size(s, s), cornerRadius = CornerRadius(s * 0.24f))
        val w = Color.White
        val left = s * 0.22f; val top = s * 0.30f; val pw = s * 0.42f; val ph = s * 0.44f
        drawRoundRect(w, Offset(left, top), Size(pw, ph), CornerRadius(s * 0.04f), style = Stroke(s * 0.045f))
        drawRect(w, Offset(left + s * 0.07f, top + s * 0.08f), Size(pw - s * 0.14f, s * 0.07f))
        for (i in 0..2) drawLine(w, Offset(left + s * 0.07f, top + s * 0.22f + i * s * 0.065f),
            Offset(left + pw - s * 0.07f, top + s * 0.22f + i * s * 0.065f), s * 0.03f, StrokeCap.Round)
        val cx = left + pw + s * 0.02f; val cy = top - s * 0.01f
        for (i in 1..2) {
            val r = s * 0.07f * i + s * 0.02f
            drawArc(w.copy(alpha = 0.85f - i * 0.2f), -75f, 60f, false, Offset(cx - r, cy - r), Size(r * 2, r * 2),
                style = Stroke(s * 0.035f, cap = StrokeCap.Round))
        }
    }
}

@Composable
fun reducedMotion(): Boolean {
    val ctx = LocalContext.current
    return remember { Settings.Global.getFloat(ctx.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) == 0f }
}

@Composable
fun Card(modifier: Modifier = Modifier, bg: Color = LocalPalette.current.article, onClick: (() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    val p = LocalPalette.current
    Column(
        modifier.fillMaxWidth().clip(RoundedCornerShape(16.dp)).background(bg).border(1.dp, p.divider, RoundedCornerShape(16.dp))
            .then(if (onClick != null) Modifier.clickable(role = Role.Button, onClick = onClick) else Modifier).padding(16.dp),
        content = content,
    )
}

@Composable
fun PrimaryButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    val p = LocalPalette.current
    Button(onClick, modifier.heightIn(min = 52.dp).fillMaxWidth(), enabled = enabled, shape = RoundedCornerShape(14.dp),
        colors = ButtonDefaults.buttonColors(containerColor = p.action, contentColor = if (p.dark) Color(0xFF0B1220) else Color.White)) {
        Text(text, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
fun SecondaryButton(text: String, modifier: Modifier = Modifier, enabled: Boolean = true, onClick: () -> Unit) {
    val p = LocalPalette.current
    OutlinedButton(onClick, modifier.heightIn(min = 52.dp).fillMaxWidth(), enabled = enabled, shape = RoundedCornerShape(14.dp),
        colors = ButtonDefaults.outlinedButtonColors(contentColor = p.text)) {
        Text(text, style = MaterialTheme.typography.labelLarge)
    }
}

@Composable
fun Chip(text: String, color: Color = LocalPalette.current.action) {
    Text(text, Modifier.clip(RoundedCornerShape(8.dp)).background(color.copy(alpha = 0.12f)).padding(horizontal = 8.dp, vertical = 3.dp),
        color = color, style = MaterialTheme.typography.labelSmall)
}

@Composable
fun SectionTitle(text: String, color: Color = LocalPalette.current.text, modifier: Modifier = Modifier) {
    Text(text, modifier.padding(top = 20.dp, bottom = 10.dp), color = color, style = MaterialTheme.typography.titleLarge)
}

@Composable
fun NewsRow(item: Item, onClick: () -> Unit) {
    val p = LocalPalette.current
    Row(Modifier.fillMaxWidth().clickable(role = Role.Button, onClick = onClick).padding(vertical = 12.dp), verticalAlignment = Alignment.Top) {
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (item.categoryHe.isNotEmpty()) Chip(item.categoryHe)
                if (item.isUpdate) { Spacer(Modifier.width(6.dp)); Chip("עדכון", p.warning) }
                Spacer(Modifier.width(8.dp))
                Text("${item.minutes} דק׳ קריאה", color = p.sub, style = MaterialTheme.typography.labelSmall)
            }
            Spacer(Modifier.height(6.dp))
            Text(item.title, color = if (item.read) p.sub else p.text, style = MaterialTheme.typography.titleMedium, maxLines = 3, overflow = TextOverflow.Ellipsis)
            if (item.summary.isNotEmpty()) {
                Spacer(Modifier.height(4.dp))
                Text(item.summary, color = p.sub, style = MaterialTheme.typography.bodyMedium, maxLines = 2, overflow = TextOverflow.Ellipsis)
            }
        }
    }
    HorizontalDivider(color = p.divider)
}

@Composable
fun EmptyState(title: String, text: String, action: String? = null, onAction: () -> Unit = {}) {
    val p = LocalPalette.current
    Column(Modifier.fillMaxWidth().padding(vertical = 40.dp, horizontal = 24.dp), horizontalAlignment = Alignment.CenterHorizontally) {
        Logo(56.dp)
        Spacer(Modifier.height(16.dp))
        Text(title, color = p.text, style = MaterialTheme.typography.titleLarge)
        Spacer(Modifier.height(6.dp))
        Text(text, color = p.sub, style = MaterialTheme.typography.bodyMedium)
        if (action != null) { Spacer(Modifier.height(18.dp)); PrimaryButton(action, onClick = onAction) }
    }
}

@Composable
fun TopBar(title: String, onBack: (() -> Unit)? = null, actions: @Composable RowScope.() -> Unit = {}) {
    val p = LocalPalette.current
    Row(Modifier.fillMaxWidth().background(p.bg).statusBarsPadding().padding(horizontal = 8.dp, vertical = 6.dp).heightIn(min = 48.dp),
        verticalAlignment = Alignment.CenterVertically) {
        if (onBack != null) IconButton(onBack) {
            Icon(androidx.compose.material.icons.Icons.AutoMirrored.Filled.ArrowBack, "חזרה", tint = p.text)
        } else Spacer(Modifier.width(12.dp))
        Text(title, Modifier.weight(1f), color = p.text, style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.Bold, fontSize = 20.sp)
        actions()
    }
}
