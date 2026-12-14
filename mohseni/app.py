import logging
import os
import time
from collections import defaultdict, deque
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram import Update
from telegram.constants import ChatMemberStatus as S
from telegram.constants import UpdateType
from telegram.error import TelegramError
from telegram.ext import (
    ApplicationBuilder,
    ApplicationHandlerStop,
    CallbackQueryHandler,
    ChatMemberHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    TypeHandler,
    filters,
)

from mohseni import config, utils
from mohseni.jobs.schedule import reconcile_lock
from mohseni.messaging import GROUPS, delete_many, safe_delete, say, send, user_mention
from mohseni.moderation.actions import do_mute, do_unmute
from mohseni.moderation.responses import punish
from mohseni.moderation.rules import decide, detect, valid_arguments
from mohseni.panel import telegram as panel
from mohseni.storage import db
from mohseni.storage.db import LOCKS
from mohseni.utils import Args

log = logging.getLogger(__name__)
from mohseni.features import extras, fun, owner, profiles
from mohseni.features.stats import _since, range_text, send_long, stats_text
from mohseni.moderation.joins import captcha_cb, on_join, on_left, schedule_captcha
from mohseni.moderation.members import purge_cb
from mohseni.panel.commands import start_private
from mohseni.registry import ALIASES, COMMANDS, HANDLED

_flood: dict[tuple, deque] = defaultdict(deque)
_notified: dict[tuple, float] = {}
_chan_ok: dict[tuple, float] = {}


