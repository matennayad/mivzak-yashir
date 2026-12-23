package il.mivzak.yashir.line

import android.content.ClipData
import android.content.Context
import android.content.Intent
import android.widget.Toast
import androidx.core.content.FileProvider
import java.io.File
import java.io.FileOutputStream
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Keeps the sound of the LAST line call (as the app heard it) and a short event log, so a failed reception can be
 * sent for checking. Only one call is kept: each new call overwrites it. Nothing leaves the phone unless the
 * person shares it from Settings.
 */
object CallDiag {
    private const val MAX = 8000 * 60 * 8 // 8 minutes at 8 kHz
    private var buf: ShortArray? = null
    @Volatile private var len = 0
    private val events = StringBuilder()
    private var t0 = 0L

    @Synchronized fun begin(source: String) {
        buf = ShortArray(MAX); len = 0; events.setLength(0); t0 = System.currentTimeMillis()
        event("start, source=$source")
    }

    fun add(frame: ShortArray, n: Int) {
        val b = buf ?: return
        val m = minOf(n, b.size - len)
        if (m > 0) { System.arraycopy(frame, 0, b, len, m); len += m }
    }

    @Synchronized fun event(s: String) {
        if (t0 == 0L) return
        events.append(String.format(Locale.US, "%7.1f  ", (System.currentTimeMillis() - t0) / 1000.0)).append(s).append('\n')
    }

    /** Writes the recording and the log to the share folder. */
    @Synchronized fun end(ctx: Context) {
        val b = buf ?: return
        val n = len
        buf = null
        event("end, ${n / 8000} s of sound")
        try {
            val dir = File(ctx.cacheDir, "share").apply { mkdirs() }
            FileOutputStream(File(dir, "last-call.wav")).use { out ->
                val head = ByteBuffer.allocate(44).order(ByteOrder.LITTLE_ENDIAN)
                head.put("RIFF".toByteArray()).putInt(36 + n * 2).put("WAVEfmt ".toByteArray()).putInt(16)
                    .putShort(1).putShort(1).putInt(8000).putInt(16000).putShort(2).putShort(16)
                    .put("data".toByteArray()).putInt(n * 2)
                out.write(head.array())
                val bb = ByteBuffer.allocate(n * 2).order(ByteOrder.LITTLE_ENDIAN)
                for (i in 0 until n) bb.putShort(b[i])
                out.write(bb.array())
            }
            val stamp = SimpleDateFormat("dd/MM HH:mm", Locale.US).format(Date(t0))
            File(dir, "last-call.txt").writeText("call $stamp\n$events")
        } catch (_: Exception) {}
    }

    fun has(ctx: Context) = File(File(ctx.cacheDir, "share"), "last-call.wav").let { it.exists() && it.length() > 44 }

    fun when_(ctx: Context): String = File(File(ctx.cacheDir, "share"), "last-call.txt")
        .takeIf { it.exists() }?.useLines { it.firstOrNull()?.removePrefix("call ") } ?: ""

    fun share(ctx: Context) {
        try {
            val dir = File(ctx.cacheDir, "share")
            val auth = ctx.packageName + ".share"
            val uris = arrayListOf(FileProvider.getUriForFile(ctx, auth, File(dir, "last-call.wav")))
            val txt = File(dir, "last-call.txt")
            if (txt.exists()) uris.add(FileProvider.getUriForFile(ctx, auth, txt))
            val send = Intent(Intent.ACTION_SEND_MULTIPLE).apply {
                type = "*/*"
                putParcelableArrayListExtra(Intent.EXTRA_STREAM, uris)
                putExtra(Intent.EXTRA_TEXT, "מבזק ישיר: הקלטת השיחה האחרונה לבדיקה")
                clipData = ClipData.newRawUri("", uris[0]).also { c -> uris.drop(1).forEach { c.addItem(ClipData.Item(it)) } }
                addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
            }
            ctx.startActivity(Intent.createChooser(send, "שליחת הקלטה לבדיקה").addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
        } catch (e: Exception) {
            Toast.makeText(ctx, "השליחה לא נפתחה: ${e.message}", Toast.LENGTH_LONG).show()
        }
    }
}
