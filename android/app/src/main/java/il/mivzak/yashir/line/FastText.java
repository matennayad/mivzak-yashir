

package il.mivzak.yashir.line;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashMap;
import java.util.Iterator;
import java.util.List;
import java.util.Map;

/**
 * Fast-tone receiver. Taken from Maane Yashir 2.6 (il.kavshirim.ai.FastText) without changes to the
 * physical layer (tones, symbol timing, preamble/sync, RS(60,52) over GF(64), block framing), so the
 * line side is identical to the one Maane Yashir already decodes. Changes for Mivzak Yashir:
 * the result exposes the raw payload symbols as bytes (binary segments) instead of decoding text.
 */
public final class FastText {
    static final int[] TONE_LO = {500, 700, 900, 1100, 1300, 1500, 1700, 1900};
    static final int[] TONE_HI = {2100, 2250, 2400, 2550, 2700, 2850, 3000, 3150};
    static final String ALPHA = " יוהלאמרתבשנדעכחקפםןגסצטזךףץ.,-'\"?!:()/%+0123456789abcdefghijklmnopqrstuvwxyz;=&@#_~$\n";
    static final int BLOCK = 64;
    static final int CW = 60;
    static final int DATA = 49;
    private static final Map<Long, Integer> DEC;
    static final int END;
    private static final int[] EXP;
    static final int[] LENS;
    private static final int[] LOG;
    static final int PAR = 8;
    static final int RATE = 8000;
    static final int[] SYNC;

    static {
        LENS = new int[]{3, 3, 4, 4, 4, 4, 4, 4, 4, 5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 7, 7, 7, 7, 7, 7, PAR, 9, 9, 7, 7, PAR, 9, PAR, 10, 11, 10, 11, 11, 12, 11, 12, 10, 10, 10, 10, 9, 9, 9, 9, 9, 9, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 14, 14, 14, 14, 14, 14, 14, 14, 9, 11};
        END = ALPHA.length();
        SYNC = new int[]{27, 36, 27, 36};
        DEC = new HashMap();
        Integer[] numArr = new Integer[LENS.length];
        for (int i = 0; i < numArr.length; i++) {
            numArr[i] = Integer.valueOf(i);
        }
        Arrays.sort(numArr, (a, b) -> cmpLens(a, b));
        long j = 0;
        int i2 = LENS[numArr[0].intValue()];
        for (int i3 = 0; i3 < numArr.length; i3++) {
            int intValue = numArr[i3].intValue();
            if (i3 > 0) {
                j = (j + 1) << (LENS[intValue] - i2);
            }
            i2 = LENS[intValue];
            DEC.put(Long.valueOf((j << 5) | LENS[intValue]), Integer.valueOf(intValue));
        }
        EXP = new int[128];
        LOG = new int[BLOCK];
        int i4 = 1;
        for (int i5 = 0; i5 < 63; i5++) {
            EXP[i5] = i4;
            LOG[i4] = i5;
            i4 <<= 1;
            if ((i4 & BLOCK) != 0) {
                i4 ^= 67;
            }
        }
        for (int i6 = 63; i6 < 128; i6++) {
            EXP[i6] = EXP[i6 - 63];
        }
    }

    static /* synthetic */ int cmpLens(Integer num, Integer num2) {
        return LENS[num.intValue()] != LENS[num2.intValue()] ? LENS[num.intValue()] - LENS[num2.intValue()] : num.intValue() - num2.intValue();
    }

    private FastText() {
    }

    static String decodeSyms(List<Integer> list) {
        StringBuilder sb = new StringBuilder();
        long j = 0;
        int i = 0;
        Iterator<Integer> it = list.iterator();
        while (true) {
            int i2 = i;
            if (it.hasNext()) {
                int intValue = it.next().intValue();
                i = i2;
                for (int i3 = 5; i3 >= 0; i3--) {
                    j = (j << 1) | ((intValue >> i3) & 1);
                    int i4 = i + 1;
                    Integer num = DEC.get(Long.valueOf((j << 5) | i4));
                    if (num != null) {
                        if (num.intValue() == END) {
                            return sb.toString();
                        }
                        sb.append(ALPHA.charAt(num.intValue()));
                        j = 0;
                        i = 0;
                    } else {
                        if (i4 > 14) {
                            return sb.toString();
                        }
                        i = i4;
                    }
                }
            } else {
                return sb.toString();
            }
        }
    }

