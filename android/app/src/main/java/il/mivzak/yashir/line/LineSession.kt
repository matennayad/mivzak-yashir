package il.mivzak.yashir.line

import android.Manifest
import android.annotation.SuppressLint
import android.content.Context
import android.content.pm.PackageManager
import android.media.AudioManager
import android.media.AudioRecord
import android.media.MediaRecorder
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.telecom.Call
import android.telecom.TelecomManager
import il.mivzak.yashir.admin.AdminState
import il.mivzak.yashir.weather.WeatherState
import il.mivzak.yashir.data.Job
import il.mivzak.yashir.data.Prefs
import il.mivzak.yashir.data.Store
import il.mivzak.yashir.data.Wire
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONObject
import kotlin.math.sqrt

/**
 * One line call: dial, log in, send one command, receive segments, verify, hang up, restore everything.
 * The call/DTMF/capture/silent-audio mechanics are the ones of Maane Yashir 2.6 (Talk.java); the protocol on top
 * is Mivzak Yashir's (see server/mivzak/line.py).
 */
object LineSession {
    enum class Phase { IDLE, PREPARING, DIALING, CONNECTING, REQUESTING, RECEIVING, DONE, FAILED, CANCELLED }
    enum class Request { DAILY, NEWS, MAGAZINE, CREATE_JOB, JOB_STATUS, JOB_DOWNLOAD, ADMIN, WEATHER }

    data class Status(
        val phase: Phase = Phase.IDLE,
        val request: Request? = null,
        val message: String = "",
        val segmentsDone: Int = 0,
        val segmentsTotal: Int = 0,
        val blocksHave: Int = 0,
        val blocksTotal: Int = 0,
        val bytes: Int = 0,
        val corrected: Int = 0,
        val startedAt: Long = 0,
        val receiveStartedAt: Long = 0,
        val silent: Boolean = false,
        val editionNo: Long = 0,
        val verified: Boolean = false,
        val job: Job? = null,
        val action: String = "",
        /** Entering the line by hand, as in Maane Yashir: 1 = at the line (before the extension), 2 = at the extension
         *  (before the login), 0 = not entering. While > 0 the call is audible and the screen shows the entry buttons. */
        val entry: Int = 0,
        val adWaiting: Boolean = false,
        val entryFailed: Boolean = false,
    ) {
        val active get() = phase in setOf(Phase.PREPARING, Phase.DIALING, Phase.CONNECTING, Phase.REQUESTING, Phase.RECEIVING)
    }

    val status = MutableStateFlow(Status())
    private val ui = Handler(Looper.getMainLooper())
    private lateinit var ctx: Context

    // capture (Talk.startCapture / listen)
    @Volatile private var listening = false
    @Volatile private var cap: ShortArray? = null
    @Volatile private var capLen = 0
    @Volatile private var lastLoud = 0L
    @Volatile private var decoding = false
    private var current: FastText.Result? = null
    private var lastBlocks = 0
    private var lastProgress = 0L
    private var resendTries = 0
    private var captureToken = 0
    private var askedAt = 0L
    @Volatile private var loudFrames = 0
    private var lastHello: JSONObject? = null
    private var recoveries = 0
    private var badFrames = 0
    private val gotThisCall = HashSet<Pair<Long, Int>>()
    private var commandAt = 0L
    private var request: Request? = null
    private var jobNum = 0L
    private var targetEdition = 0L
    private var wantedIndices: List<Int>? = null
    private var canHear = false
    private var adminCmd = ""
    private var weatherCity = ""

    // silent mode (Talk.quiet / restoreVolume)
    private var savedVolume = -1
    private var savedDtmfVol = -1
    private var dlMuted = false
    private var speakerForced = false
    private var entryAudible = false
    private var helloSeen = false
    private var loginAt = 0L

    private fun set(f: (Status) -> Status) {
        val before = status.value
        status.value = f(before)
        val a = status.value
        if (a.phase != before.phase || a.message != before.message || a.segmentsDone != before.segmentsDone)
            CallDiag.event("${a.phase} seg ${a.segmentsDone}/${a.segmentsTotal} blocks ${a.blocksHave}/${a.blocksTotal} fixed ${a.corrected}: ${a.message}")
    }

