package il.mivzak.yashir

import il.mivzak.yashir.line.ReceivePolicy
import il.mivzak.yashir.line.ReceivePolicy.Next
import org.junit.Assert.assertEquals
import org.junit.Test

class ReceivePolicyTest {
    private fun next(now: Long, snapshotAt: Long = now, heard: Boolean = true, lastLoud: Long = 0, lastProgress: Long = 0,
                     have: Int = 0, total: Int = 0, asks: Int = 0) =
        ReceivePolicy.next(now, snapshotAt, 0, heard, lastLoud, lastProgress, have, total, asks)

    /** 23/12 05:27: the answer came after 8 s, and asking again every 3 s cut it off. */
    @Test fun waitsForTheAnswerBeforeAskingAgain() {
        assertEquals(Next.WAIT, next(12_000, heard = false, have = 46, total = 48, asks = 1))
        assertEquals(Next.ASK_MISSING, next(33_000, heard = false, have = 46, total = 48, asks = 1))
    }

    /** 23/12 05:36: a whole segment arrived, nothing was decoded, and the call was given up after 75 s. */
    @Test fun undecodableFileIsAskedForAgain() {
        assertEquals(Next.WAIT, next(54_000, lastLoud = 53_500))
        assertEquals(Next.ASK_ALL, next(59_000, lastLoud = 54_000))
    }

    /** Decoding takes seconds: the file may still have been playing when the decoded sound was taken. */
    @Test fun slowDecodingIsNotMistakenForSilence() {
        assertEquals(Next.WAIT, next(60_000, snapshotAt = 55_000, lastLoud = 55_500, lastProgress = 56_000, have = 40, total = 48))
    }

    @Test fun asksForAllWhenHalfIsMissingAndGivesUpInTheEnd() {
        assertEquals(Next.ASK_ALL, next(60_000, lastLoud = 50_000, lastProgress = 50_000, have = 20, total = 48))
        assertEquals(Next.GIVE_UP, next(60_000, lastLoud = 50_000, lastProgress = 50_000, have = 46, total = 48, asks = ReceivePolicy.MAX_ASKS))
    }
}