    private static int mul(int i, int i2) {
        return (i == 0 || i2 == 0) ? 0 : EXP[LOG[i] + LOG[i2]];
    }

    private static int div(int i, int i2) {
        return i == 0 ? 0 : EXP[(((LOG[i] - LOG[i2]) % 63) + 63) % 63];
    }

    private static int pow(int i) {
        return EXP[((i % 63) + 63) % 63];
    }

    private static int eval(int[] iArr, int i) {
        int i2 = iArr[0];
        for (int i3 = 1; i3 < iArr.length; i3++) {
            i2 = mul(i2, i) ^ iArr[i3];
        }
        return i2;
    }

    private static int[] scale(int[] iArr, int i) {
        int[] iArr2 = new int[iArr.length];
        for (int i2 = 0; i2 < iArr.length; i2++) {
            iArr2[i2] = mul(iArr[i2], i);
        }
        return iArr2;
    }

    private static int[] add(int[] iArr, int[] iArr2) {
        int[] iArr3 = new int[Math.max(iArr.length, iArr2.length)];
        for (int i = 0; i < iArr.length; i++) {
            iArr3[(iArr3.length + i) - iArr.length] = iArr[i];
        }
        for (int i2 = 0; i2 < iArr2.length; i2++) {
            int length = (iArr3.length + i2) - iArr2.length;
            iArr3[length] = iArr3[length] ^ iArr2[i2];
        }
        return iArr3;
    }

    private static int[] pmul(int[] iArr, int[] iArr2) {
        int[] iArr3 = new int[(iArr.length + iArr2.length) - 1];
        for (int i = 0; i < iArr.length; i++) {
            for (int i2 = 0; i2 < iArr2.length; i2++) {
                int i3 = i + i2;
                iArr3[i3] = iArr3[i3] ^ mul(iArr[i], iArr2[i2]);
            }
        }
        return iArr3;
    }

    static int[] rsDecode(int[] iArr) {
        return rsDecode(iArr, PAR / 2);
    }

    /** Null when more than [maxErrors] symbols had to be corrected. */
    static int[] rsDecode(int[] iArr, int maxErrors) {
        int[] iArr2;
        int[] iArr3 = (int[]) iArr.clone();
        int length = iArr3.length;
        int[] iArr4 = new int[PAR];
        boolean z = false;
        int i = 0;
        while (true) {
            int i2 = i;
            if (i2 >= PAR) {
                break;
            }
            iArr4[i2] = eval(iArr3, pow(i2));
            z |= iArr4[i2] != 0;
            i = i2 + 1;
        }
        if (z) {
            int[] iArr5 = new int[9];
            System.arraycopy(iArr4, 0, iArr5, 1, PAR);
            int[] iArr6 = {1};
            int i3 = 0;
            int[] iArr7 = {1};
            while (i3 < PAR) {
                int i4 = i3 + 1;
                int i5 = iArr5[i4];
                for (int i6 = 1; i6 < iArr6.length; i6++) {
                    i5 ^= mul(iArr6[(iArr6.length - 1) - i6], iArr5[i4 - i6]);
                }
                int[] copyOf = Arrays.copyOf(iArr7, iArr7.length + 1);
                if (i5 != 0) {
                    if (copyOf.length > iArr6.length) {
                        iArr2 = scale(copyOf, i5);
                        copyOf = scale(iArr6, div(1, i5));
                    } else {
                        iArr2 = iArr6;
                    }
                    iArr6 = add(iArr2, scale(copyOf, i5));
                }
                i3++;
                iArr7 = copyOf;
            }
            int i7 = 0;
            while (i7 < iArr6.length - 1 && iArr6[i7] == 0) {
                i7++;
            }
            int[] copyOfRange = Arrays.copyOfRange(iArr6, i7, iArr6.length);
            int length2 = copyOfRange.length - 1;
            if (length2 > maxErrors) {
                return null;
            }
            int[] iArr8 = new int[copyOfRange.length];
            for (int i8 = 0; i8 < copyOfRange.length; i8++) {
                iArr8[i8] = copyOfRange[(copyOfRange.length - 1) - i8];
            }
            ArrayList arrayList = new ArrayList();
            for (int i9 = 0; i9 < length; i9++) {
                if (eval(iArr8, pow(i9)) == 0) {
                    arrayList.add(Integer.valueOf((length - 1) - i9));
                }
            }
            if (arrayList.size() != length2) {
                return null;
            }
            int[] iArr9 = {1};
            int[] iArr10 = new int[length2];
            for (int i10 = 0; i10 < length2; i10++) {
                iArr10[i10] = pow((length - 1) - ((Integer) arrayList.get(i10)).intValue());
                iArr9 = pmul(iArr9, add(new int[]{1}, new int[]{iArr10[i10], 0}));
            }
            int[] iArr11 = new int[PAR];
            for (int i11 = 0; i11 < PAR; i11++) {
                iArr11[i11] = iArr4[7 - i11];
            }
            int[] pmul = pmul(iArr11, iArr9);
            int[] copyOfRange2 = Arrays.copyOfRange(pmul, pmul.length - iArr9.length, pmul.length);
            int i12 = 0;
            while (i12 < length2) {
                int div = div(1, iArr10[i12]);
                int i13 = 1;
                int i14 = 0;
                while (i14 < length2) {
                    int mul = i14 != i12 ? mul(i13, mul(div, iArr10[i14]) ^ 1) : i13;
                    i14++;
                    i13 = mul;
                }
                if (i13 == 0) {
                    return null;
                }
                int intValue = ((Integer) arrayList.get(i12)).intValue();
                iArr3[intValue] = div(eval(copyOfRange2, div), i13) ^ iArr3[intValue];
                i12++;
            }
            for (int i15 = 0; i15 < PAR; i15++) {
                if (eval(iArr3, pow(i15)) != 0) {
                    return null;
                }
            }
        }
        return Arrays.copyOf(iArr3, length - 8);
    }