async def moderate(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg, chat, user = update.effective_message, update.effective_chat, update.effective_user
    if not (msg and chat and user) or chat.type not in GROUPS:
        return
    cfg = db.get_cfg(chat.id)
    db.ensure_chat(chat)

    if filters.StatusUpdate.ALL.check_update(update):  # پیام سیستمی (ورود/خروج/...)
        if cfg["locks"]["service"] and (msg.new_chat_members or msg.left_chat_member):
            await safe_delete(msg)
        return
    if msg.sender_chat or user.is_bot:
        return

    db.touch_user(user)
    if update.edited_message is None:
        db.count_message(chat.id, user.id)
    await fun.track(context, chat, user, msg, update.edited_message is not None)
    if await utils.is_admin(context.bot, chat.id, user.id):
        return
    if db.is_vip(chat.id, user.id):
        return

    hits = detect(msg)
    text = msg.text or msg.caption or ""
    name = user.full_name

    # 1) جوین اجباری
    ch = cfg["fjoin_channel"]
    if cfg["fjoin_on"] and ch and not await in_channel(context.bot, ch, user.id):
        try:  # پیامش پاک نمی‌شه؛ تا عضو کانال نشده سکوت می‌شه
            await do_mute(context.bot, chat.id, user.id, reason="channel membership")
        except TelegramError:
            await safe_delete(msg)
        if time.time() - _notified.get(("j", chat.id, user.id), 0) > 15:
            _notified[("j", chat.id, user.id)] = time.time()
            kb = Kb(
                [
                    [Btn("📢 عضویت در کانال", url=f"https://t.me/{ch.lstrip('@')}")],
                    [Btn("✅ عضو شدم", callback_data=f"fj|{chat.id}|{user.id}")],
                ]
            )
            await send(
                context,
                chat.id,
                utils.report(
                    user_mention(user),
                    f"برای ادامه پیام دادن باید عضو کانال {escape(ch)} بشی.",
                    "بعد از عضو شدن دکمهٔ «عضو شدم» رو بزن.",
                ),
                reply_to=msg.message_id,
                reply_markup=kb,
            )
        raise ApplicationHandlerStop

    # 3) ضد تبچی
    if cfg["tabchi_on"] and hits & {"links", "usernames", "forward"}:
        joined = db.get_join(chat.id, user.id)
        if joined and time.time() - joined < cfg["tabchi_min"] * 60:
            await safe_delete(msg)
            await punish(context, chat.id, user.id, name, "ban", "تبچی (تبلیغ بلافاصله بعد از ورود)")
            raise ApplicationHandlerStop

    key, mode, minutes = decide(msg, cfg)
    if key:
        reason = "کلمهٔ ممنوعه" if key == "words" else f"ارسال «{LOCKS[key]}» ممنوعه"
        deleted = await safe_delete(msg)
        db.audit(chat.id, "auto", "delete", user.id, reason, "ok" if deleted else "failed")
        if mode != "delete":
            await punish(context, chat.id, user.id, name, mode, reason, minutes)
        raise ApplicationHandlerStop

    # 6) ضد اسپم
    if cfg["flood_on"]:
        now = time.time()
        dq = _flood[(chat.id, user.id)]
        h = hash(utils.normalize(text)) if text else None
        dq.append((now, msg.message_id, h))
        while dq and now - dq[0][0] > max(30, cfg["flood_secs"]):
            dq.popleft()
        recent = sum(1 for e in dq if now - e[0] <= cfg["flood_secs"])
        same = sum(1 for e in dq if h is not None and e[2] == h and now - e[0] <= 30)
        if recent > cfg["flood_count"] or same >= 4:
            ids = [
                e[1]
                for e in dq
                if (recent > cfg["flood_count"] and now - e[0] <= cfg["flood_secs"])
                or (same >= 4 and e[2] == h and now - e[0] <= 30)
            ]
            dq.clear()
            deleted = await delete_many(context.bot, chat.id, ids)
            db.audit(chat.id, "auto", "delete", user.id, "flood", "ok" if deleted else "failed")
            if cfg["flood_action"] != "delete":
                await punish(
                    context,
                    chat.id,
                    user.id,
                    name,
                    cfg["flood_action"],
                    "ارسال پیام پشت‌سرهم (اسپم)",
                    cfg["flood_mute_min"],
                )
            raise ApplicationHandlerStop


async def in_channel(bot, ch: str, uid: int) -> bool:
    """عضویت کاربر در کانال (2 دقیقه کش می‌شه). اگه نتونیم چک کنیم، مسدود نمی‌کنیم."""
    if _chan_ok.get((ch, uid), 0) > time.time():
        return True
    try:
        m = await bot.get_chat_member(ch, uid)
    except TelegramError:
        return True
    ok = m.status in (S.MEMBER, S.ADMINISTRATOR, S.OWNER) or (m.status == S.RESTRICTED and m.is_member)
    if ok:
        _chan_ok[(ch, uid)] = time.time() + 120
    return ok


async def fjoin_cb(update, context):
    q = update.callback_query
    _, chat_id, uid = q.data.split("|")
    if not q.message or q.message.chat.id != int(chat_id) or q.from_user.id != int(uid):
        return await q.answer("این دکمه برای تو نیست 🙂", show_alert=True)
    ch = db.get_cfg(int(chat_id))["fjoin_channel"]
    last = db.q(
        "SELECT action,reason FROM audit WHERE chat_id=? AND target=? AND action IN ('unmute','mute') AND result='ok' ORDER BY id DESC LIMIT 1",
        (int(chat_id), int(uid)),
    ).fetchone()
    if last != ("mute", "channel membership"):
        return await q.answer("Expired")
    if await in_channel(context.bot, ch, q.from_user.id):
        try:
            await do_unmute(context.bot, int(chat_id), q.from_user.id)
        except TelegramError:
            return await q.answer("Try again · دوباره تلاش کنید")
        await q.answer("✅ تأیید شد، می‌تونی پیام بدی")
        await safe_delete(q.message)
    else:
        await q.answer("هنوز عضو کانال نشدی ❌", show_alert=True)


async def approved_guard(update, context):
    """ربات فقط توی گروه‌هایی کار می‌کنه که صاحبش تأیید کرده؛ بقیه رو بی‌صدا نادیده می‌گیره"""
    chat = update.effective_chat
    db.current_chat.set(chat.id if chat else None)
    if (
        chat is None
        or chat.type not in GROUPS
        or update.my_chat_member is not None
        or db.is_approved(chat.id)
    ):
        return
    if fun.is_owner(update.effective_user):  # حضور صاحب ربات = تأیید
        db.approve(chat.id)
        return
    await owner.on_unapproved(update, context)
    raise ApplicationHandlerStop


async def on_my_status(update, context):
    c = update.my_chat_member
    if c.chat.type not in GROUPS:
        return
    db.ensure_chat(c.chat)
    old, new = c.old_chat_member.status, c.new_chat_member.status
    if new in (S.LEFT, S.BANNED):
        db.unapprove(c.chat.id)
        return
    if old in (S.LEFT, S.BANNED) and new in (S.MEMBER, S.ADMINISTRATOR):
        if not await owner.on_bot_added(
            context, c.chat, c.from_user
        ):  # گروه تأییدنشده → فقط به صاحب خبر می‌دیم
            return
        await send(
            context,
            c.chat.id,
            "👋 سلام! من ربات مدیریت گروهم.\n"
            "برای راه‌اندازی مرحله‌ای /setup را بزنید.\n1) منو <b>ادمین</b> کن (حذف پیام، محدود کردن اعضا، پین، افزودن ادمین).\n"
            "2) توی گروه بنویس <b>تنظیمات</b> تا پنل مدیریت برات باز بشه.\n"
            "3) برای راهنما بنویس <b>/help</b>",
        )


async def router(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.message  # فقط پیام‌های جدید (نه ویرایش‌ها)
    if (
        not msg
        or not msg.text
        or not update.effective_user
        or msg.sender_chat
        or update.effective_user.is_bot
    ):
        return
    text = msg.text.strip()
    toks = text.split()
    if not toks:
        return
    name, k, slash = None, 0, False
    if toks[0].startswith("/"):
        c, _, who = toks[0][1:].partition("@")
        if who and who.lower() != (context.bot.username or "").lower():
            return
        name, k, slash = c.lower(), 1, True
    else:
        if len(text) > 300:
            return
        ntoks = [utils.normalize(t) for t in toks]
        for atoks, n in ALIASES:
            if ntoks[: len(atoks)] == atoks:
                name, k = n, len(atoks)
                break
    if name not in COMMANDS:
        return
    HANDLED[update.update_id] = time.time()  # fun.on_text این پیام رو دوباره جواب نده
    fn, right = COMMANDS[name]
    if right and not await utils.actor_can(update, context, right):
        return
    raw = text.split(None, k)[k] if len(toks) > k else ""
    if right and not valid_arguments(name, raw, bool(msg.reply_to_message)):
        if slash:
            await say(update, context, "Invalid arguments. /help · پارامترهای دستور صحیح نیست.")
        return
    if right:
        context.moderator = update.effective_user.id
    await fun.note_command(update, context, name)
    await fn(update, context, Args(toks[k:], raw, slash, " ".join(toks[:k])))


# ═════════════════════════ کارهای زمان‌بندی‌شده ═════════════════════════
async def tick(context: ContextTypes.DEFAULT_TYPE):
    """هر دقیقه: قفل خودکار، گزارش روزانه، تمیزکاری حافظه"""
    now = utils.now_local()
    cur, day = now.hour * 60 + now.minute, utils.today()
    for chat_id in db.all_chat_ids():
        if not db.is_approved(chat_id):
            continue
        db.current_chat.set(chat_id)
        cfg = db.get_cfg(chat_id)
        try:
            notice = await reconcile_lock(context.bot, chat_id, cfg, now)
            if notice:
                await send(context, chat_id, notice)
            if (
                cfg["report_on"]
                and cfg["report_last"] != day
                and 0 <= cur - utils.hm_to_min(cfg["report_time"]) < 10
            ):
                if cfg["report_kind"] == "weekly":
                    if now.weekday() == 4:  # جمعه
                        cfg["report_last"] = day
                        db.save_cfg(chat_id)
                        await send_long(context, chat_id, range_text(chat_id, _since(6), "گزارش هفتگی"))
                else:
                    cfg["report_last"] = day
                    db.save_cfg(chat_id)
                    if cfg["report_kind"] == "all":
                        await send_long(context, chat_id, stats_text(chat_id, None, "گزارش کل"))
                    else:
                        await send_long(context, chat_id, stats_text(chat_id, day, "گزارش امروز"))
        except TelegramError as e:
            log.warning("tick error in %s: %s", chat_id, e)
        try:
            await fun.tick_chat(context, chat_id, cfg, now, cur, day)
        except Exception:  # noqa: BLE001 — خطای یه گروه نباید tick بقیه رو خراب کنه
            log.exception("fun tick error in %s", chat_id)
    db.current_chat.set(None)
    t = time.time()
    for k in [k for k, v in HANDLED.items() if t - v > 120]:
        del HANDLED[k]
    for k in [k for k, v in _flood.items() if not v or t - v[-1][0] > 60]:
        del _flood[k]
    for k in [k for k, v in _notified.items() if t - v > 120]:
        del _notified[k]


STALE_SECS = 120  # پیام‌های قدیمی‌تر از این (مثلاً بعد از قطعی اینترنت) نادیده گرفته می‌شن


async def stale_guard(update, context):
    m = update.message or update.edited_message
    if m is not None:
        ts = m.edit_date if update.edited_message is not None and m.edit_date else m.date
        if ts and time.time() - ts.timestamp() > STALE_SECS:
            raise ApplicationHandlerStop


async def post_init(app):
    app.job_queue.run_repeating(tick, interval=60, first=10)
    for chat_id, uid, _msg, expires in db.captcha_all():  # کپچاهای نیمه‌کاره بعد از ریستارت
        if not db.is_approved(chat_id):
            continue
        schedule_captcha(app.job_queue, chat_id, uid, int(expires - time.time()))
    me = await app.bot.get_me()
    log.info("ربات @%s بالا اومد ✅", me.username)


async def on_error(update, context):
    log.error("خطا در پردازش آپدیت", exc_info=context.error)


async def shutdown(_app):
    db.close()


def build_app(token: str, request=None):
    from mohseni.features.controls import control_cb, register

    register()
    fun.setup()  # دستورهای سرگرمی رو ثبت کن (قبل از مرتب‌سازی عبارت‌ها)
    ALIASES.sort(key=lambda x: -len(x[0]))  # عبارت‌های بلندتر اول (مثلاً «حذف اخطار» قبل از «حذف»)
    builder = ApplicationBuilder().token(token).post_init(post_init).post_shutdown(shutdown)
    if request is not None:  # فقط برای تست
        builder = builder.request(request)
    app = builder.build()
    app.add_handler(MessageHandler(filters.ChatType.GROUPS, moderate), group=-1)
    app.add_handler(MessageHandler(filters.StatusUpdate.NEW_CHAT_MEMBERS, on_join))
    app.add_handler(MessageHandler(filters.StatusUpdate.LEFT_CHAT_MEMBER, on_left))
    app.add_handler(ChatMemberHandler(on_my_status, ChatMemberHandler.MY_CHAT_MEMBER))
    app.add_handler(CommandHandler(["start", "help"], start_private, filters=filters.ChatType.PRIVATE))
    app.add_handler(CallbackQueryHandler(control_cb, pattern=r"^ctl\|"))
    app.add_handler(CallbackQueryHandler(panel.on_callback, pattern=r"^s\|"))
    app.add_handler(CallbackQueryHandler(captcha_cb, pattern=r"^cp\|"))
    app.add_handler(TypeHandler(Update, stale_guard), group=-3)
    app.add_handler(TypeHandler(Update, approved_guard), group=-4)
    app.add_handler(CallbackQueryHandler(fjoin_cb, pattern=r"^fj\|"))
    app.add_handler(CallbackQueryHandler(purge_cb, pattern=r"^pg\|"))
    app.add_handler(CallbackQueryHandler(profiles.name_cb, pattern=r"^nm\|"))
    app.add_handler(CallbackQueryHandler(fun.ship_cb, pattern=r"^sh\|"))
    app.add_handler(CallbackQueryHandler(extras.game_cb, pattern=r"^gm\|"))
    app.add_handler(CallbackQueryHandler(owner.approve_cb, pattern=r"^ap\|"))
    app.add_handler(
        MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, owner.owner_private),
        group=3,
    )
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.Document.ALL, fun.on_document), group=3)
    app.add_handler(CallbackQueryHandler(owner.secret_cb, pattern=r"^h\|"))
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT, router), group=1)
    app.add_handler(MessageHandler(filters.ChatType.GROUPS & filters.TEXT, fun.on_text), group=2)
    app.add_error_handler(on_error)
    return app


def main():
    config.configure_logs()
    token = os.getenv("BOT_TOKEN")
    if not utils.OWNER_IDS:
        raise SystemExit("Set numeric OWNER_IDS in .env · شناسه عددی مالک را تنظیم کنید.")
    if not token or token.startswith("your_"):
        raise SystemExit("BOT_TOKEN تنظیم نشده. فایل .env.example رو کپی کن به .env و توکن رو بذار.")
    db.init()
    app = build_app(token)
    app.run_polling(
        allowed_updates=[
            UpdateType.MESSAGE,
            UpdateType.EDITED_MESSAGE,
            UpdateType.CALLBACK_QUERY,
            UpdateType.MY_CHAT_MEMBER,
        ],
        drop_pending_updates=True,
    )


if __name__ == "__main__":
    main()
