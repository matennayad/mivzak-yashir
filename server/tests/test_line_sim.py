"""Simulated phone call against the real /yemot endpoint.

The "phone" here decodes every audio file the server plays with the ORIGINAL Maane Yashir
decoder (decompiled FastText.java), checks each segment's CRC, sends ACK/resend DTMF commands
exactly as the app does, and rebuilds the edition. No AI calls are made."""
import json, os, re, shutil, subprocess, sys, tempfile, wave
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SAMPLE = ROOT / "tests" / "data" / "sample_edition_raw.json"
JAVA = ROOT / "tests" / "java_ref" / "out"


@pytest.fixture(scope="module")
def env():
    d = tempfile.mkdtemp()
    os.environ["MIVZAK_DATA_DIR"] = d
    os.environ["MIVZAK_NO_BACKGROUND"] = "1"
    os.environ["LINE_SECRET"] = "test-secret"
    os.environ.pop("YEMOT_TOKEN", None)
    for m in [m for m in list(sys.modules) if m.startswith("mivzak")]:
        del sys.modules[m]
    from fastapi.testclient import TestClient
    from mivzak import app as appmod, edition, line
    raw = json.loads(SAMPLE.read_text())
    ed = edition.assemble("daily", raw, None)
    edition.save(ed, None, None)
    line.add_device("phone1", "48151623")
    with TestClient(appmod.app) as c:
        yield c, ed, line
    shutil.rmtree(d, ignore_errors=True)


def decode_file(line, name, damage=None):
    p = line.STORE.path(name)
    if damage:
        b = bytearray(p.read_bytes()); a, z = damage
        b[44 + a * 2: 44 + z * 2] = bytes(2 * (z - a))  # silence a stretch of samples
        p = Path(str(p) + ".dmg.wav"); p.write_bytes(bytes(b))
    out = subprocess.run(["java", "-cp", str(JAVA), "RefDecode", str(p), "bin"], capture_output=True, text=True).stdout
    head = out.splitlines()[0]
    total = int(re.search(r"total=(\d+)", head).group(1))
    missing = re.search(r"missing=\[(.*)\]", head).group(1)
    syms_line = [l for l in out.splitlines() if l.startswith("SYMS ")][0][5:]
    return "complete=true" in head, total, missing, syms_line


def blocks(syms_line):
    """RefDecode prints every block as 49 'NN,' values, or '--' for a missing block."""
    out, i = [], 0
    while i < len(syms_line):
        if syms_line.startswith("--", i):
            out.append(None); i += 2
        else:
            out.append(syms_line[i:i + 49 * 3]); i += 49 * 3
    return out


def merge(a, b):
    """Same as Talk.merge() in Maane Yashir: keep good blocks, fill holes from the resend."""
    return "".join(x if x is not None else (y if y is not None else "--") for x, y in zip(blocks(a), blocks(b)))


