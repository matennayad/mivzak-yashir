"""Mivzak Yashir wire format (protocol version 1).

Edition -> independent, verifiable SEGMENTS. Each segment fits ONE fast-tone transmission (<= 63 RS blocks, 2315 bytes),
holds whole articles (or a whole magazine section), and can be decoded alone - so the app can show articles while the
download continues, resume after a disconnect, and re-request only a damaged segment.

Text coding: HB1 (lossless single-byte Hebrew transcoding) -> raw DEFLATE with a preset dictionary.
Measured on real Hebrew news segments (docs/MEASUREMENTS.md): 3.37 bits/char, vs 3.75 for zstd+dict on UTF-8,
4.02 for deflate+dict on UTF-8 and 4.52 for the Maane Yashir text-mode prefix code.  DEFLATE is built into Android
(java.util.zip.Inflater.setDictionary), so the app needs no native library.

Segment frame (big-endian):
  0  2  magic 'MY'
  2  1  protocol version (1)
  3  1  part: 0 manifest, 1 news, 2 magazine
  4  4  edition number (uint32)
  8  2  segment index
  10 2  segment count
  12 1  codec: 1 = HB1+DEFLATE+dict v1, 0 = raw UTF-8
  13 2  payload length
  15 4  CRC32 of the decompressed payload
  19 .. payload
"""
from __future__ import annotations

import json
import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from .fasttone import max_payload_bytes

PROTOCOL_VERSION = 1
MAGIC = b"MY"
HEADER = struct.Struct(">2sBBIHHBHI")
MAX_SEGMENT = max_payload_bytes()  # 2315
MAX_PAYLOAD = MAX_SEGMENT - HEADER.size

PART_MANIFEST, PART_NEWS, PART_MAGAZINE, PART_CONTROL = 0, 1, 2, 3
CODEC_RAW, CODEC_HB1_DEFLATE = 0, 1

# ---------------- HB1: lossless single-byte Hebrew ----------------
# 0x00-0x7F ASCII; 0xE0-0xFA Hebrew letters א..ת; 0x80-0x9F common punctuation; 0xFF = escape followed by UTF-8 bytes.
_EXTRA = ["״", "׳", "–", "—", "…", "₪", "“", "”", "‘", "’", "«", "»", "•", "·", "°", "%", "\u200f", "\u200e", "\u00a0", "€", "$", "×"]
_EXTRA = [c for c in _EXTRA if ord(c) > 0x7F]
_ENC = {chr(0x05D0 + i): 0xE0 + i for i in range(27)}
_ENC.update({c: 0x80 + i for i, c in enumerate(_EXTRA)})
_DEC = {v: k for k, v in _ENC.items()}
ESC = 0xFF


def hb1_encode(text: str) -> bytes:
    out = bytearray()
    for ch in text:
        o = ord(ch)
        if o < 0x80:
            out.append(o)
        elif ch in _ENC:
            out.append(_ENC[ch])
        else:
            out.append(ESC)
            out += ch.encode("utf-8")
    return bytes(out)


def hb1_decode(data: bytes) -> str:
    out = []
    i = 0
    n = len(data)
    while i < n:
        b = data[i]
        if b < 0x80:
            out.append(chr(b))
            i += 1
        elif b == ESC:
            lead = data[i + 1]
            ln = 1 if lead < 0x80 else 2 if lead < 0xE0 else 3 if lead < 0xF0 else 4
            out.append(data[i + 1:i + 1 + ln].decode("utf-8"))
            i += 1 + ln
        else:
            out.append(_DEC.get(b, "\ufffd"))
            i += 1
    return "".join(out)


# ---------------- preset dictionary ----------------
DICT_PATH = Path(__file__).with_name("hb1_dict_v1.bin")


def load_dict() -> bytes:
    return DICT_PATH.read_bytes() if DICT_PATH.exists() else b""