    static int[] blockDecode(int[] iArr) {
        return blockDecode(iArr, PAR / 2);
    }

    static int[] blockDecode(int[] iArr, int maxErrors) {
        int[] rsDecode = rsDecode(iArr, maxErrors);
        if (rsDecode == null) {
            return null;
        }
        int i = 0;
        for (int i2 = 0; i2 < rsDecode.length - 1; i2++) {
            i += (i2 + 1) * rsDecode[i2];
        }
        if (i % BLOCK != rsDecode[rsDecode.length - 1] || rsDecode[1] == 0 || rsDecode[0] >= rsDecode[1]) {
            return null;
        }
        return Arrays.copyOf(rsDecode, rsDecode.length - 1);
    }

    public static final class Result {
        public int[][] blocks;
        public boolean complete;
        public int total;
        public String text = "";
        /** missing block indices, two digits each: exactly what is sent back as "4<missing>#" */
        public String missing = "";

        /** Payload bytes (6 bits per symbol, MSB first) of the blocks received so far, in order, up to the first hole. */
        public byte[] bytes() {
            java.io.ByteArrayOutputStream out = new java.io.ByteArrayOutputStream();
            if (blocks == null) return out.toByteArray();
            int acc = 0, nbits = 0;
            for (int i = 0; i < total; i++) {
                if (blocks[i] == null) break;
                for (int v : blocks[i]) {
                    acc = (acc << 6) | (v & 63);
                    nbits += 6;
                    if (nbits >= 8) { nbits -= 8; out.write((acc >> nbits) & 0xFF); }
                }
            }
            return out.toByteArray();
        }

        /** Keep good blocks, fill holes from a later (partial) transmission - Talk.merge() in Maane Yashir. */
        public static Result merge(Result base, Result add) {
            if (add == null || add.blocks == null) return base;
            if (base == null || base.blocks == null) return add;
            // Different sizes: one of them is a false decode. Keep the one with more blocks.
            if (base.total != add.total) return count(add) >= count(base) ? add : base;
            for (int i = 0; i < add.total; i++) if (base.blocks[i] == null) base.blocks[i] = add.blocks[i];
            return FastText.decode(new short[0], 0, base);
        }

        Result() {
        }
    }

    private static double goertzel(short[] sArr, int i, int i2, double d) {
        double cos = 2.0d * Math.cos((6.283185307179586d * d) / 8000.0d);
        double d2 = 0.0d;
        double d3 = 0.0d;
        int i3 = i;
        while (i3 < i + i2) {
            double d4 = (sArr[i3] + (cos * d2)) - d3;
            i3++;
            d3 = d2;
            d2 = d4;
        }
        return ((d2 * d2) + (d3 * d3)) - (d3 * (d2 * cos));
    }