def to_segment(syms_line):
    from mivzak import fasttone, wire
    assert "--" not in syms_line, "segment still has missing blocks"
    syms = [int(x) for x in syms_line.split(",") if x]
    data = fasttone.symbols_to_bytes(syms, len(syms) * 6 // 8)
    hdr = wire.HEADER.unpack_from(data)
    return wire.parse_segment(data[: wire.HEADER.size + hdr[7]])


class Phone:
    def __init__(self, client, call="c1", phone="0501234567"):
        self.c, self.call, self.phone, self.n = client, call, phone, 0

    def send(self, digits=None):
        q = {"ApiCallId": self.call, "ApiPhone": self.phone}
        if digits is not None:
            q[f"P{self.n}"] = digits
        r = self.c.get("/yemot", params=q).text
        m = re.match(r"read=(.*?)=P(\d+),", r)
        assert m, r
        self.n = int(m.group(2))
        files = [f[2:] for f in m.group(1).split(".")]
        return files


def test_auth_required(env):
    c, ed, line = env
    p = Phone(c, "a1")
    p.send()
    f = p.send("2")
    ok, _, _, syms = decode_file(line, f[0])
    h, obj = to_segment(syms)
    assert h["part"] == 3 and obj["t"] == "error" and obj["code"] == "auth"
    f = p.send("9" + "11111111")
    assert to_segment(decode_file(line, f[0])[3])[1]["code"] == "auth"


def test_full_news_download_with_resend(env):
    c, ed, line = env
    p = Phone(c, "b1")
    p.send()
    hello = to_segment(decode_file(line, p.send("948151623")[0])[3])[1]
    assert hello["t"] == "hello" and hello["daily"] == ed["no"]
    files = p.send("2")  # REQUEST_NEWS_ONLY
    got, resent = {}, 0
    for _ in range(30):
        damage = (30000, 34000) if not resent else None  # damage the first segment once
        ok, total, missing, syms = decode_file(line, files[0], damage)
        if not ok:
            assert missing, "decoder must report the damaged blocks"
            resent += 1
            files2 = p.send("4" + missing)  # only the damaged blocks again
            _, _, _, syms2 = decode_file(line, files2[0])
            syms = merge(syms, syms2)  # blocks from the partial resend fill the holes
        h, obj = to_segment(syms)
        if h["part"] == 3:
            assert obj["t"] == "done"
            break
        got[h["index"]] = (h, obj)
        files = p.send("8")  # ACK_CHUNK
    assert resent == 1
    assert sorted(got) == list(range(len(got)))
    manifest = got[0][1]
    ids = [a["id"] for i in sorted(got) if got[i][0]["part"] == 1 for a in got[i][1] if not a.get("cont")]
    assert ids == [a["id"] for a in ed["news"]["articles"]]
    assert manifest["no"] == ed["no"]


def test_resume_and_metadata(env):
    c, ed, line = env
    p = Phone(c, "r1")
    p.send(); p.send("948151623")
    files = p.send("7" + f"{ed['no']:06d}" + "1" + "000")   # only the manifest
    h, obj = to_segment(decode_file(line, files[0])[3])
    assert h["part"] == 0 and h["index"] == 0
    files = p.send("8")
    assert to_segment(decode_file(line, files[0])[3])[1]["t"] == "done"
    files = p.send("7" + f"{ed['no']:06d}" + "0" + "002")   # resume from segment 2
    h, _ = to_segment(decode_file(line, files[0])[3])
    assert h["index"] == 2


def test_job_flow_idempotent(env):
    c, ed, line = env
    p = Phone(c, "j1")
    p.send(); p.send("948151623")
    a = to_segment(decode_file(line, p.send("5123456")[0])[3])[1]
    b = to_segment(decode_file(line, p.send("5123456")[0])[3])[1]
    assert a["t"] == "job" and a["job"] == b["job"] and a["status"] == "queued" and a["eta_sec"] > 0
    st = to_segment(decode_file(line, p.send(f"60{a['job']}")[0])[3])[1]
    assert st["status"] == "queued"
    # download before ready -> status, never a fake "ready"
    st = to_segment(decode_file(line, p.send(f"61{a['job']}")[0])[3])[1]
    assert st["t"] == "job" and st["status"] != "ready"


def test_bad_input_never_crashes(env):
    c, ed, line = env
    p = Phone(c, "x1")
    p.send(); p.send("948151623")
    for junk in ["7", "799", "6", "61", "4", "0", "None", "*#", "9" * 40, "7000000"]:
        f = p.send(junk)
        assert f  # always a valid read= reply


def test_api_requires_secret(env):
    c, ed, line = env
    assert c.post("/api/jobs").status_code == 401
    assert c.get("/admin").status_code == 401
    r = c.get(f"/api/editions/{ed['no']}/segments/0", headers={"Authorization": "Bearer test-secret"})
    assert r.status_code == 200 and r.content[:2] == b"MY"
