"""extras.py — بازی‌ها و ابزارها (معما، حدس کلمه/کشور، مسابقه، سنگ‌کاغذ‌قیچی، جدول امتیاز، هوا، ویکی، فضا، حیوانات، انیمه …)

همهٔ APIهای بیرونی از تابع `jget` رد می‌شن (تا توی تست‌ها جاش رو بگیریم). هر کدوم که شبکه نداشته باشه فقط پیام خطا می‌ده.
"""

import html
import logging
import os
import random
import re
import time
import uuid
from urllib.parse import quote

import httpx
from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram import ReplyParameters
from telegram.error import TelegramError

from mohseni import utils
from mohseni.resources import fundata
from mohseni.storage import db

log = logging.getLogger("guardbot.extras")
from mohseni.messaging import mention, say
from mohseni.registry import cmd

_N = utils.normalize
esc = lambda x: html.escape(str(x), quote=False)  # noqa: E731


async def jget(url, params=None, headers=None):
    async with httpx.AsyncClient(
        timeout=10, follow_redirects=True, headers={"User-Agent": "guardbot/1.0", **(headers or {})}
    ) as cl:
        r = await cl.get(url, params=params)
        r.raise_for_status()
        return r.json()


def _on(update, key):
    return db.get_cfg(update.effective_chat.id)[key]


async def _say(update, context, text, **kw):
    return await say(update, context, text, **kw)


async def _photo(update, context, url, caption):
    chat, msg = update.effective_chat, update.effective_message
    try:
        return await context.bot.send_photo(
            chat.id,
            url,
            caption=caption[:1000],
            parse_mode="HTML",
            reply_parameters=ReplyParameters(message_id=msg.message_id, allow_sending_without_reply=True),
        )
    except TelegramError:
        return await _say(update, context, caption + f"\n{esc(url)}")


async def _net_fail(update, context, what, e):
    log.warning("%s failed: %s", what, type(e).__name__)
    await _say(update, context, f"❌ {what}: الان جواب نمی‌گیرم، چند دیقه دیگه امتحان کن.")


def award(chat_id, uid, pts):
    db.add_points(chat_id, uid, pts)


def level(pts):
    return 1 + int((pts / 5) ** 0.5)


# ═════════════ هوا (Open-Meteo) ═════════════
WMO = {
    0: "صاف ☀️",
    1: "عمدتاً صاف 🌤",
    2: "نیمه‌ابری ⛅",
    3: "ابری ☁️",
    45: "مه 🌫",
    48: "مه 🌫",
    51: "نم‌نم باران 🌦",
    53: "نم‌نم باران 🌦",
    55: "نم‌نم باران 🌦",
    56: "باران یخ‌زده 🌧",
    57: "باران یخ‌زده 🌧",
    61: "باران ضعیف 🌧",
    63: "باران 🌧",
    65: "باران شدید 🌧",
    66: "باران یخ‌زده 🌧",
    67: "باران یخ‌زده 🌧",
    71: "برف ضعیف 🌨",
    73: "برف 🌨",
    75: "برف شدید ❄️",
    77: "دانه‌برف ❄️",
    80: "رگبار 🌦",
    81: "رگبار 🌦",
    82: "رگبار شدید ⛈",
    85: "برف 🌨",
    86: "برف شدید 🌨",
    95: "رعدوبرق ⛈",
    96: "رعدوبرق و تگرگ ⛈",
    99: "رعدوبرق و تگرگ ⛈",
}