    // ------------------------------------------------------------------ public API
    /** Admin action over the line: [cmd] is the part after "88" (see server/mivzak/admin_line.py), e.g. "01" = status. */
    fun startAdmin(context: Context, cmd: String) {
        if (status.value.active) return
        adminCmd = cmd
        start(context, Request.ADMIN)
    }

    /** Adds a regular device over the line (8814): code, optional phone, optional name. */
    fun startAddDevice(context: Context, name: String, phone: String, code: String) {
        if (status.value.active) return
        AdminState.setPending(context, code, phone)
        val nameDigits = Wire.hb1Encode(name.trim().take(20)).joinToString("") { "%03d".format(it.toInt() and 0xFF) }
        startAdmin(context, "14" + "%02d".format(code.length) + code + "%02d".format(phone.length) + phone + nameDigits)
    }

    /** Weather for [city]: the name goes to the server as HB1 bytes, 3 digits each ("89<digits>#"). */
    fun startWeather(context: Context, city: String) {
        if (status.value.active || city.isBlank()) return
        weatherCity = city.trim().take(30)
        WeatherState.setCity(context, weatherCity)
        start(context, Request.WEATHER)
    }

    fun start(context: Context, req: Request, job: Long = 0) {
        ctx = context.applicationContext
        if (status.value.active) return
        val p = Prefs(ctx)
        if (p.number.isBlank()) return fail("לא הוגדר מספר הקו. הגדרות ← תקשורת.", "settings")
        if (p.deviceKey.length < 6) return fail("לא הוגדר קוד מכשיר. הגדרות ← תקשורת.", "settings")
        if (ctx.checkSelfPermission(Manifest.permission.CALL_PHONE) != PackageManager.PERMISSION_GRANTED)
            return fail("חסרה הרשאה לחיוג. אפשר לתת אותה במסך ההגדרה.", "setup")
        request = req; jobNum = job; targetEdition = 0; wantedIndices = null
        entryAudible = false; helloSeen = false; loginAt = 0
        lastHello = null; recoveries = 0; resendTries = 0; badFrames = 0; gotThisCall.clear()
        canHear = Module.canHear(ctx)
        status.value = Status(Phase.PREPARING, req, "מכין את החיוג", startedAt = System.currentTimeMillis(), silent = canHear && p.silent)
        LineCall.lineNumber = p.number
        Thread {
            var err: String? = null
            if (!Root.isOurDialer(ctx)) {
                err = if (Root.check()) Root.becomeDialer(ctx) else "כדי לחייג ולשלוח פקודות לקו, מבזק ישיר צריך להיות זמנית אפליקציית הטלפון. אפשר לאשר זאת במסך ההגדרה."
            }
            if (err == null && canHear && p.silent) Root.silenceDtmfTone(ctx)
            ui.post {
                if (err != null) { fail(err, "setup"); return@post }
                try {
                    LineCall.appCtx = ctx
                    LineCall.dialingSince = System.currentTimeMillis()
                    val dial = p.number.split(",")[0].filter { it.isDigit() || it == '+' || it == '*' || it == '#' }
                    (ctx.getSystemService(Context.TELECOM_SERVICE) as TelecomManager).placeCall(Uri.fromParts("tel", dial, null), Bundle())
                    set { it.copy(phase = Phase.DIALING, message = "מחייג לקו") }
                    ui.postDelayed({ if (status.value.phase == Phase.DIALING && LineCall.line == null) fail("החיוג לא יצא. נסו שוב.", "retry") }, 30000)
                } catch (e: SecurityException) {
                    fail("אין הרשאה לחייג.", "setup")
                } catch (e: Exception) {
                    fail("החיוג נכשל. נסו שוב.", "retry")
                }
            }
        }.start()
    }

    fun cancel() {
        if (!status.value.active) return
        if (LineCall.line != null && status.value.phase == Phase.RECEIVING) LineCall.dtmf("0#", null)
        finish(Phase.CANCELLED, "הקבלה בוטלה. מה שכבר התקבל נשמר, ואפשר להמשיך מאותה נקודה.", hangupDelay = 800)
    }

    fun reset() { if (!status.value.active) status.value = Status() }

