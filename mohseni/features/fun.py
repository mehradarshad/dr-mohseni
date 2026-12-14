import asyncio
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timedelta, timezone
from html import escape, unescape

import httpx
from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.features.history import aggregate_export
from mohseni.messaging import GROUPS, mt, plain, reply, safe_delete, send
from mohseni.resources import phrases
from mohseni.storage import db
from mohseni.utils import fa, fmt_dur

log = logging.getLogger(__name__)
_N = utils.normalize
from mohseni.features import extras, owner, profiles
from mohseni.features.common import cooldown, is_owner
from mohseni.integrations import ai as ai_mod
from mohseni.registry import HANDLED, cmd

PRICE_URL = os.getenv("PRICE_URL", "https://nerkhara.com/api/v1/latest.json")
SHIP_SECS = 12 * 3600


async def track(context, chat, user, msg, edited=False):
    db.touch_member(chat.id, user.id)
    cfg = db.get_cfg(chat.id)
    now = int(time.time())
    if now - cfg["last_msg"] > 60:
        cfg["last_msg"] = now
        db.save_cfg(chat.id)


# ═════════════════════════ جواب‌های هوشمند به متن پیام‌ها ═════════════════════════
WHO_RE = re.compile(r"^\s*کی\s+از\s+همه\s+(.+?)\s*(?:ترینه|ترین|تره|تر)\s*[؟?!]*\s*$")
CHOOSE_RE = re.compile(r"^\s*(?:دکتر(?:\s+محسنی)?|محسنی)\s+(.+?)\s+یا\s+(.+?)\s*[؟?!]*\s*$")
CALL_WORDS = {_N(w) for w in ("دکتر", "دکی", "دکتر محسنی", "دکی محسنی", "محسنی")}
CAT = {  # دسته‌بندی دستورها برای «اعصاب‌خردی از دستورِ پشت سر هم»
    "mod": {
        "ban",
        "unban",
        "kick",
        "mute",
        "unmute",
        "warn",
        "unwarn",
        "resetwarns",
        "warns",
        "promote",
        "demote",
        "label",
        "pin",
        "unpin",
        "del",
        "purge",
        "lockgroup",
        "unlockgroup",
        "vip",
        "unvip",
    },
    "tag": {"tag", "tagall", "setgroup", "deltagset", "listtags"},
    "profile": {"setname", "setgender", "setbirth", "delname", "delgender", "delbirth", "births"},
    "fun": {"ship", "ships", "price", "wordcount"},
    "settings": {
        "filter",
        "unfilter",
        "setwelcome",
        "setrules",
        "setlink",
        "delwelcome",
        "delrules",
        "dellink",
        "deljoin",
        "delautolock",
        "setchannel",
        "setautolock",
        "setreport",
    },
}
_cmd_log: dict = {}


async def note_command(update, context, name):
    """چند دستورِ هم‌دسته پشت سر هم (3 تا توی 2 دقیقه) → ربات اعصابش خرد می‌شه (و بعدش دستور رو انجام می‌ده)"""
    user, chat = update.effective_user, update.effective_chat
    cat = next((c for c, names in CAT.items() if name in names), None)
    if (
        not cat
        or not user
        or is_owner(user)
        or not db.get_cfg(chat.id)["f_doctor"]
        or db.get_cfg(chat.id)["persona"] != "doctor"
        or db.get_cfg(chat.id)["language"] == "en"
    ):
        return
    key = (chat.id, user.id)
    dq = _cmd_log.setdefault(key, [])
    now = time.time()
    dq.append((now, cat))
    dq[:] = [x for x in dq if now - x[0] < 120]
    if sum(1 for x in dq if x[1] == cat) >= 3 and cooldown(("ann",) + key, 300):
        await reply(update, context, random.choice(phrases.ANNOYED_REPLIES))


