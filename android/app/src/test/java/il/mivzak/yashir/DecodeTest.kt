package il.mivzak.yashir

import il.mivzak.yashir.data.Wire
import il.mivzak.yashir.line.FastText
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.nio.ByteBuffer
import java.nio.ByteOrder

/** Real server audio (fast tones, 120 samples/symbol) -> app decoder -> segment parser -> articles. */
class DecodeTest {
    private fun res(name: String) = javaClass.classLoader!!.getResourceAsStream(name)!!.use { it.readBytes() }

    private fun pcm(wav: ByteArray): ShortArray {
        val n = (wav.size - 44) / 2
        val b = ByteBuffer.wrap(wav, 44, n * 2).order(ByteOrder.LITTLE_ENDIAN)
        return ShortArray(n) { b.short }
    }

    private fun decodeSegment(i: Int, damage: IntRange? = null): Pair<FastText.Result, ShortArray> {
        val s = pcm(res("seg$i.wav"))
        if (damage != null) for (k in damage) s[k] = 0
        return FastText.decode(s, s.size, null) to s
    }

    @Test fun fullEditionDecodes() {
        Wire.dictionary = res("hb1_dict_v1.bin")
        val exp = JSONObject(String(res("expected.json")))
        val ids = mutableListOf<String>()
        for (i in 0 until exp.getInt("count")) {
            val (r, _) = decodeSegment(i)
            assertTrue("segment $i complete", r.complete)
            val bytes = r.bytes()
            val seg = Wire.parse(bytes.copyOf(Wire.frameLength(bytes)))
            assertEquals(exp.getLong("no"), seg.editionNo)
            assertEquals(i, seg.index)
            if (seg.part == Wire.PART_NEWS) {
                val a = JSONArray(seg.json)
                for (k in 0 until a.length()) if (!a.getJSONObject(k).optBoolean("cont")) ids += a.getJSONObject(k).getString("id")
                if (i == 1) assertEquals(exp.getString("first"), a.getJSONObject(0).getString("h"))
            }
        }
        val e = exp.getJSONArray("ids")
        assertEquals((0 until e.length()).map { e.getString(it) }, ids)
    }

    @Test fun damagedAudioReportsMissingBlocksAndNeverCrashes() {
        Wire.dictionary = res("hb1_dict_v1.bin")
        val (r, _) = decodeSegment(1, 30000..34000)
        assertFalse(r.complete)
        assertTrue(r.missing.isNotEmpty() && r.missing.length % 2 == 0)
        // a corrupted frame is rejected cleanly
        val bad = ByteArray(200) { (it * 7).toByte() }.also { it[0] = 'M'.code.toByte(); it[1] = 'Y'.code.toByte(); it[2] = 1 }
        try { Wire.parse(bad); fail("must throw") } catch (_: Wire.WireException) {}
    }

    /** Real line recording (23/12): the tail of the previous file looked like a start signal, and the line slipped
     *  about 0.2 s inside the first block. The decoder must still find the transmission and most of its blocks. */
    @Test fun lineSlipAndEarlierTailStillDecode() {
        val s = pcm(res("line_slip.wav"))
        val r = FastText.decode(s, s.size, null)
        assertEquals(53, r.total)
        assertTrue((r.blocks?.count { it != null } ?: 0) >= 45)
    }

    /** Real line recording: data in the middle looked more like a start signal than the real start. */
    @Test fun falseStartInsideDataDoesNotHideTheTransmission() {
        val s = pcm(res("line_false_start.wav"))
        val r = FastText.decode(s, s.size, null)
        assertEquals(48, r.total)
        assertTrue(r.complete)
    }

    @Test fun hb1RoundTripsHebrewAndSymbols() {
        assertEquals("שלום", Wire.hb1Decode(byteArrayOf(0xF9.toByte(), 0xEC.toByte(), 0xE5.toByte(), 0xED.toByte())))
        assertEquals("₪", Wire.hb1Decode(byteArrayOf(0x85.toByte())))
    }
}
