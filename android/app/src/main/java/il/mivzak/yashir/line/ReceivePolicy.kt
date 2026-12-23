package il.mivzak.yashir.line

/**
 * What to do after each decoding attempt while a transmission is being received. No Android here, so it is unit-tested,
 * including with recordings of real failed calls (ReceivePolicyTest).
 */
object ReceivePolicy {
    enum class Next { WAIT, ASK_MISSING, ASK_ALL, GIVE_UP }

    const val MAX_ASKS = 6

    /**
     * @param snapshotAt when the decoded sound was taken; decoding takes seconds on a phone, so "quiet" must be judged
     *   by the sound that was decoded, not by the clock when the decoding ended
     * @param askedAt when the capture for the last command began
     * @param heard sound arrived since then
     * @param lastProgress the last time a new block was decoded (or askedAt)
     * @param asks how many times blocks of this segment were already asked for
     */
    fun next(now: Long, snapshotAt: Long, askedAt: Long, heard: Boolean, lastLoud: Long, lastProgress: Long,
             have: Int, total: Int, asks: Int): Next {
        val quietFor = snapshotAt - lastLoud
        val due = when {
            // Nothing arrived yet: the answer can take 8-12 s (server + line). The server repeats by itself after 25 s.
            !heard -> now - askedAt > 32000
            // Sound came and ended but nothing in it could be decoded.
            have == 0 -> quietFor > 4000 || now - askedAt > 100000
            // The file ended with damaged blocks, or (noisy room) nothing new for 20 s.
            else -> (quietFor > 2500 && now - lastProgress > 3000) || now - lastProgress > 20000
        }
        if (!due) return Next.WAIT
        if (asks >= MAX_ASKS) return Next.GIVE_UP
        // Resent blocks are sent twice, so from half the segment on, the whole segment is shorter (and needs no long keying).
        return if (have == 0 || (total - have) * 2 >= total) Next.ASK_ALL else Next.ASK_MISSING
    }
}