async def on_text(update, context):
    msg = update.message
    if not msg or not msg.text or not update.effective_user:
        return
    chat, user = update.effective_chat, update.effective_user
    if chat.type not in GROUPS or user.is_bot or msg.sender_chat:
        return
    if update.update_id in HANDLED:  # این پیام یه دستور بود
        return
    cfg = db.get_cfg(chat.id)
    nt = _N(msg.text)
    toks = re.findall(r"\w+", nt)
    if cfg["f_ai"] and ai_mod:
        ai_mod.remember(chat.id, db.display_name(user.id) or user.full_name, msg.text)
    if cfg["count_words"]:
        db.count_words(
            chat.id, user.id, [t for t in toks[:200] if len(t) <= 30 and not t.isdigit()]
        )  # «تعداد دفعات فلان»
    if len(msg.text) > 400:
        return
    r = msg.reply_to_message
    to_bot = bool(r and r.from_user and r.from_user.id == context.bot.id)
    # جواب‌های متنیِ بازی‌های فعال (معما، حدس کلمه، مسابقه سرعت)
    if extras and await extras.on_game_text(update, context, nt):
        return

    # فقط «ساعت» / «تاریخ» / «تقویم» … → ساعت و تاریخ دقیق (utctime.app)
    if nt in TIME_WORDS and cooldown(("time", chat.id), 5):
        return await reply(update, context, time_text(await fetch_now()))

    # «کی از همه فلان تره؟»
    m = WHO_RE.match(nt)
    if m and cfg["f_pick"]:
        ids = db.chat_user_ids(chat.id, 90)
        if ids and cooldown(("who", chat.id), 5):
            await reply(
                update,
                context,
                random.choice(phrases.WHO_IS_MOST).format(who=mt(random.choice(ids)), adj=escape(m.group(1))),
            )
        return

    # «دکتر فلان یا فلان»
    m = CHOOSE_RE.match(nt)
    if m and cfg["f_pick"]:
        left, opts = m.group(1), re.split(r"\s+یا\s+", m.group(2))
        lt = left.split()
        if len(lt) >= 3 and lt[-1] in ("تره", "ترینه", "ترین", "تر"):
            left = " ".join(lt[:-2])  # «علی خوشگل تره یا رضا» → علی | رضا
        options = [o for o in [left] + opts if o.strip()]
        if len(options) >= 2 and cooldown(("pick", chat.id), 5):
            await reply(
                update, context, random.choice(phrases.CHOOSE_ONE).format(x=escape(random.choice(options)))
            )
        return

    # صدا زدن ربات: فقط وقتی پیام «فقط» همین کلمه باشه (قبل و بعدش چیزی نباشه؛ علامت و ایموجی حساب نمی‌شن)
    call = re.sub(r"[^\w\s]", "", nt).strip()
    if cfg["f_doctor"] and call in CALL_WORDS | {"doctor"}:  # بدون کول‌داون؛ پشت‌سرهم هم جواب می‌ده
        doctor = phrases.JUST_MOHSENI if call == "محسنی" else random.choice(phrases.DOCTOR_REPLIES)
        variants = {
            "doctor": (doctor, "The doctor is in! What's up?"),
            "formal": ("در خدمتم. چه کمکی از من برمی‌آید؟", "How may I assist you?"),
            "friendly": ("سلام رفیق! چه خبر؟", "Hey there! What's up?"),
        }
        await reply(update, context, variants[cfg["persona"]][cfg["language"] == "en"])
        return

    # هوش مصنوعی: وقتی ربات منشن شد یا روی پیامش ریپلای شد (و هیچ‌کدوم از بخش‌های بالا جوابش رو نداده بود)
    bot_un = (context.bot.username or "").lower()
    if cfg["f_ai"] and ai_mod and (to_bot or (bot_un and f"@{bot_un}" in msg.text.lower())):
        ans = await ai_mod.ask(
            user.id,
            db.display_name(user.id) or user.full_name,
            re.sub(rf"@{re.escape(bot_un)}", "", msg.text, flags=re.I).strip(),
            ai_mod.history(chat.id)[:-1],
            persona=cfg["persona"],
            language=cfg["language"],
        )
        if ans and cfg["f_ai"]:
            await reply(update, context, escape(ans))
            return


# ═════════════════════════ شیپ ═════════════════════════
def ship_text(cur) -> str:
    return f"💞 <b>شیپ فعلی</b>\n{mt(cur[1])} 💞 {mt(cur[2])}"


async def c_ship(update, context, a):
    chat, user = update.effective_chat, update.effective_user
    cfg = db.get_cfg(chat.id)
    if not cfg["f_ship"]:
        return
    now = int(time.time())
    cur = db.last_ship(chat.id)
    if cur and now - cur[3] < SHIP_SECS:
        left = cur[3] + SHIP_SECS - now
        nxt = datetime.fromtimestamp(cur[3] + SHIP_SECS, utils.TZ)
        kb = Kb(
            [
                [
                    Btn("💞 نمایش دوباره‌ی همون شیپ", callback_data=f"sh|{chat.id}|{user.id}|show"),
                    Btn("✖️ کنسل", callback_data=f"sh|{chat.id}|{user.id}|no"),
                ]
            ]
        )
        return await reply(
            update,
            context,
            utils.report(
                plain(user.id),
                "کمتر از 12 ساعت از شیپ قبلی می‌گذره.",
                f"شیپ بعدی ساعت {nxt:%H:%M} ({fmt_dur(left)} دیگه) ممکنه.",
                "می‌خوای همون شیپ رو تکرار کنم؟",
            ),
            reply_markup=kb,
        )
    ids = db.chat_user_ids(chat.id, 60)
    if len(ids) < 2:
        return await reply(update, context, "برای شیپ حداقل 2 نفر باید توی گروه پیام داده باشن 😅")
    x, y = random.sample(ids, 2)
    db.add_ship(chat.id, x, y, now)
    await reply(
        update,
        context,
        f"💘 <b>شیپ جدید!</b>\n{mt(x)} 💞 {mt(y)}\n"
        f"⏳ تا {fa(SHIP_SECS // 3600)} ساعت ثابته؛ بعدش دوباره «شیپ» بزنین.",
    )


