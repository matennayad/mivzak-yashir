package il.mivzak.yashir.data

import android.content.Context
import android.content.SharedPreferences
import kotlinx.coroutines.flow.MutableStateFlow

/**
 * App settings in SharedPreferences "mivzak_prefs" (same file and keys as 1.0.0, so an update keeps them).
 * Every change bumps [changed] so Compose screens re-read.
 */
class Prefs(context: Context) {
    private val sp: SharedPreferences = context.applicationContext.getSharedPreferences("mivzak_prefs", Context.MODE_PRIVATE)

    private fun put(block: SharedPreferences.Editor.() -> Unit) {
        sp.edit().apply(block).apply()
        changed.value = changed.value + 1
    }

    var number: String
        // The line answers at its main menu and Mivzak Yashir is extension 6. A number saved without the extension
        // (as happened in 1.x setups) would land in the main menu, so it gets ",6" too.
        get() = (sp.getString("number", "") ?: "").let { if (it.isBlank() || it == LINE_ONLY) DEFAULT_NUMBER else it }
        set(v) = put { putString("number", v.trim()) }
    var deviceKey: String
        get() = sp.getString("device_key", "") ?: ""
        set(v) = put { putString("device_key", v) }
    var silent: Boolean
        get() = sp.getBoolean("silent", true)
        set(v) = put { putBoolean("silent", v) }
    /** 0 follow the device, 1 light, 2 dark. */
    var theme: Int
        get() = sp.getInt("theme", 0)
        set(v) = put { putInt("theme", v) }
    var fontScale: Float
        get() = sp.getFloat("font_scale", 1f)
        set(v) = put { putFloat("font_scale", v.coerceIn(0.85f, 1.5f)) }
    var lineSpacing: Float
        get() = sp.getFloat("line_spacing", 1.6f)
        set(v) = put { putFloat("line_spacing", v) }
    var paperMode: Boolean
        get() = sp.getBoolean("paper", false)
        set(v) = put { putBoolean("paper", v) }
    var autoMarkRead: Boolean
        get() = sp.getBoolean("auto_read", true)
        set(v) = put { putBoolean("auto_read", v) }
    var notifyReady: Boolean
        get() = sp.getBoolean("notify_ready", true)
        set(v) = put { putBoolean("notify_ready", v) }
    var keepDays: Int
        get() = sp.getInt("keep_days", 30)
        set(v) = put { putInt("keep_days", v) }
    var onboarded: Boolean
        get() = sp.getBoolean("onboarded", false)
        set(v) = put { putBoolean("onboarded", v) }
    var setupDone: Boolean
        get() = sp.getBoolean("setup_done", false)
        set(v) = put { putBoolean("setup_done", v) }

    companion object {
        val changed = MutableStateFlow(0L)
    }
}

const val LINE_ONLY = "0772254694"
const val DEFAULT_NUMBER = "0772254694,6"