    /** "המשך": at the line, presses the extension; at the extension, logs in and the data part starts. */
    fun entryContinue() {
        val s = status.value
        if (!s.active || s.entry == 0 || LineCall.line == null) return
        val p = Prefs(ctx)
        val suffix = p.number.substringAfter(",", "")
        if (s.entry == 1) {
            LineCall.dtmf(suffix, null)
            set { it.copy(entry = 2, adWaiting = false, entryFailed = false, message = "נכנסים לשלוחה $suffix. כשתשמעו \"מבזק ישיר\" לחצו המשך.") }
        } else {
            set { it.copy(entry = 0, adWaiting = false, entryFailed = false, message = "מתחבר לשרת") }
            beginData()
            helloSeen = false
            send("9" + p.deviceKey + "#")
            loginAt = commandAt
            val at = loginAt
            // The hello was measured arriving 12.4 s after the login, so 12 s was too short.
            ui.postDelayed({ checkLogin(at) }, 20000)
        }
    }

    /** "יש פרסומת": only tells the person to wait; nothing is pressed. */
    fun entryAd() {
        if (status.value.entry == 0) return
        set { it.copy(adWaiting = true, message = "מחכים שהפרסומת תיגמר. כשהיא נגמרת לחצו המשך, ואם מבקשים להקיש 1 לחצו הקש 1.") }
    }

    /** "הקש 1": for "press 1 when the ad is over" (a long press, as in Maane Yashir). */
    fun entryPressOne() {
        if (status.value.entry == 0 || LineCall.line == null) return
        LineCall.dtmf("L1", null)
        set { it.copy(adWaiting = false, message = "הוקש 1. כשהפרסומת נגמרת לחצו המשך.") }
    }

    /** No answer from the server after the login: most likely an ad or a menu was still playing. Back to step 2. */
    private fun checkLogin(at: Long) {
        val s = status.value
        if (!s.active || helloSeen || loginAt != at || s.entry != 0) return
        if (current?.blocks?.any { it != null } == true) return   // data is arriving
        stopCapture()
        entryAudio()
        set { it.copy(entry = 2, entryFailed = true, message = "הכניסה לשרת לא הצליחה. אולי עוד יש פרסומת או תפריט בשלוחה? כשהם נגמרים לחצו המשך.") }
    }

    // ------------------------------------------------------------------ call events (from LineCall)
    @JvmStatic fun onLineState(state: Int) {
        ui.post {
            when (state) {
                Call.STATE_DIALING, Call.STATE_CONNECTING -> set { it.copy(phase = Phase.CONNECTING, message = "ממתין למענה") }
                Call.STATE_ACTIVE -> if (status.value.phase in setOf(Phase.DIALING, Phase.CONNECTING)) onAnswered()
                Call.STATE_DISCONNECTED -> onLineEnded()
            }
        }
    }

    @JvmStatic fun onLineEnded() {
        ui.post { if (status.value.active) finish(Phase.FAILED, endedMessage(), hangupDelay = 0) }
    }

    private fun endedMessage(): String {
        val s = status.value
        return if (s.segmentsDone > 0) "השיחה נותקה באמצע. ${s.segmentsDone} מקטעים נשמרו, ואפשר להמשיך את הקבלה." else "השיחה הסתיימה לפני שהתקבלו נתונים. נסו שוב."
    }

    private fun onAnswered() {
        val p = Prefs(ctx)
        val suffix = p.number.substringAfter(",", "")
        startListening()
        entryAudio()
        // The line may play an ad before it lets you in, and the extension may play another one, so the person decides
        // when to go on (Maane Yashir's entry steps). The call stays audible until the data part starts.
        if (suffix.isNotEmpty())
            set { it.copy(phase = Phase.REQUESTING, entry = 1, message = "מחובר לקו. אם יש פרסומת בכניסה, חכו שתיגמר. אחר כך לחצו המשך, והטלפון יקיש $suffix.") }
        else
            set { it.copy(phase = Phase.REQUESTING, entry = 2, message = "מחובר לקו. אם יש פרסומת, חכו שתיגמר ואז לחצו המשך.") }
        ui.postDelayed(::tick, 2000)
    }