async def ship_cb(update, context):
    q = update.callback_query
    _, cid, uid, act = q.data.split("|")
    cid, uid = int(cid), int(uid)
    if q.from_user.id != uid and not await utils.can(context.bot, cid, q.from_user.id):
        return await q.answer("این دکمه مال کسی هست که «شیپ» رو زده 🙂", show_alert=True)
    await q.answer()
    await safe_delete(q.message)
    if act == "show":
        cur = db.last_ship(cid)
        if cur:
            await send(context, cid, ship_text(cur))


async def c_delship(update, context, a):
    db.reset_ships(update.effective_chat.id)
    await reply(
        update,
        context,
        utils.report(plain(update.effective_user.id), "شیپ فعلی حذف شد؛ می‌شه دوباره شیپ کرد."),
    )


async def c_resetpoints(update, context, a):
    db.reset_points(update.effective_chat.id)
    await reply(update, context, utils.report(plain(update.effective_user.id), "جدول امتیازها صفر شد."))


async def c_ships(update, context, a):
    rows = db.recent_ships(update.effective_chat.id, 10)
    if not rows:
        return await reply(update, context, "هنوز کسی شیپ نشده. بنویس: <b>شیپ</b>")
    lines = []
    for x, y, ts in rows:
        d = datetime.fromtimestamp(ts, utils.TZ)
        lines.append(f"💘 {plain(x)} 💞 {plain(y)} — {utils.jalali_str(d)} {fa(d.strftime('%H:%M'))}")
    await reply(update, context, "📜 <b>آخرین شیپ‌ها</b>\n" + "\n".join(lines))


# ═════════════════════════ قیمت ارز و طلا (nerkhara) ═════════════════════════
_price = {"ts": 0.0, "items": {}}
UNIT_FA = {"IRT": "تومان", "USD": "دلار", "USDT": "تتر"}
_ALIASES_RAW = {
    "دلار": "usd",
    "دلار ازاد": "usd",
    "دلار امریکا": "usd",
    "تتر": "usdt",
    "یورو": "eur",
    "پوند": "gbp",
    "یوان": "cny",
    "درهم": "aed",
    "لیر": "try",
    "ین": "jpy",
    "روبل": "rub",
    "دلار کانادا": "cad",
    "دلار استرالیا": "aud",
    "طلا": "gold-18k",
    "طلا 18": "gold-18k",
    "طلای 18": "gold-18k",
    "طلا 24": "gold-24k",
    "طلای 24": "gold-24k",
    "مثقال": "gold-mesghal",
    "مثقال طلا": "gold-mesghal",
    "سکه": "coin-emami",
    "سکه امامی": "coin-emami",
    "امامی": "coin-emami",
    "سکه بهار": "coin-bahar-azadi",
    "بهار ازادی": "coin-bahar-azadi",
    "نیم سکه": "coin-half",
    "نیم": "coin-half",
    "ربع سکه": "coin-quarter",
    "ربع": "coin-quarter",
    "سکه گرمی": "coin-gram",
    "گرمی": "coin-gram",
    "انس": "xau",
    "انس طلا": "xau",
    "انس نقره": "xag",
    "نقره": "silver-999",
    "پلاتین": "xpt",
    "پالادیوم": "xpd",
    "نفت": "brent",
    "برنت": "brent",
    "نفت برنت": "brent",
    "وست تگزاس": "wti",
    "بیتکوین": "btc",
    "بیت کوین": "btc",
    "اتریوم": "eth",
    "ریپل": "xrp",
    "سولانا": "sol",
    "دوج": "doge",
    "دوج کوین": "doge",
    "ترون": "trx",
    "تون": "ton",
    "کاردانو": "ada",
    "لایت کوین": "ltc",
    "بایننس": "bnb",
    "بی ان بی": "bnb",
}
PRICE_ALIASES = {_N(k): v for k, v in _ALIASES_RAW.items()}
PRICE_DEFAULT = ["usd", "eur", "usdt", "gold-18k", "coin-emami", "btc"]
PRICE_STOP = {"قیمت", "نرخ", "الان", "امروز", "چنده", "چقدره", "چقدر", "چنده؟", "رو", "را"}


async def fetch_prices() -> dict:
    if _price["items"] and time.time() - _price["ts"] < 60:
        return _price["items"]
    async with httpx.AsyncClient(timeout=8, headers={"User-Agent": "guardbot/1.0"}) as cl:
        r = await cl.get(PRICE_URL)
        r.raise_for_status()
        data = r.json()
    items = {it["id"]: it for it in data.get("items", []) if "id" in it}
    _price.update(ts=time.time(), items=items)
    return items


