package il.mivzak.yashir.ui

import androidx.activity.compose.BackHandler
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoStories
import androidx.compose.material.icons.outlined.Bookmarks
import androidx.compose.material.icons.outlined.Home
import androidx.compose.material.icons.outlined.Newspaper
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalView
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.line.LineSession

sealed class Route {
    data object Home : Route()
    data object News : Route()
    data object Magazine : Route()
    data object Library : Route()
    data class Reader(val id: String, val list: List<String>) : Route()
    data object Prepare : Route()
    data object Receive : Route()
    data object Settings : Route()
    data object Setup : Route()
    data object Admin : Route()
    data object Share : Route()
    data object Weather : Route()
}

class Nav(start: Route) {
    val stack = mutableStateListOf(start)
    val current get() = stack.last()
    fun go(r: Route) { if (r in listOf(Route.Home, Route.News, Route.Magazine, Route.Library)) { stack.clear() }; stack.add(r) }
    fun back(): Boolean = if (stack.size > 1) { stack.removeAt(stack.lastIndex); true } else false
}

@Composable
fun MivzakApp(openTarget: String?) {
    val ctx = LocalContext.current
    val prefsVer by Prefs.changed.collectAsState()
    val prefs = remember(prefsVer) { Prefs(ctx) }
    MivzakTheme(prefs.theme) {
        val p = LocalPalette.current
        if (!prefs.onboarded) { Onboarding { prefs.onboarded = true }; return@MivzakTheme }
        val nav = remember { Nav(if (prefs.setupDone) Route.Home else Route.Setup) }
        val line by LineSession.status.collectAsState()
        // While a call to the line runs, the screen stays on: once it turns off the app counts as in the background,
        // and Android can stop it from hearing the call, which breaks the transfer halfway.
        val view = LocalView.current
        DisposableEffect(line.active) { view.keepScreenOn = line.active; onDispose { view.keepScreenOn = false } }
        LaunchedEffect(openTarget) { if (openTarget == "prepare") nav.go(Route.Prepare) }
        LaunchedEffect(line.active) { if (line.active && line.request !in setOf(LineSession.Request.ADMIN, LineSession.Request.WEATHER) && nav.current !is Route.Receive && nav.current !is Route.Prepare) nav.go(Route.Receive) }
        LaunchedEffect(Unit) { Store.get(ctx).cleanup(prefs.keepDays) }
        BackHandler(nav.stack.size > 1) { nav.back() }
        val tabs = listOf(Triple(Route.Home, "בית", Icons.Outlined.Home), Triple(Route.News, "חדשות", Icons.Outlined.Newspaper),
            Triple(Route.Magazine, "מגזין", Icons.Outlined.AutoStories), Triple(Route.Library, "הספרייה שלי", Icons.Outlined.Bookmarks))
        val showTabs = nav.current in tabs.map { it.first }
        val rm = reducedMotion()
        Scaffold(containerColor = p.bg, bottomBar = {
            if (showTabs) NavigationBar(containerColor = p.article) {
                tabs.forEach { (r, label, icon: ImageVector) ->
                    NavigationBarItem(selected = nav.current == r, onClick = { nav.go(r) }, icon = { Icon(icon, null) },
                        label = { Text(label, style = MaterialTheme.typography.labelSmall) },
                        colors = NavigationBarItemDefaults.colors(selectedIconColor = p.action, selectedTextColor = p.action,
                            unselectedIconColor = p.sub, unselectedTextColor = p.sub, indicatorColor = p.action.copy(alpha = 0.12f)))
                }
            }
        }) { pad ->
            Box(Modifier.fillMaxSize().background(p.bg).padding(pad)) {
                AnimatedContent(nav.current, transitionSpec = {
                    val d = if (rm) 0 else 200
                    fadeIn(tween(d)) togetherWith fadeOut(tween(d))
                }, label = "nav") { r ->
                    when (r) {
                        Route.Home -> HomeScreen(nav)
                        Route.News -> NewsScreen(nav)
                        Route.Magazine -> MagazineScreen(nav)
                        Route.Library -> LibraryScreen(nav)
                        is Route.Reader -> ReaderScreen(nav, r.id, r.list)
                        Route.Prepare -> PrepareScreen(nav)
                        Route.Receive -> ReceiveScreen(nav)
                        Route.Settings -> SettingsScreen(nav)
                        Route.Setup -> SetupScreen(nav)
                        Route.Admin -> AdminScreen(nav)
                        Route.Share -> ShareScreen(nav)
                        Route.Weather -> WeatherScreen(nav)
                    }
                }
            }
        }
    }
}
