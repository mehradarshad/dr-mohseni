"""db.py — ذخیره‌سازی (SQLite) + تنظیمات هر گروه"""

import copy
import json
import sqlite3
import time
from contextlib import contextmanager
from contextvars import ContextVar

from mohseni import config, utils

current_chat = ContextVar("current_chat", default=None)

DB_PATH = config.database_path()
_db: sqlite3.Connection
_cache: dict[int, dict] = {}
_seen: dict[int, tuple] = {}
_known_chats: set[int] = set()

# قفل‌ها (هرکدوم ۵ حالت: خاموش / حذف / اخطار / سکوت / بن)
LOCK_MODES = ["off", "delete", "warn", "mute", "ban"]
LOCKS = {
    "links": "لینک",
    "usernames": "یوزرنیم/منشن",
    "hashtags": "هشتگ",
    "forward": "فوروارد",
    "photo": "عکس",
    "video": "ویدیو",
    "video_note": "ویدیو مسیج",
    "voice": "ویس",
    "audio": "موزیک",
    "document": "فایل",
    "sticker": "استیکر",
    "gif": "گیف",
    "contact": "مخاطب",
    "location": "مکان",
    "poll": "نظرسنجی",
    "game": "بازی",
    "dice": "تاس/شانس",
    "via_bot": "ربات اینلاین",
    "english": "انگلیسی",
    "persian": "فارسی",
    "longtext": "پیام طولانی",
    "text": "متن",
    "service": "پیام ورود/خروج",
    "bots": "افزودن ربات",
}

