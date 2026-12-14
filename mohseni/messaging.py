import logging
from html import escape

from telegram import ReplyParameters
from telegram.constants import ChatType, ParseMode
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from mohseni import utils
from mohseni.storage import db


def mention(uid, name=None):
    """منشن؛ اگه اسمی توی ربات براش ثبت شده باشه همون نوشته می‌شه (نه اسم تلگرامش)"""
    return utils.mention(uid, db.display_name(uid) or name or str(uid))


def user_mention(user):
    return mention(user.id, user.full_name)


log = logging.getLogger("guardbot")
HTML = ParseMode.HTML
GROUPS = (ChatType.GROUP, ChatType.SUPERGROUP)

ANON_ADMIN_ID = 1087968824  # GroupAnonymousBot


# ═════════════════════════ ابزارهای ارسال ═════════════════════════
async def _del_job(ctx: ContextTypes.DEFAULT_TYPE):
    try:
        await ctx.job.data.delete()
    except TelegramError:
        pass


async def send(context, chat_id, text, ttl=None, reply_to=None, **kw):
    """ارسال پیام HTML؛ reply_to = آیدی پیامی که این پیام روش ریپلای می‌شه؛ ttl = پاک‌شدن خودکار (ثانیه)"""
    if reply_to and "reply_parameters" not in kw:
        kw["reply_parameters"] = ReplyParameters(message_id=reply_to, allow_sending_without_reply=True)
    try:
        m = await context.bot.send_message(chat_id, text, parse_mode=HTML, **kw)
    except TelegramError as e:
        log.warning("send failed in %s: %s", chat_id, e)
        return None
    if ttl:
        context.job_queue.run_once(_del_job, ttl, data=m)
    return m


async def say(update, context, text, ttl=None, **kw):
    """جواب به پیامی که آپدیت ازش اومده (ریپلای روی همون پیام)"""
    if "reply_to" not in kw and update.effective_message is not None:
        kw["reply_to"] = update.effective_message.message_id
    return await send(context, update.effective_chat.id, text, ttl=ttl, **kw)


async def safe_delete(msg):
    try:
        await msg.delete()
        return True
    except TelegramError:
        return False


async def delete_many(bot, chat_id, ids):
    ids = sorted(set(ids))
    success = True
    for i in range(0, len(ids), 100):
        try:
            await bot.delete_messages(chat_id, ids[i : i + 100])
        except TelegramError:
            success = False
    return success


async def announce(context, chat_id, text, ttl=None, reply_to=None):
    """پیام توی گروه + کپی توی چت گزارش (اگه تنظیم شده باشه)"""
    await send(context, chat_id, text, ttl=ttl, reply_to=reply_to)
    lc = db.get_cfg(chat_id)["log_chat"]
    if lc:
        await send(context, lc, f"📝 <b>{escape(db.chat_title(chat_id))}</b>\n{text}")


async def fail(update, context, e: TelegramError):
    msg = str(e)
    hint = (
        " (ربات دسترسی لازم رو نداره؛ ادمینش کن و دسترسی‌ها رو بده)"
        if "rights" in msg.lower() or "administrator" in msg.lower()
        else ""
    )
    await say(update, context, f"❌ انجام نشد: {escape(msg)}{hint}")


def mention_uids(msg) -> list:
    """آیدی کسایی که توی entityهای پیام تگ شدن (text_mention یا @یوزرنیمِ شناخته‌شده)"""
    out = []
    for e in list(msg.entities or ()) + list(msg.caption_entities or ()):
        if e.type == "text_mention" and e.user and not e.user.is_bot:
            db.touch_user(e.user)
            out.append(e.user.id)
        elif e.type == "mention":
            try:
                row = db.by_username(msg.parse_entity(e) if msg.text else msg.parse_caption_entity(e))
            except Exception:  # noqa: BLE001
                row = None
            if row:
                out.append(row[0])
    return list(dict.fromkeys(out))


def _rp(message_id):
    return ReplyParameters(message_id=message_id, allow_sending_without_reply=True)


async def reply(update, context, text, ttl=None, to=None, **kw):
    mid = (to or update.effective_message).message_id
    return await send(context, update.effective_chat.id, text, ttl=ttl, reply_parameters=_rp(mid), **kw)


def plain(uid) -> str:
    return mention(uid, db.user_name(uid) or str(uid))


def mt(uid) -> str:
    return plain(uid)
