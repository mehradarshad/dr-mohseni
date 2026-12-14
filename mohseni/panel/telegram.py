"""panel.py — پنل شیشه‌ای تنظیمات (دکمه‌های اینلاین)"""

import os
import time
from datetime import timedelta
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.constants import ParseMode
from telegram.error import BadRequest, TelegramError

from mohseni import utils
from mohseni.integrations import ai
from mohseni.storage import db
from mohseni.storage.db import LOCKS

MODE_ICON = ["⚪️", "🗑", "⚠️", "🔇", "🚫"]
ACT = {"delete": "🗑 حذف", "warn": "⚠️ اخطار", "mute": "🔇 سکوت", "ban": "🚫 بن", "kick": "👢 اخراج"}

BOOLS = {
    "public_stats",
    "count_words",
    "import_on",
    "flood_on",
    "welcome_on",
    "captcha_on",
    "tabchi_on",
    "words_on",
    "profanity_on",
    "fjoin_on",
    "autolock_on",
    "report_on",
    "f_ship",
    "f_price",
    "f_tags",
    "f_birth",
    "f_pick",
    "f_doctor",
    "f_tone",
    "f_lowchat",
    "f_silence",
    "f_day",
    "f_inactive",
    "f_games",
    "f_info",
    "f_ai",
    "f_g_riddle",
    "f_g_word",
    "f_g_trivia",
    "f_g_speed",
    "f_g_country",
    "f_g_rps",
    "f_t_weather",
    "f_t_holiday",
    "f_t_wiki",
    "f_t_space",
    "f_t_pets",
    "f_t_anime",
    "f_t_movie",
    "f_t_jokes",
}
NUMS = {  # کلید: (حداقل، حداکثر، گام)
    "warn_max": (1, 10, 1),
    "flood_count": (2, 30, 1),
    "flood_secs": (1, 60, 1),
    "tabchi_min": (5, 180, 5),
}
CYCLES = {
    "warn_action": ["mute", "ban", "kick"],
    "flood_action": ["delete", "warn", "mute", "ban"],
    "words_action": ["delete", "warn", "mute", "ban"],
    "warn_mute_min": [10, 60, 180, 720, 1440],
    "flood_mute_min": [1, 5, 10, 30, 60],
    "lock_mute_min": [10, 30, 60, 360, 1440],
    "captcha_secs": [30, 60, 120, 300],
    "welcome_del": [0, 30, 60, 300],
    "autolock_from": ["21:00", "22:00", "23:00", "00:00", "01:00"],
    "autolock_to": ["05:00", "06:00", "07:00", "08:00", "09:00"],
    "report_time": ["19:00", "20:00", "21:00", "22:00", "23:00", "00:00"],
    "persona": ["doctor", "friendly", "formal"],
    "language": ["fa", "en"],
    "report_kind": ["daily", "weekly", "all"],
    "lowchat_hours": [2, 4, 6, 8, 12, 24],
    "silence_hours": [3, 6, 12, 24],
    "quiet": ["00:00-08:00", "23:00-09:00", "01:00-07:00", "02:00-10:00"],
}

HELP_MOD = """👮 <b>مدیریت اعضا</b>
• <b>سکوت</b> / میوت [مدت] — «سکوت 30» (بدون واحد = دیقه) ؛ رفع سکوت
• <b>بن</b> [مدت] ؛ رفع بن
• <b>اخراج</b> / کیک
• <b>اخطار</b> [دلیل] / گستاخ ؛ اخطارها ؛ حذف اخطار
• <b>تنظیم ادمین</b> [full] ؛ عزل ؛ تنظیم لقب متن
• <b>پین</b> ؛ حذف پین
• <b>قفل گروه</b> [مدت] (مثلاً «قفل گروه 30») ؛ باز کردن گروه
• <b>تنظیم ویژه</b> (معاف از قفل‌ها) ؛ حذف ویژه ؛ لیست ویژه
• <b>حذف</b> (ریپلای) ؛ حذف 200 (با تأیید) ؛ پاکسازی [تعداد]"""

HELP_SEC = """🔒 <b>امنیت و تنظیمات</b>
تنظیم‌های اصلی از پنل (⚙️ تنظیمات) انجام می‌شه: قفل‌ها، ضد اسپم، اخطارها، کپچا، جوین اجباری، خوش‌آمد، زمان‌بندی‌ها و لیست‌ها.
• فیلتر کلمه1, کلمه2 ؛ حذف فیلتر ؛ لیست فیلتر
• تنظیم خوشامد متن ({name} {mention} {group}) ؛ تنظیم قوانین متن ؛ تنظیم لینک
• قوانین ؛ لینک ؛ آیدی ؛ اطلاعات ؛ ادمین‌ها ؛ ریپورت
• /setchannel @کانال (جوین اجباری) ؛ /setautolock 23:30 07:15 ؛ /setlog -100…
• تأیید حذف 200 پیام با دکمهٔ «بله، پاک کن» انجام می‌شه"""

HELP_STATS = """📊 <b>آمار</b>
• آمار ؛ آمار هفتگی ؛ آمار کل (همهٔ اعضا) ؛ آمار کاربر (ریپلای) ؛ آمار من
• تنظیم آمار خودکار 22:30 [روزانه|هفتگی|کل] ؛ حذف آمار خودکار ؛ وضعیت آمار خودکار
• تعداد دفعات سلام — چند بار یه کلمه گفته شده
• /privacy حریم خصوصی، /forget حذف داده، /summary خلاصه، /setup راه‌اندازی، /preview آزمایش پیام\n• ایمپورت تاریخچه: result.json خروجی تلگرام دسکتاپ رو با کپشن «ایمپورت تاریخچه» بفرست تا آمار و شمارش از اول گروه حساب بشه"""