    /** While entering: the person hears the line, in Bluetooth headphones when connected, otherwise on the speaker. */
    private fun entryAudio() {
        if (entryAudible) return
        entryAudible = true
        restoreAudio()
        if (!LineCall.routeToBluetooth()) { LineCall.setSpeaker(true); speakerForced = true }
    }

    /** The data part: tones read from the call (silent / headphones) or through the speaker and microphone. */
    private fun beginData() {
        entryAudible = false
        val p = Prefs(ctx)
        if (canHear) {
            if (LineCall.routeToBluetooth()) { if (speakerForced) speakerForced = false; if (p.silent) quietKeepRoute() }
            else {
                if (speakerForced) { LineCall.setSpeaker(false); speakerForced = false }
                if (p.silent) quiet()
            }
        } else {
            // Without permission to hear the call: the tones are picked up by the microphone, so the speaker must be on,
            // even when Bluetooth headphones are connected.
            LineCall.setSpeaker(true); speakerForced = true
        }
    }

    // ------------------------------------------------------------------ commands
    private fun send(cmd: String) {
        CallDiag.event("send " + (if (cmd.startsWith("9")) "login" else cmd.take(3)) + "${if (cmd.length > 3) "…(" + cmd.length + ")" else ""}")
        current = null; lastBlocks = 0
        commandAt = System.currentTimeMillis()
        key(cmd)
    }

    /**
     * Presses [cmd] and starts a fresh capture only after the last key, so the end of the previous file (and our own
     * keys) is never decoded as part of the answer. Every file starts with half a second of silence, so nothing is lost.
     */
    private fun key(cmd: String) {
        cap = null
        val token = ++captureToken
        askedAt = System.currentTimeMillis(); lastProgress = askedAt
        LineCall.dtmf(cmd) {
            ui.postDelayed({
                if (token == captureToken && status.value.active) {
                    startCapture()
                    askedAt = System.currentTimeMillis(); lastProgress = askedAt
                }
            }, 300)
        }
    }

    /** The server lost its way or an edition came incomplete: ask again, in the same call, for what is still missing. */
    private fun recover(why: String): Boolean {
        val hello = lastHello ?: return false
        if (recoveries >= 3 || request == Request.ADMIN) return false   // an admin action must not run twice
        recoveries++
        CallDiag.event("recover $recoveries: $why")
        sendRequest(hello)
        return true
    }

    private fun sendRequest(hello: JSONObject) {
        val store = Store.get(ctx)
        val serverDaily = if (hello.isNull("daily")) 0L else hello.optLong("daily")
        val req = request ?: return
        set { it.copy(phase = Phase.RECEIVING, message = "מבקש מהשרת", receiveStartedAt = System.currentTimeMillis()) }
        when (req) {
            Request.DAILY, Request.NEWS, Request.MAGAZINE -> {
                if (serverDaily == 0L) return finish(Phase.FAILED, "אין עדיין מהדורה יומית מוכנה בשרת. המהדורה מוכנה בדרך כלל בסביבות 13:00.")
                targetEdition = serverDaily
                val have = store.haveSegments(serverDaily)
                val byPart = store.segmentIndicesByPart(serverDaily)
                if (have.contains(0) && byPart.isNotEmpty()) {
                    // Resume: ask only for what is missing (news first, then magazine).
                    val parts = when (req) { Request.NEWS -> listOf(Wire.PART_NEWS); Request.MAGAZINE -> listOf(Wire.PART_MAGAZINE); else -> listOf(Wire.PART_NEWS, Wire.PART_MAGAZINE) }
                    val missing = parts.flatMap { byPart[it].orEmpty() }.filter { it !in have }
                    if (missing.isEmpty()) return finish(Phase.DONE, "המהדורה כבר שמורה במכשיר במלואה.", verified = true)
                    wantedIndices = missing
                    set { it.copy(segmentsTotal = it.segmentsDone + missing.size, editionNo = serverDaily) }
                    send("7" + "%06d".format(serverDaily) + "1" + missing.joinToString("") { "%03d".format(it) } + "#")
                } else {
                    send(when (req) { Request.NEWS -> "2#"; Request.MAGAZINE -> "3#"; else -> "1#" })
                }
            }
            Request.CREATE_JOB -> {
                // The same request id is reused until the server confirms it, so a dropped call never creates a second job.
                val sp = ctx.getSharedPreferences("line_state", Context.MODE_PRIVATE)
                val reqId = sp.getString("pending_req", null) ?: (100000..999999).random().toString().also { sp.edit().putString("pending_req", it).apply() }
                send("5$reqId#")
            }
            Request.JOB_STATUS -> send("60%06d#".format(jobNum))
            Request.JOB_DOWNLOAD -> send("61%06d#".format(jobNum))
            Request.WEATHER -> {
                set { it.copy(message = "מבקש את מזג האוויר") }
                send("89" + Wire.hb1Encode(weatherCity).joinToString("") { "%03d".format(it.toInt() and 0xFF) } + "#")
            }
            Request.ADMIN -> {
                set { it.copy(message = "שולח פעולת ניהול") }
                send("88$adminCmd#")
            }
        }
    }

