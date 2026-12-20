package il.mivzak.yashir.data

import android.content.ContentValues
import android.content.Context
import android.database.Cursor
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import kotlinx.coroutines.flow.MutableStateFlow
import org.json.JSONArray
import org.json.JSONObject

data class Source(val name: String, val url: String)

data class Edition(
    val no: Long, val id: String, val kind: String, val date: String, val title: String, val created: Long,
    val segCount: Int, val segHave: Int, val receivedAt: Long, val briefTitle: String, val briefText: String,
    val magazineIssue: Int, val words: Int, val minutes: Int,
) {
    val complete get() = segCount > 0 && segHave >= segCount
}

data class Item(
    val id: String, val editionNo: Long, val kind: String, val section: String, val sectionTitle: String,
    val category: String, val categoryHe: String, val title: String, val subtitle: String, val summary: String,
    val body: List<String>, val unknown: String, val sources: List<Source>, val words: Int, val minutes: Int,
    val year: String, val isUpdate: Boolean, val verification: String, val order: Int, val readPos: Float,
    val read: Boolean, val favorite: Boolean, val complete: Boolean,
)

data class Job(val num: Long, val req: String, val created: Long, val etaAt: Long, val status: String, val editionNo: Long, val updated: Long)

/**
 * Everything received over the line, in SQLite "mivzak.db" (same file and tables as 1.0.0, so an update keeps
 * the saved editions). Segments are stored as received and unpacked into editions and items right away.
 */