async def c_weather(update, context, a):
    if not _on(update, "f_info"):
        return
    days, words = 1, []
    for w in a.list:
        n = w.translate(utils.FA2EN)
        if n.isdigit():
            days = int(n)
        elif _N(w) == "فردا":
            days = 2
        elif _N(w) not in ("روز", "امروز", "هوای", "هوا"):
            words.append(w)
    city = " ".join(words) or "تهران"
    days = max(1, min(days, 16))
    try:
        geo = await jget(
            "https://geocoding-api.open-meteo.com/v1/search", {"name": city, "count": 1, "language": "fa"}
        )
        if not geo.get("results"):
            return await _say(update, context, f"🤷 شهری به اسم «{esc(city)}» پیدا نکردم.")
        g = geo["results"][0]
        wx = await jget(
            "https://api.open-meteo.com/v1/forecast",
            {
                "latitude": g["latitude"],
                "longitude": g["longitude"],
                "timezone": "auto",
                "forecast_days": days,
                "current": "temperature_2m,relative_humidity_2m,wind_speed_10m,weather_code",
                "daily": "temperature_2m_max,temperature_2m_min,weather_code",
            },
        )
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "آب‌وهوا", e)
    cur, d = wx["current"], wx["daily"]
    lines = [
        f"🌦 <b>هوای {esc(g.get('name', city))}</b>{' — ' + esc(g['country']) if g.get('country') else ''}",
        f"🌡 الان {cur['temperature_2m']}° — {WMO.get(cur['weather_code'], '')}",
        f"💧 رطوبت {cur['relative_humidity_2m']}٪   💨 باد {cur['wind_speed_10m']} km/h",
    ]
    lines.append("")
    for i, day in enumerate(d["time"]):
        y, m, dd = map(int, day.split("-"))
        jy, jm, jd = utils.gregorian_to_jalali(y, m, dd)
        lines.append(
            f"📅 {jd} {utils.JALALI_MONTHS[jm - 1]}: {d['temperature_2m_min'][i]}° تا {d['temperature_2m_max'][i]}° — {WMO.get(d['weather_code'][i], '')}"
        )
    await _say(update, context, "\n".join(lines))


# ═════════════ تعطیلات کشورها (Nager.Date) ═════════════
async def c_holidays(update, context, a):
    if not _on(update, "f_info"):
        return
    name = _N(" ".join(a.list))
    hit = next((c for c in fundata.COUNTRIES if _N(c[1]) == name or name in _N(c[1])), None) if name else None
    if not hit:
        return await _say(
            update,
            context,
            "🗓 مثال: <code>تعطیلات آلمان</code> (ایران توی Nager.Date نیست؛ تعطیلات ایران باید جدا اضافه بشه)",
        )
    try:
        rows = await jget(f"https://date.nager.at/api/v3/NextPublicHolidays/{hit[0]}")
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "تعطیلات", e)
    lines = [f"🗓 <b>تعطیلات بعدیِ {hit[1]}</b> {fundata.flag(hit[0])}"]
    for h in rows[:6]:
        y, m, d = map(int, h["date"].split("-"))
        jy, jm, jd = utils.gregorian_to_jalali(y, m, d)
        lines.append(
            f"• {h['date']} ({jd} {utils.JALALI_MONTHS[jm - 1]}) — {esc(h.get('localName') or h.get('name'))}"
        )
    await _say(update, context, "\n".join(lines))


# ═════════════ جوک / دانستنی / فال ═════════════
async def c_joke_en(update, context, a):
    if not _on(update, "f_info"):
        return
    try:
        j = await jget(
            "https://v2.jokeapi.dev/joke/Any?safe-mode&blacklistFlags=nsfw,religious,political,racist,sexist,explicit"
        )
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "جوک", e)
    await _say(
        update, context, "😄 " + esc(j.get("joke") or f"{j.get('setup', '')}\n{j.get('delivery', '')}")
    )


async def c_joke(update, context, a):
    if not _on(update, "f_info"):
        return
    await _say(update, context, "😄 " + random.choice(fundata.JOKES))


async def c_fact(update, context, a):
    if not _on(update, "f_info"):
        return
    await _say(update, context, "🧠 " + random.choice(fundata.FACTS))


async def c_fact_en(update, context, a):
    if not _on(update, "f_info"):
        return
    try:
        j = await jget("https://uselessfacts.jsph.pl/api/v2/facts/random", {"language": "en"})
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "فکت", e)
    await _say(update, context, "🧠 " + esc(j.get("text", "")))


async def c_fal(update, context, a):
    if not _on(update, "f_info"):
        return
    await _say(update, context, "🔮 " + random.choice(fundata.FALS))


async def c_hafez(update, context, a):
    if _on(update, "f_info"):
        await _say(update, context, "📜 " + random.choice(fundata.HAFEZ))


# ═════════════ ویکی‌پدیا / فضا / حیوانات / فیلم / انیمه ═════════════
async def wiki_summary(lang, title):
    try:
        return await jget(
            f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{quote(title.replace(' ', '_'), safe='')}"
        )
    except Exception:  # noqa: BLE001
        return None


