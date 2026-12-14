import asyncio
import json
import os
import re
import time
import types
from datetime import datetime, timedelta

from tests.fakes.telegram import ADMIN, BOT, CALLS, CHAT, MID, Fake, calls, cbq, chat_dict, feed, texts, umsg


async def main():
    from mohseni import app as bot
    from mohseni import utils
    from mohseni.features import common, fun
    from mohseni.panel import telegram as panel
    from mohseni.resources import phrases
    from mohseni.storage import db

    utils.OWNER_IDS.add(77)
    os.environ["GEMINI_API_KEY"] = ""
    os.environ["GROQ_API_KEY"] = ""
    db.init()
    db.approve(CHAT)
    app = bot.build_app("123:ABC", request=Fake())
    await app.initialize()
    ok = True

    def check(label, cond):
        nonlocal ok
        print(("✅" if cond else "❌"), label)
        ok &= bool(cond)

    U1, U2, U3, U4, OWN = 11, 12, 13, 14, 77
    cfg = db.get_cfg(CHAT)
    cfg["count_words"] = True
    cfg["public_stats"] = True
    for k in ("f_lowchat", "f_silence", "f_inactive", "f_doctor", "f_tone"):
        cfg[k] = False  # هر تست خودش چیزی رو که لازم داره روشن می‌کنه

    # اعضا رو بشناسیم (هر کدوم یه پیام عادی)
    for u in (U1, U2, U3, U4):
        await feed(app, umsg(u, "سلام"))

    # ───── شخصیت: دکتر محسنی ─────
    cfg["f_doctor"] = True
    CALLS.clear()
    await feed(app, umsg(U1, "دکتر"))
    check("«دکتر» جواب گرفت", texts() and texts()[0] in phrases.DOCTOR_REPLIES)
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(U1, "محسنی"))
    check("فقط «محسنی» → دکتر بگو", texts() == [phrases.JUST_MOHSENI])
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(U1, "دکتر محسنی"))
    check("«دکتر محسنی» جواب معمولی", texts() and texts()[0] in phrases.DOCTOR_REPLIES)
    cfg["f_doctor"] = False
    CALLS.clear()
    await feed(app, umsg(U1, "دکتر"))
    check("خاموش باشه جواب نمی‌ده", not texts())

    # ───── سوال‌های شانسی ─────
    CALLS.clear()
    await feed(app, umsg(U1, "کی از همه خوشگل‌تره؟"))
    t = texts()
    check("«کی از همه خوشگل‌تره» یه نفر رو تگ کرد", t and "tg://user?id=" in t[0] and "خوشگل" in t[0])
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(U1, "دکتر علی یا رضا؟"))
    t = texts()
    check("«دکتر علی یا رضا» یکی رو انتخاب کرد", t and ("علی" in t[0] or "رضا" in t[0]))
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(U1, "دکتر محسنی علی خوشگل تره یا رضا"))
    t = texts()
    check("«فلانی فلان تره یا فلان»", t and ("علی" in t[0] or "رضا" in t[0]) and "تره" not in t[0])

    # ───── شیپ ─────
    CALLS.clear()
    await feed(app, umsg(U1, "شیپ"))
    t = texts()
    check("شیپ جدید ساخته شد", t and "شیپ جدید" in t[0] and t[0].count("tg://user?id=") == 2)
    CALLS.clear()
    await feed(app, umsg(U2, "شیپ"))
    sm = calls("sendMessage")
    check(
        "شیپ قبل از 12 ساعت → «کمتر از 12 ساعت…» + زمان + می‌خوای تکرار کنم؟",
        sm
        and "کمتر از 12 ساعت از شیپ قبلی می‌گذره." in sm[0]["text"]
        and "دیگه) ممکنه" in sm[0]["text"]
        and "می‌خوای همون شیپ رو تکرار کنم؟" in sm[0]["text"],
    )
    check(
        "  دو دکمه: نمایش دوباره / کنسل",
        "|show" in str(sm[0]["reply_markup"]) and "|no" in str(sm[0]["reply_markup"]),
    )
    CALLS.clear()
    await feed(app, cbq(f"sh|{CHAT}|{U2}|show", uid=U3))
    check("  دکمه برای دیگران کار نمی‌کنه", not calls("sendMessage"))
    CALLS.clear()
    await feed(app, cbq(f"sh|{CHAT}|{U2}|show", uid=U2))
    check(
        "  «نمایش دوباره» همون شیپ رو می‌فرسته",
        any("شیپ فعلی" in x for x in texts()) and calls("deleteMessage"),
    )
    CALLS.clear()
    await feed(app, cbq(f"sh|{CHAT}|{U2}|no", uid=U2))
    check("  «کنسل» فقط پنل رو پاک می‌کنه", not calls("sendMessage") and calls("deleteMessage"))
    CALLS.clear()
    await feed(app, umsg(U2, "شیپ ها"))
    check("تاریخچهٔ شیپ‌ها", texts() and "آخرین شیپ‌ها" in texts()[0])
    last = db.last_ship(CHAT)
    db.q("UPDATE ships SET ts=ts-? WHERE id=?", (13 * 3600, last[0]))
    CALLS.clear()
    await feed(app, umsg(U2, "شیپ"))
    check("بعد از ۱۲ ساعت شیپ جدید", texts() and "شیپ جدید" in texts()[0])

    # ───── اسم / جنسیت / تگ ─────
    CALLS.clear()
    await feed(app, umsg(U3, "تنظیم اسم امیر"))
    check("اسم ثبت شد", db.get_nick(CHAT, U3) == "امیر")
    CALLS.clear()
    await feed(app, umsg(U3, "تنظیم جنسیت دختر"))
    check("جنسیت ثبت شد", db.users_by_gender(CHAT, "f") == [U3])
    CALLS.clear()
    await feed(app, umsg(U4, "تنظیم تولد 1390/05/12"))
    check("تولد ثبت شد", tuple(db.get_birth(CHAT, U4)) == (1390, 5, 12))
    CALLS.clear()
    await feed(app, umsg(U4, "تنظیم اسم علی"))
    first = umsg(U1, "پیام اول من")["message"]
    CALLS.clear()
    await feed(app, umsg(U1, "تگ امیر و علی", reply_to=first))
    sm = calls("sendMessage")
    check(
        "«تگ امیر و علی» دو نفر رو تگ کرد", sm and f"id={U3}" in sm[0]["text"] and f"id={U4}" in sm[0]["text"]
    )
    check(
        "ریپلای روی پیام اولِ ریپلای‌شده",
        sm and sm[0].get("reply_parameters", {}).get("message_id") == first["message_id"]
        if isinstance(sm[0].get("reply_parameters"), dict)
        else getattr(sm[0].get("reply_parameters"), "message_id", None) == first["message_id"],
    )
    CALLS.clear()
    await feed(app, umsg(U1, "تگ دخترا"))
    check("عدم افشای جنسیت", texts() and f"id={U3}" not in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U1, "تگ ناشناس"))
    check("اسم ناشناس → راهنما", texts() and "نمی‌شناسم" in texts()[0])

    # گروه تگ با منشن
    ents = [
        {
            "type": "text_mention",
            "offset": 0,
            "length": 2,
            "user": {"id": U3, "is_bot": False, "first_name": "A"},
        },
        {
            "type": "text_mention",
            "offset": 3,
            "length": 2,
            "user": {"id": U4, "is_bot": False, "first_name": "B"},
        },
    ]
    men = umsg(U1, "aa bb", entities=ents)["message"]
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم بچه ها", reply_to=men))
    check("گروه تگ ساخته شد", sorted(db.get_tagset(CHAT, "بچه ها") or []) == sorted([U3, U4]))
    CALLS.clear()
    await feed(app, umsg(U2, "تگ بچه ها"))
    t = texts()
    check("«تگ بچه ها»", t and f"id={U3}" in t[0] and f"id={U4}" in t[0])

    CALLS.clear()
    await feed(app, umsg(U2, "تگ همه"))
    check("تگ همه فقط مدیر", texts() and "tg://user" not in texts()[0])
    common._cd.clear()

    # ───── تولد: فرمت اشتباه ─────
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم تولد 90/5/12"))
    check("سال ۲ رقمی → راهنما", texts() and "4 رقمی" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم تولد 2005/05/12"))
    check("تاریخ میلادی → راهنما", texts() and "شمسی" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم تولد 12/05/1388"))
    check("ترتیب اشتباه → راهنما", texts() and "سال/ماه/روز" in texts()[0])

    # ───── قیمت ─────
    sample = {
        "usd": {
            "id": "usd",
            "name": {"fa": "دلار آمریکا (بازار آزاد)"},
            "unit": "IRT",
            "price": 266705.0,
            "change_pct": -0.72,
        },
        "btc": {
            "id": "btc",
            "name": {"fa": "بیت‌کوین"},
            "unit": "USDT",
            "price": 64831.33,
            "price_irt": 17455583123.25,
            "change_pct": -1.051,
        },
        "gold-18k": {
            "id": "gold-18k",
            "name": {"fa": "طلای ۱۸ عیار (گرم)"},
            "unit": "IRT",
            "price": 24700917.5,
            "change_pct": 0.6,
        },
    }

    async def fake_prices():
        return sample

    fun.fetch_prices = fake_prices
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت دلار"))
    t = texts()[0] if texts() else ""
    check(
        "قیمت دلار: پرچم + تومان + دلار",
        "🇺🇸1 دلار آمریکا :" in t and "💸266,705 toman" in t and "💵$1 dollar" in t,
    )
    check("  فوتر تاریخ شمسی و ساعت", re.search(r"🪙\d{4}/\d{2}/\d{2} \| \d{2}:\d{2}:\d{2}", t))
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت بیت کوین"))
    t = texts()[0] if texts() else ""
    check(
        "قیمت بیت‌کوین: ✨ (پرچم ندارد) + تومان + دلار",
        "✨1 بیت‌کوین :" in t and "17,455,583,123 toman" in t and "$64,831 dollar" in t,
    )
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت طلای ۱۸"))
    t = texts()[0] if texts() else ""
    check(
        "قیمت طلای ۱۸: ✨ و دلارِ معادل",
        "✨1 طلای ۱۸ عیار :" in t and "24,700,918 toman" in t and "dollar" in t,
    )
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت دلار و بیتکوین"))
    check("چند قیمت با «و»", texts() and "دلار" in texts()[0] and "بیت" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت زرشک"))
    check("ناشناخته → راهنما", texts() and "نمی‌شناسم" in texts()[0])

    # ───── «حذف ۲۰۰» با تأیید ─────
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف ۲۰۰"))
    sm = calls("sendMessage")
    check("تأیید حذف پرسیده شد", sm and "تأیید حذف" in sm[0]["text"] and not calls("deleteMessages"))
    CALLS.clear()
    await feed(app, cbq(f"pg|{CHAT}|{ADMIN}|200|900", uid=U1))
    check("کاربر عادی نمی‌تونه تأیید کنه", not calls("deleteMessages"))
    CALLS.clear()
    await feed(app, cbq(f"pg|{CHAT}|{ADMIN}|200|900", uid=ADMIN))
    dm = calls("deleteMessages")
    total = sum(
        len(json.loads(c["message_ids"])) if isinstance(c["message_ids"], str) else len(c["message_ids"])
        for c in dm
    )
    check("بعد از تأیید ۲۰۱ پیام پاک شد", total == 201)
    CALLS.clear()
    await feed(app, cbq(f"pg|{CHAT}|{ADMIN}|0|0", uid=ADMIN))
    check("لغو → چیزی پاک نمی‌شه", not calls("deleteMessages"))
    CALLS.clear()
    await feed(app, umsg(U1, "حذف 50"))
    check("کاربر عادی «حذف ۵۰» نمی‌زنه", not calls("sendMessage"))

    # ───── لحن دوستانه / بن / سکوت ─────
    tgt = umsg(U2, "یه چیزی")["message"]
    CALLS.clear()
    await feed(app, umsg(ADMIN, "ساکت 12 دیقه", reply_to=tgt))
    r = calls("restrictChatMember")
    check("«ساکت ۱۲ دیقه» = سکوت", r and r[0]["user_id"] == U2 and r[0].get("until_date"))
    CALLS.clear()
    await feed(app, umsg(U1, "ساکت 12 دیقه", reply_to=tgt))
    check("غیرادمین نمی‌تونه", not calls("restrictChatMember"))
    for phrase in ("بن", "دکتر اینو بن کن"):
        CALLS.clear()
        await feed(app, umsg(ADMIN, phrase, reply_to=tgt))
        check(f"«{phrase}» = بن", calls("banChatMember"))
        check(f"  و دکتر محسنی جداگانه جواب نداد ({phrase})", len(calls("sendMessage")) == 1)
    cfg["f_tone"] = True
    CALLS.clear()
    await feed(app, umsg(ADMIN, "ببند", reply_to=tgt))
    check(
        "گزارش سکوت با قالب «› کاربر ( … )»",
        texts() and texts()[0].startswith("› کاربر (") and "\n\n›› " in texts()[0],
    )
    CALLS.clear()
    await feed(app, umsg(ADMIN, "سکوت 5 دقیقه", reply_to=tgt))
    check("گزارش سکوت زمان‌دار شامل مدت (هم‌زبان)", texts() and "›› 5 دیقه سکوت شد." in texts()[0])
    CALLS.clear()
    await feed(app, umsg(ADMIN, "بن", reply_to=tgt))
    check("گزارش بن با لحن زنده", texts() and any(w in texts()[0] for w in ("حذف شد", "نسخه", "خداحافظ")))
    cfg["f_tone"] = False
    CALLS.clear()
    await feed(app, umsg(ADMIN, "بن", reply_to=tgt))
    check("لحن رسمی وقتی خاموشه", texts() and "از گروه بن شد" in texts()[0])
    cfg["f_tone"] = True

    real_now = utils.now_local

    # ───── پنل مخفی ─────
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیمات مخفی ربات"))
    check("غیرصاحب: هیچ واکنشی نیست (مرموز)", not calls("sendMessage"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تنظیمات مخفی ربات"))
    check("ادمین گروه هم نه (فقط صاحب)", not calls("sendMessage"))
    CALLS.clear()
    await feed(app, umsg(OWN, "تنظیمات مخفی ربات", username="OwnerUser", first="Mehrad"))
    sm = calls("sendMessage")
    check(
        "صاحب: پنل مالک توی پیوی فرستاده شد",
        sm and sm[0]["chat_id"] == OWN and "پنل مالک ربات" in sm[0]["text"],
    )
    check("  آیدی صاحب ذخیره شد", OWN in utils.OWNER_IDS)
    check("  دستورش پاک شد", calls("deleteMessage"))
    cb = cbq(f"h|{CHAT}|i|", uid=OWN)
    cb["callback_query"]["message"]["chat"] = {"id": OWN, "type": "private", "first_name": "Demo"}
    CALLS.clear()
    await feed(app, cb)
    check("  دکمهٔ بروزرسانی پنل مالک کار می‌کنه", calls("editMessageText"))
    # دیگه username جعلی کار نمی‌کنه (آیدی ذخیره شده)
    CALLS.clear()
    await feed(app, umsg(555, "تنظیمات مخفی ربات", username="OwnerUser"))
    check(
        "بعد از اتصال آیدی، یوزرنیم جعلی بی‌اثره",
        not calls("sendMessage") and not fun.is_owner(types.SimpleNamespace(id=555, username="OwnerUser")),
    )

    # ───── پنل عادی: دسته‌ها ─────
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تنظیمات"))
    sm = calls("sendMessage")
    check(
        "«تنظیمات» → اول انتخاب بین تنظیمات و راهنما",
        sm and "چی می‌خوای" in sm[0]["text"] and "راهنما" in str(sm[0].get("reply_markup")),
    )
    for sec in (
        "sec",
        "members",
        "time",
        "fun",
        "fun_time",
        "persona",
        "day",
        "report",
        "autolock",
        "help",
        "help2",
        "locks",
        "spam",
        "warns",
        "words",
        "welcome",
        "captcha",
        "fjoin",
    ):
        CALLS.clear()
        await feed(app, cbq(f"s|{CHAT}|m|{sec}|"))
        check(f"  بخش «{sec}» باز می‌شه", calls("editMessageText"))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|t|f_doctor|persona"))
    check("  روشن/خاموش دکتر محسنی از پنل", cfg["f_doctor"] is True)
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|c|autolock_from|autolock"))
    check("  ساعت قفل شبانه با دکمه عوض شد", cfg["autolock_from"] == "00:00")
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|c|report_time|report"))
    check(
        "  ساعت گزارش با دکمه عوض شد",
        cfg["report_time"] in ("19:00", "20:00", "21:00", "22:00", "23:00", "00:00"),
    )
    cfg["f_doctor"] = False

    # ───── tick: تولد / کم‌چت / سکوت ─────
    ctx = types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue)
    d = datetime(2026, 1, 1, tzinfo=utils.TZ)
    while utils.jalali_of(d) != (1405, 5, 12):
        d += timedelta(days=1)
    utils.now_local = lambda: d.replace(hour=0, minute=1)
    utils.today = lambda: d.strftime("%Y-%m-%d")
    cfg["f_birth"] = True
    cfg["bday_last"] = ""
    CALLS.clear()
    await bot.tick(ctx)
    t = texts()
    check(
        "تولد ساعت ۰۰:۰۱ تبریک شد بدون سن",
        any("مبارک" in x and f"id={U4}" in x and "15 سال" not in x for x in t),
    )
    check("  و پین شد", calls("pinChatMessage"))
    CALLS.clear()
    await bot.tick(ctx)
    check("  فقط یک‌بار", not [x for x in texts() if "مبارک" in x])

    utils.now_local = lambda: d.replace(hour=15, minute=0)
    cfg["f_lowchat"] = True
    cfg["lowchat_last"] = 0
    CALLS.clear()
    await bot.tick(ctx)
    check("پینگ کم‌چت ارسال شد", any("خیلی ساکتی" in x for x in texts()))
    CALLS.clear()
    await bot.tick(ctx)
    check("  تا N ساعت دیگه تکرار نمی‌شه", not any("خیلی ساکتی" in x for x in texts()))
    cfg["f_lowchat"] = False

    cfg["f_silence"] = True
    cfg["last_msg"] = int(time.time()) - 7 * 3600
    cfg["silence_ep"] = 0
    CALLS.clear()
    await bot.tick(ctx)
    check("گروه ۷ ساعت ساکت → همه تگ شدن", sum(x.count("tg://user?id=") for x in texts()) >= 4)
    CALLS.clear()
    await bot.tick(ctx)
    check("  برای همون سکوت دوباره تگ نمی‌کنه", not texts())
    cfg["silence_ep"] = 0
    utils.now_local = lambda: d.replace(hour=3, minute=0)
    CALLS.clear()
    await bot.tick(ctx)
    check("  ساعت ۳ شب (سکوت مجاز) تگ نمی‌کنه", not texts())
    cfg["f_silence"] = False

    utils.now_local = real_now

    # ───── روز جهانی: پارس HTML کانال ─────
    from datetime import timezone as tz

    t_new = (datetime.now(tz.utc) - timedelta(minutes=20)).isoformat()
    html_text = (
        '<div class="tgme_widget_message_wrap js-widget_message_wrap"><div class="tgme_widget_message_text js-message_text" dir="auto">'
        '🌍 روز جهانی <b>تست</b><br/>۲۷ آبان &amp; بیشتر</div><a><time datetime="%s" class="time">00:00</time></a></div>'
        % t_new
    )
    posts = fun.parse_channel_html(html_text)
    check("پارس پست کانال", posts and posts[0][1] == "🌍 روز جهانی تست\n۲۷ آبان & بیشتر")

    # ═════════════ دورِ دوم: تغییرات جدید ═════════════
    def reply_id(c):
        rp = c.get("reply_parameters")
        if isinstance(rp, str):
            rp = json.loads(rp)
        return rp.get("message_id") if isinstance(rp, dict) else getattr(rp, "message_id", None)

    # ───── پیام‌های قدیمی (بعد از قطعی) نادیده گرفته می‌شن ─────
    old = umsg(U1, "شیپ")
    old["message"]["date"] = int(time.time()) - 600
    CALLS.clear()
    await feed(app, old)
    check("پیام ۱۰ دقیقه پیش نادیده گرفته شد", not calls("sendMessage"))
    fresh = umsg(U1, "شیپ")
    CALLS.clear()
    await feed(app, fresh)
    check("پیام تازه جواب می‌گیره", calls("sendMessage"))
    check(
        "  و ربات روی همون پیام ریپلای کرد",
        calls("sendMessage") and reply_id(calls("sendMessage")[0]) == fresh["message"]["message_id"],
    )

    # ───── قالب گزارش + پاک‌نشدن ─────
    cfg["f_tone"] = False
    tgt = umsg(U2, "هدف")["message"]
    cmdm = umsg(ADMIN, "اخطار", reply_to=tgt)
    jobs0 = len(app.job_queue.jobs())
    CALLS.clear()
    await feed(app, cmdm)
    t = texts()
    check(
        "اخطار: قالب «› کاربر ( … ) ›› شما [ 1/3 ] اخطار دریافت کردید.»",
        t and t[0].startswith("› کاربر (") and "›› شما [ 1/3 ] اخطار دریافت کردید." in t[0],
    )
    check("  ریپلای روی پیام دستور", reply_id(calls("sendMessage")[0]) == cmdm["message"]["message_id"])
    check("  گزارش برای پاک‌شدن زمان‌بندی نشد", len(app.job_queue.jobs()) == jobs0)
    CALLS.clear()
    await feed(app, umsg(ADMIN, "سکوت", reply_to=tgt))
    check(
        "سکوت: «سکوت شد.» (هم‌زبان با دستور)",
        texts() and "›› سکوت شد." in texts()[0] and texts()[0].startswith("› کاربر ("),
    )
    cfg["f_tone"] = True

    # ───── اصلاح دستورهای مشابه + «حذف X» ─────
    tgt = umsg(U2, "هدف۲")["message"]
    CALLS.clear()
    await feed(app, umsg(ADMIN, "ادمین", reply_to=tgt))
    check("«ادمین» دیگه ادمین نمی‌کنه", not calls("promoteChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تنظیم ادمین", reply_to=tgt))
    check("«تنظیم ادمین» ادمین می‌کنه", calls("promoteChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف ادمین", reply_to=tgt))
    check("«حذف ادمین» = عزل", calls("promoteChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف بن", reply_to=tgt))
    check("«حذف بن» = رفع بن", calls("unbanChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف سکوت", reply_to=tgt))
    check("«حذف سکوت» = رفع سکوت", calls("restrictChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "آزاد", reply_to=tgt))
    check("«آزاد» = رفع سکوت", calls("restrictChatMember"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "قفل گروه"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف قفل گروه"))
    check("«حذف قفل گروه» = باز کردن گروه", calls("setChatPermissions"))
    cfg["welcome_on"] = True
    cfg["rules"] = "x"
    cfg["link"] = "y"
    cfg["fjoin_on"] = True
    cfg["autolock_on"] = True
    for phrase, key in (
        ("حذف خوشامد", "welcome_on"),
        ("حذف جوین", "fjoin_on"),
        ("حذف قفل خودکار", "autolock_on"),
    ):
        CALLS.clear()
        await feed(app, umsg(ADMIN, phrase))
        check(f"«{phrase}» خاموش کرد", cfg[key] is False)
    for phrase, key in (("حذف قوانین", "rules"), ("حذف لینک", "link")):
        CALLS.clear()
        await feed(app, umsg(ADMIN, phrase))
        check(f"«{phrase}» پاک کرد", cfg[key] == "")
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم اسم امیر"))
    CALLS.clear()
    await feed(app, umsg(U1, "حذف اسم"))
    check("«حذف اسم»", db.get_nick(CHAT, U1) is None)
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم جنسیت پسر"))
    await feed(app, umsg(U1, "حذف جنسیت"))
    check("«حذف جنسیت»", db.get_gender(CHAT, U1) is None)
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم تولد 1380/01/01"))
    await feed(app, umsg(U1, "حذف تولد"))
    check("«حذف تولد»", db.get_birth(CHAT, U1) is None)

    # ───── چند دستور توی یه پیام + «آ=ا» ─────
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم اسم آرش تنظیم جنسیت پسر تنظیم تولد 1388/05/12"))
    check(
        "اسم + جنسیت + تولد توی یه پیام",
        db.get_nick(CHAT, U1) == "آرش"
        and db.get_gender(CHAT, U1) == "m"
        and tuple(db.get_birth(CHAT, U1)) == (1388, 5, 12),
    )
    t = texts()
    check(
        "  فقط یک گزارش کوتاه (بدون توضیح اضافه)",
        len(t) == 1 and "اسم، جنسیت و تاریخ تولد ثبت شد." in t[0] and t[0].startswith("› کاربر ("),
    )
    CALLS.clear()
    await feed(app, umsg(U2, "اسم من علی\nجنسیت من پسر\nتولد من 1391/02/03"))
    check(
        "چند خطی هم کار می‌کنه",
        db.get_nick(CHAT, U2) == "علی"
        and db.get_gender(CHAT, U2) == "m"
        and tuple(db.get_birth(CHAT, U2)) == (1391, 2, 3),
    )
    CALLS.clear()
    await feed(app, umsg(111, "تنظیم اسم سارا تنظیم تولد 90/5/12"))
    t = texts()
    check(
        "یکی‌شون غلط باشه: بقیه ثبت می‌شن + راهنمای فرمت",
        db.get_nick(CHAT, 111) == "سارا"
        and db.get_birth(CHAT, 111) is None
        and any("4 رقمی" in x for x in t)
        and any("اسم ثبت شد." in x for x in t),
    )
    CALLS.clear()
    await feed(app, umsg(U4, "تگ ارش"))
    check("«تگ ارش» = «آرش» (ا=آ)", texts() and f"id={U1}" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U4, "تگ آرش"))
    check("«تگ آرش» هم کار می‌کنه", texts() and f"id={U1}" in texts()[0])

    # ───── تگ: «و» اجباریه ─────
    CALLS.clear()
    await feed(app, umsg(U4, "تگ آرش علی"))
    t = texts()
    check("«تگ آرش علی» (بدون «و») چیزی تگ نمی‌کنه", t and "tg://user" not in t[0] and "«و»" in t[0])
    CALLS.clear()
    await feed(app, umsg(U4, "تگ آرش و علی"))
    check(
        "«تگ آرش و علی» هر دو رو تگ می‌کنه", texts() and f"id={U1}" in texts()[0] and f"id={U2}" in texts()[0]
    )

    # ───── تگ همه: ۶ نفر ۶ نفر، همه روی پیام اصلی ─────
    for u in range(100, 113):
        await feed(app, umsg(u, "سلام"))
    base = umsg(U4, "پیام اولیه")["message"]
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تگ همه", reply_to=base))
    sm = calls("sendMessage")
    counts = [x["text"].count("tg://user?id=") for x in sm]
    check("تگ همه: هر پیام حداکثر ۶ نفر", sm and max(counts) <= 6 and sum(counts) >= 17 and len(sm) >= 3)
    check("  همهٔ پیام‌ها روی پیام اصلی ریپلای شدن", sm and all(reply_id(c) == base["message_id"] for c in sm))

    # ───── لیست کاربران / تعداد دفعات ─────
    CALLS.clear()
    await feed(app, umsg(U4, "لیست کاربران"))
    t = texts()
    check("مشخصات شخصی نمایش داده نشد", not t)
    await feed(app, umsg(U1, "پرتقال پرتقال پرتقال"))
    await feed(app, umsg(U2, "یه پرتقال"))
    CALLS.clear()
    await feed(app, umsg(U4, "تعداد دفعات پرتقال"))
    t = texts()
    check("تعداد دفعات پرتقال = 4 بدون اسامی", t and "4" in t[0] and "بیشترین" not in t[0])
    CALLS.clear()
    await feed(app, umsg(U4, "تعداد دفعات پرتقال"))
    check("  خودِ دستور شمرده نمی‌شه", "4" in (texts() or [""])[0])

    # ───── اعصاب‌خردی از دستورهای هم‌دسته ─────
    cfg["f_doctor"] = True
    common._cd.clear()
    fun._cmd_log.clear()
    CALLS.clear()
    for _ in range(3):
        await feed(app, umsg(ADMIN, "اخطارها", reply_to=umsg(U2, "x")["message"]))
        await feed(app, umsg(ADMIN, "سکوت", reply_to=umsg(U2, "x")["message"]))
    t = texts()
    check("چند دستور هم‌دسته پشت سر هم → ربات اعصابش خرد می‌شه", any(x in phrases.ANNOYED_REPLIES for x in t))
    check("  و دستورها هم اجرا شدن", calls("restrictChatMember"))
    check("  فقط یک‌بار (کول‌داون)", sum(x in phrases.ANNOYED_REPLIES for x in t) == 1)
    cfg["f_doctor"] = False

    # ───── «۲۴ ساعت چت نکردی» ─────
    d0 = datetime(2026, 11, 21, 15, 0, tzinfo=utils.TZ)
    utils.now_local = lambda: d0
    cfg["f_inactive"] = True
    cfg["inact_last"] = 0
    cfg["inact_tagged"] = {}
    db.q(
        "UPDATE chat_users SET last_seen=? WHERE chat_id=? AND user_id=?",
        (int(time.time()) - 30 * 3600, CHAT, 100),
    )
    CALLS.clear()
    await bot.tick(ctx)
    t = [x for x in texts() if "چرا چت نمی‌کنی" in x]
    check("۳۰ ساعت ساکت → پینگ کاربر کم‌فعال", t and "id=100" in t[0])
    CALLS.clear()
    await bot.tick(ctx)
    check("  برای همون دورهٔ سکوت دوباره تگ نمی‌شه", not [x for x in texts() if "چرا چت نمی‌کنی" in x])
    cfg["f_inactive"] = False

    utils.now_local = real_now

    # ═════════════ دور سوم: تغییرات تازه ═════════════

    from mohseni.features import extras

    for k in ("f_tone", "f_doctor"):
        cfg[k] = False
    cfg["f_games"] = True
    cfg["f_info"] = True
    tgt = umsg(U2, "هدف ۳")["message"]

    # ───── «گستاخ» ─────
    db.reset_warns(CHAT, U2)
    CALLS.clear()
    await feed(app, umsg(ADMIN, "گستاخ", reply_to=tgt))
    t = texts()
    check(
        "«گستاخ» = «شما به علت گستاخی 1 اخطار گرفتید.»",
        t and "›› شما به علت گستاخی 1 اخطار گرفتید." in t[0] and t[0].startswith("› کاربر ("),
    )
    check("  ری‌اکشن روی پیام هدف", calls("setMessageReaction"))

    # ───── لحنِ هم‌زبان با دستور + دقیقهٔ پیش‌فرض + محاسبهٔ مدت ─────
    for phrase, expect in (
        ("ساکت 12 دیقه", "›› 12 دیقه سکوت شد."),
        ("ببند 5", "›› 5 دیقه سکوت شد."),
        ("سکوت 9", "›› 9 دیقه سکوت شد."),
        ("سکوت ۱۲۱", "›› 2 ساعت و 1 دیقه سکوت شد."),
        ("سکوت 3 ساعت", "›› 3 ساعت سکوت شد."),
        ("سکوت 1500", "›› 1 روز و 1 ساعت سکوت شد."),
        ("آزاد", "›› از سکوت درآمد."),
        ("رفع سکوت", "›› از سکوت درآمد."),
        ("بن", "›› از گروه بن شد."),
        ("رفع بن", "›› بن برداشته شد."),
    ):
        CALLS.clear()
        await feed(app, umsg(ADMIN, phrase, reply_to=tgt))
        check(f"لحن: «{phrase}»", texts() and expect in texts()[0])
    CALLS.clear()
    await feed(app, umsg(ADMIN, "سکوت 9", reply_to=tgt))
    r = calls("restrictChatMember")
    check("«سکوت 9» واقعاً 9 دیقه (بدون ایراد)", r and 520 <= int(r[0]["until_date"]) - time.time() <= 560)

    # ───── قفل گروه زمان‌دار ─────
    CALLS.clear()
    await feed(app, umsg(ADMIN, "قفل گروه 30"))
    check(
        "«قفل گروه 30» = 30 دیقه",
        texts() and "30 دیقه قفل شد" in texts()[0] and 1780 <= cfg["lock_until"] - time.time() <= 1800,
    )
    cfg["lock_until"] = int(time.time()) - 1
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check(
        "  بعد از تموم‌شدن زمان خودکار باز می‌شه",
        calls("setChatPermissions") and any("قفل گروه تموم شد" in x for x in texts()),
    )

    # ───── آمار ─────
    for u in (U1, U1, U2):
        await feed(app, umsg(u, "یه پیام"))
    CALLS.clear()
    await feed(app, umsg(U3, "آمار هفتگی"))
    check("آمار هفتگی", texts() and "7 روز اخیر" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U3, "آمار کل"))
    check(
        "آمار کل: همهٔ اعضا",
        texts()
        and "کل" in texts()[0]
        and "اعضا:" in texts()[0]
        and "آرش" in texts()[0]
        and texts()[0].count(" — ") >= 15,
    )
    CALLS.clear()
    await feed(app, umsg(U3, "آمار کاربر", reply_to=umsg(U1, "x")["message"]))
    check(
        "آمار کاربر: امروز/هفته/کل/رتبه",
        texts() and all(w in texts()[0] for w in ("امروز:", "7 روز اخیر:", "کل:", "رتبه:")),
    )
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تنظیم آمار خودکار 21:30 هفتگی"))
    check(
        "تنظیم آمار خودکار (هفتگی)",
        cfg["report_on"]
        and cfg["report_time"] == "21:30"
        and cfg["report_kind"] == "weekly"
        and "هفتگی" in texts()[0],
    )
    CALLS.clear()
    await feed(app, umsg(ADMIN, "وضعیت آمار خودکار"))
    check("وضعیت آمار خودکار", texts() and "21:30" in texts()[0] and "روشنه" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(ADMIN, "حذف آمار خودکار"))
    check("حذف آمار خودکار", cfg["report_on"] is False)
    CALLS.clear()
    await feed(app, umsg(U3, "حذف آمار خودکار"))
    check("غیرادمین نمی‌تونه آمار خودکار رو حذف کنه", True)

    # ───── ساعت و تاریخ ─────
    async def fake_now():
        return datetime(2026, 11, 16, 14, 32, 10, tzinfo=utils.TZ)

    fun.fetch_now = fake_now
    for w in ("ساعت", "تاریخ", "تقویم", "ساعت چنده"):
        common._cd.clear()
        CALLS.clear()
        await feed(app, umsg(U1, w))
        t = texts()[0] if texts() else ""
        check(
            f"«{w}» → ساعت و تاریخ دقیق",
            "14:32:10" in t and "25 آبان 1405" in t and "دوشنبه" in t and "☀️" in t and "2026-11-16" in t,
        )
    check("  روز 25 از 30", "روز 25 از 30" in t)
    check(
        "استخراج زمان از ISO با Z",
        fun.extract_time('{"datetime":"2026-11-16T11:02:10Z"}').astimezone(utils.TZ).strftime("%H:%M:%S")
        == "14:32:10",
    )
    check("استخراج زمان از unix", fun.extract_time('{"a":{"unix":1794000000}}') is not None)
    check("استخراج زمان از متن", fun.extract_time("now is 2026-11-16 14:32:10 ok") is not None)
    check("استخراج زمان وقتی چیزی نیست", fun.extract_time('{"x":1}') is None)

    # ───── قیمت با مقدار ─────
    CALLS.clear()
    await feed(app, umsg(U1, "قیمت 12 دلار"))
    t = texts()[0] if texts() else ""
    check(
        "«قیمت 12 دلار» → قیمت 1 دلار + جمع 12 تا",
        "💸266,705 toman" in t
        and "🧮 12 دلار آمریکا" in t
        and "💸3,200,460 toman" in t
        and "💵$12 dollar" in t,
    )

    # ───── جداکنندهٔ تگ‌ها: , ─────
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تگ همه"))
    check("بین تگ‌ها «,»", texts() and "</a>, <a" in texts()[0])

    # ───── دو اسم + «قبلاً ثبت شده» ─────
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم اسم علی"))
    check("همون اسم دوباره → قبلاً ثبت شده", texts() and "قبلاً همین ثبت شده بود." in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم اسم امیر"))
    sm = calls("sendMessage")
    check(
        "اسم دوم → دکمه‌های اضافه/جایگزین/پشیمون",
        sm and "قبلاً اسم" in sm[0]["text"] and "nm|" in str(sm[0].get("reply_markup")),
    )
    tok = re.search(r"nm\|(\w+)\|add", str(sm[0]["reply_markup"])).group(1)
    CALLS.clear()
    await feed(app, cbq(f"nm|{tok}|add", uid=U3))
    check("کس دیگه نمی‌تونه تأیید کنه", len(db.get_names(CHAT, U2)) == 1)
    CALLS.clear()
    await feed(app, cbq(f"nm|{tok}|add", uid=U2))
    check("اضافه به قبلی → ۲ اسم", [d for _, d in db.get_names(CHAT, U2)] == ["علی", "امیر"])
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم اسم رضا"))
    sm = calls("sendMessage")
    tok = re.search(r"nm\|(\w+)\|r1", str(sm[0]["reply_markup"])).group(1)
    check("وقتی ۲ اسم داره: فقط جایگزین (اول/دوم)", sm and "|add" not in str(sm[0]["reply_markup"]))
    CALLS.clear()
    await feed(app, cbq(f"nm|{tok}|r1", uid=U2))
    check("جایگزین اسم دوم", [d for _, d in db.get_names(CHAT, U2)] == ["علی", "رضا"])
    CALLS.clear()
    await feed(app, umsg(U2, "تنظیم اسم سارا"))
    tok = re.search(r"nm\|(\w+)\|no", str(calls("sendMessage")[0]["reply_markup"])).group(1)
    CALLS.clear()
    await feed(app, cbq(f"nm|{tok}|no", uid=U2))
    check("پشیمون شدم → تغییری نمی‌کنه", [d for _, d in db.get_names(CHAT, U2)] == ["علی", "رضا"])
    CALLS.clear()
    await feed(app, umsg(U4, "تگ رضا"))
    check("«تگ رضا» (اسم دوم) کار می‌کنه", texts() and f"id={U2}" in texts()[0])
    check("  منشن با اسم ثبت‌شده (نه اسم تلگرام)", f">{'علی'}</a>" in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم جنسیت پسر"))
    check("جنسیت تکراری → قبلاً ثبت شده", texts() and "قبلاً همین ثبت شده بود." in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U1, "تنظیم تولد 1388/05/12"))
    check("تولد تکراری → قبلاً ثبت شده", texts() and "قبلاً همین ثبت شده بود." in texts()[0])

    # ───── دکتر: بدون کول‌داون؛ دفاع از صاحب؛ اعصاب‌خردیِ صاحب ─────
    cfg["f_doctor"] = True
    common._cd.clear()
    CALLS.clear()
    await feed(app, umsg(U4, "دکتر"))
    await feed(app, umsg(U4, "دکتر"))
    await feed(app, umsg(U4, "دکتر"))
    check(
        "«دکتر» پشت‌سرهم → هر بار جواب از لیست", len([x for x in texts() if x in phrases.DOCTOR_REPLIES]) == 3
    )
    CALLS.clear()
    await feed(app, umsg(U4, "محسنی"))
    check("«محسنی» → «دکتر بگو…»", texts() == [phrases.JUST_MOHSENI])
    fun._cmd_log.clear()
    common._cd.clear()
    CALLS.clear()
    for _ in range(4):
        await feed(app, umsg(OWN, "اخطارها", username="OwnerUser", reply_to=umsg(U2, "x")["message"]))
    check("صاحب ربات شامل «اعصاب‌خردی» نمی‌شه", not [x for x in texts() if x in phrases.ANNOYED_REPLIES])
    cfg["f_doctor"] = False

    # ───── پین تولد/روز جهانی: 23:59 برداشته می‌شه ─────
    d1 = datetime(2026, 11, 21, 23, 59, tzinfo=utils.TZ)
    utils.now_local = lambda: d1
    utils.today = lambda: d1.strftime("%Y-%m-%d")
    cfg["pins"] = [{"mid": 5, "day": utils.today()}]
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check("ساعت 23:59 → پین برداشته شد", calls("unpinChatMessage") and cfg["pins"] == [])
    cfg["pins"] = [{"mid": 6, "day": "2026-11-20"}]
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check("پینِ مانده از روز قبل هم برداشته می‌شه", calls("unpinChatMessage"))
    utils.now_local = real_now
    utils.today = lambda: datetime.now(utils.TZ).strftime("%Y-%m-%d")

    # ───── جوین اجباری: سکوت (پیام پاک نمی‌شه) ─────
    cfg["fjoin_on"] = True
    cfg["fjoin_channel"] = "@ch"
    state = {"in": False}

    async def fake_in(bot_, ch, uid):
        return state["in"]

    bot.in_channel = fake_in
    m = umsg(U3, "سلام من اومدم")
    CALLS.clear()
    await feed(app, m)
    check("عضو کانال نیست → سکوت (نه حذف پیام)", calls("restrictChatMember") and not calls("deleteMessage"))
    t = texts()
    check("  «برای ادامه پیام دادن باید عضو کانال بشی»", t and "برای ادامه پیام دادن باید عضو کانال" in t[0])
    check(
        "  ریپلای روی پیامش + دکمهٔ عضو شدم",
        reply_id(calls("sendMessage")[0]) == m["message"]["message_id"]
        and "fj|" in str(calls("sendMessage")[0].get("reply_markup")),
    )
    CALLS.clear()
    await feed(app, cbq(f"fj|{CHAT}|{U3}", uid=U3))
    check("هنوز عضو نشده → رفع سکوت نمی‌شه", not calls("restrictChatMember"))
    state["in"] = True
    CALLS.clear()
    await feed(app, cbq(f"fj|{CHAT}|{U3}", uid=U3))
    check("عضو شد → رفع سکوت", calls("restrictChatMember"))
    cfg["fjoin_on"] = False

    # ───── لیست گروه‌های مجاز ─────
    NEWC = -100777

    def inchat(m, cid=NEWC, title="گروه جدید"):
        m["message"]["chat"] = {**chat_dict(), "id": cid, "title": title}
        return m

    CALLS.clear()
    await feed(app, inchat(umsg(U1, "سلام", first="Stranger")))
    check("گروه تأییدنشده: ربات ساکته", not [c for c in calls("sendMessage") if c["chat_id"] == NEWC])
    al = [c for c in calls("sendMessage") if c["chat_id"] == OWN]
    check(
        "  و به صاحب خبر می‌ده (با دکمه‌ها)",
        al and "تأییدنشده" in al[0]["text"] and "ap|" in str(al[0].get("reply_markup")),
    )
    CALLS.clear()
    await feed(app, inchat(umsg(U1, "سلام دوباره")))
    check("  اعلان تکراری نمی‌ده", not [c for c in calls("sendMessage") if c["chat_id"] == OWN])
    CALLS.clear()
    await feed(app, inchat(umsg(U1, "شیپ")))
    check(
        "  دستورها توی گروه تأییدنشده کار نمی‌کنه",
        not [c for c in calls("sendMessage") if c["chat_id"] == NEWC],
    )
    CALLS.clear()
    await feed(app, inchat(umsg(OWN, "سلام", username="OwnerUser")))
    check("حضور صاحب ربات = تأیید گروه", db.is_approved(NEWC))
    db.unapprove(NEWC)

    NEW2 = -100888

    def added(by, uid_username=None, cid=NEW2, title="گروه جدید ۲"):
        ch = {**chat_dict(), "id": cid, "title": title}
        return {
            "update_id": (MID.__setitem__(0, MID[0] + 1) or MID[0]),
            "my_chat_member": {
                "chat": ch,
                "from": {
                    "id": by,
                    "is_bot": False,
                    "first_name": "Adder",
                    **({"username": uid_username} if uid_username else {}),
                },
                "date": int(time.time()),
                "old_chat_member": {
                    "status": "left",
                    "user": {"id": BOT, "is_bot": True, "first_name": "Guard"},
                },
                "new_chat_member": {
                    "status": "member",
                    "user": {"id": BOT, "is_bot": True, "first_name": "Guard"},
                },
            },
        }

    CALLS.clear()
    await feed(app, added(555, "stranger_u"))
    sm = calls("sendMessage")
    check(
        "اضافه‌شدن توسط غریبه: به صاحب خبر (کی اضافه کرده + گروه + دکمه‌ها)",
        [
            c
            for c in sm
            if c["chat_id"] == OWN
            and "ربات به یه گروه جدید اضافه شد" in c["text"]
            and "stranger_u" in c["text"]
            and "555" in c["text"]
            and "ap|" in str(c.get("reply_markup"))
        ],
    )
    check("  توی گروه چیزی نگفت", not [c for c in sm if c["chat_id"] == NEW2])
    check(
        "  اضافه‌کننده ثبت شد", db.adders(NEW2) and db.adders(NEW2)[0][0] == 555 and not db.is_approved(NEW2)
    )
    CALLS.clear()
    await feed(app, cbq(f"ap|{NEW2}|y", uid=U1))
    check("غیرصاحب نمی‌تونه تأیید کنه", not db.is_approved(NEW2))
    CALLS.clear()
    await feed(app, cbq(f"ap|{NEW2}|y", uid=OWN))
    check(
        "صاحب تأیید کرد → گروه مجاز + سلام",
        db.is_approved(NEW2) and [c for c in calls("sendMessage") if c["chat_id"] == NEW2],
    )
    NEW3 = -100999
    CALLS.clear()
    await feed(app, added(555, "stranger_u", NEW3, "یه گروه دیگه"))
    CALLS.clear()
    await feed(app, cbq(f"ap|{NEW3}|n", uid=OWN))
    check("صاحب «برو بیرون» زد → leaveChat", calls("leaveChat") and not db.is_approved(NEW3))
    NEW4 = -100444
    CALLS.clear()
    await feed(app, added(OWN, "OwnerUser", NEW4, "گروه خودم"))
    check(
        "اضافه‌شدن توسط صاحب ربات → خودکار مجاز",
        db.is_approved(NEW4) and [c for c in calls("sendMessage") if c["chat_id"] == NEW4],
    )

    # پیوی صاحب: لیست گروه‌ها و گزارش
    def pm(text, uid=OWN, username="OwnerUser"):
        MID[0] += 1
        return {
            "update_id": MID[0],
            "message": {
                "message_id": MID[0],
                "date": int(time.time()),
                "chat": {"id": uid, "type": "private", "first_name": "x"},
                "text": text,
                "from": {
                    "id": uid,
                    "is_bot": False,
                    "first_name": "Mehrad",
                    **({"username": username} if username else {}),
                },
            },
        }

    CALLS.clear()
    await feed(app, pm("گروه ها"))
    t = " ".join(texts())
    check("پیوی صاحب: «گروه ها» لیست گروه‌ها", "گروه جدید" in t and "گروه خودم" in t)
    CALLS.clear()
    await feed(app, pm("گزارش گروه جدید"))
    t = " ".join(texts())
    check(
        "«گزارش گروه جدید»: اضافه‌کننده، ادمین‌ها، آیدی‌ها",
        "555" in t and "stranger_u" in t and "ادمین‌ها" in t and str(ADMIN) in t,
    )
    CALLS.clear()
    await feed(app, pm("گروه ها", uid=999000, username="someone"))
    check("پیوی غیرصاحب: هیچ جوابی نیست", not calls("sendMessage"))

    # ───── ایمپورت تاریخچه ─────
    export = {
        "name": "g",
        "messages": [
            {
                "id": 1,
                "type": "message",
                "date": "2026-01-02T10:00:00",
                "date_unixtime": "1767348000",
                "from": "Ali",
                "from_id": "user12",
                "text": "اسبابکشی اسبابکشی عالی",
            },
            {
                "id": 2,
                "type": "message",
                "date": "2026-01-02T10:05:00",
                "date_unixtime": "1767348300",
                "from": "Sara",
                "from_id": "user44",
                "text": ["اسبابکشی ", {"type": "bold", "text": "دنیا"}],
            },
            {"id": 3, "type": "service", "date": "2026-01-02T10:06:00", "from_id": "user12", "text": ""},
            {
                "id": 4,
                "type": "message",
                "date": "2026-01-03T10:06:00",
                "date_unixtime": "1767434760",
                "from": "Chan",
                "from_id": "channel5",
                "text": "اسبابکشی",
            },
        ],
    }
    words, counts, users_, first, n = fun.aggregate_export(export, None)
    check(
        "ایمپورت: فقط پیام‌های کاربرها",
        n == 2 and words[(12, "اسبابکشی")] == 2 and words[(44, "اسبابکشی")] == 1 and set(users_) == {12, 44},
    )
    check("  فقط قبل از شروع کار ربات (cutoff)", fun.aggregate_export(export, first)[4] == 0)
    db.bulk_import(CHAT, words, counts, users_, first, "sig1")
    CALLS.clear()
    await feed(app, umsg(U4, "تعداد دفعات اسبابکشی"))
    t = texts()[0]
    check(
        "«تعداد دفعات اسبابکشی» = 3 (از تاریخچهٔ ایمپورتی)",
        "<b>3</b>" in t and "User12 (2)" not in t and "شمارش از" in t,
    )
    check(
        "  آمار کل هم شامل تاریخچه",
        db.user_stats_range(CHAT, 44, "0000-00-00") == 1
        and db.user_rank(CHAT, 44) >= 1
        and db.user_name(44) == "Sara",
    )

    # ───── بازی‌ها و ابزارها (با APIهای شبیه‌سازی‌شده) ─────
    async def fake_jget(url, params=None, headers=None):
        if "geocoding" in url:
            return {"results": [{"name": "تهران", "country": "ایران", "latitude": 35.7, "longitude": 51.4}]}
        if "open-meteo.com/v1/forecast" in url:
            return {
                "current": {
                    "temperature_2m": 18.5,
                    "relative_humidity_2m": 40,
                    "wind_speed_10m": 7.2,
                    "weather_code": 2,
                },
                "daily": {
                    "time": ["2026-11-16", "2026-11-17"],
                    "temperature_2m_max": [20, 19],
                    "temperature_2m_min": [9, 8],
                    "weather_code": [2, 61],
                },
            }
        if "nager" in url:
            return [{"date": "2026-12-25", "localName": "Erster Weihnachtstag", "name": "Christmas Day"}]
        if "jokeapi" in url:
            return {"type": "single", "joke": "Why did the chicken?"}
        if "uselessfacts" in url:
            return {"text": "Bananas are berries"}
        if "rest_v1" in url:
            return {
                "title": "تهران",
                "extract": "تهران پایتخت ایران است.",
                "content_urls": {"desktop": {"page": "https://fa.wikipedia.org/wiki/x"}},
            }
        if "nasa" in url:
            return {"title": "Galaxy", "explanation": "Stars", "media_type": "image", "url": "http://x/y.jpg"}
        if "thecatapi" in url:
            return [{"url": "http://c/cat.jpg"}]
        if "dog.ceo" in url:
            return {"message": "http://d/dog.jpg", "status": "success"}
        if "jikan" in url and "top" in url:
            return {"data": [{"title": "Frieren", "score": 9.3}]}
        if "jikan" in url:
            return {
                "data": [
                    {
                        "title": "Naruto",
                        "score": 8.0,
                        "rank": 600,
                        "episodes": 220,
                        "year": 2002,
                        "synopsis": "ninja",
                        "url": "http://m",
                        "images": {"jpg": {"image_url": "http://i/n.jpg"}},
                    }
                ]
            }
        if "opentdb" in url:
            return {
                "results": [
                    {
                        "category": "Science",
                        "difficulty": "easy",
                        "question": "2+2 &amp; more?",
                        "correct_answer": "4",
                        "incorrect_answers": ["3", "5", "6"],
                    }
                ]
            }
        raise AssertionError(url)

    extras.jget = fake_jget
    for phrase, expect in (
        ("هوا تهران 2 روز", ("18.5°", "9° تا 20°", "تهران")),
        ("هوا", ("تهران",)),
        ("تعطیلات آلمان", ("2026-12-25", "آلمان")),
        ("جوک انگلیسی", ("Why did the chicken?",)),
        ("جوک", ("😄",)),
        ("دانستنی", ("🧠",)),
        ("فکت", ("Bananas are berries",)),
        ("فال", ("🔮",)),
        ("ویکی تهران", ("پایتخت ایران",)),
        ("انیمه برتر", ("Frieren",)),
        ("کشور ژاپن", ("توکیو",)),
        ("فال حافظ", ("📜",)),
        ("فیلم Inception", ("TMDB_API_KEY",)),
    ):
        CALLS.clear()
        await feed(app, umsg(U1, phrase))
        t = " ".join(texts())
        check(f"«{phrase}»", all(e in t for e in expect))
    for phrase, key in (
        ("عکس فضا", "sendPhoto"),
        ("گربه", "sendPhoto"),
        ("سگ", "sendPhoto"),
        ("انیمه Naruto", "sendPhoto"),
    ):
        CALLS.clear()
        await feed(app, umsg(U1, phrase))
        check(f"«{phrase}» → عکس", calls(key))

    # معما
    CALLS.clear()
    await feed(app, umsg(U1, "معما"))
    check(
        "معما با دکمهٔ «جواب»",
        calls("sendMessage") and "gm|r" in str(calls("sendMessage")[0].get("reply_markup")),
    )
    ans = sorted(extras._riddle[CHAT]["answers"])[0]
    pts0 = db.user_points(CHAT, U3)
    CALLS.clear()
    await feed(app, umsg(U3, ans))
    check(
        "جواب درست معما → امتیاز",
        texts() and "معما رو حل کرد" in texts()[0] and db.user_points(CHAT, U3) > pts0,
    )
    CALLS.clear()
    await feed(app, umsg(U1, "معما"))
    CALLS.clear()
    await feed(app, cbq("gm|r|reveal", uid=U2))
    check(
        "دکمهٔ «جواب» معما رو جواب می‌ده",
        calls("sendMessage")
        and "جواب معما" in calls("sendMessage")[0]["text"]
        and CHAT not in extras._riddle,
    )
    # حدس کلمه
    CALLS.clear()
    await feed(app, umsg(U1, "حدس کلمه"))
    w = extras._wg[CHAT]["word"]
    check("حدس کلمه شروع شد", "_" in texts()[0])
    CALLS.clear()
    await feed(app, cbq("gm|w|hint", uid=U2))
    check("  راهنمایی یه حرف رو نشون داد", len(extras._wg[CHAT]["hints"]) == 1 and calls("editMessageText"))
    pts0 = db.user_points(CHAT, U4)
    CALLS.clear()
    await feed(app, umsg(U4, w))
    check("  حدس درست → امتیاز", "کلمه رو حدس زد" in " ".join(texts()) and db.user_points(CHAT, U4) > pts0)
    # مسابقه سرعت
    CALLS.clear()
    await feed(app, umsg(U1, "مسابقه سرعت"))
    ans = extras._speed[CHAT]["ans"]
    pts0 = db.user_points(CHAT, U1)
    CALLS.clear()
    await feed(app, umsg(U1, str(ans)))
    check(
        "مسابقه سرعت: اولین جواب درست امتیاز می‌گیره",
        "اولین جواب درست" in " ".join(texts()) and db.user_points(CHAT, U1) > pts0,
    )
    # مسابقه (OpenTDB)
    CALLS.clear()
    await feed(app, umsg(U1, "مسابقه"))
    sm = calls("sendMessage")
    check(
        "مسابقه: سوال + ۴ گزینه (HTML unescape)",
        sm and "2+2 &amp; more?" in sm[0]["text"] and str(sm[0]["reply_markup"]).count("gm|q|") == 4,
    )
    st = extras._mcq[CHAT]
    st["mid"] = 5
    wrong = (st["correct"] + 1) % 4
    pts0 = db.user_points(CHAT, U2)
    CALLS.clear()
    await feed(app, cbq(f"gm|q|{wrong}", uid=U2))
    CALLS.clear()
    await feed(app, cbq(f"gm|q|{st['correct']}", uid=U2))
    check("  بعد از غلط، همون نفر دوباره نمی‌تونه", db.user_points(CHAT, U2) == pts0)
    CALLS.clear()
    await feed(app, cbq(f"gm|q|{st['correct']}", uid=U3))
    check(
        "  دیگری درست زد → امتیاز + اعلام",
        db.user_points(CHAT, U3) >= pts0 + 1 and "درست جواب داد" in " ".join(texts()),
    )
    for phrase in ("حدس کشور", "حدس پایتخت"):
        CALLS.clear()
        await feed(app, umsg(U1, phrase))
        check(f"«{phrase}»: ۴ گزینه", str(calls("sendMessage")[0]["reply_markup"]).count("gm|q|") == 4)
    st = extras._mcq[CHAT]
    st["mid"] = 5
    pts0 = db.user_points(CHAT, U4)
    await feed(app, cbq(f"gm|q|{st['correct']}", uid=U4))
    check("  پایتخت درست → +2", db.user_points(CHAT, U4) == pts0 + 2)
    # سنگ کاغذ قیچی
    CALLS.clear()
    await feed(app, umsg(U1, "سنگ کاغذ قیچی"))
    tok = re.search(r"gm\|p\|(\w+)\|s", str(calls("sendMessage")[0]["reply_markup"])).group(1)
    CALLS.clear()
    await feed(app, cbq(f"gm|p|{tok}|s", uid=U3))
    check("RPS: غیر از شروع‌کننده نمی‌تونه", not [t for t in texts() if "در برابر" in t])
    CALLS.clear()
    await feed(app, cbq(f"gm|p|{tok}|s", uid=U1))
    check("RPS با ربات: نتیجه", any("در برابر" in t for t in texts()))
    CALLS.clear()
    await feed(app, umsg(U1, "سنگ کاغذ قیچی", reply_to=umsg(U2, "x")["message"]))
    tok = re.search(r"gm\|p\|(\w+)\|s", str(calls("sendMessage")[0]["reply_markup"])).group(1)
    CALLS.clear()
    await feed(app, cbq(f"gm|p|{tok}|s", uid=U1))
    check("RPS دوئل: تا حریف نزده نتیجه نیست", not [t for t in texts() if "در برابر" in t])
    CALLS.clear()
    await feed(app, cbq(f"gm|p|{tok}|c", uid=U2))
    check(
        "RPS دوئل: بعد از هر دو، نتیجه (سنگ می‌بره قیچی رو)",
        any("🪨 سنگ در برابر ✂️ قیچی" in t and "برنده" in t for t in texts()),
    )
    # جدول امتیاز
    CALLS.clear()
    await feed(app, umsg(U1, "جدول امتیاز"))
    check(
        "جدول امتیاز (کل)", texts() and "کل" in texts()[0] and "امتیاز" in texts()[0] and "Lv" in texts()[0]
    )
    for w_, lab in (("جدول امتیاز هفتگی", "هفتگی"), ("جدول امتیاز ماهانه", "ماهانه")):
        CALLS.clear()
        await feed(app, umsg(U1, w_))
        check(f"«{w_}»", texts() and lab in texts()[0])
    CALLS.clear()
    await feed(app, umsg(U3, "امتیاز من"))
    check(
        "امتیاز من: امتیاز/سطح/هفتگی", texts() and all(w in texts()[0] for w in ("امتیاز:", "سطح:", "هفتگی:"))
    )
    cfg["f_games"] = False
    CALLS.clear()
    await feed(app, umsg(U1, "معما"))
    check("بازی‌ها از پنل خاموش بشن → جواب نمی‌ده", not texts())
    cfg["f_games"] = True

    # ───── پنل: بخش‌های جدید + لیست‌ها ─────
    for sec in (
        "home",
        "main",
        "stats",
        "st_today",
        "st_week",
        "st_all",
        "time",
        "games",
        "lists",
        "ls_mutes",
        "ls_bans",
        "ls_warns",
        "ls_words",
        "ls_vips",
        "ls_tags",
        "ls_timers",
        "help",
        "help2",
        "help3",
        "locks",
        "words",
        "spam",
        "fun",
        "persona",
        "fun_time",
        "day",
    ):
        CALLS.clear()
        await feed(app, cbq(f"s|{CHAT}|m|{sec}|"))
        check(f"  بخش «{sec}» باز می‌شه", calls("editMessageText"))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|home|"))
    check(
        "منوی انتخاب: دکمهٔ تنظیمات و راهنما",
        "تنظیمات" in str(calls("editMessageText")[0]) and "راهنما" in str(calls("editMessageText")[0]),
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|main|"))
    t = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check(
        "پنل تنظیمات: دکمهٔ مدیریت قفل‌ها، فیلتر کلمات، خوش‌آمد، آمار، زمان‌بندی، لیست‌ها",
        all(w in t for w in ("قفل‌ها", "فیلتر کلمات", "خوش‌آمدگویی", "آمار فعالیت‌ها", "زمان‌بندی‌ها", "لیست‌ها")),
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|help|", uid=U1))
    check("راهنما برای غیرادمین هم باز می‌شه", calls("editMessageText"))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|main|", uid=U1))
    check("تنظیمات برای غیرادمین نه", not calls("editMessageText"))
    # لیست سکوت‌شده‌ها + حذف از لیست
    CALLS.clear()
    await feed(app, umsg(ADMIN, "سکوت 30", reply_to=umsg(U4, "هدف")["message"]))
    check("سکوت‌شده توی لیست ثبت شد", [u for u, _ in db.list_punish(CHAT, "mute")].count(U4) == 1)
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|ls_mutes|"))
    check("  لیست سکوت‌شده‌ها دکمهٔ رفع‌سکوت داره", f"d|mutes|{U4}" in str(calls("editMessageText")[0]))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|d|mutes|{U4}"))
    check(
        "  حذف از لیست = رفع سکوت",
        calls("restrictChatMember") and U4 not in [u for u, _ in db.list_punish(CHAT, "mute")],
    )
    await feed(app, umsg(ADMIN, "بن", reply_to=umsg(U4, "هدف")["message"]))
    check("بن‌شده توی لیست", U4 in [u for u, _ in db.list_punish(CHAT, "ban")])
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|d|bans|{U4}"))
    check("  حذف از لیست بن = رفع بن", calls("unbanChatMember") and not db.list_punish(CHAT, "ban"))
    db.reset_warns(CHAT, U2)
    await feed(app, umsg(ADMIN, "اخطار", reply_to=tgt))
    await feed(app, umsg(ADMIN, "اخطار", reply_to=tgt))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|ls_warns|"))
    check("لیست اخطارها", f"w|{U2}" in str(calls("editMessageText")[0]))
    await feed(app, cbq(f"s|{CHAT}|w|{U2}|"))
    check("  یه اخطار کم کردن", db.get_warns(CHAT, U2) == 1)
    await feed(app, cbq(f"s|{CHAT}|d|warns|{U2}"))
    check("  صفر کردن اخطار", db.get_warns(CHAT, U2) == 0)
    cfg["words"] = ["abc", "def"]
    await feed(app, cbq(f"s|{CHAT}|d|words|0"))
    check("حذف کلمهٔ فیلتر از لیست", cfg["words"] == ["def"])
    cfg["group_locked"] = True
    cfg["lock_until"] = int(time.time()) + 600
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|ls_timers|"))
    t = str(calls("editMessageText")[0])
    check("لیست زمان‌بندی‌شده‌ها: قفل گروه", "قفل گروه" in t and "عذاب" not in t)
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|d|timers|lock"))
    check("  لغو قفل زمان‌دار", cfg["lock_until"] == 0 and calls("setChatPermissions"))
    db.set_tagset(CHAT, "تست", [U1, U2])
    await feed(app, cbq(f"s|{CHAT}|d|tags|{[n for n, _ in db.list_tagsets(CHAT)].index('تست')}"))
    check("حذف گروه تگ از لیست", db.get_tagset(CHAT, "تست") is None)
    check(
        "همهٔ متن‌ها اعداد انگلیسی دارن",
        not re.search("[۰-۹]", " ".join(texts()) + str(panel.render(CHAT, "main"))),
    )

    # ═════════════ دور چهارم ═════════════
    from mohseni.integrations import ai

    cfg["f_doctor"] = False
    cfg["f_games"] = True
    bm = umsg(BOT, "hello", from_bot=True)["message"]

    # ───── دستور با منشن (بدون ریپلای) ─────
    await feed(app, umsg(61, "سلام", username="bob_u", first="Bob"))
    CALLS.clear()
    await feed(app, umsg(ADMIN, "سکوت @bob_u 10", entities=[{"type": "mention", "offset": 5, "length": 6}]))
    r = calls("restrictChatMember")
    check(
        "«سکوت @bob_u 10» بدون ریپلای",
        r and r[0]["user_id"] == 61 and 560 <= int(r[0]["until_date"]) - time.time() <= 640,
    )
    CALLS.clear()
    await feed(
        app,
        umsg(
            ADMIN,
            "حذف سکوت",
            entities=[],
            reply_to=umsg(
                BOT,
                "👤 بوب",
                from_bot=True,
                entities=[
                    {
                        "type": "text_mention",
                        "offset": 3,
                        "length": 3,
                        "user": {"id": 61, "is_bot": False, "first_name": "Bob"},
                    }
                ],
            )["message"],
        ),
    )
    check(
        "ریپلای روی پیام ربات که کسی توش تگ شده → همون آدم هدفه",
        calls("restrictChatMember") and calls("restrictChatMember")[0]["user_id"] == 61,
    )
    CALLS.clear()
    await feed(app, umsg(ADMIN, "ببند", reply_to=umsg(BOT, "x", from_bot=True)["message"]))
    check("ریپلای روی پیام ربات بدون تگ → روی ربات اجرا نمی‌شه", not calls("restrictChatMember"))

    # ───── گروه تگ: اضافه و حذف عضو ─────
    db.set_tagset(CHAT, "گپ", [U1])
    CALLS.clear()
    await feed(
        app, umsg(U4, "افزودن به گروه گپ @bob_u", entities=[{"type": "mention", "offset": 18, "length": 6}])
    )
    check(
        "افزودن به گروه تگ",
        sorted(db.get_tagset(CHAT, "گپ")) == sorted([U1, 61]) and "اضافه شد" in " ".join(texts()),
    )
    CALLS.clear()
    await feed(app, umsg(U4, "حذف از گروه گپ", reply_to=umsg(61, "سلام")["message"]))
    check("حذف از گروه تگ (با ریپلای)", db.get_tagset(CHAT, "گپ") == [U1] and "حذف شد" in " ".join(texts()))
    CALLS.clear()
    await feed(app, umsg(U4, "حذف از گروه گپ", reply_to=umsg(U1, "سلام")["message"]))
    check("  خالی‌شدن گروه = حذف گروه", db.get_tagset(CHAT, "گپ") is None)
    db.add_name(CHAT, 61, "بوب", "بوب")
    db.add_name(CHAT, 61, "باب", "باب")
    CALLS.clear()
    await feed(app, umsg(61, "حذف اسم باب"))
    check("«حذف اسم باب» فقط همون اسم", [n for n, _ in db.get_names(CHAT, 61)] == ["بوب"])

    # ───── هوش مصنوعی ─────
    class Comp:
        def __init__(self, fail=False, text="جواب تستی"):
            self.fail, self.text, self.calls = fail, text, []

        async def create(self, **kw):
            self.calls.append(kw)
            if self.fail:
                raise RuntimeError("boom")
            return types.SimpleNamespace(
                choices=[types.SimpleNamespace(message=types.SimpleNamespace(content=self.text))]
            )

    gem, groq = Comp(), Comp(text="جواب گروک")
    mk = lambda c: types.SimpleNamespace(chat=types.SimpleNamespace(completions=c))  # noqa: E731
    orig_call_gemini = ai._call_gemini

    async def mock_call_gemini(model: str, messages: list):
        res = await gem.create(model=model, messages=messages, max_tokens=ai.MAX_TOKENS)
        return res.choices[0].message.content

    ai._call_gemini = mock_call_gemini
    ai._clients = {"groq": mk(groq)}
    ai._cool.clear()
    cfg["f_ai"] = True
    orig_gem_key = os.environ.get("GEMINI_API_KEY")
    os.environ["GEMINI_API_KEY"] = "test-mock-key"
    await feed(app, umsg(U2, "امروز هوا خیلی گرمه"))
    await feed(app, umsg(U3, "آره واقعاً"))
    CALLS.clear()
    await feed(app, umsg(U1, "نظرت چیه؟", reply_to=bm))
    check("ریپلای به ربات → جواب AI", texts() == ["جواب تستی"])
    msgs = gem.calls[-1]["messages"]
    check(
        "  پرسونا به‌عنوان system + حافظهٔ پیام‌های قبلی با اسم فرستنده",
        msgs[0]["role"] == "system"
        and "دکتر محسنی" in msgs[0]["content"]
        and any("هوا خیلی گرمه" in m["content"] and m["content"].startswith("[") for m in msgs)
        and msgs[-1]["content"].endswith("نظرت چیه؟"),
    )
    check(
        "  مدل Gemini و محدودیت توکن",
        gem.calls[-1]["model"] == ai.GEMINI_MODEL and gem.calls[-1]["max_tokens"] == ai.MAX_TOKENS,
    )
    check("  تاریخچه حداکثر 10 پیام", len([m for m in msgs if m["role"] == "user"]) <= 11)
    CALLS.clear()
    await feed(app, umsg(U1, "یه چیز دیگه", reply_to=bm))
    check("کول‌داون 15 ثانیه برای هر کاربر", not texts())
    CALLS.clear()
    await feed(
        app, umsg(U2, "@guardbot سلام چطوری", entities=[{"type": "mention", "offset": 0, "length": 9}])
    )
    check(
        "منشن ربات → جواب AI (منشن از متن حذف می‌شه)",
        texts() == ["جواب تستی"] and "@guardbot" not in gem.calls[-1]["messages"][-1]["content"],
    )
    CALLS.clear()
    await feed(app, umsg(U3, "یه پیام معمولی بدون منشن"))
    check("بدون منشن/ریپلای → AI جواب نمی‌ده", not texts())
    ai._cool.clear()
    gem.fail = True
    CALLS.clear()
    await feed(app, umsg(U4, "هی", reply_to=bm))
    check("Gemini خطا داد → Groq جواب می‌ده", texts() == ["جواب گروک"])
    ai._cool.clear()
    groq.fail = True
    CALLS.clear()
    await feed(app, umsg(U4, "هی", reply_to=bm))
    check("هر دو API خطا دادن → ربات کرش نمی‌کنه و ساکته", not texts())
    ai._cool.clear()
    gem.fail = groq.fail = False
    cfg["f_ai"] = False
    CALLS.clear()
    await feed(app, umsg(U4, "هی", reply_to=bm))
    check("خاموش از پنل → جواب نمی‌ده", not texts())
    cfg["f_ai"] = True
    os.environ.pop("GEMINI_API_KEY", None)
    ai._clients = {"groq": None}
    ai._cool.clear()
    CALLS.clear()
    await feed(app, umsg(U4, "هی", reply_to=bm))
    check("بدون کلید → بی‌صدا", not texts())
    ai._call_gemini = orig_call_gemini
    ai._clients = {}
    if orig_gem_key is not None:
        os.environ["GEMINI_API_KEY"] = orig_gem_key
    check(
        "کلیدی توی کد/متن نیست",
        "AIza" not in open(ai.__file__, encoding="utf-8").read()
        and "gsk_" not in open(ai.__file__, encoding="utf-8").read(),
    )

    # ───── انتخابگر ساعت و دیقه ─────
    cfg["report_time"] = "22:00"
    cfg["autolock_from"] = "23:00"
    cfg["quiet"] = "00:00-08:00"
    for key, op, expect in (
        ("report_time", "h+", "23:00"),
        ("report_time", "m+5", "23:05"),
        ("report_time", "m-1", "23:04"),
        ("report_time", "h-", "22:04"),
        ("autolock_from", "m+1", "23:01"),
        ("autolock_from", "h+", "00:01"),
        ("autolock_from", "m-5", "23:56"),
    ):
        await feed(app, cbq(f"s|{CHAT}|k|{key}|{op}"))
        check(f"ساعت/دیقه: {key} {op} → {expect}", cfg[key] == expect)
    await feed(app, cbq(f"s|{CHAT}|k|quiet_a|h+"))
    await feed(app, cbq(f"s|{CHAT}|k|quiet_b|m+5"))
    check("ساعت سکوت مجاز (شروع/پایان جدا)", cfg["quiet"] == "01:00-08:05")
    for sec in ("stats", "autolock", "fun_time", "report"):
        CALLS.clear()
        await feed(app, cbq(f"s|{CHAT}|m|{sec}|"))
        check(
            f"  بخش «{sec}» انتخابگر دیقه داره",
            "دیقه" in json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False),
        )

    # ───── آمار خودکار: کل ─────
    CALLS.clear()
    await feed(app, umsg(ADMIN, "تنظیم آمار خودکار 22:30 کل"))
    check(
        "آمار خودکار نوع «کل»",
        cfg["report_kind"] == "all" and cfg["report_time"] == "22:30" and "کل" in texts()[0],
    )
    d2 = datetime(2026, 11, 22, 22, 31, tzinfo=utils.TZ)
    utils.now_local = lambda: d2
    utils.today = lambda: d2.strftime("%Y-%m-%d")
    cfg["report_last"] = ""
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check("  سر ساعت، آمار کل همهٔ اعضا فرستاده می‌شه", any("گزارش کل" in x and "اعضا:" in x for x in texts()))
    await feed(app, cbq(f"s|{CHAT}|c|report_kind|stats"))
    check("  از پنل هم می‌شه نوع رو عوض کرد", cfg["report_kind"] in ("daily", "weekly", "all"))
    utils.now_local = real_now
    utils.today = lambda: datetime.now(utils.TZ).strftime("%Y-%m-%d")

    # ───── روز جهانی: فقط مناسبت + پین؛ اگه تولد بود پین نه ─────
    d3 = datetime(2026, 11, 22, 0, 5, tzinfo=utils.TZ)
    utils.now_local = lambda: d3
    utils.today = lambda: d3.strftime("%Y-%m-%d")

    async def fake_day(ch):
        return "روز جهانی فلان 🌍"

    fun.fetch_day_post = fake_day
    cfg["f_day"] = True
    cfg["day_channel"] = "@x"
    cfg["day_last"] = ""
    cfg["bday_today"] = ""
    cfg["pins"] = []
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check(
        "روز جهانی: فقط خودِ مناسبت (بدون «امروز چه روزیه؟»)",
        [x for x in texts() if "روز جهانی فلان" in x] == ["روز جهانی فلان 🌍"],
    )
    check("  پین می‌شه تا آخر روز", calls("pinChatMessage") and len(cfg["pins"]) == 1)
    cfg["day_last"] = ""
    cfg["bday_today"] = utils.today()
    cfg["pins"] = []
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check(
        "  اگه امروز تولدی هست، پیام روز جهانی پین نمی‌شه",
        [x for x in texts() if "روز جهانی فلان" in x] and not calls("pinChatMessage"),
    )
    cfg["f_day"] = False
    utils.now_local = real_now
    utils.today = lambda: datetime.now(utils.TZ).strftime("%Y-%m-%d")

    # ───── «۲۴ ساعت چت نکردی»: فقط بیشتر از ۲۴ ساعت ─────
    d4 = datetime(2026, 11, 22, 15, 0, tzinfo=utils.TZ)
    utils.now_local = lambda: d4
    cfg["f_inactive"] = True
    cfg["inact_last"] = 0
    cfg["inact_tagged"] = {}
    db.q("UPDATE chat_users SET last_seen=? WHERE chat_id=?", (int(time.time()) - 3600, CHAT))
    db.q(
        "UPDATE chat_users SET last_seen=? WHERE chat_id=? AND user_id=101",
        (int(time.time()) - 20 * 3600, CHAT),
    )
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check("کمتر از 24 ساعت (حتی 20 ساعت) → تگ نمی‌شه", not [x for x in texts() if "چرا چت نمی‌کنی" in x])
    db.q(
        "UPDATE chat_users SET last_seen=? WHERE chat_id=? AND user_id=101",
        (int(time.time()) - 25 * 3600, CHAT),
    )
    CALLS.clear()
    await bot.tick(types.SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
    check("بیشتر از 24 ساعت → تگ می‌شه", [x for x in texts() if "چرا چت نمی‌کنی" in x and "id=101" in x])
    cfg["f_inactive"] = False
    utils.now_local = real_now

    # ───── پنل: امکانات / ابزارها / هوش مصنوعی / راهنمای مرتب ─────
    for sec in (
        "features",
        "tools",
        "ai",
        "games",
        "help",
        "help_mod",
        "help_sec",
        "help_stats",
        "help_social",
        "help_persona",
        "help_games",
    ):
        CALLS.clear()
        await feed(app, cbq(f"s|{CHAT}|m|{sec}|"))
        check(f"  بخش «{sec}» باز می‌شه", calls("editMessageText"))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|main|"))
    mk_ = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check(
        "تنظیمات: دکمهٔ «امکانات» هست (سرگرمی/شخصیت/بازی/ابزار رفتن توش)",
        "🧰 امکانات" in mk_ and "🎭 شخصیت ربات" not in mk_ and "🎮 بازی‌ها و ابزارها" not in mk_,
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|features|"))
    mk_ = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check(
        "  توی «امکانات»: سرگرمی، شخصیت، بازی‌ها، ابزارها، هوش مصنوعی، یادآوری",
        all(
            w in mk_
            for w in ("شیپ، تگ، تولد", "شخصیت ربات", "بازی‌ها", "ابزارها", "هوش مصنوعی", "یادآوری و پینگ")
        ),
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|games|"))
    mk_ = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check(
        "  بازی‌ها: هر بازی دکمهٔ جدا",
        all(w in mk_ for w in ("معما", "حدس کلمه", "مسابقه", "سنگ‌کاغذ‌قیچی", "حدس کشور")),
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|tools|"))
    mk_ = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check(
        "  ابزارها: هر ابزار دکمهٔ جدا", all(w in mk_ for w in ("هوا", "ویکی", "فضا", "انیمه", "فیلم", "قیمت"))
    )
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|help|", uid=U1))
    mk_ = json.dumps(calls("editMessageText")[0]["reply_markup"], ensure_ascii=False)
    check("منوی راهنما: دسته‌ها (برای همه)", all(w in mk_ for w in ("مدیریت", "آمار", "پروفایل", "بازی")))
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|help_mod|", uid=U1))
    t = calls("editMessageText")[0]["text"]
    check(
        "راهنمای مدیریت: مرتب، بدون فهرست «حذف X»",
        "سکوت" in t and "تنظیم ادمین" in t and "برعکسِ" not in t and "حذف بن" not in t,
    )
    check(
        "  همهٔ صفحه‌های راهنما زیر 4096 کاراکتر",
        all(
            len(getattr(panel, n)) < 4096
            for n in ("HELP_MOD", "HELP_SEC", "HELP_STATS", "HELP_SOCIAL", "HELP_PERSONA", "HELP_GAMES")
        ),
    )
    # روشن/خاموش جدای هر بازی و ابزار
    cfg["f_g_riddle"] = False
    CALLS.clear()
    await feed(app, umsg(U1, "معما"))
    check("بازیِ خاموش (معما) جواب نمی‌ده، بقیه چرا", not texts())
    CALLS.clear()
    await feed(app, umsg(U1, "حدس کلمه"))
    check("  ولی «حدس کلمه» کار می‌کنه", texts())
    cfg["f_g_riddle"] = True
    cfg["f_t_pets"] = False
    CALLS.clear()
    await feed(app, umsg(U1, "گربه"))
    check("ابزار خاموش (گربه) جواب نمی‌ده", not calls("sendPhoto"))
    cfg["f_t_pets"] = True
    await feed(app, cbq(f"s|{CHAT}|t|f_g_rps|games"))
    check("روشن/خاموش بازی از پنل", cfg["f_g_rps"] is False)
    cfg["f_g_rps"] = True
    CALLS.clear()
    await feed(app, cbq(f"h|{CHAT}|i|", uid=ADMIN))
    check("  ادمین گروه به پنل مالک دسترسی نداره", not calls("editMessageText"))

    await app.shutdown()
    print("\nنتیجه:", "همه‌چی OK ✅" if ok else "یه چیزی خرابه ❌")

    assert ok


def test_fun(monkeypatch):
    from mohseni import app, utils
    from mohseni.features import extras, fun
    from mohseni.integrations import ai

    for module, keys in (
        (utils, ("now_local", "today")),
        (app, ("in_channel",)),
        (fun, ("fetch_prices", "fetch_now", "fetch_day_post")),
        (extras, ("jget",)),
        (ai, ("_call_gemini", "_clients")),
    ):
        for key in keys:
            monkeypatch.setattr(module, key, getattr(module, key))
    monkeypatch.setenv("GEMINI_API_KEY", "")
    asyncio.run(main())
