"""Server-side encoder for the Maane Yashir "fast tone" downlink, rebuilt from the app's decoder (FastText.java, v2.6).

Physical layer (unchanged from Maane Yashir, so the existing receive code works):
  * 8000 Hz mono PCM16.
  * 64 symbols; symbol s = tone LO[s // 8] + tone HI[s % 8]  (6 bits per symbol).
  * symbol length 100 / 120 / 160 samples (12.5 / 15 / 20 ms); the decoder auto-detects which.
  * preamble PRE (12 symbols), then blocks; each block = SYNC (4 symbols) + codeword (60 symbols).
  * codeword = Reed-Solomon RS(60, 52) over GF(64) (poly x^6+x+1), 8 parity symbols (corrects 4 symbol errors).
  * the 52 message symbols = [block index, total blocks, 49 payload symbols, checksum]; checksum = sum((k+1)*m[k]) mod 64.
  * at most 63 blocks per transmission (the index fits in 6 bits).

Payload layers:
  * text mode (Maane Yashir): canonical prefix code over FastText.ALPHA, END symbol terminates.  Kept for compatibility
    and for verifying this encoder against the original decoder.
  * binary mode (Mivzak Yashir): payload symbols carry raw bytes, 6 bits per symbol, MSB first.  The bytes are a
    self-describing segment frame (see wire.py) so length/CRC are known; trailing pad bits are ignored.
"""
from __future__ import annotations

import io
import math
import struct
import wave

RATE = 8000
LO = [500, 700, 900, 1100, 1300, 1500, 1700, 1900]
HI = [2100, 2250, 2400, 2550, 2700, 2850, 3000, 3150]
PRE = [0, 63, 0, 63, 9, 54, 9, 54, 18, 45, 18, 45]
SYNC = [27, 36, 27, 36]
CW = 60
PAR = 8
DATA = 49
MSG = 52
MAX_BLOCKS = 63
SYMBOL_SAMPLES = (100, 120, 160)

ALPHA = " יוהלאמרתבשנדעכחקפםןגסצטזךףץ.,-'\"?!:()/%+0123456789abcdefghijklmnopqrstuvwxyz;=&@#_~$\n"
LENS = [3, 3, 4, 4, 4, 4, 4, 4, 4, 5, 5, 5, 6, 6, 6, 6, 6, 6, 6, 7, 7, 7, 7, 7, 7, 8, 9, 9, 7, 7, 8, 9, 8, 10, 11, 10, 11,
        11, 12, 11, 12, 10, 10, 10, 10, 9, 9, 9, 9, 9, 9, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 12,
        12, 12, 12, 12, 12, 12, 12, 12, 12, 12, 14, 14, 14, 14, 14, 14, 14, 14, 9, 11]
END = len(ALPHA)
assert len(LENS) == END + 1

# ---------------- GF(64) ----------------
EXP = [0] * 128
LOG = [0] * 64
_x = 1
for _i in range(63):
    EXP[_i] = _x
    LOG[_x] = _i
    _x <<= 1
    if _x & 64:
        _x ^= 67
for _i in range(63, 128):
    EXP[_i] = EXP[_i - 63]


def gf_mul(a: int, b: int) -> int:
    if a == 0 or b == 0:
        return 0
    return EXP[LOG[a] + LOG[b]]


def _poly_mul(p: list[int], q: list[int]) -> list[int]:
    r = [0] * (len(p) + len(q) - 1)
    for i, a in enumerate(p):
        for j, b in enumerate(q):
            r[i + j] ^= gf_mul(a, b)
    return r


# generator g(x) = prod_{i=0}^{7} (x - a^i), coefficients highest degree first
GEN = [1]
for _i in range(PAR):
    GEN = _poly_mul(GEN, [1, EXP[_i]])


def rs_encode(msg: list[int]) -> list[int]:
    """Systematic RS: msg (52 symbols) + 8 parity; codeword[0] is the highest-degree coefficient (matches eval() in the app)."""
    assert len(msg) == MSG
    rem = list(msg) + [0] * PAR
    for i in range(len(msg)):
        coef = rem[i]
        if coef:
            for j in range(1, len(GEN)):
                rem[i + j] ^= gf_mul(GEN[j], coef)
    return list(msg) + rem[len(msg):]


def rs_syndromes_ok(cw: list[int]) -> bool:
    for i in range(PAR):
        x = EXP[i % 63]
        acc = cw[0]
        for c in cw[1:]:
            acc = gf_mul(acc, x) ^ c
        if acc:
            return False
    return True


# ---------------- prefix code (text mode) ----------------
def _build_codes() -> dict[int, tuple[int, int]]:
    order = sorted(range(END + 1), key=lambda k: (LENS[k], k))
    codes: dict[int, tuple[int, int]] = {}
    code = 0
    prev = LENS[order[0]]
    for n, k in enumerate(order):
        if n > 0:
            code = (code + 1) << (LENS[k] - prev)
        prev = LENS[k]
        codes[k] = (code, LENS[k])
    return codes


CODES = _build_codes()


