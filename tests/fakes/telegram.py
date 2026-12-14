"""شبیه‌سازی آفلاین: یه Request جعلی به‌جای تلگرام؛ اکشن‌ها ثبت می‌شن تا بشه چکشون کرد"""

import json
import time

from telegram import Update
from telegram.request import BaseRequest

CALLS = []
CHAT = -1001234567890
ADMIN, USER, BOT = 1, 2, 999
MID = [100]


def chat_dict():
    return {"id": CHAT, "type": "supergroup", "title": "گروه تست"}


class Fake(BaseRequest):
    @property
    def read_timeout(self):
        return 5

    async def initialize(self):
        pass

    async def shutdown(self):
        pass

    async def do_request(self, url, method, request_data=None, **kw):
        name = url.rsplit("/", 1)[-1]
        params = request_data.parameters if request_data else {}
        CALLS.append((name, params))
        r = True
        if name == "getMe":
            r = {"id": BOT, "is_bot": True, "first_name": "Guard", "username": "guardbot"}
        elif name == "getChatAdministrators":
            r = [
                {
                    "status": "creator",
                    "user": {"id": ADMIN, "is_bot": False, "first_name": "Boss"},
                    "is_anonymous": False,
                }
            ]
        elif name == "getChat":
            r = {
                **chat_dict(),
                "accent_color_id": 1,
                "max_reaction_count": 11,
                "permissions": {"can_send_messages": True, "can_send_photos": True},
            }
        elif name in ("sendMessage", "sendPhoto"):
            MID[0] += 1
            r = {
                "message_id": MID[0],
                "date": int(time.time()),
                "chat": chat_dict(),
                "text": params.get("text", ""),
            }
        return 200, json.dumps({"ok": True, "result": r}).encode()


def msg(uid, text=None, reply_to=None, mid=None, **extra):
    MID[0] += 1
    m = {
        "message_id": mid or MID[0],
        "date": int(time.time()),
        "chat": chat_dict(),
        "from": {"id": uid, "is_bot": False, "first_name": "Boss" if uid == ADMIN else f"User{uid}"},
    }
    if text is not None:
        m["text"] = text
    if reply_to:
        m["reply_to_message"] = reply_to
    m.update(extra)
    return {"update_id": MID[0], "message": m}


def calls(name):
    return [p for n, p in CALLS if n == name]


async def feed(app, data):
    errors = []

    async def collect(update, context):
        errors.append(context.error)

    app.add_error_handler(collect)
    try:
        await app.process_update(Update.de_json(data, app.bot))
    finally:
        app.remove_error_handler(collect)
    if errors:
        raise errors[0]


def umsg(uid, text, username=None, reply_to=None, entities=None, from_bot=False, first=None):
    """پیام با یوزرنیم/ورودی دلخواه"""
    MID[0] += 1
    m = {
        "message_id": MID[0],
        "date": int(time.time()),
        "chat": chat_dict(),
        "text": text,
        "from": {
            "id": uid,
            "is_bot": from_bot,
            "first_name": first or f"User{uid}",
            **({"username": username} if username else {}),
        },
    }
    if reply_to:
        m["reply_to_message"] = reply_to
    if entities:
        m["entities"] = entities
    return {"update_id": MID[0], "message": m}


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


def texts():
    return [p.get("text", "") for p in calls("sendMessage")]
