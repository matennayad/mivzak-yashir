"""Stress test of the physical layer: many real-text segments of varied sizes through the ORIGINAL decoder."""
import json, random, subprocess, sys
from mivzak import fasttone, wire
from mivzak.db import connect
W = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 60
bodies = [r[0] for r in connect().execute("SELECT body FROM articles WHERE body IS NOT NULL AND length(body)>300 LIMIT 400")]
random.seed(7); bad = 0
for k in range(N):
    txt = random.choice(bodies)[: random.randint(300, 9000)]
    items = [{"id": f"9{k}-n1", "cat": "israel", "catHe": "בארץ", "h": txt[:60], "body": [txt]}]
    comp, crc, _ = wire._make(wire.PART_NEWS, items, 9000 + k, wire.load_dict())
    comp = comp[: wire.MAX_PAYLOAD]
    seg = wire.Segment(wire.PART_NEWS, 1, 3, 9000 + k, comp, crc).to_bytes()
    open(W, "wb").write(fasttone.encode_bytes_wav(seg, random.choice([100, 120, 160])))
    out = subprocess.run(["java", "-cp", "tests/java_ref/out", "RefDecode", W, "bin"], capture_output=True, text=True).stdout
    head = out.splitlines()[0]
    syms = [l for l in out.splitlines() if l.startswith("SYMS ")]
    ok = "complete=true" in head and fasttone.symbols_to_bytes([int(x) for x in syms[0][5:].split(",") if x], len(seg)) == seg
    if not ok: bad += 1; print("FAIL", k, len(seg), head)
print(f"{N - bad}/{N} segments decoded byte-exact")