HELP_SOCIAL = """👥 <b>پروفایل، تگ، تولد</b>
• تنظیم اسم علی ؛ تنظیم جنسیت پسر ؛ تنظیم تولد 1388/05/12 — چندتا توی یه پیام هم می‌شه (تا 2 اسم برای هر نفر)
• تگ علی ؛ تگ علی و رضا (بین اسم‌ها «و») ؛ تگ همه (فقط مدیر)
• گروه تگ: چند نفر رو منشن کن ← ریپلای «تنظیم اسم_گروه» ؛ افزودن به گروه X @کسی ؛ حذف از گروه X @کسی ؛ لیست تگ ها
• شیپ ؛ شیپ ها ؛ تولدها
• قیمت دلار ؛ قیمت 12 دلار ؛ ساعت / تاریخ / تقویم"""

HELP_PERSONA = """🎭 <b>دکتر محسنی و هوش مصنوعی</b>
• فقط بنویس «دکتر» یا «دکی» یا «محسنی» یا «دکتر محسنی» (بدون چیز دیگه) تا جواب بده
• «دکتر X یا Y؟» ← یکی رو انتخاب می‌کنه ؛ «کی از همه خوشگل‌تره؟» ← یه نفر رو تگ می‌کنه
• ربات رو منشن (@) کن یا روی پیامش ریپلای بزن تا با هوش مصنوعی چت کنه (15 ثانیه کول‌داون)
• لحن دوستانه و بقیهٔ شخصیت‌ها از پنل ← 🧰 امکانات قابل تنظیمه"""

HELP_GAMES = """🎮 <b>بازی‌ها و ابزارها</b>
🧩 معما ؛ حدس کلمه ؛ مسابقه ؛ مسابقه سرعت ؛ حدس کشور ؛ حدس پایتخت ؛ سنگ کاغذ قیچی (ریپلای = دوئل)
🏆 جدول امتیاز [هفتگی|ماهانه] ؛ امتیاز من
🌍 هوا تهران [5 روز] ؛ تعطیلات آلمان ؛ ویکی تهران ؛ عکس فضا ؛ کشور ژاپن
🐱 گربه ؛ سگ ؛ انیمه X ؛ انیمه برتر ؛ فیلم X
😄 جوک ؛ جوک انگلیسی ؛ دانستنی ؛ فکت ؛ فال ؛ فال حافظ
🎲 تاس ؛ دارت ؛ بسکتبال ؛ فوتبال ؛ بولینگ ؛ اسلات ؛ سکه"""


def _cb(chat_id, kind, arg="", extra=""):
    return f"s|{chat_id}|{kind}|{arg}|{extra}"


def _tgl(c, cfg, key, label, sec):
    return [Btn(f"{'✅' if cfg[key] else '❌'} {label}", callback_data=_cb(c, "t", key, sec))]


def _cyc(c, cfg, key, label, sec, fmt=lambda v: v):
    return [Btn(f"{label}: {fmt(cfg[key])}", callback_data=_cb(c, "c", key, sec))]


KEY_SEC = {
    "report_time": "stats",
    "autolock_from": "autolock",
    "autolock_to": "autolock",
    "quiet_a": "fun_time",
    "quiet_b": "fun_time",
}


def tget(cfg, key) -> str:
    if key in ("quiet_a", "quiet_b"):
        return cfg["quiet"].split("-")[0 if key == "quiet_a" else 1]
    return cfg[key]


def tset(cfg, key, val):
    if key in ("quiet_a", "quiet_b"):
        a_, b_ = cfg["quiet"].split("-")
        cfg["quiet"] = f"{val}-{b_}" if key == "quiet_a" else f"{a_}-{val}"
    else:
        cfg[key] = val


def adjust_time(cfg, key, op) -> str:
    """op: h+ h- m+5 m-5 m+1 m-1 → ساعت یا دیقه رو جابه‌جا می‌کنه (حلقه‌ای)"""
    h, m = map(int, tget(cfg, key).split(":"))
    delta = (60 if op == "h+" else -60) if op in ("h+", "h-") else int(op[1:])
    t = (h * 60 + m + delta) % 1440  # دیقه به ساعت سرریز می‌کنه (00:01 - 5 = 23:56)
    tset(cfg, key, f"{t // 60:02d}:{t % 60:02d}")
    return KEY_SEC[key]


def _picker(c, cfg, key, label):
    """سه ردیف: مقدار فعلی ، ساعت ±۱ ، دیقه ±۱ و ±۵ — هم ساعت هم دیقه قابل تنظیمه"""
    return [
        [Btn(f"🕒 {label}: {tget(cfg, key)}", callback_data=_cb(c, "noop"))],
        [
            Btn("⏪ ساعت -1", callback_data=_cb(c, "k", key, "h-")),
            Btn("ساعت +1 ⏩", callback_data=_cb(c, "k", key, "h+")),
        ],
        [
            Btn("-5", callback_data=_cb(c, "k", key, "m-5")),
            Btn("-1", callback_data=_cb(c, "k", key, "m-1")),
            Btn("دیقه", callback_data=_cb(c, "noop")),
            Btn("+1", callback_data=_cb(c, "k", key, "m+1")),
            Btn("+5", callback_data=_cb(c, "k", key, "m+5")),
        ],
    ]


def _num(c, cfg, key, label, sec, unit=""):
    return [
        Btn("➖", callback_data=_cb(c, "n", key, "-" + sec)),
        Btn(f"{label}: {utils.fa(cfg[key])}{unit}", callback_data=_cb(c, "noop")),
        Btn("➕", callback_data=_cb(c, "n", key, "+" + sec)),
    ]