def build_dict(sample_texts: list[str], size: int = 32768) -> bytes:
    """Most-recent-wins: DEFLATE looks back from the end, so frequent material goes last."""
    joined = hb1_encode("\n".join(sample_texts))
    return joined[-size:]


def compress(text: str, zdict: bytes | None = None) -> bytes:
    zdict = load_dict() if zdict is None else zdict
    co = zlib.compressobj(9, zlib.DEFLATED, -15, 9, zlib.Z_DEFAULT_STRATEGY, zdict) if zdict else zlib.compressobj(9, zlib.DEFLATED, -15)
    data = hb1_encode(text)
    return co.compress(data) + co.flush()


def decompress(blob: bytes, zdict: bytes | None = None) -> str:
    zdict = load_dict() if zdict is None else zdict
    do = zlib.decompressobj(-15, zdict=zdict) if zdict else zlib.decompressobj(-15)
    return hb1_decode(do.decompress(blob) + do.flush())


# ---------------- segments ----------------
@dataclass
class Segment:
    part: int
    index: int
    count: int
    edition_no: int
    payload: bytes   # compressed
    crc: int         # of the uncompressed HB1 bytes
    codec: int = CODEC_HB1_DEFLATE

    def to_bytes(self) -> bytes:
        return HEADER.pack(MAGIC, PROTOCOL_VERSION, self.part, self.edition_no, self.index, self.count, self.codec,
                           len(self.payload), self.crc) + self.payload


def parse_segment(data: bytes, zdict: bytes | None = None) -> tuple[dict, object]:
    """Validate and decode one segment -> (header, json object). Raises ValueError on any corruption."""
    if len(data) < HEADER.size:
        raise ValueError("short segment")
    magic, ver, part, ed, idx, cnt, codec, ln, crc = HEADER.unpack_from(data)
    if magic != MAGIC or ver != PROTOCOL_VERSION:
        raise ValueError("bad magic/version")
    payload = data[HEADER.size:HEADER.size + ln]
    if len(payload) != ln or idx >= cnt:
        raise ValueError("bad length/index")
    if codec == CODEC_HB1_DEFLATE:
        zdict = load_dict() if zdict is None else zdict
        do = zlib.decompressobj(-15, zdict=zdict) if zdict else zlib.decompressobj(-15)
        raw = do.decompress(payload) + do.flush()
    else:
        raw = payload
    if zlib.crc32(raw) & 0xFFFFFFFF != crc:
        raise ValueError("crc mismatch")
    text = hb1_decode(raw) if codec == CODEC_HB1_DEFLATE else raw.decode("utf-8")
    return {"part": part, "edition_no": ed, "index": idx, "count": cnt}, json.loads(text)


def _make(part: int, obj, edition_no: int, zdict: bytes) -> tuple[bytes, int, int]:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    raw = hb1_encode(text)
    co = zlib.compressobj(9, zlib.DEFLATED, -15, 9, zlib.Z_DEFAULT_STRATEGY, zdict) if zdict else zlib.compressobj(9, zlib.DEFLATED, -15)
    comp = co.compress(raw) + co.flush()
    return comp, zlib.crc32(raw) & 0xFFFFFFFF, len(raw)


