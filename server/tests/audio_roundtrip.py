"""Full chain test: edition -> segments -> fast-tone audio (same physical layer as Maane Yashir)
-> ORIGINAL Maane Yashir decoder (Java, decompiled) -> bytes -> parse_segment."""
import json, subprocess, sys, pathlib
from mivzak import wire, edition, fasttone

def run(ed_json: str, workdir: str, sym_samples: int = 120):
    ed = edition.assemble('on_demand', json.load(open(ed_json)), None)
    segs = wire.build_segments(ed)
    ok = 0
    for i, s in enumerate(segs):
        b = s.to_bytes(); w = pathlib.Path(workdir) / f'seg{i}.wav'
        w.write_bytes(fasttone.encode_bytes_wav(b, sym_samples))
        out = subprocess.run(['java', '-cp', 'tests/java_ref/out', 'RefDecode', str(w), 'bin'],
                             capture_output=True, text=True).stdout
        line = [l for l in out.splitlines() if l.startswith('SYMS ')]
        head = out.splitlines()[0] if out else 'no output'
        if 'complete=true' not in head or not line:
            print(f'seg {i}: FAILED {head}'); continue
        syms = [int(x) for x in line[0][5:].split(',') if x]
        h, obj = wire.parse_segment(fasttone.symbols_to_bytes(syms, len(b)))
        dur = len(w.read_bytes()) / 16000
        print(f'seg {i}: {len(b)} bytes, part {h["part"]}, audio {dur:.1f}s, CRC ok')
        ok += 1
    print(f'{ok}/{len(segs)} segments passed')
    return ok == len(segs)

if __name__ == '__main__':
    sys.exit(0 if run(sys.argv[1], sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 120) else 1)