async def c_wiki(update, context, a):
    if not _on(update, "f_info"):
        return
    q = a.raw.strip()
    if not q:
        return await _say(update, context, "📚 مثال: <code>ویکی تهران</code>")
    data = None
    for lang in ("fa", "en"):
        data = await wiki_summary(lang, q)
        if not data or data.get("type") == "disambiguation":
            try:
                s = await jget(
                    f"https://{lang}.wikipedia.org/w/api.php",
                    {"action": "opensearch", "search": q, "limit": 1, "format": "json"},
                )
                if s[1]:
                    data = await wiki_summary(lang, s[1][0])
            except Exception:  # noqa: BLE001
                data = None
        if data and data.get("extract"):
            break
    if not data or not data.get("extract"):
        return await _say(update, context, "🤷 توی ویکی‌پدیا چیزی پیدا نکردم.")
    cap = f"📚 <b>{esc(data.get('title', q))}</b>\n{esc(data['extract'][:700])}\n{esc(data.get('content_urls', {}).get('desktop', {}).get('page', ''))}"
    thumb = (data.get("thumbnail") or {}).get("source")
    await (_photo(update, context, thumb, cap) if thumb else _say(update, context, cap))


async def c_apod(update, context, a):
    if not _on(update, "f_info"):
        return
    try:
        j = await jget(
            "https://api.nasa.gov/planetary/apod", {"api_key": os.getenv("NASA_API_KEY") or "DEMO_KEY"}
        )
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "ناسا", e)
    cap = f"🌌 <b>{esc(j.get('title', ''))}</b>\n{esc(j.get('explanation', '')[:700])}"
    if j.get("media_type") == "image":
        await _photo(update, context, j.get("url"), cap)
    else:
        await _say(update, context, cap + f"\n{esc(j.get('url', ''))}")


async def c_cat(update, context, a):
    if not _on(update, "f_info"):
        return
    key = os.getenv("CAT_API_KEY")
    try:
        j = await jget(
            "https://api.thecatapi.com/v1/images/search", headers={"x-api-key": key} if key else None
        )
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "گربه", e)
    await _photo(update, context, j[0]["url"], "🐱")


async def c_dog(update, context, a):
    if not _on(update, "f_info"):
        return
    try:
        j = await jget("https://dog.ceo/api/breeds/image/random")
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "سگ", e)
    await _photo(update, context, j["message"], "🐶")


async def c_movie(update, context, a):
    if not _on(update, "f_info"):
        return
    key, q = os.getenv("TMDB_API_KEY"), a.raw.strip()
    if not key:
        return await _say(
            update,
            context,
            "🎬 برای جستجوی فیلم یه کلید رایگان از themoviedb.org بگیر و توی .env بذار: <code>TMDB_API_KEY=...</code>",
        )
    if not q:
        return await _say(update, context, "🎬 مثال: <code>فیلم Inception</code>")
    try:
        hdr = {"Authorization": f"Bearer {key}"} if key.startswith("eyJ") else None
        j = await jget(
            "https://api.themoviedb.org/3/search/movie",
            {"query": q, "language": "fa-IR", **({} if hdr else {"api_key": key})},
            hdr,
        )
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "فیلم", e)
    if not j.get("results"):
        return await _say(update, context, "🤷 فیلمی پیدا نشد.")
    m = j["results"][0]
    cap = (
        f"🎬 <b>{esc(m.get('title', ''))}</b> ({esc(m.get('original_title', ''))})\n⭐️ {m.get('vote_average')} | 📅 {esc(m.get('release_date', ''))}\n"
        f"{esc((m.get('overview') or '')[:500])}"
    )
    if m.get("poster_path"):
        await _photo(update, context, "https://image.tmdb.org/t/p/w500" + m["poster_path"], cap)
    else:
        await _say(update, context, cap)


