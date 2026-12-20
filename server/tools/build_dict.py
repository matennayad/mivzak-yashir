"""Build the HB1 DEFLATE preset dictionary (32 KB) from collected Hebrew text.
The same file must be shipped in the Android app (app/src/main/assets/hb1_dict_v1.bin)."""
import json, sys
from mivzak.db import connect
from mivzak.wire import build_dict, DICT_PATH

rows = [r[0] for r in connect().execute(
    "SELECT body FROM articles WHERE body IS NOT NULL AND language='he' AND length(body)>400 ORDER BY collected_at DESC LIMIT 200")]
skeleton = json.dumps([{"id": "1001-n1", "cat": "security", "catHe": "ביטחון", "h": "", "sh": "", "sum": "", "body": [""], "unk": "",
                        "src": [{"n": "ynet", "u": "https://www.ynet.co.il/news/article/", "t": 0}], "upd": False, "w": 0, "rt": 1, "ver": "checked"},
                       {"id": "1001-mfea1", "h": "", "sh": "", "body": ["## "], "sec": "feature", "secTitle": "כתבת היום", "secIdx": 0}],
                      ensure_ascii=False, separators=(",", ":"))
common = ("צה\"ל ראש הממשלה הכנסת הממשלה משרד הביטחון לפי הדיווח על פי הודעת דובר צה\"ל ישראל ירושלים תל אביב עזה לבנון איראן "
          "ארצות הברית הנשיא שר הביטחון האופוזיציה הקואליציה המשטרה בית המשפט העליון כך נמסר עדיין לא ידוע טייס מטוס טיסה נחיתה "
          "המראה חברת התעופה נמל התעופה בן גוריון חקירה ממצאים ")
sample = [skeleton * 3] + rows + [common * 4, skeleton * 4]
d = build_dict(sample)
DICT_PATH.write_bytes(d)
print("dictionary", len(d), "bytes from", len(rows), "articles ->", DICT_PATH)
