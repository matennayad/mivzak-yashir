package il.mivzak.yashir.admin

import android.content.Context
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject

/**
 * What the app knows about admin: whether the server said this phone is the admin phone (sent in every
 * "hello"), and the last answers of admin actions. The admin screen is shown only when [isAdmin] is true,
 * so a friend's copy of the same APK never shows it (the server also refuses admin commands from it).
 */
object AdminState {
    private const val FILE = "admin_state"
    /** Bumped on every change so Compose screens re-read. */
    val version = MutableStateFlow(0)

    private fun sp(ctx: Context) = ctx.getSharedPreferences(FILE, Context.MODE_PRIVATE)

    fun isAdmin(ctx: Context): Boolean = sp(ctx).getBoolean("is_admin", false)

    fun setAdmin(ctx: Context, admin: Boolean) {
        if (isAdmin(ctx) == admin) return
        sp(ctx).edit().putBoolean("is_admin", admin).apply()
        version.value++
    }

    /** cmd = the two digits after "88" (01 status, 10 devices, 11 new friend code...). */
    fun saveResult(ctx: Context, cmd: String, o: JSONObject) {
        val key = when (cmd.take(2)) { "01" -> "status"; "10" -> "devices"; "11", "14" -> "friend"; else -> "last" }
        // A device added by hand (14): the server never sends the code back, so keep the one that was typed.
        val obj = if (cmd.take(2) == "14" && o.optBoolean("ok")) JSONObject(o.toString()).put("code", pendingCode(ctx)).put("phone", pendingPhone(ctx)) else o
        sp(ctx).edit().putString(key, obj.toString()).putLong("${key}_at", System.currentTimeMillis()).apply()
        if (cmd.take(2) == "14" && o.optBoolean("ok")) sp(ctx).edit().remove("devices").apply()
        if (key == "last" && cmd.take(2) in setOf("12", "13")) sp(ctx).edit().remove("devices").apply() // list changed
        version.value++
    }

    fun result(ctx: Context, key: String): JSONObject? = sp(ctx).getString(key, null)?.let { runCatching { JSONObject(it) }.getOrNull() }

    fun resultAt(ctx: Context, key: String): Long = sp(ctx).getLong("${key}_at", 0)

    /** The device being added (8814): its code and phone stay on this phone only, to put them in the share text. */
    fun setPending(ctx: Context, code: String, phone: String) { sp(ctx).edit().putString("pending_code", code).putString("pending_phone", phone).apply() }
    private fun pendingCode(ctx: Context) = sp(ctx).getString("pending_code", "") ?: ""
    private fun pendingPhone(ctx: Context) = sp(ctx).getString("pending_phone", "") ?: ""

    fun clearFriend(ctx: Context) { sp(ctx).edit().remove("friend").remove("friend_at").apply(); version.value++ }
}
