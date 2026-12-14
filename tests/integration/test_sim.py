import asyncio
import time

from tests.fakes.telegram import (
    ADMIN,
    CALLS,
    CHAT,
    MID,
    USER,
    Fake,
    calls,
    chat_dict,
    feed,
    msg,
)


async def main():
    from mohseni import app as bot
    from mohseni.storage import db

    db.init()
    db.approve(CHAT)
    app = bot.build_app("123:ABC", request=Fake())
    await app.initialize()
    ok = True

    def check(label, cond):
        nonlocal ok
        print(("✅" if cond else "❌"), label)
        ok &= bool(cond)

    # ۱) ادمین «تنظیمات» می‌نویسه → پنل با کیبورد
    CALLS.clear()
    await feed(app, msg(ADMIN, "تنظیمات"))
    sm = calls("sendMessage")
    check(
        "«تنظیمات» اول دو گزینه (تنظیمات/راهنما) نشون می‌ده",
        sm and "چی می‌خوای" in sm[0]["text"] and "reply_markup" in sm[0],
    )
    CALLS.clear()
    await feed(app, msg(USER, "راهنما"))
    check(
        "«راهنما» برای همه هم همین منو",
        calls("sendMessage") and "چی می‌خوای" in calls("sendMessage")[0]["text"],
    )
    # کاربر عادی نباید پنل بگیره
    CALLS.clear()
    await feed(app, msg(USER, "تنظیمات"))
    check("کاربر عادی پنل نمی‌گیره", not calls("sendMessage"))

    # ۲) قفل لینک (حالت بن=۴) از طریق کال‌بک پنل
    def cbq(data, uid=ADMIN):
        MID[0] += 1
        return {
            "update_id": MID[0],
            "callback_query": {
                "id": "1",
                "chat_instance": "x",
                "data": data,
                "from": {"id": uid, "is_bot": False, "first_name": "x"},
                "message": {"message_id": 5, "date": int(time.time()), "chat": chat_dict(), "text": "p"},
            },
        }

    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|m|locks|"))
    check("منوی قفل‌ها", calls("editMessageText") and "قفل‌ها" in calls("editMessageText")[0]["text"])
    for _ in range(1):
        await feed(app, cbq(f"s|{CHAT}|l|links|"))  # delete
    check("قفل لینک روی حذف", db.get_cfg(CHAT)["locks"]["links"] == 1)
    CALLS.clear()
    await feed(app, cbq(f"s|{CHAT}|l|links|", uid=USER))
    check("غیرادمین نمی‌تونه پنل رو تغییر بده", db.get_cfg(CHAT)["locks"]["links"] == 1)

    CALLS.clear()
    await feed(app, msg(USER, "بیا اینجا t.me/spamchannel"))
    check("پیام لینک‌دار پاک شد", calls("deleteMessage"))
    CALLS.clear()
    await feed(app, msg(ADMIN, "https://example.com"))
    check("ادمین معاف از قفل", not calls("deleteMessage"))
    CALLS.clear()
    await feed(app, msg(USER, "سلام چطوری"))
    check("پیام عادی دست نخورد", not calls("deleteMessage"))

    # ۳) سکوت با ریپلای (فارسی) + مدت
    target_msg = msg(USER, "hello")["message"]
    CALLS.clear()
    await feed(app, msg(ADMIN, "سکوت 10 دقیقه", reply_to=target_msg))
    r = calls("restrictChatMember")
    check("سکوت انجام شد", r and r[0]["user_id"] == USER)
    check("مدت سکوت تنظیم شد", r and r[0].get("until_date"))
    # بن با /ban
    CALLS.clear()
    await feed(app, msg(ADMIN, "/ban@guardbot", reply_to=target_msg))
    check("بن با slash", calls("banChatMember"))
    # کاربر عادی نمی‌تونه بن کنه
    CALLS.clear()
    await feed(app, msg(USER, "/ban", reply_to=msg(ADMIN, "x")["message"]))
    check("کاربر عادی بن نمی‌کنه", not calls("banChatMember"))
    # روی ادمین اجرا نمی‌شه
    CALLS.clear()
    await feed(app, msg(ADMIN, "بن", reply_to=msg(ADMIN, "x")["message"]))
    check("روی ادمین اجرا نشد", not calls("banChatMember"))

    # ۴) اخطار تا سقف
    for i in range(3):
        CALLS.clear()
        await feed(app, msg(ADMIN, "اخطار اسپم", reply_to=target_msg))
    check("اخطار سوم → سکوت خودکار", calls("restrictChatMember"))
    CALLS.clear()
    await feed(app, msg(ADMIN, "حذف اخطار", reply_to=target_msg))
    check("«حذف اخطار» قبل از «حذف» تطبیق داده شد", calls("sendMessage") and not calls("deleteMessage"))

    # ۵) ضد اسپم
    cfg = db.get_cfg(CHAT)
    cfg["flood_on"] = True
    cfg["flood_count"] = 3
    cfg["flood_secs"] = 10
    cfg["flood_action"] = "mute"
    CALLS.clear()
    for i in range(5):
        await feed(app, msg(3, f"پیام {i}"))
    check("اسپم تشخیص داده شد و پیام‌ها پاک شدند", calls("deleteMessages"))
    check("اسپمر سکوت شد", [c for c in calls("restrictChatMember") if c["user_id"] == 3])

    # ۶) فیلتر کلمه
    CALLS.clear()
    await feed(app, msg(ADMIN, "فیلتر بد, ممنوعه"))
    check("کلمه‌ها اضافه شدند", set(db.get_cfg(CHAT)["words"]) >= {"بد", "ممنوعه"})
    CALLS.clear()
    await feed(app, msg(4, "این خیلی ممنوعه است"))
    check("کلمه‌ی فیلتر پاک شد", calls("deleteMessage"))
    CALLS.clear()
    await feed(app, msg(4, "ممنوعهها نه"))
    check("تطبیق کلمه‌ی کامل (نه زیررشته)", not calls("deleteMessage"))

    # ۷) ورود عضو + کپچا + خوش‌آمد
    cfg["captcha_on"] = True
    cfg["welcome_on"] = True
    CALLS.clear()
    await feed(app, msg(USER, new_chat_members=[{"id": 5, "is_bot": False, "first_name": "New"}]))
    check("عضو جدید محدود شد (کپچا)", [c for c in calls("restrictChatMember") if c["user_id"] == 5])
    check("پیام کپچا با دکمه", [c for c in calls("sendMessage") if "reply_markup" in c])
    CALLS.clear()
    await feed(app, cbq(f"cp|{CHAT}|5", uid=6))
    check("کپچا برای دیگران کار نمی‌کنه", not calls("restrictChatMember"))
    data = cbq(f"cp|{CHAT}|5", uid=5)
    data["callback_query"]["message"]["message_id"] = db.captcha_get(CHAT, 5)[0]
    CALLS.clear()
    await feed(app, data)
    check(
        "کپچا درست → رفع محدودیت + خوش‌آمد",
        calls("restrictChatMember") and [c for c in calls("sendMessage") if "خوش اومدی" in c["text"]],
    )

    # ۸) آمار
    CALLS.clear()
    await feed(app, msg(USER, "آمار"))
    t = calls("sendMessage")
    check("آمار نمایش داده شد", t and "آمار گروه" in t[0]["text"])

    # ۹) ویرایش پیام هم کنترل می‌شه
    CALLS.clear()
    e = msg(USER, "t.me/spam")["message"]
    await feed(app, {"update_id": 9999, "edited_message": e})
    check("پیام ویرایش‌شده‌ی لینک‌دار هم پاک شد", calls("deleteMessage"))

    # ۱۰) قفل گروه
    CALLS.clear()
    await feed(app, msg(ADMIN, "قفل گروه"))
    check("قفل گروه", calls("setChatPermissions"))
    CALLS.clear()
    await feed(app, msg(ADMIN, "باز کردن گروه"))
    check("باز کردن گروه (دسترسی‌های قبلی)", calls("setChatPermissions"))

    # ۱۱) ورود ربات توسط غیرادمین با قفل bots
    db.get_cfg(CHAT)["locks"]["bots"] = 4
    CALLS.clear()
    await feed(app, msg(USER, new_chat_members=[{"id": 77, "is_bot": True, "first_name": "SomeBot"}]))
    check("ربات اضافه‌شده توسط عضو عادی بن شد", [c for c in calls("banChatMember") if c["user_id"] == 77])

    await app.shutdown()
    print("\nنتیجه:", "همه‌چی OK ✅" if ok else "یه چیزی خرابه ❌")

    assert ok


def test_sim(monkeypatch):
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