    private static double match(short[] sArr, int i, int i2, int i3, int[] iArr) {
        int i4 = i3 / PAR;
        int i5 = i3 - (i4 * 2);
        if (i2 < 0 || (iArr.length * i3) + i2 > i) {
            return 0.0d;
        }
        double d = 0.0d;
        double d2 = 1.0E-9d;
        for (int i6 = 0; i6 < iArr.length; i6++) {
            int i7 = (i6 * i3) + i2 + i4;
            d += goertzel(sArr, i7, i5, TONE_LO[iArr[i6] / PAR]) + goertzel(sArr, i7, i5, TONE_HI[iArr[i6] % PAR]);
            for (int i8 = i7; i8 < i7 + i5; i8++) {
                d2 += sArr[i8] * sArr[i8];
            }
        }
        return ((2.0d * d) / i5) / d2;
    }

    private static int best(short[] sArr, int i, int i2, int i3, int i4, int[] iArr, double d) {
        int i5 = -1;
        int max = Math.max(1, i4 / 4);
        double d2 = 0.0d;
        int min = Math.min(i3, i - (iArr.length * i4));
        int max2 = Math.max(0, i2);
        while (max2 <= min) {
            double match = match(sArr, i, max2, i4, iArr);
            if (match > d2) {
                i5 = max2;
            } else {
                match = d2;
            }
            max2 += max;
            d2 = match;
        }
        if (i5 < 0 || d2 < d) {
            return -1;
        }
        int i6 = i5 - max;
        int i7 = i5;
        while (i6 <= i5 + max) {
            double match2 = match(sArr, i, i6, i4, iArr);
            if (match2 > d2) {
                i7 = i6;
            } else {
                match2 = d2;
            }
            i6++;
            d2 = match2;
        }
        return i7;
    }

    private static double sym(short[] sArr, int i, int i2, int i3, int[] iArr) {
        int i4 = i3 / PAR;
        int i5 = i3 - (i4 * 2);
        if (i2 < 0 || i2 + i3 > i) {
            iArr[0] = 0;
            return 0.0d;
        }
        int i6 = 0;
        int i7 = 0;
        double d = -1.0d;
        double d2 = -1.0d;
        double d3 = 1.0E-9d;
        int i8 = 0;
        while (i8 < PAR) {
            double goertzel = goertzel(sArr, i2 + i4, i5, TONE_LO[i8]);
            double goertzel2 = goertzel(sArr, i2 + i4, i5, TONE_HI[i8]);
            if (goertzel > d) {
                i6 = i8;
            } else {
                goertzel = d;
            }
            if (goertzel2 > d2) {
                i7 = i8;
            } else {
                goertzel2 = d2;
            }
            i8++;
            d2 = goertzel2;
            d = goertzel;
        }
        for (int i9 = i2 + i4; i9 < i2 + i4 + i5; i9++) {
            d3 += sArr[i9] * sArr[i9];
        }
        iArr[0] = (i6 * PAR) + i7;
        return ((2.0d * (d2 + d)) / i5) / d3;
    }

    private static int readCw(short[] sArr, int i, int i2, int i3, int[] iArr, double[] dArr, int i4) {
        int[] iArr2 = new int[1];
        int i5 = 0;
        int max = Math.max(2, i3 / PAR);
        while (true) {
            int i6 = i5;
            if (i4 < CW) {
                int i7 = (i4 * i3) + i2 + i6;
                int i8 = 0;
                double d = -1.0d;
                int i9 = -2;
                while (i9 <= 2) {
                    double sym = sym(sArr, i, i7 + i9, i3, iArr2);
                    if (sym > d) {
                        i8 = i9;
                    } else {
                        sym = d;
                    }
                    i9++;
                    d = sym;
                }
                i5 = Math.max(-max, Math.min(max, i6 + i8));
                dArr[i4] = sym(sArr, i, (i4 * i3) + i2 + i5, i3, iArr2);
                iArr[i4] = iArr2[0];
                i4++;
            } else {
                return (i3 * CW) + i2 + i6;
            }
        }
    }

