package il.mivzak.yashir.data

import java.io.ByteArrayOutputStream
import java.nio.ByteBuffer
import java.util.zip.CRC32
import java.util.zip.DataFormatException
import java.util.zip.Inflater

/** One decoded segment of an edition (server/mivzak/wire.py). [json] is the decoded payload text. */
data class Segment(val part: Int, val editionNo: Long, val index: Int, val count: Int, val json: String, val rawSize: Int)

/**
 * Mivzak Yashir wire format v1 (see server/mivzak/wire.py):
 * 19-byte header 'MY' ver part ed(u32) idx(u16) count(u16) codec(u8) len(u16) crc32, then the payload:
 * codec 1 = raw DEFLATE with the preset dictionary [dictionary], over HB1 text (single-byte Hebrew).
 */
object Wire {
    const val PART_MANIFEST = 0
    const val PART_NEWS = 1
    const val PART_MAGAZINE = 2
    const val PART_CONTROL = 3
    private const val HEADER = 19

    class WireException(msg: String) : Exception(msg)

    @Volatile var dictionary: ByteArray = ByteArray(0)

    private val EXTRA = charArrayOf('\u05f4', '\u05f3', '\u2013', '\u2014', '\u2026', '\u20aa', '\u201c', '\u201d', '\u2018', '\u2019',
        '\u00ab', '\u00bb', '\u2022', '\u00b7', '\u00b0', '\u200f', '\u200e', '\u00a0', '\u20ac', '\u00d7')

    /** Length of the frame at the start of [b] (header + payload), or -1 when it is not a frame. */
    fun frameLength(b: ByteArray): Int {
        if (b.size < HEADER || b[0] != 'M'.code.toByte() || b[1] != 'Y'.code.toByte()) return -1
        return HEADER + (((b[13].toInt() and 0xFF) shl 8) or (b[14].toInt() and 0xFF))
    }

    fun parse(data: ByteArray): Segment {
        if (data.size < HEADER) throw WireException("short segment")
        val bb = ByteBuffer.wrap(data)
        if (bb.get() != 'M'.code.toByte() || bb.get() != 'Y'.code.toByte()) throw WireException("bad magic")
        val ver = bb.get().toInt() and 0xFF
        if (ver != 1) throw WireException("unsupported version $ver")
        val part = bb.get().toInt() and 0xFF
        val ed = bb.int.toLong() and 0xFFFFFFFFL
        val idx = bb.short.toInt() and 0xFFFF
        val count = bb.short.toInt() and 0xFFFF
        val codec = bb.get().toInt() and 0xFF
        val len = bb.short.toInt() and 0xFFFF
        val crc = bb.int.toLong() and 0xFFFFFFFFL
        if (part > 3 || count == 0 || idx >= count) throw WireException("bad header")
        if (data.size < HEADER + len) throw WireException("truncated payload")
        val payload = data.copyOfRange(HEADER, HEADER + len)
        val raw = when (codec) {
            0 -> payload
            1 -> inflate(payload)
            else -> throw WireException("unknown codec $codec")
        }
        val c = CRC32().apply { update(raw) }
        if (c.value != crc) throw WireException("crc mismatch")
        return Segment(part, ed, idx, count, hb1Decode(raw), raw.size)
    }

    private fun inflate(payload: ByteArray): ByteArray {
        val inf = Inflater(true)
        try {
            if (dictionary.isNotEmpty()) inf.setDictionary(dictionary)
            inf.setInput(payload)
            val out = ByteArrayOutputStream(payload.size * 3)
            val buf = ByteArray(8192)
            var idle = 0
            while (!inf.finished()) {
                val n = inf.inflate(buf)
                if (n == 0) {
                    if (inf.needsInput() || inf.needsDictionary()) break
                    if (++idle > 4) break
                } else out.write(buf, 0, n)
                if (out.size() > 4_000_000) throw WireException("payload too large")
            }
            return out.toByteArray()
        } catch (e: DataFormatException) {
            throw WireException("corrupt data")
        } finally {
            inf.end()
        }
    }

    /** Text -> HB1 bytes (the inverse of [hb1Decode]); used to send a city name over the line as digits. */
    fun hb1Encode(text: String): ByteArray {
        val out = ByteArrayOutputStream(text.length)
        var i = 0
        while (i < text.length) {
            val cp = text.codePointAt(i)
            val ch = text[i]
            val extra = EXTRA.indexOf(ch)
            when {
                cp < 0x80 -> out.write(cp)
                cp in 0x5D0..0x5EA -> out.write(cp - 0x4F0)
                extra >= 0 && cp <= 0xFFFF -> out.write(0x80 + extra)
                else -> { out.write(0xFF); out.write(String(Character.toChars(cp)).toByteArray(Charsets.UTF_8)) }
            }
            i += Character.charCount(cp)
        }
        return out.toByteArray()
    }

    /** HB1: 0x00-0x7F ASCII, 0xE0-0xFA Hebrew letters, 0x80.. punctuation table, 0xFF + UTF-8 bytes. */
    fun hb1Decode(b: ByteArray): String {
        val sb = StringBuilder(b.size)
        var i = 0
        while (i < b.size) {
            val v = b[i].toInt() and 0xFF
            when {
                v < 0x80 -> sb.append(v.toChar())
                v == 0xFF -> {
                    val j = i + 1
                    if (j >= b.size) throw WireException("bad escape")
                    val lead = b[j].toInt() and 0xFF
                    val n = if (lead < 0x80) 1 else if (lead < 0xE0) 2 else if (lead < 0xF0) 3 else 4
                    if (j + n > b.size) throw WireException("bad escape")
                    sb.append(String(b, j, n, Charsets.UTF_8))
                    i += n + 1
                    continue
                }
                v in 0xE0..0xFA -> sb.append((v + 0x4F0).toChar())
                v - 0x80 < EXTRA.size -> sb.append(EXTRA[v - 0x80])
                else -> sb.append('\uFFFD')
            }
            i++
        }
        return sb.toString()
    }
}