async def c_anime(update, context, a):
    if not _on(update, "f_info"):
        return
    q = a.raw.strip()
    try:
        if not q or _N(q) in ("برتر", "محبوب", "top"):
            j = await jget("https://api.jikan.moe/v4/top/anime", {"limit": 10})
            rows = [
                f"{i + 1}. {esc(x.get('title'))} — ⭐️ {x.get('score')}"
                for i, x in enumerate(j.get("data", []))
            ]
            return await _say(update, context, "🍥 <b>انیمه‌های برتر</b>\n" + "\n".join(rows))
        j = await jget("https://api.jikan.moe/v4/anime", {"q": q, "limit": 1})
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "انیمه", e)
    if not j.get("data"):
        return await _say(update, context, "🤷 انیمه‌ای پیدا نشد.")
    x = j["data"][0]
    cap = (
        f"🍥 <b>{esc(x.get('title'))}</b>\n⭐️ {x.get('score')} | 🏅 رتبه {x.get('rank')} | 📺 {x.get('episodes')} قسمت | 📅 {x.get('year')}\n"
        f"{esc((x.get('synopsis') or '')[:500])}\n{esc(x.get('url', ''))}"
    )
    img = ((x.get("images") or {}).get("jpg") or {}).get("image_url")
    await (_photo(update, context, img, cap) if img else _say(update, context, cap))


async def c_country(update, context, a):
    name = _N(" ".join(a.list))
    hit = next((c for c in fundata.COUNTRIES if name and (_N(c[1]) == name or name in _N(c[1]))), None)
    if not hit:
        return await _say(update, context, "🌍 مثال: <code>کشور ژاپن</code>")
    await _say(
        update, context, f"{fundata.flag(hit[0])} <b>{hit[1]}</b>\n🏛 پایتخت: {hit[2]}\n🌎 قاره: {hit[3]}"
    )


# ═════════════ بازی‌ها ═════════════
_riddle: dict = {}
_wg: dict = {}
_speed: dict = {}
_mcq: dict = {}
_rps: dict = {}
LIFE = 600  # بعد از 10 دیقه بازی‌های بی‌جواب منقضی می‌شن


async def c_riddle(update, context, a):
    if not _on(update, "f_games"):
        return
    q, ans, diff = random.choice(fundata.RIDDLES)
    chat = update.effective_chat
    kb = Kb([[Btn("💡 جواب", callback_data="gm|r|reveal")]])
    m = await _say(
        update,
        context,
        f"🧩 <b>معما</b> ({'⭐' * diff})\n{q}\n\nجواب رو همین‌جا بنویس؛ اولین نفرِ درست {diff + 1} امتیاز می‌گیره.",
        reply_markup=kb,
    )
    _riddle[chat.id] = dict(
        answers={_N(x) for x in ans}, shown=ans[0], pts=diff + 1, t=time.time(), mid=m.message_id if m else 0
    )


async def c_wordguess(update, context, a):
    if not _on(update, "f_games"):
        return
    word = random.choice(fundata.WORDS)
    _wg[update.effective_chat.id] = dict(word=word, hints=set(), t=time.time())
    kb = Kb([[Btn("💡 راهنمایی (-1 امتیاز)", callback_data="gm|w|hint")]])
    await _say(
        update,
        context,
        f"🔤 <b>حدس کلمه</b>\n{_mask(_wg[update.effective_chat.id])}\n({len(word)} حرفی) — جواب رو بنویس!",
        reply_markup=kb,
    )


def _mask(g):
    return " ".join(ch if i in g["hints"] else "_" for i, ch in enumerate(g["word"]))


async def c_speed(update, context, a):
    if not _on(update, "f_games"):
        return
    x, y = random.randint(6, 19), random.randint(3, 12)
    op = random.choice("+-×")
    ans = x + y if op == "+" else x - y if op == "-" else x * y
    _speed[update.effective_chat.id] = dict(ans=ans, t=time.time())
    await _say(update, context, f"⚡️ <b>مسابقه سرعت</b>\n{x} {op} {y} = ؟\nاولین نفرِ درست امتیاز می‌گیره!")


async def _send_mcq(update, context, text, options, correct, pts):
    kb = Kb([[Btn(str(o)[:60], callback_data=f"gm|q|{i}")] for i, o in enumerate(options)])
    m = await _say(update, context, text, reply_markup=kb)
    _mcq[update.effective_chat.id] = dict(
        correct=correct, opts=options, pts=pts, done=set(), t=time.time(), mid=m.message_id if m else 0
    )