DEFAULTS = {
    "locks": {k: 0 for k in LOCKS},
    "lock_mute_min": 30,
    # اخطار
    "warn_max": 3,
    "warn_action": "mute",
    "warn_mute_min": 60,
    # ضد اسپم
    "flood_on": False,
    "flood_count": 6,
    "flood_secs": 5,
    "flood_action": "mute",
    "flood_mute_min": 10,
    # خوش‌آمدگویی / کپچا / ضد تبچی
    "welcome_on": False,
    "welcome_del": 0,
    "welcome_text": "سلام {mention} 👋\nبه گروه «{group}» خوش اومدی!\nقوانین رو با نوشتن «قوانین» ببین.",
    "captcha_on": False,
    "captcha_secs": 60,
    "tabchi_on": False,
    "tabchi_min": 10,
    # فیلتر کلمات
    "words": [],
    "words_on": False,
    "profanity_on": False,
    "words_action": "delete",
    # جوین اجباری
    "fjoin_on": False,
    "fjoin_channel": "",
    # قفل زمان‌دار و گزارش روزانه
    "autolock_on": False,
    "autolock_from": "23:00",
    "autolock_to": "07:00",
    "group_locked": False,
    "saved_perms": None,
    "report_on": False,
    "report_time": "22:00",
    "report_last": "",
    # متفرقه
    "rules": "",
    "link": "",
    "log_chat": 0,
    # ── سرگرمی (پنل «سرگرمی») ──
    "f_games": True,
    "f_info": True,
    "f_ai": False,
    "language": "fa",
    "persona": "doctor",
    "count_words": False,
    "import_on": False,
    "manual_lock": False,
    "public_stats": False,
    "f_g_riddle": True,
    "f_g_word": True,
    "f_g_trivia": True,
    "f_g_speed": True,
    "f_g_country": True,
    "f_g_rps": True,
    "f_t_weather": True,
    "f_t_holiday": True,
    "f_t_wiki": True,
    "f_t_space": True,
    "f_t_pets": True,
    "f_t_anime": True,
    "f_t_movie": True,
    "f_t_jokes": True,
    "bday_today": "",
    "f_ship": True,
    "f_price": True,
    "f_tags": True,
    "f_birth": False,
    "f_pick": True,
    "f_doctor": True,
    "f_tone": True,
    "f_lowchat": True,
    "lowchat_hours": 8,
    "lowchat_last": 0,
    "f_inactive": True,
    "inact_tagged": {},
    "inact_last": 0,
    "f_silence": True,
    "silence_hours": 6,
    "quiet": "00:00-08:00",
    "last_msg": 0,
    "silence_ep": 0,
    "f_day": False,
    "day_channel": "",
    "day_last": "",
    "bday_last": "",
    # ── زمان‌بندی و پین‌ها ──
    "lock_until": 0,
    "report_kind": "daily",
    "pins": [],
}

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(chat_id INTEGER PRIMARY KEY, title TEXT, data TEXT NOT NULL DEFAULT '{}');
CREATE TABLE IF NOT EXISTS users(user_id INTEGER PRIMARY KEY, name TEXT, username TEXT);
CREATE INDEX IF NOT EXISTS users_un ON users(username);
CREATE TABLE IF NOT EXISTS msgcount(chat_id INTEGER, user_id INTEGER, day TEXT, n INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY(chat_id, user_id, day));
CREATE TABLE IF NOT EXISTS warns(chat_id INTEGER, user_id INTEGER, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS vips(chat_id INTEGER, user_id INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS adds(chat_id INTEGER, user_id INTEGER, n INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS members(chat_id INTEGER, user_id INTEGER, joined INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS chat_users(chat_id INTEGER, user_id INTEGER, last_seen INTEGER, PRIMARY KEY(chat_id, user_id));
CREATE TABLE IF NOT EXISTS nicks(chat_id INTEGER, user_id INTEGER, name TEXT, PRIMARY KEY(chat_id, user_id));
CREATE INDEX IF NOT EXISTS nicks_name ON nicks(chat_id, name);
CREATE TABLE IF NOT EXISTS names(chat_id INTEGER, user_id INTEGER, name TEXT, disp TEXT, pos INTEGER, PRIMARY KEY(chat_id, user_id, name));
CREATE INDEX IF NOT EXISTS names_name ON names(chat_id, name);
CREATE TABLE IF NOT EXISTS approved(chat_id INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS chat_adders(chat_id INTEGER, user_id INTEGER, name TEXT, username TEXT, ts INTEGER);
CREATE TABLE IF NOT EXISTS punish_log(chat_id INTEGER, user_id INTEGER, kind TEXT, until INTEGER, ts INTEGER, PRIMARY KEY(chat_id, user_id, kind));
CREATE TABLE IF NOT EXISTS points(chat_id INTEGER, user_id INTEGER, ts INTEGER, pts INTEGER);
CREATE TABLE IF NOT EXISTS tagsets(chat_id INTEGER, name TEXT, members TEXT, PRIMARY KEY(chat_id, name));
CREATE TABLE IF NOT EXISTS genders(user_id INTEGER PRIMARY KEY, g TEXT);
CREATE TABLE IF NOT EXISTS births(user_id INTEGER PRIMARY KEY, y INTEGER, m INTEGER, d INTEGER);
CREATE TABLE IF NOT EXISTS ships(id INTEGER PRIMARY KEY AUTOINCREMENT, chat_id INTEGER, a INTEGER, b INTEGER, ts INTEGER);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
CREATE TABLE IF NOT EXISTS wordcount(chat_id INTEGER, word TEXT, user_id INTEGER, n INTEGER, PRIMARY KEY(chat_id, word, user_id));
CREATE TABLE IF NOT EXISTS captcha(chat_id INTEGER, user_id INTEGER, msg_id INTEGER, expires REAL, PRIMARY KEY(chat_id, user_id));
"""


def close():
    if "_db" in globals():
        _db.close()
    _cache.clear()
    _seen.clear()
    _member_seen.clear()
    _known_chats.clear()
    current_chat.set(None)


@contextmanager
def transaction():
    _db.execute("BEGIN")
    try:
        yield
        _db.commit()
    except BaseException:
        _db.rollback()
        raise


def init():
    global _db
    close()
    _db = sqlite3.connect(DB_PATH, isolation_level=None)  # autocommit
    _db.execute("PRAGMA journal_mode=WAL")
    _db.execute("PRAGMA synchronous=NORMAL")
    _db.executescript(_SCHEMA)
    _migrate()


def q(sql, args=()):
    return _db.execute(sql, args)


# ───────────────────── تنظیمات هر گروه ─────────────────────
def get_cfg(chat_id: int) -> dict:
    c = _cache.get(chat_id)
    if c is None:
        row = q("SELECT data FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
        c = copy.deepcopy(DEFAULTS)
        for k, v in (json.loads(row[0]) if row else {}).items():
            if k not in DEFAULTS:
                continue
            if isinstance(c.get(k), dict) and isinstance(v, dict):
                c[k].update(v)
            else:
                c[k] = v
        _cache[chat_id] = c
    return c


def save_cfg(chat_id: int):
    q(
        "INSERT INTO chats(chat_id, data) VALUES(?, ?) ON CONFLICT(chat_id) DO UPDATE SET data=excluded.data",
        (chat_id, json.dumps(get_cfg(chat_id), ensure_ascii=False)),
    )


def ensure_chat(chat):
    if chat.id in _known_chats:
        return
    q(
        "INSERT INTO chats(chat_id, title) VALUES(?, ?) ON CONFLICT(chat_id) DO UPDATE SET title=excluded.title",
        (chat.id, chat.title or ""),
    )
    _known_chats.add(chat.id)


def chat_title(chat_id: int) -> str:
    row = q("SELECT title FROM chats WHERE chat_id=?", (chat_id,)).fetchone()
    return (row[0] if row else "") or ""


def all_chat_ids() -> list[int]:
    return [r[0] for r in q("SELECT chat_id FROM chats")]


# ───────────────────── کاربران ─────────────────────
def touch_user(u):
    val = (u.full_name, (u.username or "").lower())
    if _seen.get(u.id) != val:
        q(
            "INSERT INTO users(user_id, name, username) VALUES(?,?,?) "
            "ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, username=COALESCE(NULLIF(excluded.username,''), users.username)",
            (u.id, *val),
        )
        _seen[u.id] = val


def user_name(uid: int):
    row = q("SELECT name FROM users WHERE user_id=?", (uid,)).fetchone()
    return row[0] if row else None


def by_username(un: str):
    return q(
        "SELECT u.user_id,u.name FROM users u JOIN chat_users c ON c.user_id=u.user_id WHERE c.chat_id=? AND u.username=? ORDER BY c.last_seen DESC LIMIT 1",
        (current_chat.get(), un.lstrip("@").lower()),
    ).fetchone()


# ───────────────────── آمار پیام‌ها ─────────────────────
def count_message(chat_id: int, user_id: int):
    q(
        "INSERT INTO msgcount(chat_id, user_id, day, n) VALUES(?,?,?,1) "
        "ON CONFLICT(chat_id, user_id, day) DO UPDATE SET n=n+1",
        (chat_id, user_id, utils.today()),
    )


def stats_top(chat_id: int, day: str | None = None, limit: int = 10):
    sql = (
        "SELECT m.user_id, COALESCE(u.name, CAST(m.user_id AS TEXT)), SUM(m.n) AS s FROM msgcount m "
        "LEFT JOIN users u ON u.user_id=m.user_id WHERE m.chat_id=?"
    )
    args: list = [chat_id]
    if day:
        sql += " AND m.day=?"
        args.append(day)
    return q(sql + " GROUP BY m.user_id ORDER BY s DESC LIMIT ?", (*args, limit)).fetchall()


def stats_totals(chat_id: int, day: str | None = None):
    sql, args = "SELECT COALESCE(SUM(n),0), COUNT(DISTINCT user_id) FROM msgcount WHERE chat_id=?", [chat_id]
    if day:
        sql += " AND day=?"
        args.append(day)
    return q(sql, args).fetchone()


def user_stats(chat_id: int, user_id: int):
    t = q(
        "SELECT COALESCE(SUM(n),0) FROM msgcount WHERE chat_id=? AND user_id=? AND day=?",
        (chat_id, user_id, utils.today()),
    ).fetchone()[0]
    a = q(
        "SELECT COALESCE(SUM(n),0) FROM msgcount WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    ).fetchone()[0]
    return t, a


# ───────────────────── اخطار / ویژه / ادد ─────────────────────
def add_warn(chat_id, user_id) -> int:
    q("INSERT INTO warns VALUES(?,?,1) ON CONFLICT(chat_id,user_id) DO UPDATE SET n=n+1", (chat_id, user_id))
    return get_warns(chat_id, user_id)


def get_warns(chat_id, user_id) -> int:
    row = q("SELECT n FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
    return row[0] if row else 0


def reset_warns(chat_id, user_id):
    q("DELETE FROM warns WHERE chat_id=? AND user_id=?", (chat_id, user_id))


def add_vip(chat_id, user_id):
    q("INSERT OR IGNORE INTO vips VALUES(?,?)", (chat_id, user_id))


def del_vip(chat_id, user_id):
    q("DELETE FROM vips WHERE chat_id=? AND user_id=?", (chat_id, user_id))


def is_vip(chat_id, user_id) -> bool:
    return q("SELECT 1 FROM vips WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone() is not None


def list_vips(chat_id):
    return q(
        "SELECT v.user_id, COALESCE(u.name, CAST(v.user_id AS TEXT)) FROM vips v "
        "LEFT JOIN users u ON u.user_id=v.user_id WHERE v.chat_id=?",
        (chat_id,),
    ).fetchall()


def set_join(chat_id, user_id):
    q("INSERT OR REPLACE INTO members VALUES(?,?,?)", (chat_id, user_id, int(time.time())))


def get_join(chat_id, user_id):
    row = q("SELECT joined FROM members WHERE chat_id=? AND user_id=?", (chat_id, user_id)).fetchone()
    return row[0] if row else None


# ───────────────────── کپچا ─────────────────────
def captcha_add(chat_id, user_id, msg_id, expires):
    q("INSERT OR REPLACE INTO captcha VALUES(?,?,?,?)", (chat_id, user_id, msg_id, expires))


def captcha_get(chat_id, user_id):
    return q(
        "SELECT msg_id, expires FROM captcha WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    ).fetchone()


def captcha_del(chat_id, user_id):
    q("DELETE FROM captcha WHERE chat_id=? AND user_id=?", (chat_id, user_id))


def captcha_all():
    return q("SELECT chat_id, user_id, msg_id, expires FROM captcha").fetchall()


# ───────────────────── اعضای دیده‌شده در هر گروه (برای شیپ، تگ، انتخاب تصادفی) ─────────────────────
_member_seen: dict[tuple, float] = {}


def touch_member(chat_id: int, user_id: int):
    """ربات لیست اعضا رو از تلگرام نمی‌تونه بگیره؛ فقط کسایی رو می‌شناسه که پیام دادن (هر ۱۰ دقیقه یه بار ثبت می‌شه)"""
    now = time.time()
    if now - _member_seen.get((chat_id, user_id), 0) < 60:
        return
    _member_seen[(chat_id, user_id)] = now
    q(
        "INSERT INTO chat_users VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET last_seen=excluded.last_seen",
        (chat_id, user_id, int(now)),
    )


def forget_member(chat_id: int, user_id: int):
    _member_seen.pop((chat_id, user_id), None)
    q("DELETE FROM chat_users WHERE chat_id=? AND user_id=?", (chat_id, user_id))


def chat_user_ids(chat_id: int, days: int = 60) -> list[int]:
    since = int(time.time()) - days * 86400
    return [
        r[0] for r in q("SELECT user_id FROM chat_users WHERE chat_id=? AND last_seen>=?", (chat_id, since))
    ]


def quietest_users(chat_id: int, days: int = 7, limit: int = 3) -> list[int]:
    """کم‌چت‌ترین اعضا توی ۷ روز گذشته (کسایی که اصلاً پیام ندادن هم حساب می‌شن)"""
    since_day = time.strftime("%Y-%m-%d", time.localtime(time.time() - days * 86400))
    rows = q(
        "SELECT cu.user_id, COALESCE(SUM(m.n), 0) AS s FROM chat_users cu "
        "LEFT JOIN msgcount m ON m.chat_id=cu.chat_id AND m.user_id=cu.user_id AND m.day>=? "
        "WHERE cu.chat_id=? AND cu.last_seen>=? GROUP BY cu.user_id ORDER BY s ASC LIMIT ?",
        (since_day, chat_id, int(time.time()) - 60 * 86400, limit),
    ).fetchall()
    return [r[0] for r in rows]


# ───────────────────── اسم / جنسیت / گروه‌های تگ ─────────────────────
def set_gender(chat_id, user_id, g):
    q(
        "INSERT INTO group_genders VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET g=excluded.g",
        (chat_id, user_id, g),
    )


def users_by_gender(chat_id, g) -> list[int]:
    return [
        r[0]
        for r in q(
            "SELECT cu.user_id FROM chat_users cu JOIN group_genders x ON cu.chat_id=x.chat_id AND x.user_id=cu.user_id "
            "WHERE cu.chat_id=? AND x.g=?",
            (chat_id, g),
        )
    ]


def set_tagset(chat_id, name, uids):
    q(
        "INSERT INTO tagsets VALUES(?,?,?) ON CONFLICT(chat_id,name) DO UPDATE SET members=excluded.members",
        (chat_id, name, json.dumps(list(uids))),
    )


def get_tagset(chat_id, name):
    row = q("SELECT members FROM tagsets WHERE chat_id=? AND name=?", (chat_id, name)).fetchone()
    return json.loads(row[0]) if row else None


def del_tagset(chat_id, name) -> bool:
    return q("DELETE FROM tagsets WHERE chat_id=? AND name=?", (chat_id, name)).rowcount > 0


def list_tagsets(chat_id):
    return [
        (r[0], json.loads(r[1])) for r in q("SELECT name, members FROM tagsets WHERE chat_id=?", (chat_id,))
    ]


# ───────────────────── تولد (شمسی) ─────────────────────
def set_birth(chat_id, user_id, y, m, d):
    q(
        "INSERT INTO group_births VALUES(?,?,?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET y=excluded.y, m=excluded.m, d=excluded.d",
        (chat_id, user_id, y, m, d),
    )


def get_birth(chat_id, user_id):
    return q(
        "SELECT y, m, d FROM group_births WHERE chat_id=? AND user_id=?",
        (
            chat_id,
            user_id,
        ),
    ).fetchone()


def births_on(chat_id, days: list[tuple]):
    """تولدهای امروز (لیست (ماه، روز)) برای اعضای شناخته‌شدهٔ این گروه → [(uid, سال تولد)]"""
    out = []
    for m, d in days:
        out += q(
            "SELECT b.user_id, b.y FROM group_births b JOIN chat_users cu ON cu.chat_id=b.chat_id AND cu.user_id=b.user_id "
            "WHERE cu.chat_id=? AND b.m=? AND b.d=?",
            (chat_id, m, d),
        ).fetchall()
    return out


def births_in_chat(chat_id):
    return q(
        "SELECT b.user_id, b.y, b.m, b.d FROM group_births b JOIN chat_users cu ON cu.chat_id=b.chat_id AND cu.user_id=b.user_id "
        "WHERE cu.chat_id=?",
        (chat_id,),
    ).fetchall()


# ───────────────────── شیپ ─────────────────────
def del_gender(chat_id, user_id):
    return (
        q(
            "DELETE FROM group_genders WHERE chat_id=? AND user_id=?",
            (
                chat_id,
                user_id,
            ),
        ).rowcount
        > 0
    )


def del_birth(chat_id, user_id):
    return (
        q(
            "DELETE FROM group_births WHERE chat_id=? AND user_id=?",
            (
                chat_id,
                user_id,
            ),
        ).rowcount
        > 0
    )


def get_gender(chat_id, user_id):
    row = q(
        "SELECT g FROM group_genders WHERE chat_id=? AND user_id=?",
        (
            chat_id,
            user_id,
        ),
    ).fetchone()
    return row[0] if row else None


# ───────────────────── کاربرای ساکت (برای «۲۴ ساعت چت نکردی») ─────────────────────
def last_ship(chat_id):
    return q("SELECT id, a, b, ts FROM ships WHERE chat_id=? ORDER BY id DESC LIMIT 1", (chat_id,)).fetchone()


def add_ship(chat_id, a, b, ts):
    q("INSERT INTO ships(chat_id, a, b, ts) VALUES(?,?,?,?)", (chat_id, a, b, ts))


def recent_ships(chat_id, limit=10):
    return q(
        "SELECT a, b, ts FROM ships WHERE chat_id=? ORDER BY id DESC LIMIT ?", (chat_id, limit)
    ).fetchall()


# ───────────────────── کلید-مقدار (مثلاً آیدی صاحب ربات) ─────────────────────
def kv_get(k, default=None):
    row = q("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return row[0] if row else default


def kv_set(k, v):
    q("INSERT INTO kv VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, str(v)))


def stats_overview():
    return (
        q("SELECT COUNT(*) FROM chats").fetchone()[0],
        q("SELECT COUNT(*) FROM users").fetchone()[0],
        q("SELECT COALESCE(SUM(n),0) FROM msgcount").fetchone()[0],
    )


# ───────────────────── حذف اسم / جنسیت / تولد ─────────────────────
def idle_users(chat_id, min_idle_s, max_idle_s):
    now = int(time.time())
    return q(
        "SELECT user_id, last_seen FROM chat_users WHERE chat_id=? AND last_seen<=? AND last_seen>=? ORDER BY last_seen",
        (chat_id, now - min_idle_s, now - max_idle_s),
    ).fetchall()


# ───────────────────── شمارش کلمه‌ها («تعداد دفعات فلان») ─────────────────────
def count_words(chat_id, user_id, words):
    """words: لیست کلمه‌های نرمال‌شدهٔ یک پیام (فقط شمارنده نگه می‌داریم، نه متن پیام)"""
    if not words:
        return
    agg: dict = {}
    for w in words:
        agg[w] = agg.get(w, 0) + 1
    with transaction():
        if kv_get(f"wc_since_{chat_id}") is None:
            kv_set(f"wc_since_{chat_id}", int(time.time()))
        _db.executemany(
            "INSERT INTO wordcount VALUES(?,?,?,?) ON CONFLICT(chat_id,word,user_id) DO UPDATE SET n=n+excluded.n",
            [(chat_id, w, user_id, n) for w, n in agg.items()],
        )


def word_stats(chat_id, word):
    rows = q(
        "SELECT user_id, n FROM wordcount WHERE chat_id=? AND word=? ORDER BY n DESC", (chat_id, word)
    ).fetchall()
    since = kv_get(f"wc_since_{chat_id}")
    return sum(r[1] for r in rows), rows[:3], int(since) if since else None


# ───────────────────── اسم‌ها (تا ۲ اسم برای هر نفر) ─────────────────────
def _migrate():
    version = q("PRAGMA user_version").fetchone()[0]
    if version > 2:
        raise RuntimeError("Database is newer than this bot")
    with transaction():
        if version < 1:
            q("INSERT OR IGNORE INTO names SELECT chat_id,user_id,name,name,0 FROM nicks")
            # Leave unscoped legacy birthdays and genders offline. Never infer approval.
            q(
                "CREATE TABLE IF NOT EXISTS group_births(chat_id INTEGER,user_id INTEGER,y INTEGER,m INTEGER,d INTEGER,PRIMARY KEY(chat_id,user_id))"
            )
            q(
                "CREATE TABLE IF NOT EXISTS group_genders(chat_id INTEGER,user_id INTEGER,g TEXT,PRIMARY KEY(chat_id,user_id))"
            )
            for cid, raw in q("SELECT chat_id,data FROM chats").fetchall():
                cfg = json.loads(raw)
                cfg.update(
                    f_ai=False,
                    f_birth=False,
                    manual_lock=bool(
                        cfg.get("lock_until") or (cfg.get("group_locked") and not cfg.get("autolock_on"))
                    ),
                )
                q("UPDATE chats SET data=? WHERE chat_id=?", (json.dumps(cfg), cid))
            q("PRAGMA user_version=1")
        if version < 2:
            q(
                "CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,chat_id INTEGER,actor TEXT,action TEXT,target INTEGER,reason TEXT,result TEXT,ts INTEGER)"
            )
            q("CREATE INDEX IF NOT EXISTS audit_by_chat ON audit(chat_id,id)")
            q("CREATE INDEX IF NOT EXISTS activity ON msgcount(chat_id,day)")
            q("PRAGMA user_version=2")


def get_names(chat_id, user_id):
    return q(
        "SELECT name, disp FROM names WHERE chat_id=? AND user_id=? ORDER BY pos", (chat_id, user_id)
    ).fetchall()


def add_name(chat_id, user_id, name, disp, replace_pos=None):
    """replace_pos=None → اضافه (حداکثر ۲ اسم)؛ ۰ یا ۱ → جایگزین اسم اول/دوم"""
    cur = get_names(chat_id, user_id)
    if replace_pos is not None and replace_pos < len(cur):
        q(
            "DELETE FROM names WHERE chat_id=? AND user_id=? AND name=?",
            (chat_id, user_id, cur[replace_pos][0]),
        )
        pos = replace_pos
    else:
        pos = len(cur)
    q("INSERT OR REPLACE INTO names VALUES(?,?,?,?,?)", (chat_id, user_id, name, disp, pos))


def set_nick(chat_id, user_id, name):  # سازگاری با کد قدیمی: همه رو با یه اسم عوض می‌کنه
    q("DELETE FROM names WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    add_name(chat_id, user_id, name, name)


def get_nick(chat_id, user_id):
    n = get_names(chat_id, user_id)
    return n[0][1] if n else None


def users_by_nick(chat_id, name) -> list[int]:
    return [r[0] for r in q("SELECT user_id FROM names WHERE chat_id=? AND name=?", (chat_id, name))]


def del_nick(chat_id, user_id):
    return q("DELETE FROM names WHERE chat_id=? AND user_id=?", (chat_id, user_id)).rowcount > 0


def display_name(user_id, chat_id=None):
    """اسمی که توی ربات براش ثبت شده؛ اگه نبود اسم تلگرامش"""
    row = q(
        "SELECT disp FROM names WHERE chat_id=? AND user_id=? ORDER BY pos LIMIT 1",
        (chat_id if chat_id is not None else current_chat.get(), user_id),
    ).fetchone()
    return row[0] if row else user_name(user_id)


# ───────────────────── گروه‌های مجاز ─────────────────────
def is_approved(chat_id) -> bool:
    return q("SELECT 1 FROM approved WHERE chat_id=?", (chat_id,)).fetchone() is not None


def approve(chat_id):
    q("INSERT OR IGNORE INTO approved VALUES(?)", (chat_id,))


def unapprove(chat_id):
    q("DELETE FROM approved WHERE chat_id=?", (chat_id,))
    q("DELETE FROM captcha WHERE chat_id=?", (chat_id,))
    if get_cfg(chat_id)["f_ai"]:
        get_cfg(chat_id)["f_ai"] = False
        save_cfg(chat_id)
    from mohseni.integrations import ai

    ai.clear(chat_id)


def add_adder(chat_id, user_id, name, username):
    q("INSERT INTO chat_adders VALUES(?,?,?,?,?)", (chat_id, user_id, name, username or "", int(time.time())))


def adders(chat_id):
    return q(
        "SELECT user_id, name, username, ts FROM chat_adders WHERE chat_id=? ORDER BY ts DESC", (chat_id,)
    ).fetchall()


def all_chats():
    return q("SELECT chat_id, title FROM chats ORDER BY title").fetchall()


def known_users(chat_id):
    return q(
        "SELECT u.user_id, u.name, u.username, cu.last_seen FROM chat_users cu JOIN users u ON u.user_id=cu.user_id "
        "WHERE cu.chat_id=? ORDER BY cu.last_seen DESC",
        (chat_id,),
    ).fetchall()


# ───────────────────── لیست سکوت‌شده‌ها / بن‌شده‌ها ─────────────────────
def log_punish(chat_id, user_id, kind, seconds=None):
    until = int(time.time() + seconds) if seconds else 0
    q(
        "INSERT OR REPLACE INTO punish_log VALUES(?,?,?,?,?)",
        (chat_id, user_id, kind, until, int(time.time())),
    )


def clear_punish(chat_id, user_id, kind):
    q("DELETE FROM punish_log WHERE chat_id=? AND user_id=? AND kind=?", (chat_id, user_id, kind))


def list_punish(chat_id, kind):
    now = int(time.time())
    q("DELETE FROM punish_log WHERE until>0 AND until<?", (now,))
    return q(
        "SELECT user_id, until FROM punish_log WHERE chat_id=? AND kind=? ORDER BY ts DESC", (chat_id, kind)
    ).fetchall()


# ───────────────────── آمار بازه‌ای ─────────────────────
def stats_top_range(chat_id, since_day, limit=10):
    return q(
        "SELECT m.user_id, COALESCE(u.name, m.user_id), SUM(m.n) s FROM msgcount m LEFT JOIN users u ON u.user_id=m.user_id "
        "WHERE m.chat_id=? AND m.day>=? GROUP BY m.user_id ORDER BY s DESC LIMIT ?",
        (chat_id, since_day, limit),
    ).fetchall()


def stats_total_range(chat_id, since_day):
    r = q(
        "SELECT COALESCE(SUM(n),0), COUNT(DISTINCT user_id) FROM msgcount WHERE chat_id=? AND day>=?",
        (chat_id, since_day),
    ).fetchone()
    return r[0], r[1]


def user_stats_range(chat_id, user_id, since_day):
    return q(
        "SELECT COALESCE(SUM(n),0) FROM msgcount WHERE chat_id=? AND user_id=? AND day>=?",
        (chat_id, user_id, since_day),
    ).fetchone()[0]


def user_rank(chat_id, user_id):
    mine = user_stats_range(chat_id, user_id, "0000-00-00")
    higher = q(
        "SELECT COUNT(*) FROM (SELECT user_id, SUM(n) s FROM msgcount WHERE chat_id=? GROUP BY user_id) WHERE s>?",
        (chat_id, mine),
    ).fetchone()[0]
    return higher + 1


def add_count(chat_id, user_id, day, n):
    q(
        "INSERT INTO msgcount(chat_id, user_id, day, n) VALUES(?,?,?,?) ON CONFLICT(chat_id,user_id,day) DO UPDATE SET n=n+excluded.n",
        (chat_id, user_id, day, n),
    )


# ───────────────────── امتیاز بازی‌ها ─────────────────────
def add_points(chat_id, user_id, pts):
    q("INSERT INTO points VALUES(?,?,?,?)", (chat_id, user_id, int(time.time()), pts))


def top_points(chat_id, since_ts=0, limit=10):
    return q(
        "SELECT user_id, SUM(pts) s FROM points WHERE chat_id=? AND ts>=? GROUP BY user_id ORDER BY s DESC LIMIT ?",
        (chat_id, since_ts, limit),
    ).fetchall()


def user_points(chat_id, user_id):
    return q(
        "SELECT COALESCE(SUM(pts),0) FROM points WHERE chat_id=? AND user_id=?", (chat_id, user_id)
    ).fetchone()[0]


# ───────────────────── ایمپورت تاریخچه (خروجی تلگرام دسکتاپ) ─────────────────────
def bulk_import(chat_id, words, counts, users, first_ts, sig):
    """words {(uid, کلمه): n} ، counts {(uid, روز): n} ، users {uid: (نام, آخرین زمان)}"""
    with transaction():
        if kv_get(f"wc_import_{chat_id}") == sig:
            return
        _db.executemany(
            "INSERT INTO wordcount VALUES(?,?,?,?) ON CONFLICT(chat_id,word,user_id) DO UPDATE SET n=n+excluded.n",
            [(chat_id, w, u, n) for (u, w), n in words.items()],
        )
        _db.executemany(
            "INSERT INTO msgcount(chat_id, user_id, day, n) VALUES(?,?,?,?) "
            "ON CONFLICT(chat_id,user_id,day) DO UPDATE SET n=n+excluded.n",
            [(chat_id, u, d, n) for (u, d), n in counts.items()],
        )
        for u, (name, ts) in users.items():
            _db.execute("INSERT OR IGNORE INTO users(user_id, name, username) VALUES(?,?,'')", (u, name))
            _db.execute(
                "INSERT INTO chat_users VALUES(?,?,?) ON CONFLICT(chat_id,user_id) DO UPDATE SET "
                "last_seen=MAX(last_seen, excluded.last_seen)",
                (chat_id, u, ts),
            )
        old = kv_get(f"wc_since_{chat_id}")
        kv_set(f"wc_since_{chat_id}", min(int(old), first_ts) if old else first_ts)
        kv_set(f"wc_import_{chat_id}", sig)


def dec_warn(chat_id, user_id) -> int:
    q("UPDATE warns SET n=n-1 WHERE chat_id=? AND user_id=?", (chat_id, user_id))
    q("DELETE FROM warns WHERE chat_id=? AND user_id=? AND n<=0", (chat_id, user_id))
    return get_warns(chat_id, user_id)


def list_warns(chat_id):
    return q("SELECT user_id, n FROM warns WHERE chat_id=? AND n>0 ORDER BY n DESC", (chat_id,)).fetchall()


def stats_everyone(chat_id, since_day="0000-00-00"):
    """همهٔ اعضایی که ربات می‌شناسه (حتی اونایی که پیام نداده‌ان) با تعداد پیامشون از since_day"""
    return q(
        "SELECT x.user_id, COALESCE(u.name, CAST(x.user_id AS TEXT)), COALESCE(SUM(m.n), 0) AS s FROM "
        "(SELECT user_id FROM chat_users WHERE chat_id=? UNION SELECT user_id FROM msgcount WHERE chat_id=?) x "
        "LEFT JOIN users u ON u.user_id=x.user_id LEFT JOIN msgcount m ON m.user_id=x.user_id AND m.chat_id=? AND m.day>=? "
        "GROUP BY x.user_id ORDER BY s DESC",
        (chat_id, chat_id, chat_id, since_day),
    ).fetchall()


def reset_ships(chat_id):
    q("DELETE FROM ships WHERE chat_id=?", (chat_id,))


def reset_points(chat_id):
    q("DELETE FROM points WHERE chat_id=?", (chat_id,))


def remove_name(chat_id, user_id, name) -> bool:
    return (
        q("DELETE FROM names WHERE chat_id=? AND user_id=? AND name=?", (chat_id, user_id, name)).rowcount > 0
    )


def audit(cid, actor, action, target=None, reason="", result="ok"):
    return q(
        "INSERT INTO audit(chat_id,actor,action,target,reason,result,ts) VALUES(?,?,?,?,?,?,?)",
        (cid, str(actor), action, target, reason[:180], result, int(time.time())),
    ).lastrowid


def events(cid, query="", limit=100):
    rows = q(
        """SELECT id,actor,action,target,reason,result,ts FROM audit WHERE chat_id=?
        AND instr(lower(actor||' '||action||' '||coalesce(target,'')||' '||reason||' '||result),lower(?))>0
        ORDER BY id DESC LIMIT ?""",
        (cid, query, limit),
    )
    return [dict(zip(("id", "actor", "action", "target", "reason", "result", "ts"), row)) for row in rows]


def forget_profile(cid, uid):
    """Erase social data. Keep enforcement and accountability records independent."""
    with transaction():
        for table in (
            "group_births",
            "group_genders",
            "names",
            "nicks",
            "chat_users",
            "msgcount",
            "wordcount",
            "points",
        ):
            q(f"DELETE FROM {table} WHERE chat_id=? AND user_id=?", (cid, uid))
        for table in ("genders", "births"):
            q(f"DELETE FROM {table} WHERE user_id=?", (uid,))
        q("DELETE FROM ships WHERE chat_id=? AND (a=? OR b=?)", (cid, uid, uid))
        for name, ids in list_tagsets(cid):
            if uid in ids:
                set_tagset(cid, name, [u for u in ids if u != uid])
        q(
            "DELETE FROM users WHERE user_id=? AND NOT EXISTS(SELECT 1 FROM chat_users WHERE user_id=?)",
            (uid, uid),
        )
        get_cfg(cid)["inact_tagged"].pop(str(uid), None)
        save_cfg(cid)
    _member_seen.pop((cid, uid), None)
    _seen.pop(uid, None)