FLAGS = {
    "usd": "🇺🇸",
    "eur": "🇪🇺",
    "gbp": "🇬🇧",
    "cny": "🇨🇳",
    "aed": "🇦🇪",
    "try": "🇹🇷",
    "jpy": "🇯🇵",
    "rub": "🇷🇺",
    "cad": "🇨🇦",
    "aud": "🇦🇺",
    "chf": "🇨🇭",
    "inr": "🇮🇳",
    "sar": "🇸🇦",
    "qar": "🇶🇦",
    "kwd": "🇰🇼",
    "omr": "🇴🇲",
    "bhd": "🇧🇭",
    "iqd": "🇮🇶",
    "afn": "🇦🇫",
    "azn": "🇦🇿",
    "amd": "🇦🇲",
    "gel": "🇬🇪",
    "thb": "🇹🇭",
    "myr": "🇲🇾",
    "sgd": "🇸🇬",
    "hkd": "🇭🇰",
    "krw": "🇰🇷",
    "sek": "🇸🇪",
    "nok": "🇳🇴",
    "dkk": "🇩🇰",
    "pkr": "🇵🇰",
    "uah": "🇺🇦",
    "kzt": "🇰🇿",
    "brl": "🇧🇷",
    "mxn": "🇲🇽",
    "zar": "🇿🇦",
    "nzd": "🇳🇿",
    "lbp": "🇱🇧",
    "syp": "🇸🇾",
}