def split_article(article: dict, zdict: bytes, edition_no: int) -> list[dict]:
    """An article too big for one segment is split into continuation parts (same id, part k of n)."""
    comp, _, _ = _make(PART_NEWS, [article], edition_no, zdict)
    if len(comp) <= MAX_PAYLOAD:
        return [article]
    body = article.get("body", [])
    n = 2
    while True:
        per = max(1, -(-len(body) // n))
        parts = []
        for k in range(n):
            chunk = body[k * per:(k + 1) * per]
            if not chunk:
                continue
            p = dict(article) if k == 0 else {"id": article["id"], "cont": True}
            p["body"] = chunk
            p["part"] = [k + 1, n]
            parts.append(p)
        if all(len(_make(PART_NEWS, [p], edition_no, zdict)[0]) <= MAX_PAYLOAD for p in parts):
            return parts
        n += 1


def pack_items(part: int, items: list[dict], edition_no: int, zdict: bytes | None = None) -> list[tuple[list[dict], bytes, int]]:
    """Greedy: put as many whole items as fit into each segment. Returns [(items, compressed, crc)]."""
    zdict = load_dict() if zdict is None else zdict
    units: list[dict] = []
    for it in items:
        units.extend(split_article(it, zdict, edition_no))
    out = []
    cur: list[dict] = []
    last = None
    for u in units:
        trial = cur + [u]
        comp, crc, _ = _make(part, trial, edition_no, zdict)
        if len(comp) <= MAX_PAYLOAD:
            cur, last = trial, (comp, crc)
        else:
            if cur:
                out.append((cur, *last))
            comp, crc, _ = _make(part, [u], edition_no, zdict)
            cur, last = [u], (comp, crc)
    if cur:
        out.append((cur, *last))
    return out


def build_segments(edition: dict, zdict: bytes | None = None) -> list[Segment]:
    """Manifest first, then news, then magazine (so news can be read before the magazine arrives)."""
    zdict = load_dict() if zdict is None else zdict
    no = int(edition["no"])
    news_items = edition.get("news", {}).get("articles", [])
    mag_items = []
    for sec in edition.get("magazine", {}).get("sections", []):
        for i, it in enumerate(sec["items"]):
            mag_items.append({**it, "sec": sec["key"], "secTitle": sec["title"], "secIdx": i})
    news_packs = pack_items(PART_NEWS, news_items, no, zdict) if news_items else []
    mag_packs = pack_items(PART_MAGAZINE, mag_items, no, zdict) if mag_items else []
    count = 1 + len(news_packs) + len(mag_packs)
    manifest = {k: v for k, v in edition.items() if k not in ("news", "magazine")}
    manifest["brief"] = edition.get("news", {}).get("brief", "")
    manifest["segments"] = (
        [{"i": 0, "part": PART_MANIFEST}]
        + [{"i": 1 + k, "part": PART_NEWS, "ids": [x["id"] for x in items if not x.get("cont")]} for k, (items, _, _) in enumerate(news_packs)]
        + [{"i": 1 + len(news_packs) + k, "part": PART_MAGAZINE, "ids": [x["id"] for x in items if not x.get("cont")]}
           for k, (items, _, _) in enumerate(mag_packs)])
    manifest["toc"] = [{"id": a["id"], "h": a["h"], "cat": a.get("cat"), "rt": a.get("rt")} for a in news_items] + \
                      [{"id": m["id"], "h": m.get("h") or m.get("title") or "", "sec": m["sec"]} for m in mag_items]
    comp, crc, _ = _make(PART_MANIFEST, manifest, no, zdict)
    if len(comp) > MAX_PAYLOAD:  # very large editions: drop the TOC details, the segments still carry everything
        manifest["toc"] = []
        comp, crc, _ = _make(PART_MANIFEST, manifest, no, zdict)
    segs = [Segment(PART_MANIFEST, 0, count, no, comp, crc)]
    for k, (_, c, r) in enumerate(news_packs):
        segs.append(Segment(PART_NEWS, 1 + k, count, no, c, r))
    for k, (_, c, r) in enumerate(mag_packs):
        segs.append(Segment(PART_MAGAZINE, 1 + len(news_packs) + k, count, no, c, r))
    return segs


def control_segment(obj: dict, edition_no: int = 0, zdict: bytes | None = None) -> Segment:
    """Small status/control message sent over the line (job status, errors, edition availability).
    Always a single segment (index 0, count 1)."""
    zdict = load_dict() if zdict is None else zdict
    comp, crc, _ = _make(PART_CONTROL, obj, edition_no, zdict)
    if len(comp) > MAX_PAYLOAD:
        raise ValueError("control message too large")
    return Segment(PART_CONTROL, 0, 1, edition_no, comp, crc)
