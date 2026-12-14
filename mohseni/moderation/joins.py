import logging
import time
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import safe_delete, send, user_mention
from mohseni.moderation.actions import do_ban, do_kick, do_unmute
from mohseni.moderation.responses import punish
from mohseni.storage import db
from mohseni.storage.db import LOCK_MODES

log = logging.getLogger(__name__)


# ═════════════════════════ ورود و خروج اعضا ═════════════════════════
async def on_join(update, context):
    msg, chat, adder = update.effective_message, update.effective_chat, update.effective_user
    cfg = db.get_cfg(chat.id)
    adder_is_admin = await utils.is_admin(context.bot, chat.id, adder.id) if adder else False
    for m in msg.new_chat_members:
        if m.id == context.bot.id:
            continue
        db.touch_user(m)
        if not m.is_bot:
            db.touch_member(chat.id, m.id)
        db.set_join(chat.id, m.id)

        if m.is_bot:  # قفل افزودن ربات
            mode = cfg["locks"]["bots"]
            if mode and not adder_is_admin:
                try:
                    await do_ban(context.bot, chat.id, m.id, reason="bot lock")
                except TelegramError:
                    pass
                if mode >= 2 and adder:
                    await punish(
                        context,
                        chat.id,
                        adder.id,
                        adder.full_name,
                        LOCK_MODES[mode],
                        "افزودن ربات ممنوعه",
                        cfg["lock_mute_min"],
                    )
            continue

        if cfg["captcha_on"] and not (adder and adder.id != m.id and adder_is_admin):
            await start_captcha(context, chat, m)
        else:
            await send_welcome(context, chat, m)


async def on_left(update, context):
    msg, chat = update.effective_message, update.effective_chat
    u = msg.left_chat_member
    if u:
        db.forget_member(chat.id, u.id)
    if u and db.captcha_get(chat.id, u.id):
        row = db.captcha_get(chat.id, u.id)
        db.captcha_del(chat.id, u.id)
        try:
            await context.bot.delete_message(chat.id, row[0])
        except TelegramError:
            pass


async def send_welcome(context, chat, user):
    cfg = db.get_cfg(chat.id)
    if not cfg["welcome_on"]:
        return
    template = cfg["welcome_text"]
    if cfg["language"] == "en" and template == db.DEFAULTS["welcome_text"]:
        template = "Welcome to {group}, {mention}! Use /rules and /privacy to get started."
    text = (
        escape(template)
        .replace("{mention}", user_mention(user))
        .replace("{name}", escape(user.full_name))
        .replace("{group}", escape(chat.title or ""))
        .replace("{id}", str(user.id))
    )
    await send(context, chat.id, text, ttl=cfg["welcome_del"] or None)


async def start_captcha(context, chat, user):
    secs = db.get_cfg(chat.id)["captcha_secs"]
    try:
        # A bounded restriction also recovers after a crash before persistence.
        await context.bot.restrict_chat_member(
            chat.id, user.id, utils.no_perms(), until_date=utils.until(secs + 60)
        )
    except TelegramError:
        return await send_welcome(context, chat, user)
    kb = Kb([[Btn("✅ تأیید / Verify", callback_data=f"cp|{chat.id}|{user.id}")]])
    m = await send(
        context, chat.id, f"{user_mention(user)} · تأیید عضویت / Verify within {secs}s", reply_markup=kb
    )
    if not m:
        try:
            await do_unmute(context.bot, chat.id, user.id, reason="captcha delivery failed")
            return
        except TelegramError:
            secs = 5
    db.captcha_add(chat.id, user.id, m.message_id if m else 0, time.time() + secs)
    schedule_captcha(context.job_queue, chat.id, user.id, secs)


def schedule_captcha(job_queue, chat_id, uid, secs):
    name = f"cap_{chat_id}_{uid}"
    for job in job_queue.get_jobs_by_name(name):
        job.schedule_removal()
    job_queue.run_once(captcha_expire, max(1, secs), data=(chat_id, uid), name=name)


async def captcha_expire(context):
    cid, uid = context.job.data
    row = db.captcha_get(cid, uid)
    if not row or not db.is_approved(cid):
        return
    if row[1] > time.time():
        return schedule_captcha(context.job_queue, cid, uid, row[1] - time.time())
    db.captcha_del(cid, uid)
    try:
        if row[0]:
            await do_kick(context.bot, cid, uid, reason="captcha expired")
            await context.bot.delete_message(cid, row[0])
        else:
            await do_unmute(context.bot, cid, uid, reason="captcha recovery")
    except TelegramError:
        log.warning("Captcha recovery failed, bounded restriction in %s", cid)


async def captcha_cb(update, context):
    q = update.callback_query
    _, cid, uid = q.data.split("|")
    cid, uid = int(cid), int(uid)
    row = db.captcha_get(cid, uid)
    if (
        q.from_user.id != uid
        or not q.message
        or q.message.chat.id != cid
        or not row
        or row[0] != q.message.message_id
        or time.time() >= row[1]
    ):
        return await q.answer("Invalid or expired · نامعتبر", show_alert=True)
    for job in context.job_queue.get_jobs_by_name(f"cap_{cid}_{uid}"):
        job.schedule_removal()
    try:
        await do_unmute(context.bot, cid, uid, reason="captcha verified")
    except TelegramError:
        db.captcha_add(cid, uid, 0, time.time() + 5)
        schedule_captcha(context.job_queue, cid, uid, 5)
        return await q.answer("Retrying · در حال تلاش مجدد", show_alert=True)
    db.captcha_del(cid, uid)
    await q.answer("✅ تأیید شد / Verified")
    await safe_delete(q.message)
    await send_welcome(context, q.message.chat, q.from_user)
