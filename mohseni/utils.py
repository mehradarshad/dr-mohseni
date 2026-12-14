"""utils.py — توابع کمکی (زمان، متن فارسی، دسترسی‌ها، کش ادمین‌ها)"""

import os
import re
import time
from datetime import datetime, timedelta, timezone
from html import escape
from zoneinfo import ZoneInfo

from telegram import ChatPermissions
from telegram.constants import ChatMemberStatus as S
from telegram.error import TelegramError

TZ = ZoneInfo(os.getenv("TIMEZONE", "Asia/Tehran"))
OWNER_IDS = {int(x) for x in os.getenv("OWNER_IDS", "").replace(" ", "").split(",") if x.strip("-").isdigit()}

EN2FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
FA2EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
_STRIP = dict.fromkeys(
    map(ord, "\u200c\u200d\u200e\u200f\u064b\u064c\u064d\u064e\u064f\u0650\u0651\u0652\u0640"), None
)


# ───────────────────────── زمان ─────────────────────────
def now_local() -> datetime:
    return datetime.now(TZ)


def today() -> str:
    return now_local().strftime("%Y-%m-%d")


def fa(n) -> str:
    """همه‌جای ربات از رقم انگلیسی استفاده می‌شه؛ رقم فارسی/عربی هم اگه بود انگلیسی می‌شه"""
    return str(n).translate(FA2EN)


def until(seconds):
    """ثانیه -> datetime برای until_date (None یعنی همیشگی)"""
    return datetime.now(timezone.utc) + timedelta(seconds=seconds) if seconds else None


_UNITS = {
    "s": 1,
    "sec": 1,
    "ث": 1,
    "ثانیه": 1,
    "m": 60,
    "min": 60,
    "د": 60,
    "دقیقه": 60,
    "دیقه": 60,
    "دقیقه‌ای": 60,
    "h": 3600,
    "ساعت": 3600,
    "ساعته": 3600,
    "d": 86400,
    "روز": 86400,
    "روزه": 86400,
    "w": 604800,
    "هفته": 604800,
}
_DUR_RE = re.compile(r"(\d+)\s*([a-zA-Z\u0600-\u06FF]+)")


def parse_duration(text: str):
    """'10m' | '2 ساعت' | '1d 12h' -> ثانیه (یا None اگر مدتی پیدا نشد)"""
    text = (text or "").translate(FA2EN)
    total, found = 0, False
    for num, unit in _DUR_RE.findall(text):
        sec = _UNITS.get(unit.lower())
        if sec:
            total += int(num) * sec
            found = True
    if not found:  # عدد بدون واحد = دیقه (سکوت 9 → 9 دیقه)
        nums = re.findall(r"\d+", text)
        if len(nums) == 1:
            return int(nums[0]) * 60
    return total if found else None


def fmt_dur(sec: int) -> str:
    sec = int(sec)
    if sec <= 0:
        return "خاموش"
    parts = []
    for name, size in (("روز", 86400), ("ساعت", 3600), ("دیقه", 60), ("ثانیه", 1)):
        if sec >= size:
            parts.append(f"{sec // size} {name}")
            sec %= size
    return " و ".join(parts[:3])  # 121 دیقه → «2 ساعت و 1 دیقه»


def hm_to_min(hm: str) -> int:
    h, m = hm.split(":")
    return int(h) * 60 + int(m)


