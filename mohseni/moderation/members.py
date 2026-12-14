import logging
import time
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.jobs.schedule import reconcile_lock
from mohseni.messaging import (
    ANON_ADMIN_ID,
    announce,
    delete_many,
    fail,
    mention,
    mention_uids,
    safe_delete,
    say,
    send,
)
from mohseni.moderation.actions import do_ban, do_mute, do_unban, do_unmute
from mohseni.moderation.responses import _tmid, react, t_ban, t_mute, t_unban, t_unmute, warn_user
from mohseni.registry import cmd
from mohseni.storage import db
from mohseni.utils import Args, fa, fmt_dur

log = logging.getLogger(__name__)


async def target(update, context, a: Args, allow_admin=False, self_default=False):
    """پیدا کردن کاربر هدف → (uid, name, بقیه‌ی آرگومان‌ها) یا None"""
    msg = update.effective_message
    uid = name = None
    rest = list(a.list)
    r = msg.reply_to_message
    ments = mention_uids(msg)  # کسایی که توی خودِ پیام دستور تگ شدن (@یوزرنیم یا منشن)
    if ments:
        uid, name = ments[0], db.user_name(ments[0]) or str(ments[0])
        rest = [x for x in a.list if not x.startswith("@")]
    elif r and r.from_user and r.from_user.id == context.bot.id and mention_uids(r):
        # روی پیامی ریپلای زده که ربات فرستاده و چند نفر توش تگ شدن (مثل شیپ/تگ) → همون آدم‌ها هدف‌ان
        uid, name = mention_uids(r)[0], db.user_name(mention_uids(r)[0]) or str(mention_uids(r)[0])
    elif r and r.from_user:
        uid, name = r.from_user.id, r.from_user.full_name
    elif a.list:
        x = a.list[0]
        if x.lstrip("-").isdigit():
            uid, name = int(x), db.user_name(int(x)) or x
            rest = a.list[1:]
        elif x.startswith("@"):
            row = db.by_username(x)
            if row:
                uid, name = row
            rest = a.list[1:]
    elif self_default and update.effective_user:
        uid, name = update.effective_user.id, update.effective_user.full_name
    if uid is None:
        if a.slash:
            await say(
                update,
                context,
                "Reply to a member or specify their numeric ID. /help"
                if db.get_cfg(msg.chat_id)["language"] == "en"
                else "↩️ روی پیام کاربر ریپلای کن یا آیدی عددی بنویس.",
            )
        return None
    if uid == context.bot.id:
        await say(update, context, "😅 من؟! نه ممنون.")
        return None
    if not allow_admin and (
        uid == ANON_ADMIN_ID or await utils.is_admin(context.bot, update.effective_chat.id, uid)
    ):
        await say(
            update,
            context,
            "Admins are protected."
            if db.get_cfg(msg.chat_id)["language"] == "en"
            else "🛡 روی ادمین‌ها نمی‌تونم این کار رو انجام بدم.",
        )
        return None
    return uid, name, rest


# ── مدیریت اعضا ──
@cmd("ban", ["بن", "بنش", "دکتر اینو بن کن", "محسنی اینو بن کن"], "can_restrict_members")
async def c_ban(update, context, a):
    t = await target(update, context, a)
    if not t:
        return
    uid, name, rest = t
    secs = utils.parse_duration(" ".join(rest))
    try:
        await do_ban(context.bot, update.effective_chat.id, uid, secs, actor=update.effective_user.id)
    except TelegramError as e:
        return await fail(update, context, e)
    await announce(
        context,
        update.effective_chat.id,
        t_ban(update.effective_chat.id, mention(uid, name), secs, alias=a.alias),
        reply_to=update.effective_message.message_id,
    )
    await react(context.bot, update.effective_chat.id, _tmid(update), "😈")