    static int[] findStart(short[] sArr, int i) {
        double match;
        int[] iArr = {0, 63, 0, 63, 9, 54, 9, 54, 18, 45, 18, 45};
        int i2 = 0;
        int i3 = -1;
        double d = 0.0d;
        int[] iArr2 = {100, 120, 160};
        int length = iArr2.length;
        int i4 = 0;
        while (i4 < length) {
            int i5 = iArr2[i4];
            int best = best(sArr, i, 0, i, i5, iArr, 0.35d);
            if (best < 0) {
                match = d;
                best = i3;
                i5 = i2;
            } else {
                match = match(sArr, i, best, i5, iArr);
                if (match <= d) {
                    match = d;
                    best = i3;
                    i5 = i2;
                }
            }
            i4++;
            d = match;
            i3 = best;
            i2 = i5;
        }
        if (i3 < 0) {
            return null;
        }
        return new int[]{i2, (iArr.length * n0(i2)) + i3};
    }

    private static int n0(int i) {
        return i;
    }

    /**
     * Mivzak Yashir: the capture can hold more than one start signal (the tail of the previous file, or data that
     * happens to look like one). The single strongest is not always the right one, so try the few strongest and keep
     * what decodes best; later transmissions with the same block count fill its holes.
     */
    public static Result decode(short[] sArr, int i, Result result) {
        if (result == null) {
            result = new Result();
        }
        if (i <= 0) {
            return finish(result);
        }
        List<int[]> starts = findStarts(sArr, i);
        Result win = null;
        int winHave = 0;
        int winAt = 0;
        List<int[]> ats = new ArrayList<>();
        List<Result> rs = new ArrayList<>();
        for (int[] st : starts) {
            Result r = decodeFrom(sArr, i, st[0], st[1], new Result());
            int have = count(r);
            rs.add(r);
            ats.add(st);
            if (have > winHave) {
                winHave = have;
                win = r;
                winAt = st[1];
            }
            // Nearly everything that was sent so far is decoded: no need to try weaker start signals.
            if (r.complete || have > 0 && have >= (i - st[1]) / (BLOCK * st[0]) - 2) break;
        }
        if (win == null) {
            return finish(result);
        }
        for (int k = 0; k < rs.size(); k++) {
            Result r = rs.get(k);
            if (r == win || r.blocks == null || r.total != win.total || ats.get(k)[1] < winAt) continue;
            for (int b = 0; b < win.total; b++) if (win.blocks[b] == null) win.blocks[b] = r.blocks[b];
        }
        if (result.blocks == null || result.total != win.total) {
            result.total = win.total;
            result.blocks = new int[win.total][];
        }
        for (int b = 0; b < win.total; b++) if (win.blocks[b] != null) result.blocks[b] = win.blocks[b];
        return finish(result);
    }

    private static int count(Result r) {
        int n = 0;
        if (r != null && r.blocks != null) for (int[] b : r.blocks) if (b != null) n++;
        return n;
    }

    /** Up to 6 start signals (any speed), strongest first: {symbolSamples, dataStart}. */
    static List<int[]> findStarts(short[] sArr, int i) {
        int[] pre = {0, 63, 0, 63, 9, 54, 9, 54, 18, 45, 18, 45};
        List<double[]> cands = new ArrayList<>();
        // A faint tail or line noise can look like a perfect start signal once normalised: ignore quiet stretches.
        double[] sq = new double[i + 1];
        for (int k = 0; k < i; k++) sq[k + 1] = sq[k] + (double) sArr[k] * sArr[k];
        for (int sym : new int[]{100, 120, 160}) {
            int step = Math.max(1, sym / 4);
            int gap = pre.length * sym;
            int last = i - (pre.length * sym);
            double runBest = 0;
            int runAt = -1;
            for (int p = 0; p <= last; p += step) {
                double ms = (sq[p + gap] - sq[p]) / gap;
                double v = ms < 250.0 * 250.0 ? 0 : match(sArr, i, p, sym, pre);
                if (runAt >= 0 && p - runAt > gap) {
                    if (runBest >= 0.35d) cands.add(new double[]{runBest, sym, runAt});
                    runBest = 0;
                    runAt = -1;
                }
                if (v > runBest) {
                    runBest = v;
                    runAt = p;
                }
            }
            if (runAt >= 0 && runBest >= 0.35d) cands.add(new double[]{runBest, sym, runAt});
        }
        cands.sort((x, y) -> Double.compare(y[0], x[0]));
        List<int[]> out = new ArrayList<>();
        for (double[] c : cands) {
            if (out.size() >= 6) break;
            int sym = (int) c[1];
            int at = (int) c[2];
            int step = Math.max(1, sym / 4);
            int fine = best(sArr, i, at - step, at + step, sym, pre, 0.35d);
            if (fine < 0) fine = at;
            out.add(new int[]{sym, (pre.length * sym) + fine});
        }
        return out;
    }

