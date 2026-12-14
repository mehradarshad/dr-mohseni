"""import_history.py — (اختیاری) تاریخچهٔ کامل یه گروه رو با «اکانت خودت» می‌خونه و توی دیتابیس ربات می‌ریزه
(شمارش کلمه‌ها «تعداد دفعات X» و آمار از اول گروه).

چرا لازمه؟ ربات‌های تلگرام تاریخچه رو نمی‌تونن بخونن؛ ولی اکانت خودت می‌تونه (فقط گروه‌هایی که عضوشونی).
این کار معادل «Export chat history» تلگرام دسکتاپه (همون پیام‌ها و فرستنده‌ها)، فقط خودکار.

آماده‌سازی (یه بار):
  1) pip install telethon
  2) از https://my.telegram.org ← API development tools یه api_id و api_hash بگیر
  3) توی .env بذار:  TG_API_ID=...   TG_API_HASH=...
اجرا (وقتی ربات خاموشه یا روشنه فرقی نداره؛ دیتابیس WAL هست):
  python -m scripts.import_history "بخشی از اسم گروه"
بار اول شمارهٔ تلفن و کدِ تلگرام رو می‌پرسه (فقط روی کامپیوتر خودت؛ فایل session.* رو به کسی نده).

نکته: این اسکریپت فقط شمارنده‌ها (تعداد پیام و کلمه‌ها) و اسم/آیدی فرستنده‌ها رو ذخیره می‌کنه، نه متن پیام‌ها رو.
"""

import asyncio
import os
import sys
from pathlib import Path

try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass

from mohseni.features import fun  # noqa: E402
from mohseni.storage import db  # noqa: E402


async def main(query: str):
    from telethon import TelegramClient

    api_id, api_hash = os.getenv("TG_API_ID"), os.getenv("TG_API_HASH")
    if not (api_id and api_hash):
        sys.exit("TG_API_ID و TG_API_HASH رو توی .env بذار (راهنما بالای همین فایله).")
    db.init()
    async with TelegramClient(
        str(Path(__file__).with_name("import_session")), int(api_id), api_hash
    ) as client:
        target = None
        async for d in client.iter_dialogs():
            if d.is_group and query.replace(" ", "") in (d.name or "").replace(" ", ""):
                target = d
                break
        if not target:
            sys.exit(f"گروهی با «{query}» توی لیست چت‌هات پیدا نشد (باید عضوش باشی).")
        ent = target.entity
        chat_id = (
            int(f"-100{ent.id}")
            if getattr(ent, "megagroup", False) or getattr(ent, "broadcast", False)
            else -ent.id
        )
        if not db.is_approved(chat_id) or not db.get_cfg(chat_id)["import_on"]:
            sys.exit("Approve this group and enable imports first.")
        print(f"گروه: {target.name} | شناسهٔ ربات: {chat_id} — در حال خوندن تاریخچه…")
        msgs, n = [], 0
        async for m in client.iter_messages(ent):
            if not m.sender_id or not m.text:
                continue
            msgs.append(
                {
                    "id": m.id,
                    "type": "message",
                    "date_unixtime": int(m.date.timestamp()),
                    "from": "",
                    "from_id": f"user{m.sender_id}",
                    "text": m.text,
                }
            )
            n += 1
            if n % 5000 == 0:
                print(f"  {n} پیام…")
        names = {}
        async for u in client.iter_participants(ent, limit=None):
            names[u.id] = (
                " ".join(x for x in (u.first_name, u.last_name) if x) or str(u.id),
                u.username or "",
            )
        for m in msgs:
            uid = int(m["from_id"][4:])
            m["from"] = names.get(uid, (str(uid), ""))[0]
    since = db.kv_get(f"wc_since_{chat_id}")
    words, counts, users, first_ts, count = fun.aggregate_export(
        {"messages": msgs}, int(since) if since else None
    )
    if not count:
        sys.exit("پیام قابل شمارشی نبود (یا همه‌ش بعد از شروع کار ربات بود).")
    db.bulk_import(
        chat_id,
        words if db.get_cfg(chat_id)["count_words"] else {},
        counts,
        users,
        first_ts,
        f"tele:{len(msgs)}:{msgs[0]['id']}:{msgs[-1]['id']}",
    )
    print(
        f"✅ {count} پیام از {len(users)} نفر ایمپورت شد. حالا «تعداد دفعات X» و «آمار کل» از اول گروه حساب می‌شن."
    )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit('استفاده: python -m scripts.import_history "بخشی از اسم گروه"')
    asyncio.run(main(" ".join(sys.argv[1:])))
