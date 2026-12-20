package il.mivzak.yashir.weather

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/** The last city asked for and the last weather answer from the server ({"t":"weather",...}, see server/mivzak/weather.py). */
object WeatherState {
    val version = MutableStateFlow(0)
    private fun sp(ctx: Context) = ctx.getSharedPreferences("weather", Context.MODE_PRIVATE)

    fun city(ctx: Context): String = sp(ctx).getString("city", "") ?: ""
    fun setCity(ctx: Context, city: String) { sp(ctx).edit().putString("city", city).apply() }

    fun save(ctx: Context, o: JSONObject) {
        sp(ctx).edit().putString("last", o.toString()).putLong("at", System.currentTimeMillis()).apply()
        version.value++
    }

    fun last(ctx: Context): JSONObject? = sp(ctx).getString("last", null)?.let { runCatching { JSONObject(it) }.getOrNull() }
    fun lastAt(ctx: Context): Long = sp(ctx).getLong("at", 0)
}
