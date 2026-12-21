"""Phone-line protocol of Mivzak Yashir (server side), on top of a Yemot HaMashiach API extension.

Uplink (phone -> server): DTMF digits sent by the app during the call, every command ends with '#'
(the same mechanism Maane Yashir uses: LineCall.dtmf). Downlink (server -> phone): fast-tone audio
files (fasttone.py, the exact physical layer Maane Yashir decodes), one wire segment per file.

Commands (protocol v1):
  9<key>          LOGIN with the device key (6-12 digits). Required first, unless LINE_OPEN=1.
  1               REQUEST_DAILY_EDITION   (latest daily edition, all parts; news first)
  2               REQUEST_NEWS_ONLY       (latest daily edition, manifest + news)
  3               REQUEST_MAGAZINE_ONLY   (latest daily edition, manifest + magazine)
  5<req6>         CREATE_NEWS_JOB         (client request id, 6 digits; idempotent) -> control segment
  60<job6>        GET_JOB_STATUS          -> control segment
  61<job6>        DOWNLOAD_JOB_EDITION    (only when ready; otherwise the status is returned)
  7<ed6><m><i3..> RESUME_DOWNLOAD / GET_EDITION_METADATA: edition no (6 digits, zero padded),
                  m=0 -> from segment i onward, m=1 -> exactly the listed segments (3 digits each).
                  "7<ed6>1000" = only the manifest (metadata).
  8               ACK_CHUNK (segment decoded and verified by CRC) -> next segment
  4<b2..>         resend only these damaged blocks of the current segment (as in Maane Yashir)
  0               CANCEL_REQUEST
  5               keep-alive (Maane Yashir compatible), answered with the idle prompt
  88<op2>[args]   ADMIN (only for a device with role 'admin'), answered with {"t":"admin","op":..}:
                  8801 status · 8802 run daily · 8803 run on-demand news · 8804 collect now
                  8805 retry the last failed job · 8810 list devices · 8811 new friend device (code returned)
                  8812<n2> disable device n · 8813<n2> enable device n (n = position in the 8810 list)
                  8814<LL><code><PP><phone><name HB1> add a regular device (admin_line._add_device)
  89<city>        WEATHER: city as HB1 bytes, 3 digits per byte -> {"t":"weather",...} (weather.py)
Every reply is a Yemot `read=` that plays the next file and waits for the next command.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import threading
import time
from dataclasses import dataclass, field

from . import edition as editions
from . import fasttone, jobs, wire
from .config import settings
from .db import connect, log

PROTOCOL_VERSION = 1
SYM = int(__import__("os").environ.get("LINE_SYMBOL_SAMPLES", "120"))
AUDIO_TAG = "t2"  # bump when the audio format changes (t2: longer silence at the end, doubled resends)
READ_TIMEOUT = int(__import__("os").environ.get("LINE_READ_TIMEOUT", "25"))
EMPTY = "None"
TAP_EMPTY = ",No,no,no,,,,Ok," + EMPTY
SESSION_TTL = 3600

RATE = {  # subject kind -> (max events, window seconds)
    "login_fail": (5, 3600),
    "job": (12, 3600),
    "job_day": (40, 86400),
    "call": (60, 3600),
}


def rate_hit(subject: str, kind: str, record: bool = True) -> bool:
    """True when the limit is exceeded."""
    limit, window = RATE[kind if kind != "job_day" else "job_day"]
    conn = connect()
    k = "job" if kind == "job_day" else kind
    n = conn.execute("SELECT COUNT(*) FROM rate_events WHERE subject=? AND kind=? AND ts>?", (subject, k, time.time() - window)).fetchone()[0]
    if n >= limit:
        return True
    if record and kind != "job_day":
        conn.execute("INSERT INTO rate_events(ts, subject, kind) VALUES(?,?,?)", (time.time(), subject, k))
        conn.commit()
    return False


def key_hash(key: str) -> str:
    return hmac.new((settings.line_secret or "mivzak").encode(), key.encode(), hashlib.sha256).hexdigest()


def add_device(device_id: str, key: str, phones: list[str] | None = None, role: str | None = None, label: str = "") -> None:
    if not (key.isdigit() and 6 <= len(key) <= 12):
        raise ValueError("device key must be 6-12 digits")
    conn = connect()
    if role is None:  # keep the role of a device that is re-added; the very first device is the admin
        old = conn.execute("SELECT role FROM devices WHERE id=?", (device_id,)).fetchone()
        first = not conn.execute("SELECT 1 FROM devices WHERE role='admin'").fetchone()
        role = old["role"] if old else ("admin" if first else "user")
    conn.execute("INSERT OR REPLACE INTO devices(id, key_hash, phones, enabled, created_at, role, label) VALUES(?,?,?,1,?,?,?)",
                 (device_id, key_hash(key), json.dumps(phones or []), time.time(), role, label))
    conn.commit()


def is_admin(device_id: str | None) -> bool:
    import os
    if not device_id:
        return False
    if device_id in [d.strip() for d in os.environ.get("ADMIN_DEVICES", "").split(",") if d.strip()]:
        return True
    r = connect().execute("SELECT role FROM devices WHERE id=? AND enabled=1", (device_id,)).fetchone()
    return bool(r and r["role"] == "admin")


def next_friend_name() -> str:
    conn = connect()
    n = 1
    while conn.execute("SELECT 1 FROM devices WHERE id=?", (f"friend{n}",)).fetchone():
        n += 1
    return f"friend{n}"


def new_friend_device(label: str = "") -> tuple[str, str]:
    """A new device for a friend: name friend1, friend2... and a random 8-digit code (shown once)."""
    import secrets as _s
    name = next_friend_name()
    code = "".join(_s.choice("0123456789") for _ in range(8))
    while check_device_any(code):
        code = "".join(_s.choice("0123456789") for _ in range(8))
    add_device(name, code, role="user", label=label)
    return name, code


def check_device_any(key: str) -> bool:
    """Is this code already used by any device (enabled or not)?"""
    h = key_hash(key)
    return any(hmac.compare_digest(r["key_hash"], h) for r in connect().execute("SELECT key_hash FROM devices"))


def check_device(key: str, phone: str) -> str | None:
    h = key_hash(key)
    for r in connect().execute("SELECT id, key_hash, phones FROM devices WHERE enabled=1"):
        if hmac.compare_digest(r["key_hash"], h):
            phones = json.loads(r["phones"] or "[]")
            if phones and phone not in phones:
                return None
            connect().execute("UPDATE devices SET last_seen=? WHERE id=?", (time.time(), r["id"]))
            connect().commit()
            return r["id"]
    return None


# ---------------------------------------------------------------------------------------------
# Audio store: where the fast-tone files live. YemotStore uploads to the extension; LocalStore
# keeps them on disk (tests, simulator, and the admin "listen" button).
class LocalStore:
    def __init__(self) -> None:
        self.dir = settings.data_dir / "audio"
        self.dir.mkdir(parents=True, exist_ok=True)

    def ensure(self, name: str, make) -> str:
        p = self.dir / f"{name}.wav"
        if not p.exists():
            p.write_bytes(make())
        return name

    def path(self, name: str):
        return self.dir / f"{name}.wav"


class YemotStore(LocalStore):
    """Uploads each file once (UploadFile, the same API Kav AI uses) and remembers it."""

    def __init__(self, token: str, ext: str) -> None:
        super().__init__()
        self.token, self.ext = token, ext.strip("/")
        self.base = "https://www.call2all.co.il/ym/api/"
        self._uploaded: dict[str, float] = {}
        self._lock = threading.Lock()

    def ensure(self, name: str, make) -> str:
        super().ensure(name, make)
        with self._lock:
            if name in self._uploaded:
                return name
        import httpx
        data = self.path(name).read_bytes()
        last = ""
        for field_name in ("file", "upload"):
            try:
                r = httpx.post(self.base + "UploadFile",
                               params={"token": self.token, "path": f"ivr2:{self.ext}/{name}.wav", "convertAudio": "0"},
                               files={field_name: (f"{name}.wav", data, "audio/wav")}, timeout=30)
                j = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
                if r.status_code == 200 and j.get("responseStatus") == "OK":
                    with self._lock:
                        self._uploaded[name] = time.time()
                    return name
                last = str(j)[:200] or r.text[:200]
            except Exception as e:  # noqa: BLE001
                last = str(e)
        raise RuntimeError(f"upload failed: {last}")


def make_store():
    import os
    tok, ext = os.environ.get("YEMOT_TOKEN", ""), os.environ.get("YEMOT_EXT", "")
    return YemotStore(tok, ext) if tok and ext else LocalStore()


STORE = make_store()


def _silence_wav() -> bytes:
    return fasttone.to_wav(b"\x00\x00" * 800)  # 0.1 s


# ---------------------------------------------------------------------------------------------
# Yemot reads "." as the separator between prompt parts, so these sentences use commas only.
NO_APP_MSG = "זו שלוחת הנתונים של מבזק ישיר, היא פועלת רק דרך האפליקציה, והאפליקציה לא שלחה קוד מכשיר"
ENTRY_MSG = "מבזק ישיר"
BAD_CODE_MSG = "קוד המכשיר שגוי, בדקו את הקוד בהגדרות האפליקציה"


@dataclass
class Session:
    call_id: str
    phone: str
    device: str | None = None
    n: int = 0
    queue: list = field(default_factory=list)     # [(edition_no, segment index)]
    current: tuple | None = None                  # (edition_no, index, name, nbytes)
    repeats: int = 0
    resends: int = 0
    edition_cache: dict = field(default_factory=dict)
    last: float = field(default_factory=time.time)
    sent_bytes: int = 0
    sent_segments: int = 0
    command: str = ""
    idle: int = 0                                 # timeouts in a row before a login (a person, not the app)
    last_control: bytes = b""                     # the last control reply, so its damaged blocks can be sent again


_sessions: dict[str, Session] = {}
_slock = threading.Lock()


def _session(call_id: str, phone: str) -> Session:
    with _slock:
        now = time.time()
        for k in [k for k, s in _sessions.items() if now - s.last > SESSION_TTL]:
            _sessions.pop(k, None)
        s = _sessions.get(call_id)
        if s is None:
            s = _sessions[call_id] = Session(call_id, phone)
        s.last = now
        return s


def _read(s: Session, files: list[str], say: str = "") -> str:
    s.n += 1
    prompt = ".".join(f"f-{f}" for f in files) or "f-" + STORE.ensure("mvsil", _silence_wav)
    if say:
        prompt = "t-" + say + "." + prompt
    return f"read={prompt}=P{s.n},no,*,1,{READ_TIMEOUT}{TAP_EMPTY}"


def _control(s: Session, obj: dict, edition_no: int = 0) -> str:
    obj = {"v": PROTOCOL_VERSION, **obj}
    seg = wire.control_segment(obj, edition_no)
    data = seg.to_bytes()
    name = "mvc" + hashlib.sha1(data).hexdigest()[:12] + f"x{SYM}{AUDIO_TAG}"
    STORE.ensure(name, lambda: fasttone.encode_bytes_wav(data, SYM))
    s.current = None
    s.last_control, s.resends = data, 0
    return _read(s, [name])


def _resend_control(s: Session, missing: set[int]) -> str:
    """The app lost blocks of a control reply (hello, done, an error...): send just those again, doubled."""
    data = s.last_control
    s.resends += 1
    key = hashlib.sha1(data + ",".join(map(str, sorted(missing))).encode()).hexdigest()[:12]
    name = f"mvr{key}x{SYM}{AUDIO_TAG}"
    STORE.ensure(name, lambda: fasttone.encode_bytes_wav(data, SYM, missing or None))
    return _read(s, [name])


def _edition(s: Session, no: int) -> dict | None:
    if no not in s.edition_cache:
        s.edition_cache[no] = editions.by_no(no)
    return s.edition_cache[no]


def _segment_file(ed: dict, idx: int, only: set[int] | None = None) -> tuple[str, int]:
    segs = wire.build_segments(ed)
    data = segs[idx].to_bytes()
    suffix = "" if not only else "r" + hashlib.sha1(",".join(map(str, sorted(only))).encode()).hexdigest()[:8]
    name = f"mv{ed['no']}v{ed.get('rev', 0)}s{idx:03d}x{SYM}{AUDIO_TAG}{suffix}"
    STORE.ensure(name, lambda: fasttone.encode_bytes_wav(data, SYM, only))
    return name, len(data)


def _send_next(s: Session) -> str:
    if not s.queue:
        _record(s, ok=True, note="done")
        s.current = None
        return _control(s, {"t": "done"})
    no, idx = s.queue.pop(0)
    ed = _edition(s, no)
    name, nbytes = _segment_file(ed, idx)
    s.current = (no, idx, name, nbytes)
    s.repeats = s.resends = 0
    s.sent_bytes += nbytes
    s.sent_segments += 1
    return _read(s, [name])


def _record(s: Session, ok: bool, note: str = "") -> None:
    if not s.sent_segments and not note:
        return
    conn = connect()
    conn.execute("INSERT INTO transmissions(ts, device, command, edition_id, part, chunks_sent, bytes_sent, ok, note) VALUES(?,?,?,?,?,?,?,?,?)",
                 (time.time(), s.device, s.command, str(s.current[0]) if s.current else None, "", s.sent_segments, s.sent_bytes, int(ok), note))
    conn.commit()


def _start(s: Session, ed: dict | None, part: str, indices: list[int] | None = None) -> str:
    if not ed:
        return _control(s, {"t": "error", "code": "no_edition", "msg": "אין עדיין מהדורה מוכנה"})
    segs = editions.segments_for(ed, part)
    wanted = [x.index for x in segs] if indices is None else [i for i in indices if 0 <= i < len(wire.build_segments(ed))]
    s.queue = [(ed["no"], i) for i in wanted]
    s.edition_cache[ed["no"]] = ed
    s.sent_segments = s.sent_bytes = 0
    return _send_next(s)


def handle(params: dict) -> str:
    """One Yemot API request -> response text."""
    call_id = str(params.get("ApiCallId") or params.get("call") or "local")
    phone = str(params.get("ApiPhone") or "")
    if params.get("hangup") == "yes":
        s = _sessions.pop(call_id, None)
        if s and s.sent_segments:
            _record(s, ok=not s.queue, note="hangup")
        return ""
    s = _session(call_id, phone)
    if s.n == 0:
        if phone and rate_hit(phone, "call"):
            return "id_list_message=t-" + "יותר מדי שיחות, נסו מאוחר יותר" + "&hangup=yes"
        # Said once on entry, so the person knows the call reached Mivzak Yashir and no ad is playing any more.
        return _read(s, [], say=ENTRY_MSG)
    raw = str(params.get(f"P{s.n}") or "").strip()
    d = "" if raw == EMPTY else "".join(ch for ch in raw if ch.isdigit())
    try:
        return _dispatch(s, d)
    except Exception as e:  # noqa: BLE001 - never crash the call; tell the app
        log("line", f"error on '{d[:20]}': {e}", "error")
        return _control(s, {"t": "error", "code": "server", "msg": "שגיאת שרת זמנית. נסו שוב"})


def _dispatch(s: Session, d: str) -> str:
    import os
    if d == "" and s.device is None:
        # The app logs in within seconds. Silence before any login means a person dialed in: tell them, then let them go.
        s.idle += 1
        if s.idle >= 4:  # about 100 s, so a person waiting at the entry step still has time
            return "id_list_message=t-" + NO_APP_MSG + "&go_to_folder=/"
        return _read(s, [])
    if d == "":  # timeout without a command
        if s.current and s.repeats < 1:
            s.repeats += 1
            return _read(s, [s.current[2]])
        return _read(s, [])
    cmd = d[0]
    if s.device is None and cmd != "9" and os.environ.get("LINE_OPEN") != "1":
        return _control(s, {"t": "error", "code": "auth", "msg": "נדרשת התחברות"})
    if cmd == "9":
        subj = s.phone or s.call_id
        if rate_hit(subj, "login_fail", record=False):
            return _control(s, {"t": "error", "code": "blocked", "msg": "יותר מדי ניסיונות"})
        dev = check_device(d[1:], s.phone)
        if not dev:
            rate_hit(subj, "login_fail")
            # The app reads the control tones; a person hears the sentence after them.
            return _control(s, {"t": "error", "code": "auth", "msg": "קוד המכשיר שגוי"}).replace("=P", ".t-" + BAD_CODE_MSG + "=P", 1)
        s.device = dev
        latest = editions.latest("daily")
        return _control(s, {"t": "hello", "daily": latest["no"] if latest else None,
                            "daily_date": latest["date"] if latest else None, "admin": is_admin(dev)})
    s.command = d[:2]
    if cmd in "123" and len(d) == 1:
        part = {"1": "all", "2": "news", "3": "magazine"}[cmd]
        return _start(s, editions.latest("daily"), part)
    if cmd == "5":
        if len(d) == 1:
            return _read(s, [])  # keep-alive
        if len(d) != 7:
            return _control(s, {"t": "error", "code": "format"})
        if s.device and not is_admin(s.device):
            # Friends' phones get the ready editions and the weather; preparing news on request is the admin's.
            return _control(s, {"t": "error", "code": "not_admin", "msg": "בקשת הכנה זמינה רק בטלפון הניהול. המהדורה המוכנה ומזג האוויר זמינים תמיד"})
        dev = s.device or "open"
        existing = connect().execute("SELECT 1 FROM jobs WHERE device=? AND client_request_id=?", (dev, d[1:])).fetchone()
        if not existing and (rate_hit(dev, "job", record=False) or rate_hit(dev, "job_day", record=False)):
            return _control(s, {"t": "error", "code": "rate", "msg": "הגעת למגבלת הבקשות. נסו מאוחר יותר"})
        job, created = jobs.create("on_demand_news", device=dev, client_request_id=d[1:])
        if created:
            rate_hit(dev, "job")
        return _control(s, {"t": "job", **jobs.public_status(job), "req": d[1:]})
    if cmd == "6" and len(d) == 8 and d[1] in "01":
        job = jobs.get(num=int(d[2:]))
        if not job or (s.device and job["device"] not in (s.device, "scheduler")):
            return _control(s, {"t": "error", "code": "no_job", "msg": "הבקשה לא נמצאה"})
        st = jobs.public_status(job)
        if d[1] == "1" and st["status"] == "ready":
            return _start(s, editions.load(job["edition_id"]), "all")
        return _control(s, {"t": "job", **st})
    if cmd == "7" and len(d) >= 8:
        no, mode, rest = int(d[1:7]), d[7], d[8:]
        idx = [int(rest[i:i + 3]) for i in range(0, len(rest) - len(rest) % 3, 3)]
        ed = _edition(s, no)
        if not ed:
            return _control(s, {"t": "error", "code": "no_edition", "msg": "המהדורה כבר לא זמינה בשרת"})
        total = len(wire.build_segments(ed))
        indices = list(range(idx[0] if idx else 0, total)) if mode == "0" else idx
        return _start(s, ed, "all", indices)
    if d.startswith("89") and len(d) > 2:
        from . import weather
        return _control(s, weather.handle(d[2:]))
    if d.startswith("88") and len(d) >= 4:
        from . import admin_line
        if not is_admin(s.device):
            return _control(s, {"t": "error", "code": "not_admin", "msg": "למכשיר הזה אין הרשאת ניהול"})
        return _control(s, admin_line.handle(d[2:4], d[4:], s.device))
    if cmd == "8":
        return _send_next(s)
    if cmd == "4":
        if not s.current:
            if s.last_control and s.resends < 3:
                return _resend_control(s, {int(d[1:][i:i + 2]) for i in range(0, len(d) - 1 - (len(d) - 1) % 2, 2)})
            return _read(s, [])
        if s.resends >= 3:
            s.queue.insert(0, (s.current[0], s.current[1]))
            return _send_next(s)
        s.resends += 1
        missing = {int(d[1:][i:i + 2]) for i in range(0, len(d) - 1 - (len(d) - 1) % 2, 2)}
        no, idx = s.current[0], s.current[1]
        name, _ = _segment_file(_edition(s, no), idx, missing or None)
        return _read(s, [name])
    if cmd == "0":
        _record(s, ok=False, note="cancelled")
        s.queue, s.current = [], None
        return _control(s, {"t": "cancelled"})
    return _control(s, {"t": "error", "code": "unknown", "msg": "פקודה לא מוכרת"})