    private static Result decodeFrom(short[] sArr, int i, int i2, int i3, Result result) {
        int[] iArr = new int[CW];
        double[] dArr = new double[CW];
        Map<Integer, int[][]> bySize = new HashMap<>();
        int i4 = 0;
        int i5 = i3;
        while ((i2 * BLOCK) + i5 <= i && i4 < 12) {
            int best = best(sArr, i, (i5 - (i2 * 2)) - (i2 / 2), (i2 * 2) + i5 + (i2 / 2), i2, SYNC, 0.3d);
            if (best < 0) {
                // The line can drop or stretch a fraction of a second: look for the next sync over a whole block.
                best = best(sArr, i, i5, i5 + (i2 * BLOCK), i2, SYNC, 0.6d);
            }
            if (best < 0) {
                i4++;
                i5 = (i2 * BLOCK) + i5;
            } else {
                int length = best + (SYNC.length * i2);
                int readCw = readCw(sArr, i, length, i2, iArr, dArr, 0);
                int[] blockDecode = blockDecode(iArr);
                if (blockDecode == null) {
                    int i6 = 1;
                    int[] iArr2 = blockDecode;
                    int i7 = readCw;
                    while (i6 >= -1 && iArr2 == null) {
                        int[] iArr3 = new int[CW];
                        double[] dArr2 = new double[CW];
                        int i8 = 0;
                        double d = -1.0d;
                        int[] iArr4 = new int[1];
                        int i9 = -4;
                        while (i9 <= 4) {
                            double d2 = 0.0d;
                            for (int i10 = 54; i10 < CW; i10++) {
                                d2 += sym(sArr, i, (i10 * i2) + length + (i6 * 160) + i9, i2, iArr4);
                            }
                            if (d2 > d) {
                                i8 = i9;
                            } else {
                                d2 = d;
                            }
                            i9++;
                            d = d2;
                        }
                        int readCw2 = readCw(sArr, i, (i6 * 160) + length + i8, i2, iArr3, dArr2, 0);
                        int[] iArr5 = new int[CW];
                        int i11 = i7;
                        for (int i12 = 1; i12 < CW && iArr2 == null; i12++) {
                            System.arraycopy(iArr, 0, iArr5, 0, i12);
                            System.arraycopy(iArr3, i12, iArr5, i12, 60 - i12);
                            iArr2 = blockDecode(iArr5, 2); // ~120 splices are tried: a heavily corrected one is probably a wrong block
                            if (iArr2 != null) {
                                i11 = readCw2;
                            }
                        }
                        i6 -= 2;
                        i7 = i11;
                    }
                    blockDecode = iArr2;
                    readCw = i7;
                }
                if (blockDecode != null) {
                    // A wrong block may claim another size: it must not erase the good ones. The size most blocks agree on wins.
                    int[][] same = bySize.computeIfAbsent(blockDecode[1], k -> new int[k][]);
                    if (same[blockDecode[0]] == null) same[blockDecode[0]] = Arrays.copyOfRange(blockDecode, 2, blockDecode.length);
                }
                int max = Math.max(readCw, ((i2 * BLOCK) + best) - i2);
                i4 = 0;
                i5 = max;
            }
        }
        int most = 0;
        for (Map.Entry<Integer, int[][]> e : bySize.entrySet()) {
            int n = 0;
            for (int[] x : e.getValue()) if (x != null) n++;
            if (n > most) {
                most = n;
                result.total = e.getKey();
                result.blocks = e.getValue();
            }
        }
        return finish(result);
    }

    private static Result finish(Result result) {
        if (result.blocks == null) {
            result.text = "";
            result.missing = "";
            result.complete = false;
        } else {
            ArrayList arrayList = new ArrayList();
            StringBuilder sb = new StringBuilder();
            boolean z = false;
            for (int i = 0; i < result.total; i++) {
                if (result.blocks[i] == null) {
                    sb.append(String.format("%02d", Integer.valueOf(i)));
                    z = true;
                } else if (!z) {
                    int[] iArr = result.blocks[i];
                    int length = iArr.length;
                    for (int i2 = 0; i2 < length; i2++) {
                        arrayList.add(Integer.valueOf(iArr[i2]));
                    }
                }
            }
            result.missing = sb.toString();
            result.complete = sb.length() == 0;
        }
        return result;
    }
}