class Store private constructor(ctx: Context) : SQLiteOpenHelper(ctx, "mivzak.db", null, 1) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL("""CREATE TABLE editions(no INTEGER PRIMARY KEY, id TEXT, kind TEXT, date TEXT, title TEXT, created INTEGER,
            seg_count INTEGER, manifest TEXT, received_at INTEGER, brief_title TEXT, brief_text TEXT, mag_issue INTEGER,
            words INTEGER, minutes INTEGER)""")
        db.execSQL("CREATE TABLE segments(no INTEGER, idx INTEGER, part INTEGER, data BLOB, received_at INTEGER, PRIMARY KEY(no, idx))")
        db.execSQL("""CREATE TABLE items(id TEXT PRIMARY KEY, no INTEGER, kind TEXT, sec TEXT, sec_title TEXT, cat TEXT, cat_he TEXT,
            title TEXT, sub TEXT, summary TEXT, parts TEXT, nparts INTEGER, unk TEXT, src TEXT, words INTEGER, minutes INTEGER,
            year TEXT, upd INTEGER, ver TEXT, ord INTEGER, read_pos REAL DEFAULT 0, read INTEGER DEFAULT 0, fav INTEGER DEFAULT 0,
            opened_at INTEGER DEFAULT 0)""")
        db.execSQL("CREATE INDEX items_no ON items(no)")
        db.execSQL("CREATE VIRTUAL TABLE items_fts USING fts4(title, body)")
        db.execSQL("CREATE TABLE jobs(num INTEGER PRIMARY KEY, req TEXT, created INTEGER, eta_at INTEGER, status TEXT, edition_no INTEGER, updated INTEGER)")
        db.execSQL("CREATE TABLE line_log(ts INTEGER, kind TEXT, segments INTEGER, bytes INTEGER, seconds INTEGER, corrected INTEGER, ok INTEGER, note TEXT)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {}

    // ------------------------------------------------------------------ segments in
    /** Saves a verified segment and unpacks it: manifest -> edition row, news/magazine -> items. */
    fun saveSegment(seg: Segment, raw: ByteArray) {
        val db = writableDatabase
        db.beginTransaction()
        try {
            db.insertWithOnConflict("segments", null, ContentValues().apply {
                put("no", seg.editionNo); put("idx", seg.index); put("part", seg.part); put("data", raw)
                put("received_at", System.currentTimeMillis())
            }, SQLiteDatabase.CONFLICT_REPLACE)
            when (seg.part) {
                Wire.PART_MANIFEST -> saveManifest(db, seg, JSONObject(seg.json))
                Wire.PART_NEWS, Wire.PART_MAGAZINE -> {
                    val arr = JSONArray(seg.json)
                    val kind = if (seg.part == Wire.PART_NEWS) "news" else "mag"
                    for (k in 0 until arr.length()) saveItem(db, seg.editionNo, kind, arr.getJSONObject(k), seg.index * 100 + k)
                }
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }
        bump()
    }

    private fun saveManifest(db: SQLiteDatabase, seg: Segment, o: JSONObject) {
        val brief = o.opt("brief")
        val briefTitle = (brief as? JSONObject)?.optString("title").orEmpty()
        val briefText = (brief as? JSONObject)?.optString("summary") ?: (brief as? String).orEmpty()
        val stats = o.optJSONObject("stats") ?: JSONObject()
        db.insertWithOnConflict("editions", null, ContentValues().apply {
            put("no", seg.editionNo); put("id", o.optString("id")); put("kind", o.optString("kind", "daily"))
            put("date", o.optString("date")); put("title", o.optString("title")); put("created", o.optLong("created"))
            put("seg_count", seg.count); put("manifest", o.toString()); put("received_at", System.currentTimeMillis())
            put("brief_title", briefTitle); put("brief_text", briefText); put("mag_issue", 0)
            put("words", stats.optInt("words")); put("minutes", stats.optInt("reading_minutes"))
        }, SQLiteDatabase.CONFLICT_REPLACE)
    }

    private fun saveItem(db: SQLiteDatabase, no: Long, kind: String, o: JSONObject, order: Int) {
        val id = o.getString("id")
        val partArr = o.optJSONArray("part")
        val k = partArr?.optInt(0) ?: 1
        val n = partArr?.optInt(1) ?: 1
        val body = o.optJSONArray("body") ?: JSONArray()
        val old = db.rawQuery("SELECT parts FROM items WHERE id=?", arrayOf(id)).use { if (it.moveToFirst()) it.getString(0) else null }
        val parts = if (old != null) JSONObject(old) else JSONObject()
        parts.put(k.toString(), body)
        if (old != null && o.optBoolean("cont")) {
            db.execSQL("UPDATE items SET parts=?, nparts=? WHERE id=?", arrayOf<Any>(parts.toString(), n, id))
        } else {
            val cv = ContentValues().apply {
                put("id", id); put("no", no); put("kind", kind); put("sec", o.optString("sec")); put("sec_title", o.optString("secTitle"))
                put("cat", o.optString("cat")); put("cat_he", o.optString("catHe")); put("title", o.optString("h"))
                put("sub", o.optString("sh")); put("summary", o.optString("sum")); put("parts", parts.toString()); put("nparts", n)
                put("unk", o.optString("unk")); put("src", (o.optJSONArray("src") ?: JSONArray()).toString())
                put("words", o.optInt("w")); put("minutes", o.optInt("rt", 1))
                put("year", if (o.has("year")) o.opt("year").toString() else "")
                put("upd", if (o.optBoolean("upd")) 1 else 0); put("ver", o.optString("ver"))
                put("ord", if (kind == "mag") order * 10 + o.optInt("secIdx") else order)
            }
            if (old == null) db.insert("items", null, cv)
            else { cv.remove("id"); db.update("items", cv, "id=?", arrayOf(id)) }
        }
        db.rawQuery("SELECT rowid, title FROM items WHERE id=?", arrayOf(id)).use { c ->
            if (!c.moveToFirst()) return
            val rowid = c.getLong(0)
            db.execSQL("DELETE FROM items_fts WHERE docid=?", arrayOf<Any>(rowid))
            db.execSQL("INSERT INTO items_fts(docid, title, body) VALUES(?,?,?)", arrayOf<Any>(rowid, c.getString(1) ?: "", bodyOf(parts).joinToString("\n")))
        }
    }

    // ------------------------------------------------------------------ editions and segments out
    fun editions(): List<Edition> =
        readableDatabase.rawQuery("SELECT e.*, (SELECT COUNT(*) FROM segments s WHERE s.no=e.no) have FROM editions e ORDER BY received_at DESC", null)
            .use { c -> buildList { while (c.moveToNext()) add(edition(c)) } }

    fun latestEdition(kind: String? = null): Edition? = editions().firstOrNull { kind == null || it.kind == kind }

    fun haveSegments(no: Long): Set<Int> =
        readableDatabase.rawQuery("SELECT idx FROM segments WHERE no=?", arrayOf(no.toString())).use { c -> buildSet { while (c.moveToNext()) add(c.getInt(0)) } }

    /** From the manifest: part -> segment indices of that part. Empty until the manifest arrived. */
    fun segmentIndicesByPart(no: Long): Map<Int, List<Int>> {
        val m = readableDatabase.rawQuery("SELECT manifest FROM editions WHERE no=?", arrayOf(no.toString())).use { c ->
            if (c.moveToFirst() && !c.isNull(0)) JSONObject(c.getString(0)) else null
        } ?: return emptyMap()
        val segs = m.optJSONArray("segments") ?: return emptyMap()
        val out = LinkedHashMap<Int, MutableList<Int>>()
        for (i in 0 until segs.length()) {
            val s = segs.getJSONObject(i)
            out.getOrPut(s.getInt("part")) { mutableListOf() }.add(s.getInt("i"))
        }
        return out
    }

    // ------------------------------------------------------------------ items
    fun items(no: Long, kind: String): List<Item> = query("SELECT * FROM items WHERE no=? AND kind=? ORDER BY ord", no.toString(), kind)

    fun item(id: String): Item? = query("SELECT * FROM items WHERE id=?", id).firstOrNull()

    fun favorites(): List<Item> = query("SELECT * FROM items WHERE fav=1 ORDER BY opened_at DESC")

    fun continueReading(): Item? = query("SELECT * FROM items WHERE read=0 AND read_pos>0.02 ORDER BY opened_at DESC LIMIT 1").firstOrNull()

    fun search(q: String, kind: String?, onlyFavorites: Boolean, onlyUnread: Boolean): List<Item> {
        val words = q.trim().split(Regex("\\s+")).map { it.replace("\"", "").replace("*", "") }.filter { it.isNotEmpty() }
        if (words.isEmpty()) return emptyList()
        val match = words.joinToString(" ") { "$it*" }
        val sql = StringBuilder("SELECT i.* FROM items i JOIN items_fts f ON f.docid=i.rowid WHERE items_fts MATCH ?")
        val args = mutableListOf(match)
        if (kind != null) { sql.append(" AND i.kind=?"); args += kind }
        if (onlyFavorites) sql.append(" AND i.fav=1")
        if (onlyUnread) sql.append(" AND i.read=0")
        sql.append(" ORDER BY i.no DESC, i.ord LIMIT 200")
        return try { query(sql.toString(), *args.toTypedArray()) } catch (e: Exception) { emptyList() }
    }

    fun setFavorite(id: String, fav: Boolean) {
        writableDatabase.execSQL("UPDATE items SET fav=? WHERE id=?", arrayOf<Any>(if (fav) 1 else 0, id)); bump()
    }

    fun setRead(id: String, read: Boolean) {
        writableDatabase.execSQL("UPDATE items SET read=? WHERE id=?", arrayOf<Any>(if (read) 1 else 0, id)); bump()
    }

    fun setReadPos(id: String, pos: Float) {
        writableDatabase.execSQL("UPDATE items SET read_pos=?, opened_at=?, read=CASE WHEN ?>0.97 THEN 1 ELSE read END WHERE id=?",
            arrayOf<Any>(pos, System.currentTimeMillis(), pos, id))
        bump()
    }

    // ------------------------------------------------------------------ jobs, log, storage
    fun activeJob(): Job? = readableDatabase.rawQuery(
        "SELECT * FROM jobs WHERE status IN ('queued','running','ready') AND created>? ORDER BY created DESC LIMIT 1",
        arrayOf((System.currentTimeMillis() - 6 * 3600_000L).toString())).use { c ->
        if (!c.moveToFirst()) null
        else Job(c.getLong(0), c.getString(1) ?: "", c.getLong(2), c.getLong(3), c.getString(4) ?: "", c.getLong(5), c.getLong(6))
    }

    fun saveJob(j: Job) {
        writableDatabase.insertWithOnConflict("jobs", null, ContentValues().apply {
            put("num", j.num); put("req", j.req); put("created", j.created); put("eta_at", j.etaAt); put("status", j.status)
            put("edition_no", j.editionNo); put("updated", j.updated)
        }, SQLiteDatabase.CONFLICT_REPLACE)
        bump()
    }

    fun logTransfer(kind: String, segments: Int, bytes: Int, seconds: Int, corrected: Int, ok: Boolean, note: String) {
        writableDatabase.execSQL("INSERT INTO line_log VALUES(?,?,?,?,?,?,?,?)",
            arrayOf<Any>(System.currentTimeMillis(), kind, segments, bytes, seconds, corrected, if (ok) 1 else 0, note))
    }

    fun storageBytes(): Long = readableDatabase.path?.let { java.io.File(it).length() } ?: 0L

    /** Deletes editions older than [days] days, except favourite items (they are kept forever). */
    fun cleanup(days: Int) {
        val db = writableDatabase
        val old = db.rawQuery("SELECT no FROM editions WHERE received_at<?", arrayOf((System.currentTimeMillis() - days * 86_400_000L).toString()))
            .use { c -> buildList { while (c.moveToNext()) add(c.getLong(0)) } }
        for (no in old) {
            db.execSQL("DELETE FROM items_fts WHERE docid IN (SELECT rowid FROM items WHERE no=? AND fav=0)", arrayOf<Any>(no))
            db.execSQL("DELETE FROM items WHERE no=? AND fav=0", arrayOf<Any>(no))
            db.execSQL("DELETE FROM segments WHERE no=?", arrayOf<Any>(no))
            db.execSQL("DELETE FROM editions WHERE no=? AND NOT EXISTS(SELECT 1 FROM items WHERE no=?)", arrayOf<Any>(no, no))
        }
        bump()
    }

    // ------------------------------------------------------------------ rows
    private fun query(sql: String, vararg args: String): List<Item> =
        readableDatabase.rawQuery(sql, args).use { c -> buildList { while (c.moveToNext()) add(item(c)) } }

    private fun edition(c: Cursor) = Edition(
        c.getLong(c.getColumnIndexOrThrow("no")), str(c, "id"), str(c, "kind").ifEmpty { "daily" }, str(c, "date"), str(c, "title"),
        c.getLong(c.getColumnIndexOrThrow("created")), c.getInt(c.getColumnIndexOrThrow("seg_count")), c.getInt(c.getColumnIndexOrThrow("have")),
        c.getLong(c.getColumnIndexOrThrow("received_at")), str(c, "brief_title"), str(c, "brief_text"),
        c.getInt(c.getColumnIndexOrThrow("mag_issue")), c.getInt(c.getColumnIndexOrThrow("words")), c.getInt(c.getColumnIndexOrThrow("minutes")))

    private fun item(c: Cursor): Item {
        val parts = JSONObject(str(c, "parts").ifEmpty { "{}" })
        val src = JSONArray(str(c, "src").ifEmpty { "[]" })
        return Item(
            id = str(c, "id"), editionNo = c.getLong(c.getColumnIndexOrThrow("no")), kind = str(c, "kind"), section = str(c, "sec"),
            sectionTitle = str(c, "sec_title"), category = str(c, "cat"), categoryHe = str(c, "cat_he"), title = str(c, "title"),
            subtitle = str(c, "sub"), summary = str(c, "summary"), body = bodyOf(parts), unknown = str(c, "unk"),
            sources = (0 until src.length()).map { src.getJSONObject(it).let { s -> Source(s.optString("n"), s.optString("u")) } },
            words = c.getInt(c.getColumnIndexOrThrow("words")), minutes = c.getInt(c.getColumnIndexOrThrow("minutes")),
            year = str(c, "year"), isUpdate = c.getInt(c.getColumnIndexOrThrow("upd")) == 1, verification = str(c, "ver"),
            order = c.getInt(c.getColumnIndexOrThrow("ord")), readPos = c.getFloat(c.getColumnIndexOrThrow("read_pos")),
            read = c.getInt(c.getColumnIndexOrThrow("read")) == 1, favorite = c.getInt(c.getColumnIndexOrThrow("fav")) == 1,
            complete = parts.length() >= c.getInt(c.getColumnIndexOrThrow("nparts")))
    }

    private fun str(c: Cursor, col: String): String = c.getString(c.getColumnIndexOrThrow(col)) ?: ""

    companion object {
        val version = MutableStateFlow(0L)
        @Volatile private var instance: Store? = null

        fun get(ctx: Context): Store = instance ?: synchronized(this) { instance ?: Store(ctx.applicationContext).also { instance = it } }

        private fun bump() { version.value = version.value + 1 }

        /** The paragraphs of all received parts, in part order. */
        private fun bodyOf(parts: JSONObject): List<String> {
            val keys = parts.keys().asSequence().mapNotNull { it.toIntOrNull() }.sorted()
            return keys.flatMap { k -> parts.getJSONArray(k.toString()).let { a -> (0 until a.length()).map { a.getString(it) } } }.toList()
        }
    }
}