    // ------------------------------------------------------------------ receiving
    private fun tick() {
        if (!status.value.active || !listening) return
        ui.postDelayed(::tick, 1500)
        val buf = cap ?: return
        if (decoding) return
        decoding = true
        val n = capLen
        val takenAt = System.currentTimeMillis()
        Thread {
            val r = try { FastText.decode(buf, n, null) } catch (e: Exception) { null }
            ui.post { decoding = false; onDecoded(r, buf, takenAt) }
        }.start()
    }

    private fun onDecoded(r: FastText.Result?, buf: ShortArray, takenAt: Long) {
        if (buf !== cap || !status.value.active) return
        if (r?.blocks != null) current = FastText.Result.merge(current, r)
        val cur = current
        val now = System.currentTimeMillis()
        val have = cur?.blocks?.count { it != null } ?: 0
        if (have > lastBlocks) {
            // Each answer that brings something new earns more tries; only answers that bring nothing count towards giving up.
            if (lastBlocks > 0) resendTries = 0
            lastBlocks = have; lastProgress = now
        }
        set { it.copy(blocksHave = have, blocksTotal = cur?.total ?: 0) }
        if (cur != null && cur.complete) return onSegmentAudio(cur)
        if (!helloSeen && have == 0) return          // logging in: checkLogin() handles silence
        val next = ReceivePolicy.next(now, takenAt, askedAt, loudFrames >= 15, lastLoud, lastProgress, have, cur?.total ?: 0, resendTries)
        when (next) {
            ReceivePolicy.Next.WAIT -> Unit
            ReceivePolicy.Next.GIVE_UP -> finish(Phase.FAILED,
                if (have == 0) "לא התקבלו נתונים מהקו אחרי כמה ניסיונות. חלקים שהושלמו נשמרו, ואפשר להמשיך מהם."
                else "חלק מהנתונים לא נקלט אחרי כמה ניסיונות. חלקים שהושלמו נשמרו, ואפשר להמשיך מהם.")
            else -> {
                resendTries++
                val missing = if (next == ReceivePolicy.Next.ASK_ALL) "" else cur!!.missing
                val lost = (cur?.total ?: 0) - have
                set { it.copy(corrected = it.corrected + lost, message = "מבקש שוב חלקים שנפגמו") }
                CallDiag.event("resend ${if (missing.isEmpty()) "all" else "$lost blocks"}, try $resendTries")
                key("4$missing#")                    // `current` is kept: the answer fills its holes
            }
        }
    }

