package il.mivzak.yashir.line

import android.app.AlarmManager
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import il.mivzak.yashir.MainActivity
import il.mivzak.yashir.R
import il.mivzak.yashir.data.Prefs

/** Local reminder when the estimated preparation time has passed. It never says "ready": only the server knows that. */
object Reminder {
    private const val CH = "ready"
    fun schedule(ctx: Context, at: Long) {
        if (!Prefs(ctx).notifyReady) return
        val am = ctx.getSystemService(AlarmManager::class.java) ?: return
        am.setAndAllowWhileIdle(AlarmManager.RTC_WAKEUP, at, pending(ctx))
    }
    fun cancel(ctx: Context) { ctx.getSystemService(AlarmManager::class.java)?.cancel(pending(ctx)) }
    private fun pending(ctx: Context) = PendingIntent.getBroadcast(ctx, 1, Intent(ctx, ReminderReceiver::class.java),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun show(ctx: Context) {
        val nm = ctx.getSystemService(NotificationManager::class.java) ?: return
        if (nm.getNotificationChannel(CH) == null)
            nm.createNotificationChannel(NotificationChannel(CH, "מהדורה לפי דרישה", NotificationManager.IMPORTANCE_DEFAULT))
        val pi = PendingIntent.getActivity(ctx, 2, Intent(ctx, MainActivity::class.java).putExtra("open", "prepare"),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        try {
            nm.notify(31, android.app.Notification.Builder(ctx, CH).setSmallIcon(R.drawable.ic_notify)
                .setContentTitle("מבזק ישיר").setContentText("עבר זמן ההכנה המשוער. ניתן לבדוק אם המהדורה מוכנה.")
                .setContentIntent(pi).setAutoCancel(true).setColor(0xFF16304E.toInt()).build())
        } catch (_: SecurityException) {}
    }
}

class ReminderReceiver : BroadcastReceiver() {
    override fun onReceive(ctx: Context, intent: Intent) = Reminder.show(ctx)
}