_act = lambda v: ACT.get(v, v)  # noqa: E731
_mins = lambda m: utils.fmt_dur(m * 60)  # noqa: E731
_secs = lambda s: utils.fmt_dur(s) if s else "خاموش"  # noqa: E731


PARENT = {
    "main": "home",
    "help": "home",
    "locks": "main",
    "spam": "main",
    "warns": "main",
    "words": "main",
    "welcome": "main",
    "captcha": "main",
    "fjoin": "main",
    "stats": "main",
    "st_today": "stats",
    "st_week": "stats",
    "st_all": "stats",
    "report": "stats",
    "time": "main",
    "autolock": "time",
    "day": "time",
    "fun_time": "features",
    "features": "main",
    "fun": "features",
    "persona": "features",
    "games": "features",
    "tools": "features",
    "ai": "features",
    "lists": "main",
}
PARENT.update(
    {k: "help" for k in ("help_mod", "help_sec", "help_stats", "help_social", "help_persona", "help_games")}
)
HELP_PAGES = {
    "help_mod": ("👮 مدیریت", "HELP_MOD"),
    "help_sec": ("🔒 امنیت و تنظیمات", "HELP_SEC"),
    "help_stats": ("📊 آمار", "HELP_STATS"),
    "help_social": ("👥 پروفایل و تگ", "HELP_SOCIAL"),
    "help_persona": ("🎭 دکتر و هوش مصنوعی", "HELP_PERSONA"),
    "help_games": ("🎮 بازی و ابزار", "HELP_GAMES"),
}
LIST_LABEL = {
    "ls_mutes": "🔇 سکوت‌شده‌ها",
    "ls_bans": "🚫 بن‌شده‌ها",
    "ls_warns": "⚠️ اخطارها",
    "ls_words": "🔤 کلمات فیلتر",
    "ls_vips": "⭐ کاربران ویژه",
    "ls_tags": "🏷 گروه‌های تگ",
    "ls_timers": "⏳ زمان‌بندی‌شده‌ها",
}
PARENT.update({k: "lists" for k in LIST_LABEL})


def _onoff(v):
    return "🟢 روشن" if v else "⚫️ خاموش"