    private fun onSegmentAudio(r: FastText.Result) {
        val bytes = r.bytes()
        val len = Wire.frameLength(bytes)
        val seg = try {
            if (len < 0 || len > bytes.size) throw Wire.WireException("length")
            Wire.parse(bytes.copyOf(len))
        } catch (e: Exception) {
            // Every block passed RS but the frame is wrong: ask for the whole segment again (bounded).
            if (badFrames++ < 4) { CallDiag.event("bad frame: ${e.message}"); current = null; lastBlocks = 0; key("4#") }
            else finish(Phase.FAILED, "נתונים שגויים התקבלו מהקו. מה שהתקבל נשמר. נסו שוב.")
            return
        }
        if (seg.part == Wire.PART_CONTROL) return onControl(JSONObject(seg.json))
        val store = Store.get(ctx)
        // When a key press is lost the server repeats the last segment: save it again, but count it once.
        val isNew = gotThisCall.add(seg.editionNo to seg.index)
        store.saveSegment(seg, bytes.copyOf(len))
        if (isNew) resendTries = 0
        set {
            val total = if (wantedIndices != null) it.segmentsTotal else seg.count
            it.copy(segmentsDone = it.segmentsDone + (if (isNew) 1 else 0), segmentsTotal = total, bytes = it.bytes + len, editionNo = seg.editionNo,
                message = if (seg.part == Wire.PART_MAGAZINE) "מקבל את המגזין" else "מקבל חדשות")
        }
        send("8#")
    }

    private fun onControl(o: JSONObject) {
        when (o.optString("t")) {
            "hello" -> {
                helloSeen = true
                lastHello = o
                // Every login tells the app whether this phone is the admin phone (friends' phones never are).
                AdminState.setAdmin(ctx, o.optBoolean("admin", false))
                if (request == Request.ADMIN && !o.optBoolean("admin", false))
                    return finish(Phase.FAILED, "למכשיר הזה אין הרשאת ניהול.")
                sendRequest(o)
            }
            "weather" -> {
                if (o.optBoolean("ok")) { WeatherState.save(ctx, o); finish(Phase.DONE, "מזג האוויר התקבל.") }
                else finish(Phase.FAILED, o.optString("msg").ifEmpty { "מזג האוויר לא התקבל." })
            }
            "admin" -> {
                AdminState.saveResult(ctx, adminCmd, o)
                val msg = o.optString("msg").ifEmpty { if (o.optBoolean("ok")) "בוצע." else "הפעולה לא בוצעה." }
                finish(if (o.optBoolean("ok")) Phase.DONE else Phase.FAILED, msg)
            }
            "job" -> {
                val st = o.optString("status")
                val eta = o.optLong("eta_sec", 300)
                val job = Job(o.optLong("job"), o.optString("req"), System.currentTimeMillis(),
                    System.currentTimeMillis() + eta * 1000, st, o.optLong("edition"), System.currentTimeMillis())
                ctx.getSharedPreferences("line_state", Context.MODE_PRIVATE).edit().remove("pending_req").apply()
                val store = Store.get(ctx)
                val prev = store.activeJob()
                store.saveJob(if (prev != null && prev.num == job.num) job.copy(created = prev.created) else job)
                set { it.copy(job = job) }
                when {
                    request == Request.JOB_DOWNLOAD && st == "ready" -> Unit // segments follow
                    st == "ready" -> finish(Phase.DONE, "המהדורה מוכנה בשרת. אפשר להוריד אותה עכשיו.")
                    st == "failed" -> finish(Phase.FAILED, o.optString("error", "ההכנה נכשלה בשרת. אפשר לבקש שוב."))
                    else -> {
                        Reminder.schedule(ctx, job.etaAt)
                        finish(Phase.DONE, "הבקשה התקבלה. זמן הכנה משוער: ${(eta + 59) / 60} דקות. אפשר לנתק ולהתקשר שוב אחר כך.")
                    }
                }
            }
            "done" -> verifyAndFinish()
            "cancelled" -> finish(Phase.CANCELLED, "הקבלה בוטלה.")
            "error" -> { if (o.optString("code") == "server" && recover("server error")) return
                // A digit of the code can get lost on the line, and a server restart forgets the login: log in once more.
                if (o.optString("code") == "auth" && recoveries == 0) {
                    recoveries++; CallDiag.event("login again")
                    helloSeen = false
                    send("9" + Prefs(ctx).deviceKey + "#")
                    loginAt = commandAt
                    val at = loginAt
                    ui.postDelayed({ checkLogin(at) }, 20000)
                    return
                }
                if (o.optString("code") == "not_admin") AdminState.setAdmin(ctx, false); finish(Phase.FAILED, o.optString("msg", "שגיאה בשרת").ifEmpty { "שגיאה בשרת" } +
                when (o.optString("code")) { "auth" -> ". בדקו את קוד המכשיר בהגדרות."; "rate" -> ""; else -> "" }) }
            else -> finish(Phase.FAILED, "התקבלה תשובה לא מוכרת מהשרת.")
        }
    }