@cmd("unban", ["رفع بن", "حذف بن", "آنبن", "انبن"], "can_restrict_members")
async def c_unban(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if not t:
        return
    try:
        await do_unban(context.bot, update.effective_chat.id, t[0], actor=update.effective_user.id)
    except TelegramError as e:
        return await fail(update, context, e)
    await announce(
        context,
        update.effective_chat.id,
        t_unban(update.effective_chat.id, mention(t[0], t[1]), a.alias),
        reply_to=update.effective_message.message_id,
    )
    await react(context.bot, update.effective_chat.id, _tmid(update), "🤝")


@cmd("kick", ["اخراج", "کیک"], "can_restrict_members")
async def c_kick(update, context, a):
    t = await target(update, context, a)
    if t:
        from mohseni.features.controls import confirm

        await confirm(update, context, "kick", t[0], mention(t[0], t[1]))


@cmd("mute", ["سکوت", "میوت", "ساکت", "ببند"], "can_restrict_members")
async def c_mute(update, context, a):
    t = await target(update, context, a)
    if not t:
        return
    uid, name, rest = t
    secs = utils.parse_duration(" ".join(rest))
    try:
        await do_mute(context.bot, update.effective_chat.id, uid, secs, actor=update.effective_user.id)
    except TelegramError as e:
        return await fail(update, context, e)
    await announce(
        context,
        update.effective_chat.id,
        t_mute(update.effective_chat.id, mention(uid, name), secs, alias=a.alias),
        reply_to=update.effective_message.message_id,
    )
    await react(context.bot, update.effective_chat.id, _tmid(update), "🤡")


@cmd("unmute", ["رفع سکوت", "حذف سکوت", "آزاد", "ازاد"], "can_restrict_members")
async def c_unmute(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if not t:
        return
    try:
        await do_unmute(context.bot, update.effective_chat.id, t[0], actor=update.effective_user.id)
    except TelegramError as e:
        return await fail(update, context, e)
    await announce(
        context,
        update.effective_chat.id,
        t_unmute(update.effective_chat.id, mention(t[0], t[1]), a.alias),
        reply_to=update.effective_message.message_id,
    )
    await react(context.bot, update.effective_chat.id, _tmid(update), "🕊")


@cmd("warn", ["اخطار", "گستاخ", "گستاخی"], "can_restrict_members")
async def c_warn(update, context, a):
    t = await target(update, context, a)
    if t:
        await warn_user(
            context,
            update.effective_chat.id,
            t[0],
            t[1],
            " ".join(t[2]),
            reply_to=update.effective_message.message_id,
            alias=a.alias,
        )
        await react(context.bot, update.effective_chat.id, _tmid(update), "🤨")


@cmd("unwarn", ["حذف اخطار", "رفع اخطار"], "can_restrict_members")
async def c_unwarn(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if t:
        n = db.dec_warn(update.effective_chat.id, t[0])
        db.audit(update.effective_chat.id, update.effective_user.id, "unwarn", t[0], reason="manual")
        await say(
            update, context, utils.report(mention(t[0], t[1]), f"یک اخطار حذف شد. [ {fa(n)} ] اخطار دارید.")
        )


@cmd("resetwarns", ["ریست اخطار", "پاک کردن اخطار"], "can_restrict_members")
async def c_resetwarns(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if t:
        db.reset_warns(update.effective_chat.id, t[0])
        db.audit(update.effective_chat.id, update.effective_user.id, "resetwarns", t[0], reason="manual")
        await say(update, context, utils.report(mention(t[0], t[1]), "اخطارها صفر شد."))


@cmd("warns", ["اخطارها", "اخطار ها"], "any")
async def c_warns(update, context, a):
    t = await target(update, context, a, allow_admin=True, self_default=True)
    if t:
        mx = db.get_cfg(update.effective_chat.id)["warn_max"]
        await say(
            update,
            context,
            utils.report(
                mention(t[0], t[1]),
                f"اخطارها: [ {fa(db.get_warns(update.effective_chat.id, t[0]))}/{fa(mx)} ]",
            ),
        )


@cmd("promote", ["تنظیم ادمین", "ارتقا"], "can_promote_members")
async def c_promote(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if not t:
        return
    full = any(x.lower() in ("full", "کامل") for x in t[2])
    try:
        await context.bot.promote_chat_member(
            update.effective_chat.id,
            t[0],
            can_delete_messages=True,
            can_restrict_members=True,
            can_pin_messages=True,
            can_invite_users=True,
            can_manage_video_chats=True,
            can_change_info=full,
            can_promote_members=full,
            can_manage_tags=full,
        )
        db.audit(update.effective_chat.id, update.effective_user.id, "promote", t[0], reason="manual")
    except TelegramError as e:
        db.audit(
            update.effective_chat.id,
            update.effective_user.id,
            "promote",
            t[0],
            reason="manual",
            result="failed",
        )
        return await fail(update, context, e)
    utils.forget_admins(update.effective_chat.id)
    await announce(
        context,
        update.effective_chat.id,
        utils.report(mention(t[0], t[1]), "ادمین شد" + (" (دسترسی کامل)." if full else ".")),
        reply_to=update.effective_message.message_id,
    )


@cmd("demote", ["عزل", "حذف ادمین"], "can_promote_members")
async def c_demote(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if not t:
        return
    try:
        await context.bot.promote_chat_member(
            update.effective_chat.id,
            t[0],
            can_delete_messages=False,
            can_restrict_members=False,
            can_pin_messages=False,
            can_invite_users=False,
            can_manage_video_chats=False,
            can_change_info=False,
            can_promote_members=False,
            can_manage_tags=False,
            can_post_messages=False,
            can_edit_messages=False,
            is_anonymous=False,
        )
        db.audit(update.effective_chat.id, update.effective_user.id, "demote", t[0], reason="manual")
    except TelegramError as e:
        db.audit(
            update.effective_chat.id,
            update.effective_user.id,
            "demote",
            t[0],
            reason="manual",
            result="failed",
        )
        return await fail(update, context, e)
    utils.forget_admins(update.effective_chat.id)
    await announce(
        context,
        update.effective_chat.id,
        utils.report(mention(t[0], t[1]), "از ادمینی برداشته شد."),
        reply_to=update.effective_message.message_id,
    )


@cmd("label", ["تنظیم لقب", "برچسب"], "can_promote_members")
async def c_label(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if not t:
        return
    uid, name, rest = t
    tag = " ".join(rest)[:16]
    chat_id = update.effective_chat.id
    try:
        if uid in await utils.admins_of(context.bot, chat_id):
            await context.bot.set_chat_administrator_custom_title(chat_id, uid, tag)
        else:
            await context.bot.set_chat_member_tag(chat_id, uid, tag or None)
        db.audit(update.effective_chat.id, update.effective_user.id, "label", t[0], reason="manual")
    except TelegramError as e:
        db.audit(
            update.effective_chat.id,
            update.effective_user.id,
            "label",
            t[0],
            reason="manual",
            result="failed",
        )
        return await fail(update, context, e)
    await say(
        update,
        context,
        utils.report(mention(uid, name), f"لقب: «{escape(tag)}»" if tag else "لقب برداشته شد."),
    )


# ── پیام‌ها ──
@cmd("pin", ["پین", "سنجاق"], "can_pin_messages")
async def c_pin(update, context, a):
    r = update.effective_message.reply_to_message
    if not r:
        return await say(update, context, "↩️ روی پیامی که می‌خوای پین بشه ریپلای کن.")
    try:
        await context.bot.pin_chat_message(update.effective_chat.id, r.message_id)
        db.audit(update.effective_chat.id, update.effective_user.id, "pin", None, reason="manual")
    except TelegramError as e:
        db.audit(
            update.effective_chat.id, update.effective_user.id, "pin", None, reason="manual", result="failed"
        )
        await fail(update, context, e)


@cmd("unpin", ["حذف پین", "برداشتن پین", "حذف سنجاق"], "can_pin_messages")
async def c_unpin(update, context, a):
    r = update.effective_message.reply_to_message
    try:
        await context.bot.unpin_chat_message(update.effective_chat.id, r.message_id if r else None)
        db.audit(update.effective_chat.id, update.effective_user.id, "unpin", None, reason="manual")
    except TelegramError as e:
        db.audit(
            update.effective_chat.id,
            update.effective_user.id,
            "unpin",
            None,
            reason="manual",
            result="failed",
        )
        await fail(update, context, e)


BULK_MAX = 2000


async def ask_bulk_delete(update, context, n):
    """«حذف 200» → اول تأیید می‌گیریم، بعد آخرین n پیام پاک می‌شه"""
    chat, user = update.effective_chat, update.effective_user
    n = max(1, min(n, BULK_MAX))
    uid = 0 if user.id == ANON_ADMIN_ID else user.id  # ادمین ناشناس: هر ادمینِ دارای دسترسی می‌تونه تأیید کنه
    kb = Kb(
        [
            [
                Btn(
                    "✅ بله، پاک کن",
                    callback_data=f"pg|{chat.id}|{uid}|{n}|{update.effective_message.message_id}",
                ),
                Btn("❌ لغو", callback_data=f"pg|{chat.id}|{uid}|0|0"),
            ]
        ]
    )
    await send(
        context,
        chat.id,
        f"⚠️ <b>تأیید حذف</b>\nآخرین <b>{fa(n)}</b> پیام پاک بشه؟\n"
        "این کار برگشت نداره. (پیام‌های قدیمی‌تر از 48 ساعت رو تلگرام اجازه حذف نمی‌ده)",
        ttl=120,
        reply_markup=kb,
    )


async def purge_cb(update, context):
    q = update.callback_query
    _, chat_id, uid, n, anchor = q.data.split("|")
    chat_id, uid, n, anchor = int(chat_id), int(uid), int(n), int(anchor)
    if (
        q.message is None
        or q.message.chat.id != chat_id
        or uid not in (0, q.from_user.id)
        or not await utils.can(context.bot, chat_id, q.from_user.id, "can_delete_messages")
    ):
        return await q.answer("این دکمه فقط برای ادمینی هست که دستور رو داده.", show_alert=True)
    if n == 0:
        await q.answer("لغو شد.")
        return await safe_delete(q.message)
    await q.answer("در حال پاک کردن…")
    ok = await delete_many(context.bot, chat_id, range(max(anchor - n, 1), anchor + 1))
    db.audit(chat_id, q.from_user.id, "purge", reason=f"requested {n}", result="ok" if ok else "failed")
    await safe_delete(q.message)
    await send(context, chat_id, f"🧹 {fa(n)} پیام پاک شد." if ok else "حذف کامل نشد. /audit")


@cmd("del", ["حذف"], "can_delete_messages")
async def c_del(update, context, a):
    msg = update.effective_message
    n = next((int(x.translate(utils.FA2EN)) for x in a.list if x.translate(utils.FA2EN).isdigit()), None)
    if n and not msg.reply_to_message:
        return await ask_bulk_delete(update, context, n)
    if msg.reply_to_message:
        ok = await safe_delete(msg.reply_to_message)
        db.audit(
            msg.chat_id, update.effective_user.id, "delete", reason="reply", result="ok" if ok else "failed"
        )
    await safe_delete(msg)


@cmd("purge", ["پاکسازی"], "can_delete_messages")
async def c_purge(update, context, a):
    msg = update.effective_message
    n = next((int(x.translate(utils.FA2EN)) for x in a.list if x.translate(utils.FA2EN).isdigit()), None)
    if msg.reply_to_message:
        first = msg.reply_to_message.message_id
    elif n:
        first = msg.message_id - min(n, 300)
    else:
        return await say(
            update, context, "↩️ روی اولین پیامی که می‌خوای پاک بشه ریپلای کن، یا تعداد رو بنویس: پاکسازی 50"
        )
    await ask_bulk_delete(update, context, max(1, min(1000, msg.message_id - first)))


@cmd("lockgroup", ["قفل گروه", "بستن گروه"], "can_restrict_members")
async def c_lockgroup(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    secs = utils.parse_duration(" ".join(a.list))  # «قفل گروه 30» = 30 دیقه
    try:
        await utils.lock_group(context.bot, cid, cfg)
    except TelegramError as e:
        return await fail(update, context, e)
    cfg["manual_lock"] = True
    cfg["lock_until"] = int(time.time() + secs) if secs else 0
    db.audit(cid, update.effective_user.id, "lock", reason=str(secs or "manual"))
    db.save_cfg(cid)
    if cfg["language"] == "en":
        return await announce(
            context, cid, "Group locked." if not secs else f"Group locked for {secs // 60} min."
        )
    await announce(
        context,
        cid,
        f"🔒 گروه {fmt_dur(secs)} قفل شد." if secs else "🔒 گروه قفل شد؛ فقط ادمین‌ها می‌تونن پیام بدن.",
        reply_to=update.effective_message.message_id,
    )


@cmd(
    "unlockgroup",
    ["باز کردن گروه", "بازکردن گروه", "بازگروه", "حذف قفل گروه", "حذف قفل"],
    "can_restrict_members",
)
async def c_unlockgroup(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    try:
        cfg["manual_lock"] = False
        cfg["lock_until"] = 0
        await reconcile_lock(context.bot, cid, cfg, utils.now_local())
    except TelegramError as e:
        return await fail(update, context, e)
    cfg["lock_until"] = 0
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "unlock")
    if cfg["group_locked"]:
        return await say(update, context, "قفل شبانه هنوز فعال است.")
    await announce(
        context,
        cid,
        "Group unlocked." if cfg["language"] == "en" else "🔓 گروه باز شد.",
        reply_to=update.effective_message.message_id,
    )


# ── کاربران ویژه ──
@cmd("vip", ["تنظیم ویژه", "کاربر ویژه"], "can_restrict_members")
async def c_vip(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if t:
        db.add_vip(update.effective_chat.id, t[0])
        db.audit(update.effective_chat.id, update.effective_user.id, "vip", t[0], reason="manual")
        await say(
            update,
            context,
            utils.report(mention(t[0], t[1]), "کاربر ویژه شد.", "از قفل‌ها، اسپم و فیلترها معافه."),
        )


@cmd("unvip", ["حذف ویژه", "حذف تنظیم ویژه"], "can_restrict_members")
async def c_unvip(update, context, a):
    t = await target(update, context, a, allow_admin=True)
    if t:
        db.del_vip(update.effective_chat.id, t[0])
        db.audit(update.effective_chat.id, update.effective_user.id, "unvip", t[0], reason="manual")
        await say(update, context, utils.report(mention(t[0], t[1]), "از کاربران ویژه حذف شد."))


@cmd("vips", ["لیست ویژه", "ویژه ها"], "any")
async def c_vips(update, context, a):
    rows = db.list_vips(update.effective_chat.id)
    await say(
        update,
        context,
        "⭐️ <b>کاربران ویژه</b>\n" + ("\n".join(f"• {mention(u, n)}" for u, n in rows) or "خالیه"),
    )