async def c_trivia(update, context, a):
    if not _on(update, "f_games"):
        return
    try:
        j = await jget("https://opentdb.com/api.php", {"amount": 1, "type": "multiple"})
        r = j["results"][0]
    except Exception as e:  # noqa: BLE001
        return await _net_fail(update, context, "مسابقه", e)
    opts = [html.unescape(x) for x in r["incorrect_answers"]] + [html.unescape(r["correct_answer"])]
    random.shuffle(opts)
    pts = {"easy": 1, "medium": 2, "hard": 3}.get(r.get("difficulty"), 1)
    await _send_mcq(
        update,
        context,
        f"🧠 <b>مسابقه</b> ({esc(r.get('difficulty'))} | {esc(html.unescape(r.get('category', '')))})\n{esc(html.unescape(r['question']))}",
        opts,
        opts.index(html.unescape(r["correct_answer"])),
        pts,
    )


async def _country_quiz(update, context, mode):
    if not _on(update, "f_games"):
        return
    pool = random.sample(fundata.COUNTRIES, 4)
    c = pool[0]
    if mode == "flag":
        text, opts = (
            f"🏳️ <b>حدس کشور</b>\nاین پرچم مال کدوم کشوره؟\n\n{fundata.flag(c[0])}",
            [x[1] for x in pool],
        )
    else:
        text, opts = (
            f"🏛 <b>حدس پایتخت</b>\nپایتخت <b>{c[1]}</b> کدومه؟ {fundata.flag(c[0])}",
            [x[2] for x in pool],
        )
    order = list(range(4))
    random.shuffle(order)
    await _send_mcq(update, context, text, [opts[i] for i in order], order.index(0), 2)


async def c_flagquiz(update, context, a):
    await _country_quiz(update, context, "flag")


async def c_capquiz(update, context, a):
    await _country_quiz(update, context, "cap")


RPS = {"s": "🪨 سنگ", "p": "📄 کاغذ", "c": "✂️ قیچی"}
BEATS = {"s": "c", "c": "p", "p": "s"}


async def c_rps(update, context, a):
    if not _on(update, "f_games"):
        return
    msg, user = update.effective_message, update.effective_user
    r = msg.reply_to_message
    b = r.from_user if r and r.from_user and not r.from_user.is_bot and r.from_user.id != user.id else None
    tok = uuid.uuid4().hex[:6]
    _rps[tok] = dict(
        chat=update.effective_chat.id, a=user.id, b=b.id if b else None, ca=None, cb=None, t=time.time()
    )
    kb = Kb([[Btn(v, callback_data=f"gm|p|{tok}|{k}") for k, v in RPS.items()]])
    who = (
        f"{mention(user.id, user.full_name)} ⚔️ {mention(b.id, b.full_name)}"
        if b
        else f"{mention(user.id, user.full_name)} ⚔️ ربات"
    )
    await _say(
        update,
        context,
        f"✊ <b>سنگ کاغذ قیچی</b>\n{who}\nهرکدوم انتخابتون رو بزنین (مخفی می‌مونه تا هر دو بزنین).",
        reply_markup=kb,
    )


