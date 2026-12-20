@file:OptIn(androidx.compose.ui.text.ExperimentalTextApi::class)
package il.mivzak.yashir.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalLayoutDirection
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.LayoutDirection
import androidx.compose.ui.unit.sp
import il.mivzak.yashir.R

@Immutable
data class Palette(
    val primary: Color, val action: Color, val bg: Color, val article: Color, val text: Color, val sub: Color,
    val divider: Color, val magazine: Color, val magazineBg: Color, val success: Color, val warning: Color, val error: Color,
    val paper: Color, val dark: Boolean,
)

val Light = Palette(Color(0xFF16304E), Color(0xFF2563EB), Color(0xFFF5F7FA), Color(0xFFFFFFFF), Color(0xFF17212F),
    Color(0xFF64748B), Color(0xFFE2E8F0), Color(0xFFB68A42), Color(0xFFFAF7F0), Color(0xFF16834A), Color(0xFFC98512),
    Color(0xFFC24141), Color(0xFFF7F1E3), false)
val Dark = Palette(Color(0xFF16304E), Color(0xFF77A8FF), Color(0xFF101722), Color(0xFF17212E), Color(0xFFF1F5F9),
    Color(0xFFA7B4C5), Color(0xFF2B394A), Color(0xFFD8B475), Color(0xFF1C1A15), Color(0xFF4CC38A), Color(0xFFE7B252),
    Color(0xFFF08080), Color(0xFF1E1B16), true)

val LocalPalette = staticCompositionLocalOf { Light }

private fun heebo(w: Int) = Font(R.font.heebo, FontWeight(w), variationSettings = FontVariation.Settings(FontVariation.weight(w)))
private fun serif(w: Int) = Font(R.font.noto_serif_hebrew, FontWeight(w), variationSettings = FontVariation.Settings(FontVariation.weight(w)))

/** Local fonts only (no download): Heebo for the interface and news, Noto Serif Hebrew for the magazine. */
val Sans = FontFamily(heebo(400), heebo(500), heebo(600), heebo(700), heebo(800))
val Serif = FontFamily(serif(400), serif(500), serif(600), serif(700))

@Composable
fun MivzakTheme(themePref: Int, content: @Composable () -> Unit) {
    val dark = when (themePref) { 1 -> false; 2 -> true; else -> isSystemInDarkTheme() }
    val p = if (dark) Dark else Light
    val scheme = if (dark) darkColorScheme(primary = p.action, background = p.bg, surface = p.article, onBackground = p.text,
        onSurface = p.text, secondary = p.magazine, error = p.error, outline = p.divider)
    else lightColorScheme(primary = p.action, background = p.bg, surface = p.article, onBackground = p.text,
        onSurface = p.text, secondary = p.magazine, error = p.error, outline = p.divider)
    val t = Typography(
        headlineLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Bold, fontSize = 26.sp, lineHeight = 34.sp),
        headlineMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Bold, fontSize = 22.sp, lineHeight = 30.sp),
        titleLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Bold, fontSize = 19.sp, lineHeight = 26.sp),
        titleMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 17.sp, lineHeight = 24.sp),
        bodyLarge = TextStyle(fontFamily = Sans, fontSize = 17.sp, lineHeight = 27.sp),
        bodyMedium = TextStyle(fontFamily = Sans, fontSize = 15.sp, lineHeight = 22.sp),
        labelLarge = TextStyle(fontFamily = Sans, fontWeight = FontWeight.SemiBold, fontSize = 16.sp),
        labelMedium = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Medium, fontSize = 13.sp),
        labelSmall = TextStyle(fontFamily = Sans, fontWeight = FontWeight.Medium, fontSize = 12.sp),
    )
    CompositionLocalProvider(LocalPalette provides p, LocalLayoutDirection provides LayoutDirection.Rtl) {
        MaterialTheme(colorScheme = scheme, typography = t, content = content)
    }
}
