package il.mivzak.yashir

import android.content.Intent
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.runtime.mutableStateOf
import androidx.core.splashscreen.SplashScreen.Companion.installSplashScreen
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.data.Wire
import il.mivzak.yashir.line.LineSession
import il.mivzak.yashir.ui.MivzakApp

class MainActivity : ComponentActivity() {
    private val open = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        installSplashScreen()
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        if (Wire.dictionary.isEmpty()) Wire.dictionary = assets.open("hb1_dict_v1.bin").use { it.readBytes() }
        Store.get(this)
        LineSession.restoreLeftovers(this)
        open.value = intent?.getStringExtra("open")
        setContent { MivzakApp(open.value) }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        open.value = intent.getStringExtra("open")
    }
}