def render(chat_id: int, sec: str = "main"):
    """-> (متن HTML, کیبورد) برای یک بخش از پنل"""
    cfg, c = db.get_cfg(chat_id), chat_id
    back = [
        Btn("🔙 بازگشت", callback_data=_cb(c, "m", PARENT.get(sec, "main"))),
        Btn("🏠 منوی اصلی", callback_data=_cb(c, "m", "main")),
    ]
    title = escape(db.chat_title(c))

    if cfg["language"] == "en" and sec in {
        "main",
        "home",
        "help",
        "persona",
        "locks",
        "fun",
        "games",
        "tools",
        "ai",
        "features",
        "spam",
        "captcha",
    }:
        from mohseni.panel.english import render_english

        return render_english(c, cfg, sec)
    if sec == "locks":
        text = (
            "🔒 <b>قفل‌ها</b>\nروی هر دکمه بزن تا حالتش عوض بشه:\n⚪️ خاموش ← 🗑 حذف ← ⚠️ اخطار ← 🔇 سکوت ← 🚫 بن"
        )
        items = [
            Btn(f"{MODE_ICON[cfg['locks'][k]]} {label}", callback_data=_cb(c, "l", k))
            for k, label in LOCKS.items()
        ]
        rows = [items[i : i + 2] for i in range(0, len(items), 2)]
        rows.append(_cyc(c, cfg, "lock_mute_min", "مدت سکوت قفل‌ها", "locks", _mins))
        return text, Kb(rows + [back])

    if sec == "spam":
        text = (
            f"🚫 <b>ضد اسپم</b>\nاگه کسی در {utils.fa(cfg['flood_secs'])} ثانیه بیشتر از "
            f"{utils.fa(cfg['flood_count'])} پیام بفرسته (یا یه پیام رو چندبار تکرار کنه)، پیام‌هاش پاک می‌شه و مجازات اعمال می‌شه."
        )
        rows = [
            _tgl(c, cfg, "flood_on", "ضد اسپم", sec),
            _num(c, cfg, "flood_count", "تعداد پیام", sec),
            _num(c, cfg, "flood_secs", "بازه (ثانیه)", sec),
            _cyc(c, cfg, "flood_action", "مجازات", sec, _act),
            _cyc(c, cfg, "flood_mute_min", "مدت سکوت", sec, _mins),
        ]
        return text, Kb(rows + [back])

    if sec == "welcome":
        text = (
            f"👋 <b>خوش‌آمدگویی</b>\nمتن فعلی:\n<blockquote>{escape(cfg['welcome_text'])}</blockquote>\n"
            "تغییر متن: <code>تنظیم خوشامد متن جدید</code>\nمتغیرها: {mention} {name} {group} {id}"
        )
        rows = [
            _tgl(c, cfg, "welcome_on", "خوش‌آمدگویی", sec),
            _cyc(c, cfg, "welcome_del", "حذف خودکار", sec, _secs),
        ]
        return text, Kb(rows + [back])

    if sec == "captcha":
        text = (
            "🤖 <b>کپچا و ضد تبچی</b>\n• کپچا: عضو جدید تا زدن دکمه نمی‌تونه پیام بده و اگه نزنه اخراج می‌شه.\n"
            "• ضد تبچی: عضوی که تازه اومده و فوراً لینک/یوزرنیم/فوروارد بفرسته بن می‌شه."
        )
        rows = [
            _tgl(c, cfg, "captcha_on", "کپچا", sec),
            _cyc(c, cfg, "captcha_secs", "مهلت کپچا", sec, _secs),
            _tgl(c, cfg, "tabchi_on", "ضد تبچی", sec),
            _num(c, cfg, "tabchi_min", "دیقه‌ی اول ورود", sec),
        ]
        return text, Kb(rows + [back])

    if sec == "warns":
        text = f"⚠️ <b>اخطارها</b>\nبعد از {utils.fa(cfg['warn_max'])} اخطار: {_act(cfg['warn_action'])}"
        rows = [
            _num(c, cfg, "warn_max", "حداکثر اخطار", sec),
            _cyc(c, cfg, "warn_action", "مجازات", sec, _act),
            _cyc(c, cfg, "warn_mute_min", "مدت سکوت", sec, _mins),
        ]
        return text, Kb(rows + [back])

    if sec == "words":
        text = (
            f"🔤 <b>فیلتر کلمات</b>\nتعداد کلمات فیلتر: {utils.fa(len(cfg['words']))}\n"
            "افزودن: <code>فیلتر کلمه1, کلمه2</code>\nحذف: <code>حذف فیلتر کلمه</code>\nلیست: <code>لیست فیلتر</code>"
        )
        rows = [
            _tgl(c, cfg, "words_on", "فیلتر کلمات", sec),
            _tgl(c, cfg, "profanity_on", "فیلتر الفاظ رکیک", sec),
            _cyc(c, cfg, "words_action", "مجازات", sec, _act),
        ]
        return text, Kb(rows + [back])

    if sec == "fjoin":
        ch = escape(cfg["fjoin_channel"]) or "تنظیم نشده"
        text = (
            f"📢 <b>جوین اجباری</b>\nکانال: {ch}\nتنظیم کانال: <code>/setchannel @channel</code>\n"
            "⚠️ ربات باید توی اون کانال ادمین باشه."
        )
        return text, Kb([_tgl(c, cfg, "fjoin_on", "جوین اجباری", sec), back])

    if sec == "autolock":
        text = (
            f"🌙 <b>قفل شبانه</b>\nبازه: {utils.fa(cfg['autolock_from'])} تا {utils.fa(cfg['autolock_to'])}\n"
            "ساعت و دیقهٔ شروع/پایان رو با دکمه‌ها تنظیم کن (یا <code>/setautolock 23:30 07:15</code>)"
        )
        return text, Kb(
            [
                _tgl(c, cfg, "autolock_on", "قفل شبانه", sec),
                *_picker(c, cfg, "autolock_from", "شروع قفل"),
                *_picker(c, cfg, "autolock_to", "پایان قفل"),
                back,
            ]
        )

    if sec == "report":
        text = (
            f"📊 <b>گزارش روزانه</b>\nهر روز ساعت {utils.fa(cfg['report_time'])} آمار فعال‌ترین‌ها توی گروه فرستاده می‌شه.\n"
            "آمار لحظه‌ای: <code>آمار</code> یا <code>برترین‌ها</code> — ساعت دلخواه: <code>/setreport 22:30</code>"
        )
        return text, Kb(
            [
                _tgl(c, cfg, "report_on", "گزارش روزانه", sec),
                *_picker(c, cfg, "report_time", "ساعت گزارش"),
                back,
            ]
        )

    if sec == "day":
        ch = escape(cfg["day_channel"]) or "تنظیم نشده"
        text = (
            f"📅 <b>روز جهانی</b>\nهر شب ساعت 00:00 پست «امروز چه روزیه» از یه کانال عمومی گرفته و توی گروه گذاشته می‌شه.\n"
            f"کانال: {ch}\nتنظیم: <code>/setdaychannel @channel</code>"
        )
        return text, Kb([_tgl(c, cfg, "f_day", "روز جهانی", sec), back])

    if sec == "fun_time":
        text = (
            "🔔 <b>یادآوری و پینگ</b>\n"
            f"• پینگ کم‌چت‌ها: هر {utils.fa(cfg['lowchat_hours'])} ساعت (10 صبح تا 11 شب) یکی از کم‌چت‌ترین‌ها رو تگ می‌کنم.\n"
            "• 24 ساعت بی‌پیام: هرکی 24 ساعت پیام نده تگ می‌شه (هر 30 دیقه حداکثر یه نفر).\n"
            f"• سکوت طولانی: اگه گروه {utils.fa(cfg['silence_hours'])} ساعت ساکت بمونه (به‌جز {utils.fa(cfg['quiet'])}) همه رو تگ می‌کنم."
        )
        rows = [
            _tgl(c, cfg, "f_lowchat", "پینگ کم‌چت‌ها", sec),
            _cyc(c, cfg, "lowchat_hours", "فاصله (ساعت)", sec, utils.fa),
            _tgl(c, cfg, "f_inactive", "تگ «24 ساعت چت نکردی»", sec),
            _tgl(c, cfg, "f_silence", "تگ همه در سکوت طولانی", sec),
            _cyc(c, cfg, "silence_hours", "سکوت بیش از (ساعت)", sec, utils.fa),
            *_picker(c, cfg, "quiet_a", "شروع سکوت مجاز"),
            *_picker(c, cfg, "quiet_b", "پایان سکوت مجاز"),
        ]
        return text, Kb(rows + [back])

    if sec == "fun":
        text = (
            "🎮 <b>امکانات سرگرمی</b>\nبرای راهنمای دستورها: 📖 راهنما ← سرگرمی.\n"
            "تگ همه فقط برای مدیران فعال است."
        )
        rows = [
            _tgl(c, cfg, "f_ship", "💘 شیپ (12 ساعته)", sec),
            _tgl(c, cfg, "f_price", "💰 قیمت ارز و طلا", sec),
            _tgl(c, cfg, "f_tags", "🏷 تگ اسم / گروه", sec),
            _tgl(c, cfg, "f_birth", "🎂 تبریک تولد + پین", sec),
            _tgl(c, cfg, "f_pick", "🎲 «کی از همه…» و «دکتر… یا …»", sec),
            _tgl(c, cfg, "count_words", "شمارش واژه‌ها", sec),
            _tgl(c, cfg, "import_on", "ورود تاریخچه", sec),
        ]
        return text, Kb(rows + [back])

    if sec == "persona":
        text = "🎭 شخصیت و زبان پاسخ‌ها"
        rows = [
            _tgl(c, cfg, "f_doctor", "پاسخ به دکتر", sec),
            _cyc(
                c,
                cfg,
                "persona",
                "لحن",
                sec,
                {"doctor": "دکتر محسنی", "friendly": "دوستانه", "formal": "رسمی"}.get,
            ),
            _cyc(c, cfg, "language", "Language / زبان", sec),
        ]
        return text, Kb(rows + [back])

    if sec == "help":
        btns = [Btn(lbl, callback_data=_cb(c, "m", k)) for k, (lbl, _v) in HELP_PAGES.items()]
        rows = [btns[i : i + 2] for i in range(0, len(btns), 2)]
        return (
            "📖 <b>راهنما</b>\nکدوم بخش رو می‌خوای؟ (دستورها فارسی‌ان؛ روی پیام کاربر ریپلای کن یا @یوزرنیمش رو بنویس)",
            Kb(rows + [[Btn("🏠 برگشت", callback_data=_cb(c, "m", "home"))]]),
        )

    if sec in HELP_PAGES:
        return globals()[HELP_PAGES[sec][1]], Kb([[Btn("🔙 منوی راهنما", callback_data=_cb(c, "m", "help"))]])

    if sec == "home":
        return (
            f"👋 چی می‌خوای؟\n<i>{title}</i>",
            Kb(
                [
                    [
                        Btn("⚙️ تنظیمات", callback_data=_cb(c, "m", "main")),
                        Btn("📖 راهنما", callback_data=_cb(c, "m", "help")),
                    ],
                    [Btn("❌ بستن", callback_data=_cb(c, "x"))],
                ]
            ),
        )

    if sec == "stats":
        kind = utils.REPORT_KIND.get(cfg["report_kind"], "روزانه")
        text = (
            f"📊 <b>آمار فعالیت‌ها</b>\nآمار خودکار: {_onoff(cfg['report_on'])} — {kind} ساعت {cfg['report_time']}\n"
            "دستورها: <code>آمار</code> | <code>آمار هفتگی</code> | <code>آمار کل</code> | <code>آمار کاربر</code> | "
            "<code>تنظیم آمار خودکار 22:00</code> | <code>حذف آمار خودکار</code> | <code>وضعیت آمار خودکار</code>"
        )
        rows = [
            [
                Btn("📅 امروز", callback_data=_cb(c, "m", "st_today")),
                Btn("🗓 7 روز اخیر", callback_data=_cb(c, "m", "st_week")),
                Btn("🏆 کل", callback_data=_cb(c, "m", "st_all")),
            ],
            _tgl(c, cfg, "public_stats", "نمایش عمومی رتبه اعضا", sec),
            _tgl(c, cfg, "report_on", "آمار خودکار", sec),
            *_picker(c, cfg, "report_time", "ساعت آمار"),
            _cyc(
                c,
                cfg,
                "report_kind",
                "نوع",
                sec,
                lambda v: {"daily": "روزانه", "weekly": "هفتگی (جمعه)", "all": "کل"}[v],
            ),
        ]
        return text, Kb(rows + [back])

    if sec in ("st_today", "st_week", "st_all"):
        if sec == "st_today":
            total, users = db.stats_totals(c, utils.today())
            top, label = db.stats_top(c, utils.today(), 10), "امروز"
        elif sec == "st_week":
            since = (utils.now_local().date() - timedelta(days=6)).isoformat()
            total, users = db.stats_total_range(c, since)
            top, label = db.stats_top_range(c, since, 10), "7 روز اخیر"
        else:
            total, users = db.stats_totals(c, None)
            top, label = db.stats_top(c, None, 10), "کل"
        medals = ["🥇", "🥈", "🥉"]
        lines = [
            f"{medals[i] if i < 3 else str(i + 1) + '.'} {escape(str(db.display_name(u, c) or n))} — {k}"
            for i, (u, n, k) in enumerate(top)
        ]
        return (
            f"📊 <b>آمار — {label}</b>\n💬 پیام‌ها: {total} | 👥 کاربران فعال: {users}\n\n"
            + ("\n".join(lines) or "هنوز آماری نیست."),
            Kb([back]),
        )

    if sec == "time":
        now = time.time()
        lines = []
        if cfg["lock_until"] and cfg["lock_until"] > now:
            lines.append(
                f"🔒 قفل گروه تا {utils.fa(time.strftime('%H:%M', time.localtime(cfg['lock_until'])))} (قفل زمان‌دار)"
            )
        lines.append(
            f"🌙 قفل شبانه: {_onoff(cfg['autolock_on'])} ({cfg['autolock_from']} تا {cfg['autolock_to']})"
        )
        lines.append(f"📊 آمار خودکار: {_onoff(cfg['report_on'])} ({cfg['report_time']})")
        lines.append(f"📅 روز جهانی: {_onoff(cfg['f_day'])}")
        lines.append(
            f"🔔 یادآوری و پینگ‌ها: {_onoff(cfg['f_lowchat'] or cfg['f_inactive'] or cfg['f_silence'])}"
        )
        text = (
            "⏰ <b>زمان‌بندی‌ها</b>\n"
            + "\n".join(lines)
            + "\n\nقفل دستی با مدت: <code>قفل گروه 30</code> (دیقه)"
        )
        rows = [
            [
                Btn("🌙 قفل شبانه", callback_data=_cb(c, "m", "autolock")),
                Btn("📊 آمار خودکار", callback_data=_cb(c, "m", "report")),
            ],
            [
                Btn("📅 روز جهانی", callback_data=_cb(c, "m", "day")),
                Btn("🔔 یادآوری و پینگ", callback_data=_cb(c, "m", "fun_time")),
            ],
        ]
        return text, Kb(rows + [back])

    if sec == "features":
        text = "🧰 <b>امکانات</b>\nهرچی غیر از مدیریتِ خشک گروهه؛ هر بخش رو باز کن و روشن/خاموش کن."
        grid = [
            ("💘 شیپ، تگ، تولد، قیمت", "fun"),
            ("🎭 شخصیت ربات", "persona"),
            ("🎮 بازی‌ها", "games"),
            ("🌍 ابزارها", "tools"),
            ("🤖 هوش مصنوعی", "ai"),
            ("🔔 یادآوری و پینگ", "fun_time"),
        ]
        btns = [Btn(lbl, callback_data=_cb(c, "m", k)) for lbl, k in grid]
        return text, Kb([btns[i : i + 2] for i in range(0, len(btns), 2)] + [back])

    if sec == "games":
        text = "🎮 <b>بازی‌ها</b>\nهر بازی رو جدا روشن/خاموش کن (دستورها: 📖 راهنما ← بازی و ابزار)"
        rows = [
            _tgl(c, cfg, "f_games", "🎮 همهٔ بازی‌ها", sec),
            _tgl(c, cfg, "f_g_riddle", "🧩 معما", sec),
            _tgl(c, cfg, "f_g_word", "🔤 حدس کلمه", sec),
            _tgl(c, cfg, "f_g_trivia", "🧠 مسابقه", sec),
            _tgl(c, cfg, "f_g_speed", "⚡️ مسابقه سرعت", sec),
            _tgl(c, cfg, "f_g_country", "🏳️ حدس کشور/پایتخت", sec),
            _tgl(c, cfg, "f_g_rps", "✊ سنگ‌کاغذ‌قیچی", sec),
        ]
        return text, Kb(rows + [[Btn("🏆 جدول امتیاز: «جدول امتیاز»", callback_data=_cb(c, "noop"))], back])

    if sec == "tools":
        text = "🌍 <b>ابزارها</b>\nهر ابزار رو جدا روشن/خاموش کن. (فیلم و فضا و گربه ممکنه کلید رایگان بخوان: .env.example)"
        rows = [
            _tgl(c, cfg, "f_info", "🌍 همهٔ ابزارها", sec),
            _tgl(c, cfg, "f_price", "💰 قیمت ارز و طلا", sec),
            _tgl(c, cfg, "f_t_weather", "🌦 هوا", sec),
            _tgl(c, cfg, "f_t_holiday", "🗓 تعطیلات کشورها", sec),
            _tgl(c, cfg, "f_t_wiki", "📚 ویکی‌پدیا", sec),
            _tgl(c, cfg, "f_t_space", "🌌 عکس فضا", sec),
            _tgl(c, cfg, "f_t_pets", "🐱 گربه و سگ", sec),
            _tgl(c, cfg, "f_t_anime", "🍥 انیمه", sec),
            _tgl(c, cfg, "f_t_movie", "🎬 فیلم", sec),
            _tgl(c, cfg, "f_t_jokes", "😄 جوک، دانستنی، فال", sec),
        ]
        return text, Kb(rows + [back])

    if sec == "ai":
        g, q_ = bool(os.getenv("GEMINI_API_KEY")), bool(os.getenv("GROQ_API_KEY"))
        text = (
            "🤖 <b>هوش مصنوعی</b>\nوقتی ربات منشن (@) بشه یا روی پیامش ریپلای بخوره و دستور/جملهٔ آماده‌ای جوابش رو نداده باشه، "
            "با همون لحن دکتر محسنی جواب می‌ده (هر کاربر 15 ثانیه کول‌داون).\n"
            f"کلید Gemini: {'✅' if g else '❌'}   کلید Groq: {'✅' if q_ else '❌'}\n"
            "کلیدها فقط توی فایل <code>.env</code> کنار ربات می‌ره (GEMINI_API_KEY / GROQ_API_KEY)."
        )
        return text, Kb([_tgl(c, cfg, "f_ai", "🤖 جواب با هوش مصنوعی", sec), back])

    if sec == "lists":
        counts = {
            "ls_mutes": len(db.list_punish(c, "mute")),
            "ls_bans": len(db.list_punish(c, "ban")),
            "ls_warns": len(db.list_warns(c)),
            "ls_words": len(cfg["words"]),
            "ls_vips": len(db.list_vips(c)),
            "ls_tags": len(db.list_tagsets(c)),
            "ls_timers": len(timer_items(cfg)),
        }
        btns = [Btn(f"{LIST_LABEL[k]} ({v})", callback_data=_cb(c, "m", k)) for k, v in counts.items()]
        rows = [btns[i : i + 2] for i in range(0, len(btns), 2)]
        return "📋 <b>لیست‌ها</b>\nهر لیست رو باز کن، ببین و حذف/تغییر بده.", Kb(rows + [back])

    if sec in LIST_LABEL:
        return render_list(c, sec, cfg, back)

    if sec == "help3":
        return HELP_GAMES, Kb([[Btn("◀️ سرگرمی", callback_data=_cb(c, "m", "help2"))], back])

    # main — داشبورد + دکمهٔ هر بخش
    locks_on = sum(1 for v in cfg["locks"].values() if v)
    fun_on = sum(
        1
        for k in (
            "f_ship",
            "f_price",
            "f_tags",
            "f_birth",
            "f_pick",
            "f_doctor",
            "f_tone",
            "f_lowchat",
            "f_silence",
            "f_day",
            "f_inactive",
        )
        if cfg[k]
    )
    text = (
        f"⚙️ <b>پنل مدیریت</b> — {title}\n\n"
        f"🔒 قفل‌های فعال: {locks_on}   🚫 ضد اسپم: {_onoff(cfg['flood_on'])}\n"
        f"👋 خوش‌آمد: {_onoff(cfg['welcome_on'])}   🤖 کپچا: {_onoff(cfg['captcha_on'])}\n"
        f"🌙 قفل شبانه: {_onoff(cfg['autolock_on'])}   🎉 سرگرمی‌های روشن: {fun_on}\n\n"
        "یه بخش رو انتخاب کن 👇"
    )
    grid = [
        ("🔒 قفل‌ها", "locks"),
        ("🔤 فیلتر کلمات", "words"),
        ("🚫 ضد اسپم", "spam"),
        ("⚠️ اخطارها", "warns"),
        ("👋 خوش‌آمدگویی", "welcome"),
        ("🤖 کپچا و ضد تبچی", "captcha"),
        ("📢 جوین اجباری", "fjoin"),
        ("📊 آمار فعالیت‌ها", "stats"),
        ("⏰ زمان‌بندی‌ها", "time"),
        ("🧰 امکانات", "features"),
        ("📋 لیست‌ها", "lists"),
    ]
    btns = [Btn(label, callback_data=_cb(c, "m", k)) for label, k in grid]
    rows = [btns[i : i + 2] for i in range(0, len(btns), 2)]
    rows.append(
        [Btn("📖 راهنما", callback_data=_cb(c, "m", "help")), Btn("❌ بستن", callback_data=_cb(c, "x"))]
    )
    return text, Kb(rows)