def text_to_symbols(text: str) -> list[int]:
    bits: list[int] = []
    for ch in text:
        k = ALPHA.find(ch)
        if k < 0:
            continue  # characters outside the alphabet are dropped (same as FastCode.clean on the app side)
        code, ln = CODES[k]
        bits.extend((code >> (ln - 1 - b)) & 1 for b in range(ln))
    code, ln = CODES[END]
    bits.extend((code >> (ln - 1 - b)) & 1 for b in range(ln))
    return _bits_to_symbols(bits)


def bytes_to_symbols(data: bytes) -> list[int]:
    bits = [(byte >> (7 - b)) & 1 for byte in data for b in range(8)]
    return _bits_to_symbols(bits)


def symbols_to_bytes(syms: list[int], nbytes: int) -> bytes:
    bits = [(s >> (5 - b)) & 1 for s in syms for b in range(6)]
    out = bytearray()
    for i in range(0, min(len(bits) // 8, nbytes)):
        v = 0
        for b in bits[i * 8:(i + 1) * 8]:
            v = (v << 1) | b
        out.append(v)
    return bytes(out)


def _bits_to_symbols(bits: list[int]) -> list[int]:
    while len(bits) % 6:
        bits.append(0)
    return [int("".join(map(str, bits[i:i + 6])), 2) for i in range(0, len(bits), 6)]


def max_payload_bytes() -> int:
    """Largest byte payload that fits one transmission (63 blocks)."""
    return (MAX_BLOCKS * DATA * 6) // 8


# ---------------- framing ----------------
def symbols_to_blocks(payload: list[int]) -> list[list[int]]:
    total = max(1, math.ceil(len(payload) / DATA))
    if total > MAX_BLOCKS:
        raise ValueError(f"payload needs {total} blocks; max {MAX_BLOCKS} per transmission")
    blocks = []
    for idx in range(total):
        data = payload[idx * DATA:(idx + 1) * DATA]
        # filler for the last block: a fixed pseudo-random sequence, not zeros. Long runs of zero symbols in the last
        # block were measured to create a false preamble match in the original decoder (it picks the best match
        # in the whole buffer). The receiver ignores everything after the frame length, so filler is harmless.
        data = data + [(37 * k + 11) % 64 for k in range(DATA - len(data))]
        msg = [idx, total] + data
        checksum = sum((k + 1) * v for k, v in enumerate(msg)) % 64
        blocks.append(rs_encode(msg + [checksum]))
    return blocks


def blocks_to_symbol_stream(blocks: list[list[int]], only: set[int] | None = None) -> list[int]:
    """Full stream: preamble + (SYNC + codeword) for each block. `only` resends a subset (missing blocks)."""
    stream = list(PRE)
    for i, cw in enumerate(blocks):
        if only is not None and i not in only:
            continue
        stream += SYNC + cw
    if only is not None:
        # A resend is short and its blocks were already lost once: send them a second time in the same file.
        for i, cw in enumerate(blocks):
            if i in only:
                stream += SYNC + cw
    return stream


# The phone line cuts roughly the last second of a played file, so every file ends with enough silence to lose.
LEAD_MS, TAIL_MS = 500, 1800


def synth(stream: list[int], sym_samples: int = 120, amplitude: float = 0.42, lead_ms: int = LEAD_MS, tail_ms: int = TAIL_MS) -> bytes:
    """Render symbols to PCM16 little-endian samples (no header)."""
    if sym_samples not in SYMBOL_SAMPLES:
        raise ValueError("symbol length must be one of %s" % (SYMBOL_SAMPLES,))
    ramp = max(4, sym_samples // 10)
    out = bytearray()
    out += b"\x00\x00" * (RATE * lead_ms // 1000)
    a = amplitude * 32767
    for s in stream:
        f1, f2 = LO[s // 8], HI[s % 8]
        w1, w2 = 2 * math.pi * f1 / RATE, 2 * math.pi * f2 / RATE
        for n in range(sym_samples):
            env = 1.0
            if n < ramp:
                env = 0.5 - 0.5 * math.cos(math.pi * n / ramp)
            elif n >= sym_samples - ramp:
                env = 0.5 - 0.5 * math.cos(math.pi * (sym_samples - 1 - n) / ramp)
            v = a * env * (math.sin(w1 * n) + math.sin(w2 * n)) / 2
            out += struct.pack("<h", int(max(-32767, min(32767, v))))
    out += b"\x00\x00" * (RATE * tail_ms // 1000)
    return bytes(out)


def to_wav(pcm: bytes) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm)
    return buf.getvalue()


def duration_seconds(n_symbols: int, sym_samples: int = 120) -> float:
    return n_symbols * sym_samples / RATE + (LEAD_MS + TAIL_MS) / 1000


def encode_text_wav(text: str, sym_samples: int = 120) -> bytes:
    return to_wav(synth(blocks_to_symbol_stream(symbols_to_blocks(text_to_symbols(text))), sym_samples))


def encode_bytes_wav(data: bytes, sym_samples: int = 120, only: set[int] | None = None) -> bytes:
    blocks = symbols_to_blocks(bytes_to_symbols(data))
    return to_wav(synth(blocks_to_symbol_stream(blocks, only), sym_samples))