    private fun verifyAndFinish() {
        val s = status.value
        val no = s.editionNo
        if (no == 0L) return finish(Phase.FAILED, "לא התקבלה מהדורה.")
        val store = Store.get(ctx)
        val have = store.haveSegments(no)
        val byPart = store.segmentIndicesByPart(no)
        val needed = when (request) {
            Request.NEWS -> listOf(0) + byPart[Wire.PART_NEWS].orEmpty()
            Request.MAGAZINE -> listOf(0) + byPart[Wire.PART_MAGAZINE].orEmpty()
            else -> byPart.values.flatten()
        }
        val ok = byPart.isNotEmpty() && needed.all { it in have }
        if (ok) finish(Phase.DONE, "המהדורה התקבלה ונבדקה בהצלחה.", verified = true)
        else if (recover("incomplete edition")) return
        else finish(Phase.FAILED, "המהדורה לא התקבלה במלואה. מה שהתקבל נשמר, ואפשר להמשיך את הקבלה.")
    }

    // ------------------------------------------------------------------ finish + restore
    private fun fail(msg: String, action: String = "") {
        status.value = status.value.copy(phase = Phase.FAILED, message = msg, action = action)
    }

    private fun finish(phase: Phase, msg: String, verified: Boolean = false, hangupDelay: Long = 600) {
        if (!status.value.active) return
        val s = status.value
        set { it.copy(phase = phase, message = msg, verified = verified, action = if (phase == Phase.FAILED && it.segmentsDone > 0) "resume" else it.action) }
        stopListening()
        restoreAudio()
        ui.postDelayed({ LineCall.hangupLine() }, hangupDelay)
        Thread { if (canHear) Root.restoreDtmfTone(ctx) }.start()
        try {
            val secs = ((System.currentTimeMillis() - s.startedAt) / 1000).toInt()
            Store.get(ctx).logTransfer(request?.name ?: "", s.segmentsDone, s.bytes, secs, s.corrected, phase == Phase.DONE, msg)
        } catch (_: Exception) {}
    }

    private fun startCapture() { cap = null; capLen = 0; loudFrames = 0; cap = ShortArray(1_440_000) }
    private fun stopCapture() { captureToken++; cap = null; capLen = 0; current = null }

    @SuppressLint("MissingPermission")
    private fun startListening() {
        if (listening) return
        listening = true
        Thread({
            var rec: AudioRecord? = null
            try {
                val src = if (canHear) MediaRecorder.AudioSource.VOICE_DOWNLINK else MediaRecorder.AudioSource.MIC
                rec = AudioRecord(src, 8000, android.media.AudioFormat.CHANNEL_IN_MONO, android.media.AudioFormat.ENCODING_PCM_16BIT,
                    maxOf(AudioRecord.getMinBufferSize(8000, android.media.AudioFormat.CHANNEL_IN_MONO, android.media.AudioFormat.ENCODING_PCM_16BIT), 8000))
                if (rec.state != AudioRecord.STATE_INITIALIZED) {
                    ui.post { finish(Phase.FAILED, "לא ניתן להאזין לשיחה. בדקו את הרשאת המיקרופון.") }
                    return@Thread
                }
                rec.startRecording()
                CallDiag.begin(if (canHear) "downlink" else "mic")
                val frame = ShortArray(160)
                while (listening) {
                    val n = rec.read(frame, 0, frame.size)
                    if (n <= 0) {
                        // The recorder died (audio route change): without this the screen would stay on "receiving" forever.
                        if (listening) ui.post { finish(Phase.FAILED, "ההאזנה לשיחה נקטעה. חלקים שהושלמו נשמרו, ואפשר להמשיך מהם.") }
                        break
                    }
                    CallDiag.add(frame, n)
                    var e = 0.0
                    for (i in 0 until n) e += frame[i] * frame[i].toDouble()
                    if (sqrt(e / n) / 32768.0 > 0.012) { lastLoud = System.currentTimeMillis(); if (cap != null) loudFrames++ }
                    val c = cap
                    if (c != null) {
                        val m = minOf(n, c.size - capLen)
                        if (m > 0) { System.arraycopy(frame, 0, c, capLen, m); capLen += m }
                    }
                }
            } catch (e: Exception) {
                ui.post { finish(Phase.FAILED, "שגיאה בהאזנה לשיחה.") }
            } finally {
                try { rec?.stop() } catch (_: Exception) {}
                rec?.release()
                listening = false
                CallDiag.end(ctx)
            }
        }, "mivzak-listen").start()
    }