async def game_cb(update, context):
    q = update.callback_query
    p = q.data.split("|")
    chat, user = q.message.chat, q.from_user
    if p[1] == "r":  # معما: نمایش جواب
        r = _riddle.pop(chat.id, None)
        if not r:
            return await q.answer("این معما تموم شده.")
        await q.answer()
        return await q.message.reply_html(f"💡 جواب معما: <b>{esc(r['shown'])}</b>")
    if p[1] == "w":  # راهنمایی حدس کلمه
        g = _wg.get(chat.id)
        if not g:
            return await q.answer("این بازی تموم شده.")
        left = [i for i in range(len(g["word"])) if i not in g["hints"]]
        if len(left) <= 1:
            return await q.answer("دیگه راهنمایی نمونده!")
        g["hints"].add(random.choice(left))
        await q.answer()
        try:
            await q.edit_message_text(
                f"🔤 <b>حدس کلمه</b>\n{_mask(g)}\n({len(g['word'])} حرفی)",
                parse_mode="HTML",
                reply_markup=q.message.reply_markup,
            )
        except TelegramError:
            pass
        return
    if p[1] == "q":  # چهارگزینه‌ای
        s = _mcq.get(chat.id)
        if not s or s["mid"] != q.message.message_id or time.time() - s["t"] > LIFE:
            return await q.answer("این سوال تموم شده.", show_alert=True)
        if user.id in s["done"]:
            return await q.answer("یه بار شانس داشتی 😉", show_alert=True)
        if int(p[2]) == s["correct"]:
            _mcq.pop(chat.id, None)
            award(chat.id, user.id, s["pts"])
            await q.answer("✅ درسته!")
            try:
                await q.edit_message_reply_markup(None)
            except TelegramError:
                pass
            return await q.message.reply_html(
                utils.report(
                    mention(user.id, user.full_name),
                    f"درست جواب داد: {esc(s['opts'][s['correct']])}",
                    f"+{s['pts']} امتیاز",
                )
            )
        s["done"].add(user.id)
        return await q.answer("❌ اشتباه!", show_alert=True)
    if p[1] == "p":  # سنگ کاغذ قیچی
        g = _rps.get(p[2])
        if not g or time.time() - g["t"] > LIFE:
            return await q.answer("این بازی تموم شده.", show_alert=True)
        side = "a" if user.id == g["a"] else "b" if user.id == g["b"] else None
        if not side:
            return await q.answer("این بازی مال شما نیست 🙂", show_alert=True)
        g["c" + side] = p[3]
        if g["b"] is None:  # با ربات
            g["cb"] = random.choice("spc")
        if g["ca"] is None or g["cb"] is None:
            return await q.answer("انتخابت ثبت شد؛ منتظر حریف…")
        _rps.pop(p[2], None)
        ca, cb = g["ca"], g["cb"]
        res = (
            "مساوی شد 🤝"
            if ca == cb
            else (
                f"برنده: {mention(g['a'], '')}"
                if BEATS[ca] == cb
                else (f"برنده: {mention(g['b'], '')}" if g["b"] else "ربات برد 😎")
            )
        )
        if ca != cb:
            winner = g["a"] if BEATS[ca] == cb else g["b"]
            if winner:
                award(chat.id, winner, 1)
        await q.answer()
        try:
            await q.edit_message_reply_markup(None)
        except TelegramError:
            pass
        await q.message.reply_html(f"✊ {RPS[ca]} در برابر {RPS[cb]}\n🏆 {res}")