def timer_items(cfg):
    """چیزهایی که الان زمان‌بندی‌شدن: [(کلید حذف، متن)]"""
    items, now = [], time.time()
    if cfg["lock_until"] and cfg["lock_until"] > now:
        items.append(("lock", f"🔒 قفل گروه تا {time.strftime('%H:%M', time.localtime(cfg['lock_until']))}"))
    if cfg["autolock_on"]:
        items.append(("autolock", f"🌙 قفل شبانه {cfg['autolock_from']} تا {cfg['autolock_to']}"))
    if cfg["report_on"]:
        items.append(("report", f"📊 آمار خودکار {cfg['report_time']}"))
    if cfg["f_day"]:
        items.append(("day", "📅 روز جهانی"))
    return items


def render_list(c, sec, cfg, back):
    """نمایش یه لیست؛ هر ردیف یه دکمه داره که همون مورد رو حذف/اصلاح می‌کنه"""
    rows, lines, now = [], [], time.time()
    nm = lambda u: escape(str(db.display_name(u, c) or u))[:18]  # noqa: E731
    if sec in ("ls_mutes", "ls_bans"):
        kind = "mute" if sec == "ls_mutes" else "ban"
        for uid, until in db.list_punish(c, kind)[:10]:
            left = utils.fmt_dur(until - now) if until else "دائمی"
            rows.append(
                [
                    Btn(
                        f"{'🔊 رفع سکوت' if kind == 'mute' else '✅ رفع بن'}: {nm(uid)} ({left})",
                        callback_data=_cb(c, "d", kind + "s", uid),
                    )
                ]
            )
        lines.append("فقط سکوت/بن‌هایی که با ربات انجام شده ثبت می‌شن.")
    elif sec == "ls_warns":
        for uid, n in db.list_warns(c)[:10]:
            rows.append(
                [
                    Btn(f"➖ {nm(uid)} [{n}/{cfg['warn_max']}]", callback_data=_cb(c, "w", uid)),
                    Btn("🗑 صفر", callback_data=_cb(c, "d", "warns", uid)),
                ]
            )
    elif sec == "ls_words":
        for i, w in enumerate(cfg["words"][:20]):
            rows.append([Btn(f"❌ {w}", callback_data=_cb(c, "d", "words", i))])
        lines.append("افزودن: <code>فیلتر کلمه1, کلمه2</code>")
    elif sec == "ls_vips":
        for uid, name in db.list_vips(c)[:10]:
            rows.append([Btn(f"❌ {nm(uid)}", callback_data=_cb(c, "d", "vips", uid))])
        lines.append("افزودن: <code>تنظیم ویژه</code> (ریپلای)")
    elif sec == "ls_tags":
        for i, (name, members) in enumerate(db.list_tagsets(c)[:10]):
            rows.append([Btn(f"❌ {name} ({len(members)} نفر)", callback_data=_cb(c, "d", "tags", i))])
    elif sec == "ls_timers":
        for key, label in timer_items(cfg)[:12]:
            rows.append([Btn(f"❌ {label}", callback_data=_cb(c, "d", "timers", key))])
    head = f"{LIST_LABEL[sec]}\n" + ("\n".join(lines) + "\n" if lines else "")
    return head + ("" if rows else "\nخالیه 🙂"), Kb(rows + [back])