def _num(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return f"{round(v):,}"
    return f"{v:,.2f}" if abs(v) < 1000 else f"{v:,.0f}"


def fmt_item(it: dict, usd_price: float | None, amount: float | None = None) -> str:
    """🇺🇸1 دلار آمریکا :\n\n💸269,401 toman\n💵$1 dollar   (پرچم ناشناخته → ✨) ؛ اگه مقدار داده بشه جمع کلش هم زیرش میاد"""
    name = re.sub(r"\s*\(.*?\)", "", it.get("name", {}).get("fa") or it["id"]).strip()
    unit, price = it.get("unit"), float(it["price"])
    toman = usd = None
    if it["id"] == "usd":
        toman, usd = price, 1.0
    elif unit == "IRT":
        toman, usd = price, (price / usd_price if usd_price else None)
    elif unit in ("USD", "USDT"):
        usd = price
        toman = it.get("price_irt") or (price * usd_price if usd_price else None)
    lines = [f"{FLAGS.get(it['id'], '✨')}1 {name} :", ""]
    if toman is not None:
        lines.append(f"💸{toman:,.0f} toman")
    if usd is not None:
        lines.append(f"💵${_num(usd)} dollar")
    if amount:
        lines += ["", f"🧮 {_num(amount)} {name} :"]
        if toman is not None:
            lines.append(f"💸{toman * amount:,.0f} toman")
        if usd is not None:
            lines.append(f"💵${_num(usd * amount)} dollar")
    if it.get("stale"):
        lines.append("⚠️ (نرخ قدیمی)")
    return "\n".join(lines)


def find_items(items: dict, text: str):
    """«قیمت دلار و تتر» → آیتم‌ها؛ اولویت با اسم‌های رایج، بعد جستجو توی نام فارسی"""
    words = [w for w in _N(text).replace("؟", " ").split() if w not in PRICE_STOP]
    q = " ".join(words)
    found, missing = [], []
    for part in [p.strip() for p in re.split(r"\s+و\s+|[،,]", q) if p.strip()]:
        key = PRICE_ALIASES.get(part)
        if key and key in items:
            found.append(items[key])
            continue
        hit = next((it for it in items.values() if part in _N(it.get("name", {}).get("fa", ""))), None)
        (found if hit else missing).append(hit or part)
    return found, missing


async def c_price(update, context, a):
    if not db.get_cfg(update.effective_chat.id)["f_price"]:
        return
    try:
        items = await fetch_prices()
    except Exception as e:  # noqa: BLE001 — شبکه/JSON هر خطایی می‌تونه باشه
        log.warning("price fetch failed: %s", e)
        return await reply(update, context, "❌ الان نمی‌تونم نرخ‌ها رو بگیرم؛ چند دیقه دیگه امتحان کن.")
    txt, amount = _N(a.raw).replace(",", ""), None
    m = re.search(r"(\d+(?:\.\d+)?)", txt)
    if m:  # «قیمت 12 دلار» → قیمت یه دلار + جمع 12 تاش
        amount = float(m.group(1))
        txt = (txt[: m.start()] + " " + txt[m.end() :]).strip()
    found, missing = (
        find_items(items, txt) if txt.strip() else ([items[k] for k in PRICE_DEFAULT if k in items], [])
    )
    if not found:
        return await reply(
            update,
            context,
            "این رو نمی‌شناسم 🤷 مثال: <code>قیمت دلار</code> ، <code>قیمت 12 دلار</code> ، "
            "<code>قیمت طلا</code> ، <code>قیمت سکه</code> ، <code>قیمت یورو و تتر</code>",
        )
    usd_price = float(items["usd"]["price"]) if "usd" in items else None
    now = utils.now_local()
    jy, jm, jd = utils.jalali_of(now)
    text = "\n\n".join(fmt_item(i, usd_price, amount) for i in found)
    if missing:
        text += f"\n\n🤷 پیدا نشد: {escape('، '.join(missing))}"
    text += f"\n\n🪙{jy}/{jm:02d}/{jd:02d} | {now.strftime('%H:%M:%S')}"
    await reply(update, context, text)


# ── «تعداد دفعات فلان» ──
async def c_wordcount(update, context, a):
    if not db.get_cfg(update.effective_chat.id)["count_words"]:
        return await reply(update, context, "شمارش واژه‌ها خاموش است.")
    word = _N(" ".join(a.list)).strip().strip("«»\"'")
    if not word:
        return await reply(update, context, "🔢 مثال: <code>تعداد دفعات سلام</code>")
    if len(word.split()) > 1:
        return await reply(update, context, "🔢 فقط یه کلمه بنویس؛ مثلاً: <code>تعداد دفعات سلام</code>")
    total, top, since = db.word_stats(update.effective_chat.id, word)
    if not since:
        return await reply(update, context, "🔢 هنوز شمارشی شروع نشده؛ از این به بعد همهٔ کلمه‌ها شمرده می‌شن.")
    lines = [f"🔢 «<b>{escape(word)}</b>» تا الان <b>{fa(total)}</b> بار توی گروه گفته شده."]

    lines.append(f"›› شمارش از {utils.jalali_str(datetime.fromtimestamp(since, utils.TZ))}")
    await reply(update, context, "\n".join(lines))


# ═════════════════════════ «امروز چه روزیه؟» از کانال ═════════════════════════
def parse_channel_html(html_text: str):
    """صفحهٔ پیش‌نمایش عمومی کانال (t.me/s/نام) → [(زمان ISO، متن)]"""
    posts = []
    for chunk in html_text.split("tgme_widget_message_wrap")[1:]:
        t = re.search(r"tgme_widget_message_text[^>]*>(.*?)</div>", chunk, re.S)
        d = re.search(r'<time[^>]*datetime="([^"]+)"', chunk)
        if t and d:
            body = re.sub(r"<br\s*/?>", "\n", t.group(1))
            body = unescape(re.sub(r"<[^>]+>", "", body)).strip()
            if body:
                posts.append((d.group(1), body))
    return posts


async def fetch_day_post(channel: str):
    """آخرین پستِ کانال که توی 3 ساعت اخیر گذاشته شده (پست ساعت 00:00) → متن یا None"""
    async with httpx.AsyncClient(
        timeout=10, headers={"User-Agent": "Mozilla/5.0"}, follow_redirects=True
    ) as cl:
        r = await cl.get(f"https://t.me/s/{channel.lstrip('@')}")
        r.raise_for_status()
    now = datetime.now(timezone.utc)
    for iso, body in reversed(parse_channel_html(r.text)):
        try:
            dt = datetime.fromisoformat(iso)
        except ValueError:
            continue
        if timedelta(0) <= now - dt <= timedelta(hours=3):
            return body
    return None


async def c_setdaychannel(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    x = a.list[0] if a.list else ""
    if x.lower() in ("off", "خاموش"):
        cfg["f_day"] = False
        db.save_cfg(cid)
        return await reply(update, context, "📅 «روز جهانی» خاموش شد.")
    if not re.fullmatch(r"@?[A-Za-z][A-Za-z0-9_]{3,}", x):
        return await reply(
            update, context, "مثال: <code>/setdaychannel @channelname</code> (کانال باید عمومی باشه)"
        )
    cfg["day_channel"], cfg["f_day"] = "@" + x.lstrip("@"), True
    db.save_cfg(cid)
    await reply(
        update,
        context,
        f"📅 هر شب ساعت 00:00 پست «امروز چه روزیه» رو از {escape(cfg['day_channel'])} می‌گیرم و توی گروه می‌ذارم.",
    )


# ═════════════════════════ کارهای زمان‌بندی‌شده (هر دقیقه از tick صدا زده می‌شه) ═════════════════════════


async def inactive(context, chat_id, cfg, cur):
    """کسی 24 ساعت پیام نداده → تگش می‌کنیم (هر 30 دقیقه حداکثر یه نفر، 10 صبح تا 11 شب، برای هر دورهٔ سکوت یک‌بار)"""
    if not cfg["f_inactive"] or not (10 * 60 <= cur < 23 * 60) or time.time() - cfg["inact_last"] < 1800:
        return
    for uid, seen in db.idle_users(chat_id, 24 * 3600, 14 * 86400):
        if cfg["inact_tagged"].get(str(uid)) == seen:
            continue
        cfg["inact_tagged"][str(uid)] = seen
        cfg["inact_last"] = int(time.time())
        db.save_cfg(chat_id)
        await send(
            context,
            chat_id,
            (
                f"{mt(uid)}, we miss you! 👋"
                if cfg["language"] == "en"
                else phrases.INACTIVE.format(who=mt(uid))
            ),
        )
        return


async def pin_today(context, chat_id, cfg, mid, day):
    try:
        await context.bot.pin_chat_message(chat_id, mid)
    except TelegramError:
        return
    cfg["pins"].append({"mid": mid, "day": day})
    db.save_cfg(chat_id)


async def tick_chat(context, chat_id, cfg, now, cur, day):
    # پینِ تولد و روز جهانی ساعت 23:59 همون روز برداشته می‌شه (یا اگه مال روز قبل مونده)
    if cfg["pins"]:
        keep = []
        for p in cfg["pins"]:
            if p["day"] != day or cur >= 23 * 60 + 59:
                try:
                    await context.bot.unpin_chat_message(chat_id, p["mid"])
                except TelegramError:
                    pass
            else:
                keep.append(p)
        if len(keep) != len(cfg["pins"]):
            cfg["pins"] = keep
            db.save_cfg(chat_id)

    # تولد: 00:00 تا 00:09
    if cfg["f_birth"] and cfg["bday_last"] != day and cur < 10:
        cfg["bday_last"] = day
        db.save_cfg(chat_id)
        jy, jm, jd = utils.jalali_of(now)
        todays = [(jm, jd)]
        if (jm, jd) == (12, 29) and utils.jalali_of(now + timedelta(days=1))[1] == 1:
            todays.append((12, 30))  # سال کبیسه نیست → تولدهای 30 اسفند امروز تبریک می‌گیرن
        for uid, by in db.births_on(chat_id, todays):
            cfg["bday_today"] = day
            m = await send(
                context,
                chat_id,
                (
                    f"🎂 Happy birthday, {plain(uid)}!"
                    if cfg["language"] == "en"
                    else phrases.BIRTHDAY.format(who=plain(uid))
                ),
            )
            if m:
                await pin_today(context, chat_id, cfg, m.message_id, day)

    # «امروز چه روزیه» از کانال: 00:00 تا 00:59 (هر دقیقه تا وقتی پست پیدا بشه)
    if cfg["f_day"] and cfg["day_channel"] and cfg["day_last"] != day and cur < 60:
        try:
            body = await fetch_day_post(cfg["day_channel"])
        except Exception as e:  # noqa: BLE001
            log.warning("day channel fetch failed: %s", e)
            body = None
        if body:
            cfg["day_last"] = day
            db.save_cfg(chat_id)
            m = await send(context, chat_id, escape(body[:1500]))
            if m and cfg.get("bday_today") != day:  # اگه امروز تولدی هست، فقط پیام تولد پین می‌شه
                await pin_today(context, chat_id, cfg, m.message_id, day)

    # پینگ کم‌چت‌ها: 10 صبح تا 11 شب، هر N ساعت یه نفر
    if (
        cfg["f_lowchat"]
        and 10 * 60 <= cur < 23 * 60
        and time.time() - cfg["lowchat_last"] >= cfg["lowchat_hours"] * 3600
    ):
        ids = db.quietest_users(chat_id, 7, 3)
        cfg["lowchat_last"] = int(time.time())
        db.save_cfg(chat_id)
        if ids:
            await send(
                context,
                chat_id,
                ("How are you, {who}? 👋" if cfg["language"] == "en" else phrases.LOWCHAT).format(
                    who=mt(random.choice(ids))
                ),
            )

    # گروه خیلی ساکته → همه رو تگ کن (بیرون از ساعت‌های «سکوت مجاز»)
    if cfg["f_silence"]:
        last = cfg["last_msg"]
        if not last:
            cfg["last_msg"] = int(time.time())
            db.save_cfg(chat_id)
        elif time.time() - last >= cfg["silence_hours"] * 3600 and cfg["silence_ep"] != last:
            qa, qb = cfg["quiet"].split("-")
            ids = db.chat_user_ids(chat_id, 60)
            if ids and not utils.in_window(cur, qa, qb):
                cfg["silence_ep"] = last
                db.save_cfg(chat_id)
                await profiles.tag_ids(
                    context,
                    chat_id,
                    ids,
                    "Anyone around? 👋" if cfg["language"] == "en" else phrases.SILENCE,
                    compact=True,
                )

    await inactive(context, chat_id, cfg, cur)


# ═════════════════════════ ساعت و تاریخ (utctime.app) ═════════════════════════
TIME_URL = os.getenv("TIME_URL", "https://utctime.app/api/now/Asia/Tehran")
TIME_WORDS = {
    _N(w)
    for w in (
        "ساعت",
        "زمان",
        "تاریخ",
        "تقویم",
        "ساعت چنده",
        "ساعت چند",
        "تاریخ امروز",
        "امروز",
        "ساعت و تاریخ",
        "الان ساعت چنده",
        "امروز چندمه",
        "چندم",
        "ساعت چنده الان",
        "تقویم امروز",
    )
}
WEEKDAYS = ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"]
_ISO = re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?")


def _walk(o):
    if isinstance(o, dict):
        for v in o.values():
            yield from _walk(v)
    elif isinstance(o, list):
        for v in o:
            yield from _walk(v)
    else:
        yield o


def extract_time(text: str):
    """هر جور جوابی باشه (JSON یا متن) سعی می‌کنه یه زمان ازش دربیاره؛ فرمتِ API رو از قبل نمی‌دونستیم"""
    try:
        vals = list(_walk(json.loads(text)))
    except ValueError:
        vals = [text]
    for v in vals:
        if isinstance(v, str):
            m = _ISO.search(v)
            if m:
                try:
                    dt = datetime.fromisoformat(m.group(0).replace("Z", "+00:00"))
                    return dt if dt.tzinfo else dt.replace(tzinfo=utils.TZ)
                except ValueError:
                    continue
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            if 1.5e9 < v < 3e9:
                return datetime.fromtimestamp(v, utils.TZ)
            if 1.5e12 < v < 3e12:
                return datetime.fromtimestamp(v / 1000, utils.TZ)
    return None


async def fetch_now():
    try:
        async with httpx.AsyncClient(timeout=6, headers={"User-Agent": "guardbot/1.0"}) as cl:
            r = await cl.get(TIME_URL)
            r.raise_for_status()
        dt = extract_time(r.text)
        if dt:
            return dt.astimezone(utils.TZ)
    except Exception as e:  # noqa: BLE001
        log.warning("time api failed: %s", e)
    return utils.now_local()  # اگه API جواب نداد، ساعت خودِ دستگاه


def days_in_jalali_month(now):
    jy, jm, jd = utils.jalali_of(now)
    d, n = now, jd
    while utils.jalali_of(d + timedelta(days=1))[1] == jm:
        d += timedelta(days=1)
        n += 1
    return n


def time_text(now) -> str:
    jy, jm, jd = utils.jalali_of(now)
    h = now.hour
    icon = "🌅" if 5 <= h < 11 else "☀️" if 11 <= h < 17 else "🌇" if 17 <= h < 20 else "🌙"
    dim = days_in_jalali_month(now)
    return "\n".join(
        [
            f"{icon} <b>ساعت:</b> {now:%H:%M:%S}",
            f"📅 <b>تاریخ شمسی:</b> {WEEKDAYS[now.weekday()]} {jd} {utils.JALALI_MONTHS[jm - 1]} {jy}",
            f"🗓 <b>تاریخ میلادی:</b> {now:%Y-%m-%d} ({now:%A})",
            f"📆 روز {jd} از {dim} ماه ({dim - jd} روز تا آخر {utils.JALALI_MONTHS[jm - 1]})",
            "🌍 Asia/Tehran (UTC+03:30)",
        ]
    )


# ═════════════════════════ ایمپورت تاریخچه (برای «تعداد دفعات X» و آمار از اول گروه) ═════════════════════════
async def on_document(update, context):
    """فایل result.json خروجی تلگرام با کپشن «ایمپورت تاریخچه» → شمارش کلمه‌ها و آمار از اول گروه"""
    msg, chat, user = update.message, update.effective_chat, update.effective_user
    if not msg or not msg.document or chat.type not in GROUPS or not user:
        return
    cap = _N(msg.caption or "")
    if "ایمپورت" not in cap or not ("تاریخچه" in cap or "هیستوری" in cap):
        return
    if not await utils.can(context.bot, chat.id, user.id):
        return
    if not db.get_cfg(chat.id)["import_on"]:
        return await reply(update, context, "ورود تاریخچه در تنظیمات خاموش است.")
    doc = msg.document
    if (doc.file_size or 0) > 20 * 1024 * 1024:
        return await reply(
            update,
            context,
            "📦 ربات‌ها فقط فایل تا 20MB رو می‌تونن بگیرن. خروجی رو سبک‌تر کن (بدون عکس/ویدیو، فقط JSON) یا بازهٔ زمانی کوتاه‌تر بگیر.",
        )
    try:
        data = bytes(await (await doc.get_file()).download_as_bytearray())
        j = json.loads(data.decode("utf-8"))
    except (TelegramError, ValueError, UnicodeError):
        return await reply(update, context, "فایل باید خروجی معتبر result.json باشد.")
    if (
        not isinstance(j, dict)
        or not isinstance(j.get("messages"), list)
        or not j["messages"]
        or not all(isinstance(m, dict) for m in j["messages"])
    ):
        return await reply(update, context, "فایل خالی یا نامعتبر است.")
    if str(j.get("id")) not in (str(chat.id), str(chat.id).removeprefix("-100"), str(abs(chat.id))):
        return await reply(update, context, "شناسهٔ گروه در فایل با این گروه مطابقت ندارد.")
    sig = f"{len(j.get('messages', []))}:{j.get('messages', [{}])[0].get('id')}:{j.get('messages', [{}])[-1].get('id')}"
    if db.kv_get(f"wc_import_{chat.id}") == sig:
        return await reply(update, context, "این فایل قبلاً ایمپورت شده.")
    since = db.kv_get(f"wc_since_{chat.id}")
    words, counts, users, first_ts, n = await asyncio.to_thread(
        aggregate_export, j, int(since) if since else None
    )
    if not n:
        return await reply(
            update, context, "پیام قابل شمارشی توی فایل نبود (یا همه‌ش بعد از شروع کار ربات بود)."
        )
    if not db.is_approved(chat.id) or not db.get_cfg(chat.id)["import_on"]:
        return
    db.bulk_import(chat.id, words if db.get_cfg(chat.id)["count_words"] else {}, counts, users, first_ts, sig)
    await reply(
        update,
        context,
        utils.report(
            plain(user.id),
            f"تاریخچه ایمپورت شد: {n} پیام از {len(users)} نفر.",
            f"شمارش از {utils.jalali_str(datetime.fromtimestamp(first_ts, utils.TZ))} حساب می‌شه.",
        ),
    )


# ═════════════════════════ ثبت دستورها ═════════════════════════
# (نام، عبارت‌ها، دسترسی لازم، تابع)
TABLE = [
    ("ship", ["شیپ", "شیپ کن", "شیپینگ"], None, c_ship),
    ("ships", ["شیپ ها", "شیپها", "آخرین شیپ ها", "آخرین شیپها", "تاریخچه شیپ"], None, c_ships),
    ("price", ["قیمت", "نرخ"], None, c_price),
    ("tag", ["تگ"], None, profiles.c_tag),
    ("tagall", ["همه رو تگ کن", "همه را تگ کن", "تگ همه"], None, profiles.c_tagall),
    ("setname", ["تنظیم اسم", "تنظیم نام", "اسم من", "نام من"], None, profiles.c_profile),
    ("setgender", ["تنظیم جنسیت", "جنسیت من"], None, profiles.c_profile),
    (
        "setbirth",
        ["تنظیم تولد", "تنظیم تاریخ تولد", "ثبت تولد", "تولد من", "تاریخ تولد من"],
        None,
        profiles.c_profile,
    ),
    ("delname", ["حذف اسم", "حذف نام", "حذف تنظیم اسم"], None, profiles.c_delname),
    ("delgender", ["حذف جنسیت", "حذف تنظیم جنسیت"], None, profiles.c_delgender),
    ("delbirth", ["حذف تولد", "حذف تاریخ تولد", "حذف تنظیم تولد"], None, profiles.c_delbirth),
    ("setgroup", ["تنظیم"], None, profiles.c_setgroup),
    ("deltagset", ["حذف تگ", "حذف گروه تگ"], "any", profiles.c_deltagset),
    ("tagset_add", ["افزودن به گروه", "اضافه به گروه"], None, profiles.c_tagset_add),
    ("tagset_rm", ["حذف از گروه"], None, profiles.c_tagset_rm),
    ("delship", ["حذف شیپ"], "any", c_delship),
    ("resetpoints", ["ریست امتیاز", "ریست امتیازها", "حذف امتیازها"], "any", c_resetpoints),
    ("listtags", ["لیست تگ ها", "لیست تگها", "تگ ها", "تگها", "گروه های تگ"], None, profiles.c_listtags),
    ("births", ["تولدها", "تولد ها", "لیست تولد", "لیست تولدها"], None, profiles.c_births),
    ("wordcount", ["تعداد دفعات", "تعداد تکرار"], None, c_wordcount),
    ("setdaychannel", [], "any", c_setdaychannel),
    ("secret", ["تنظیمات مخفی ربات", "تنظیمات مخفی"], None, owner.c_secret),
]


def setup():
    from mohseni.registry import COMMANDS

    if "ship" in COMMANDS:
        return
    extras.setup()
    for name, aliases, right, fn in TABLE:
        cmd(name, aliases, right)(fn)