def valid_hm(hm: str) -> bool:
    return bool(re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", hm or ""))


def norm_hm(hm: str) -> str:
    h, m = hm.split(":")
    return f"{int(h):02d}:{m}"


def in_window(now_min: int, start: str, end: str) -> bool:
    """آیا ساعت فعلی بین start و end هست؟ (پشتیبانی از بازهٔ شبانه مثل ۲۳:۰۰ تا ۰۷:۰۰)"""
    a, b = hm_to_min(start), hm_to_min(end)
    if a == b:
        return False
    return a <= now_min < b if a < b else (now_min >= a or now_min < b)


# ───────────────────────── تاریخ شمسی ─────────────────────────
JALALI_MONTHS = [
    "فروردین",
    "اردیبهشت",
    "خرداد",
    "تیر",
    "مرداد",
    "شهریور",
    "مهر",
    "آبان",
    "آذر",
    "دی",
    "بهمن",
    "اسفند",
]


def gregorian_to_jalali(gy: int, gm: int, gd: int):
    """تاریخ میلادی -> (سال، ماه، روز) شمسی"""
    g_d_m = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        355666
        + (365 * gy)
        + ((gy2 + 3) // 4)
        - ((gy2 + 99) // 100)
        + ((gy2 + 399) // 400)
        + gd
        + g_d_m[gm - 1]
    )
    jy = -1595 + 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm, jd = 1 + days // 31, 1 + days % 31
    else:
        jm, jd = 7 + (days - 186) // 30, 1 + (days - 186) % 30
    return jy, jm, jd


def jalali_of(dt: datetime):
    return gregorian_to_jalali(dt.year, dt.month, dt.day)


def jalali_str(dt: datetime | None = None) -> str:
    """مثل «۲۵ آبان ۱۴۰۵»"""
    jy, jm, jd = jalali_of(dt or now_local())
    return f"{fa(jd)} {JALALI_MONTHS[jm - 1]} {fa(jy)}"


def valid_jalali(y: int, m: int, d: int) -> bool:
    if not (1 <= m <= 12 and 1 <= d <= 31 and 1300 <= y <= 1500):
        return False
    return d <= (31 if m <= 6 else 30)


def money(x: float) -> str:
    """۲۶۸٬۶۵۲ — جداکنندهٔ هزارگان + ارقام فارسی"""
    if abs(x) >= 1000:
        s = f"{x:,.0f}"
    elif abs(x) >= 1:
        s = f"{x:,.2f}".rstrip("0").rstrip(".")
    else:
        s = f"{x:.4f}".rstrip("0").rstrip(".") or "0"
    return fa(s).replace(",", "٬")


def report(who: str, line: str, *more: str) -> str:
    """قالب یکدست گزارش‌ها:
    › کاربر ( فلانی )

    ›› شما [ 1/3 ] اخطار دریافت کردید."""
    out = f"› کاربر ( {who} )\n\n›› {line}"
    for m in more:
        out += f"\n›› {m}"
    return out


def tokens(text: str) -> list[str]:
    """کلمه‌های نرمال‌شدهٔ متن (برای تشخیص کلیدواژه‌ها)"""
    return re.findall(r"\w+", normalize(text))


# ───────────────────────── متن ─────────────────────────
def normalize(text: str) -> str:
    """یکسان‌سازی متن فارسی (ی/ک عربی، نیم‌فاصله، اعراب، ارقام) برای فیلتر و دستورها"""
    t = (text or "").lower().translate(_STRIP)
    t = (
        t.replace("ي", "ی")
        .replace("ك", "ک")
        .replace("ة", "ه")
        .replace("أ", "ا")
        .replace("إ", "ا")
        .replace("آ", "ا")
    )
    return t.translate(FA2EN)


def _words(text: str) -> str:
    return " " + " ".join(re.findall(r"\w+", normalize(text))) + " "


def contains_word(text: str, words) -> str | None:
    """اگه یکی از کلمات/عبارات توی متن (به‌صورت کلمهٔ کامل) باشه، همونو برمی‌گردونه"""
    hay = _words(text)
    for w in words:
        n = _words(w)
        if len(n) > 2 and n in hay:
            return w
    return None


def load_words(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8") as f:
            return [normalize(x.strip()) for x in f if x.strip() and not x.startswith("#")]
    except FileNotFoundError:
        return []


def mention(user_id: int, name: str) -> str:
    return f'<a href="tg://user?id={user_id}">{escape(name or str(user_id))}</a>'


def user_mention(u) -> str:
    return mention(u.id, u.full_name)


class Args:
    """آرگومان‌های دستور: list = کلمه‌ها، raw = باقی متن با همون فاصله‌ها/خط‌ها"""

    def __init__(self, list_=None, raw="", slash=False, alias=""):
        self.list, self.raw, self.slash, self.alias = (
            list_ or [],
            raw,
            slash,
            alias,
        )  # alias = عبارتی که کاربر برای دستور نوشته


# ───────────────────────── دسترسی‌ها ─────────────────────────
def no_perms() -> ChatPermissions:
    return ChatPermissions.no_permissions()


def default_perms() -> ChatPermissions:
    return ChatPermissions(
        can_send_messages=True,
        can_send_audios=True,
        can_send_documents=True,
        can_send_photos=True,
        can_send_videos=True,
        can_send_video_notes=True,
        can_send_voice_notes=True,
        can_send_polls=True,
        can_send_other_messages=True,
        can_add_web_page_previews=True,
        can_invite_users=True,
        can_change_info=False,
        can_pin_messages=False,
    )


_admins: dict[int, tuple[float, dict]] = {}


async def admins_of(bot, chat_id: int, ttl: int = 60) -> dict:
    """{user_id: ChatMember} ادمین‌های گروه — هر ۶۰ ثانیه فقط یک بار از تلگرام گرفته می‌شه"""
    hit = _admins.get(chat_id)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    try:
        d = {m.user.id: m for m in await bot.get_chat_administrators(chat_id)}
    except TelegramError:
        return {}
    _admins[chat_id] = (time.time(), d)
    return d


def forget_admins(chat_id: int):
    _admins.pop(chat_id, None)


async def is_admin(bot, chat_id: int, user_id: int) -> bool:
    return user_id in OWNER_IDS or user_id in await admins_of(bot, chat_id)


async def can(bot, chat_id: int, user_id: int, right: str | None = None) -> bool:
    """right=None یا 'any' یعنی فقط ادمین بودن؛ وگرنه نام دسترسی مثل can_restrict_members"""
    if user_id in OWNER_IDS:
        return True
    m = (await admins_of(bot, chat_id, ttl=0)).get(user_id)
    if m is None:
        return False
    if m.status == S.OWNER or right in (None, "any"):
        return True
    return bool(getattr(m, right, False))


async def actor_can(update, context, right=None) -> bool:
    msg = update.effective_message
    if msg.sender_chat and msg.sender_chat.id == msg.chat_id:  # ادمین ناشناس (Anonymous)
        return False
    return await can(context.bot, msg.chat_id, update.effective_user.id, right)


async def lock_group(bot, chat_id: int, cfg: dict):
    """بستن کامل گروه؛ دسترسی‌های قبلی ذخیره می‌شن تا موقع باز کردن برگردن"""
    if not cfg.get("group_locked"):
        chat = await bot.get_chat(chat_id)
        cfg["saved_perms"] = chat.permissions.to_dict() if chat.permissions else None
    await bot.set_chat_permissions(chat_id, no_perms())
    cfg["group_locked"] = True


async def unlock_group(bot, chat_id: int, cfg: dict):
    saved = cfg.get("saved_perms")
    await bot.set_chat_permissions(chat_id, ChatPermissions(**saved) if saved else default_perms())
    cfg["group_locked"] = False


REPORT_KIND = {"daily": "روزانه (آمار امروز)", "weekly": "هفتگی (جمعه‌ها)", "all": "کل (آمار همهٔ دوران)"}