async def on_game_text(update, context, nt) -> bool:
    """جواب‌های متنیِ بازی‌های فعال؛ True یعنی پیام مصرف شد"""
    chat, user, now = update.effective_chat, update.effective_user, time.time()
    r = _riddle.get(chat.id)
    if r and now - r["t"] < LIFE and nt in r["answers"]:
        _riddle.pop(chat.id, None)
        award(chat.id, user.id, r["pts"])
        await say(
            update,
            context,
            utils.report(
                mention(user.id, user.full_name), f"معما رو حل کرد: {esc(r['shown'])}", f"+{r['pts']} امتیاز"
            ),
        )
        return True
    g = _wg.get(chat.id)
    if g and now - g["t"] < LIFE and nt == _N(g["word"]):
        _wg.pop(chat.id, None)
        pts = max(1, len(g["word"]) // 2 - len(g["hints"]) + 1)
        award(chat.id, user.id, pts)
        await say(
            update,
            context,
            utils.report(
                mention(user.id, user.full_name), f"کلمه رو حدس زد: {esc(g['word'])}", f"+{pts} امتیاز"
            ),
        )
        return True
    s = _speed.get(chat.id)
    if s and now - s["t"] < 90 and re.fullmatch(r"-?\d+", nt.strip()) and int(nt) == s["ans"]:
        _speed.pop(chat.id, None)
        took = now - s["t"]
        pts = 3 if took < 5 else 2
        award(chat.id, user.id, pts)
        await say(
            update,
            context,
            utils.report(
                mention(user.id, user.full_name), f"اولین جواب درست! ({took:.1f} ثانیه)", f"+{pts} امتیاز"
            ),
        )
        return True
    return False


# ═════════════ جدول امتیاز ═════════════
def lb_text(chat_id, since, label):
    rows = db.top_points(chat_id, since, 10)
    medals = ["🥇", "🥈", "🥉"]
    lines = [
        f"{medals[i] if i < 3 else str(i + 1) + '.'} {mention(u, '')} — {s} امتیاز (Lv {level(s)})"
        for i, (u, s) in enumerate(rows)
    ]
    return f"🏆 <b>جدول امتیاز — {label}</b>\n" + (
        "\n".join(lines) or "هنوز کسی امتیازی نگرفته؛ <b>معما</b> یا <b>مسابقه</b> بزن!"
    )


async def c_lb(update, context, a):
    k = _N(" ".join(a.list))
    cid, now = update.effective_chat.id, time.time()
    if "هفتگی" in k:
        txt = lb_text(cid, now - 7 * 86400, "هفتگی")
    elif "ماهانه" in k:
        txt = lb_text(cid, now - 30 * 86400, "ماهانه")
    else:
        txt = lb_text(cid, 0, "کل")
    await _say(update, context, txt)


async def c_mypoints(update, context, a):
    u, cid = update.effective_user, update.effective_chat.id
    pts = db.user_points(cid, u.id)
    await _say(
        update,
        context,
        utils.report(
            mention(u.id, u.full_name),
            f"امتیاز: {pts}",
            f"سطح: {level(pts)}",
            f"هفتگی: {sum(s for x, s in db.top_points(cid, time.time() - 7 * 86400, 1000) if x == u.id)}",
        ),
    )


GATES = {
    "weather": "f_t_weather",
    "holidays": "f_t_holiday",
    "joke": "f_t_jokes",
    "joke_en": "f_t_jokes",
    "fact": "f_t_jokes",
    "fact_en": "f_t_jokes",
    "fal": "f_t_jokes",
    "hafez": "f_t_jokes",
    "wiki": "f_t_wiki",
    "apod": "f_t_space",
    "cat": "f_t_pets",
    "dog": "f_t_pets",
    "movie": "f_t_movie",
    "anime": "f_t_anime",
    "riddle": "f_g_riddle",
    "wordguess": "f_g_word",
    "speed": "f_g_speed",
    "trivia": "f_g_trivia",
    "flagquiz": "f_g_country",
    "capquiz": "f_g_country",
    "rps": "f_g_rps",
}


def _gated(fn, key):
    async def w(update, context, a):
        if db.get_cfg(update.effective_chat.id)[key]:
            return await fn(update, context, a)

    return w


TABLE = [
    ("weather", ["هوا", "آب و هوا", "آب وهوا", "وضع هوا"], None, c_weather),
    ("holidays", ["تعطیلات"], None, c_holidays),
    ("joke_en", ["جوک انگلیسی"], None, c_joke_en),
    ("joke", ["جوک"], None, c_joke),
    ("fact", ["دانستنی"], None, c_fact),
    ("fact_en", ["فکت"], None, c_fact_en),
    ("fal", ["فال"], None, c_fal),
    ("hafez", ["فال حافظ"], None, c_hafez),
    ("wiki", ["ویکی", "ویکی پدیا"], None, c_wiki),
    ("apod", ["عکس فضا", "نجوم", "عکس نجومی"], None, c_apod),
    ("cat", ["گربه"], None, c_cat),
    ("dog", ["سگ"], None, c_dog),
    ("movie", ["فیلم"], None, c_movie),
    ("anime", ["انیمه"], None, c_anime),
    ("country", ["کشور"], None, c_country),
    ("riddle", ["معما"], None, c_riddle),
    ("wordguess", ["حدس کلمه"], None, c_wordguess),
    ("speed", ["مسابقه سرعت"], None, c_speed),
    ("trivia", ["مسابقه", "سوال عمومی"], None, c_trivia),
    ("flagquiz", ["حدس کشور", "حدس پرچم"], None, c_flagquiz),
    ("capquiz", ["حدس پایتخت"], None, c_capquiz),
    ("rps", ["سنگ کاغذ قیچی"], None, c_rps),
    ("leaderboard", ["جدول امتیاز", "جدول امتیازات", "رتبه بندی"], None, c_lb),
    ("mypoints", ["امتیاز من", "امتیاز"], None, c_mypoints),
]


def setup():
    for name, aliases, right, fn in TABLE:
        if name in GATES:
            fn = _gated(fn, GATES[name])
        cmd(name, aliases, right)(fn)