async def delete_item(context, chat_id, cfg, lst, key, actor):
    """حذف یه مورد از لیست‌ها → اسم بخشی که باید دوباره نشون داده بشه"""
    try:
        from mohseni.moderation.actions import do_unban, do_unmute

        if lst == "mutes":
            await do_unmute(context.bot, chat_id, int(key), actor=actor, reason="panel")
        elif lst == "bans":
            await do_unban(context.bot, chat_id, int(key), actor=actor, reason="panel")
        elif lst == "warns":
            db.reset_warns(chat_id, int(key))
        elif lst == "words":
            if 0 <= int(key) < len(cfg["words"]):
                cfg["words"].pop(int(key))
        elif lst == "vips":
            db.del_vip(chat_id, int(key))
        elif lst == "tags":
            sets = db.list_tagsets(chat_id)
            if 0 <= int(key) < len(sets):
                db.del_tagset(chat_id, sets[int(key)][0])
        elif lst == "timers":
            if key == "lock":
                cfg.update(lock_until=0, manual_lock=False)
                from mohseni.jobs.schedule import reconcile_lock

                await reconcile_lock(context.bot, chat_id, cfg, utils.now_local())
            else:
                cfg[{"autolock": "autolock_on", "report": "report_on", "day": "f_day"}[key]] = False
    except TelegramError:
        return None
    return {
        "mutes": "ls_mutes",
        "bans": "ls_bans",
        "warns": "ls_warns",
        "words": "ls_words",
        "vips": "ls_vips",
        "tags": "ls_tags",
        "timers": "ls_timers",
    }[lst]