    private fun stopListening() { captureToken++; listening = false; cap = null }

    private fun am() = ctx.getSystemService(Context.AUDIO_SERVICE) as AudioManager

    /** Silent mode (root + permission to hear the call): call and keypad volume to zero, earpiece path muted. */
    private fun quiet() {
        val am = am()
        try {
            if (savedVolume < 0) savedVolume = am.getStreamVolume(AudioManager.STREAM_VOICE_CALL)
            ctx.getSharedPreferences("line_state", Context.MODE_PRIVATE).edit().putInt("saved_call_volume", savedVolume).apply()
            am.setStreamVolume(AudioManager.STREAM_VOICE_CALL, am.getStreamMinVolume(AudioManager.STREAM_VOICE_CALL), 0)
            am.adjustStreamVolume(AudioManager.STREAM_VOICE_CALL, AudioManager.ADJUST_MUTE, 0)
        } catch (_: Exception) {}
        try { if (savedDtmfVol < 0) savedDtmfVol = am.getStreamVolume(AudioManager.STREAM_DTMF); am.setStreamVolume(AudioManager.STREAM_DTMF, 0, 0) } catch (_: Exception) {}
        try { am.setParameters("Set_SpeechCall_DL_Mute=1"); dlMuted = true } catch (_: Exception) {}
        if (LineCall.speakerOn()) LineCall.setSpeaker(false)
    }

    /** Silent mode while the sound goes to Bluetooth headphones: only the keypad tones are muted, the route stays. */
    private fun quietKeepRoute() {
        val am = am()
        try { if (savedDtmfVol < 0) savedDtmfVol = am.getStreamVolume(AudioManager.STREAM_DTMF); am.setStreamVolume(AudioManager.STREAM_DTMF, 0, 0) } catch (_: Exception) {}
    }

    /** Always runs at the end (success, error, cancel, disconnect): the phone's audio is left as it was. */
    private fun restoreAudio() {
        val am = am()
        if (savedVolume >= 0) {
            try { am.adjustStreamVolume(AudioManager.STREAM_VOICE_CALL, AudioManager.ADJUST_UNMUTE, 0) } catch (_: Exception) {}
            try { am.setStreamVolume(AudioManager.STREAM_VOICE_CALL, savedVolume, 0) } catch (_: Exception) {}
            savedVolume = -1
            ctx.getSharedPreferences("line_state", Context.MODE_PRIVATE).edit().putInt("saved_call_volume", -1).apply()
        }
        if (dlMuted) { try { am.setParameters("Set_SpeechCall_DL_Mute=0") } catch (_: Exception) {}; dlMuted = false }
        if (savedDtmfVol >= 0) { try { am.setStreamVolume(AudioManager.STREAM_DTMF, savedDtmfVol, 0) } catch (_: Exception) {}; savedDtmfVol = -1 }
        if (speakerForced) { LineCall.setSpeaker(false); speakerForced = false }
    }

    /** After a crash during a call: put back a call volume that was saved but never restored (Talk.restoreLeftovers). */
    fun restoreLeftovers(context: Context) {
        val sp = context.getSharedPreferences("line_state", Context.MODE_PRIVATE)
        val v = sp.getInt("saved_call_volume", -1)
        if (v < 0 || status.value.active) return
        val am = context.getSystemService(Context.AUDIO_SERVICE) as AudioManager
        try { am.setParameters("Set_SpeechCall_DL_Mute=0") } catch (_: Exception) {}
        try { am.setStreamVolume(AudioManager.STREAM_VOICE_CALL, v, 0) } catch (_: Exception) {}
        sp.edit().putInt("saved_call_volume", -1).apply()
        Thread { Root.restoreDtmfTone(context) }.start()
    }
}