async def on_callback(update, context):
    q = update.callback_query
    parts = (q.data + "||||").split("|")
    _, chat_id, kind, arg, extra = parts[:5]
    chat_id = int(chat_id)

    open_page = kind == "m" and (arg in ("home", "help") or arg in HELP_PAGES)  # راهنما برای همه بازه
    if q.message is None or q.message.chat.id != chat_id:
        return await q.answer()
    right = None
    if (
        kind == "w"
        or (kind == "d" and arg in {"bans", "mutes", "warns", "timers", "vips"})
        or arg
        in {
            "autolock_on",
            "captcha_on",
            "fjoin_on",
            "tabchi_on",
            "warn_action",
            "words_action",
            "flood_action",
        }
    ):
        right = "can_restrict_members"
    if kind == "l" or arg in {"words_on", "profanity_on", "flood_on"}:
        right = "can_delete_messages"
        if not await utils.can(context.bot, chat_id, q.from_user.id, "can_restrict_members"):
            return await q.answer("⛔", show_alert=True)
    if not open_page and not await utils.can(context.bot, chat_id, q.from_user.id, right):
        return await q.answer("⛔️ فقط ادمین‌ها می‌تونن تنظیمات رو عوض کنن.", show_alert=True)

    cfg, sec = db.get_cfg(chat_id), "main"
    if kind == "x":
        await q.answer()
        try:
            await q.message.delete()
        except TelegramError:
            pass
        return
    if kind == "noop":
        return await q.answer()
    if kind == "m":
        sec = arg
    elif kind == "t" and arg in BOOLS:
        cfg[arg] = not cfg[arg]
        sec = extra
        if arg == "f_ai":
            ai.clear(chat_id)
            if cfg[arg]:
                try:
                    await context.bot.send_message(
                        chat_id,
                        "AI enabled · Up to 10 messages may go to Gemini or Groq. /privacy\nهوش مصنوعی روشن شد. حداکثر ۱۰ پیام اخیر برای پاسخ و خلاصه به سرویس بیرونی ارسال می‌شود.",
                    )
                except TelegramError:
                    cfg[arg] = False
                    return await q.answer("اعلام عمومی ممکن نبود.", show_alert=True)
        if arg == "autolock_on" and not cfg[arg] and cfg["group_locked"] and not cfg["manual_lock"]:
            try:
                await utils.unlock_group(context.bot, chat_id, cfg)
            except TelegramError:
                pass
    elif kind == "c" and arg in CYCLES:
        vals = CYCLES[arg]
        cfg[arg] = vals[(vals.index(cfg[arg]) + 1) % len(vals)] if cfg[arg] in vals else vals[0]
        if arg == "persona":
            cfg["f_tone"] = cfg["persona"] == "doctor"
        if arg == "report_time":  # ساعت جدید گذشته؟ پس امروز دیگه گزارش نده
            n = utils.now_local()
            cfg["report_last"] = utils.today() if n.hour * 60 + n.minute >= utils.hm_to_min(cfg[arg]) else ""
        sec = extra
    elif kind == "n" and arg in NUMS:
        lo, hi, step = NUMS[arg]
        cfg[arg] = max(lo, min(hi, cfg[arg] + (step if extra[0] == "+" else -step)))
        sec = extra[1:]
    elif kind == "l" and arg in LOCKS:
        cfg["locks"][arg] = (cfg["locks"][arg] + 1) % 5
        sec = "locks"
    elif kind == "w":  # یه اخطار کم کن
        db.dec_warn(chat_id, int(arg))
        sec = "ls_warns"
    elif kind == "d":
        sec = await delete_item(context, chat_id, cfg, arg, extra, q.from_user.id)
        if sec is None:
            return await q.answer("Action failed · ناموفق", show_alert=True)
    elif kind == "k" and arg in KEY_SEC:
        sec = adjust_time(cfg, arg, extra)
        if arg == "report_time":  # ساعت جدید گذشته؟ پس امروز دیگه گزارش نده
            n = utils.now_local()
            cfg["report_last"] = (
                utils.today() if n.hour * 60 + n.minute >= utils.hm_to_min(cfg["report_time"]) else ""
            )
    if kind != "m":
        db.save_cfg(chat_id)
        db.audit(chat_id, q.from_user.id, "settings", reason=arg)
    await q.answer()
    text, kb = render(chat_id, sec)
    try:
        await q.edit_message_text(text, reply_markup=kb, parse_mode=ParseMode.HTML)
    except BadRequest:
        pass  # message is not modified
