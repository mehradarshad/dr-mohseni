"""Group setup, reversible moderation and member data controls."""

import secrets
import time
from datetime import datetime
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.integrations import ai
from mohseni.moderation.actions import do_kick, undo
from mohseni.moderation.rules import preview
from mohseni.storage import db

_pending = {}


def tr(cid, fa, en):
    return en if db.get_cfg(cid)["language"] == "en" else fa


async def confirm(update, context, action, target, label):
    from mohseni.messaging import say

    cid = update.effective_chat.id
    now = time.monotonic()
    for k in [k for k, v in _pending.items() if v[0] < now]:
        _pending.pop(k, None)
    key = secrets.token_urlsafe(10)
    _pending[key] = (now + 90, cid, update.effective_user.id, action, target)
    title = {
        "kick": ("اخراج کاربر", "Kick member"),
        "forget": ("حذف داده‌های من", "Erase my data"),
        "undo": ("برگرداندن اقدام", "Undo action"),
    }[action]
    await say(
        update,
        context,
        f"{tr(cid, *title)} · {label}?",
        ttl=90,
        reply_markup=Kb(
            [
                [
                    Btn(tr(cid, "تأیید", "Confirm"), callback_data=f"ctl|yes|{key}"),
                    Btn(tr(cid, "لغو", "Cancel"), callback_data=f"ctl|no|{key}"),
                ]
            ]
        ),
    )


async def control_cb(update, context):
    from mohseni.features import profiles

    q = update.callback_query
    _, choice, key = q.data.split("|")
    cid, uid = update.effective_chat.id, q.from_user.id
    if choice == "setup":
        if not await utils.can(context.bot, cid, uid):
            return await q.answer("Admins only", show_alert=True)
        await q.answer()
        return await wizard(update, context, key)
    item = _pending.get(key)
    if not item or item[0] < time.monotonic() or item[1:3] != (cid, uid):
        return await q.answer("Invalid or expired · نامعتبر", show_alert=True)
    _, _, _, action, target = _pending.pop(key)
    if choice != "yes":
        await q.answer()
        return await q.edit_message_text(tr(cid, "لغو شد.", "Cancelled."))
    if action != "forget" and not await utils.can(context.bot, cid, uid, "can_restrict_members"):
        return await q.answer("Permission denied", show_alert=True)
    await q.answer()
    try:
        if action == "kick":
            if target == context.bot.id or await utils.is_admin(context.bot, cid, target):
                return await q.edit_message_text("Protected · امکان اخراج وجود ندارد")
            await do_kick(context.bot, cid, target, actor=uid)
        elif action == "undo":
            if not await undo(context.bot, cid, target, uid):
                return await q.edit_message_text(
                    tr(cid, "این اقدام دیگر قابل برگشت نیست.", "Action no longer active.")
                )
        elif action == "forget":
            db.forget_profile(cid, uid)
            ai.clear(cid)
            for k, entry in list(profiles._pend_names.items()):
                if entry["chat"] == cid and entry["uid"] == uid:
                    profiles._pend_names.pop(k, None)
        await q.edit_message_text(tr(cid, "انجام شد ✅", "Done ✅"))
    except TelegramError:
        await q.edit_message_text(
            tr(cid, "عملیات ناموفق بود. دسترسی ربات را بررسی کنید.", "Failed. Check bot permissions.")
        )


async def wizard(update, context, step="permissions"):
    from mohseni.messaging import send

    cid = update.effective_chat.id

    def button(fa, en, value):
        return Btn(tr(cid, fa, en), callback_data="ctl|setup|" + value)

    if step == "permissions":
        try:
            member = await context.bot.get_chat_member(cid, context.bot.id)
        except TelegramError:
            member = None
        lines = [tr(cid, "۱ از ۳ · بررسی دسترسی‌ها", "1 of 3 · Check permissions")]
        for perm, fa, en in (
            ("can_delete_messages", "حذف پیام", "Delete messages"),
            ("can_restrict_members", "محدودیت عضو", "Restrict members"),
            ("can_pin_messages", "سنجاق پیام", "Pin messages"),
        ):
            lines.append(("✓ " if getattr(member, perm, False) else "○ ") + tr(cid, fa, en))
        text = "\n".join(lines)
        kb = [[button("بررسی مجدد", "Refresh", "permissions"), button("زبان", "Language", "language")]]
    elif step == "language":
        text = "۲ از ۳ · زبان / 2 of 3 · Language"
        kb = [[button("فارسی", "فارسی", "fa"), button("English", "English", "en")]]
    elif step in ("fa", "en"):
        db.get_cfg(cid)["language"] = step
        db.save_cfg(cid)
        text = tr(cid, "۳ از ۳ · لحن پاسخ را انتخاب کنید", "3 of 3 · Choose a voice")
        kb = [
            [
                button("رسمی", "Formal", "formal"),
                button("دوستانه", "Friendly", "friendly"),
                button("دکتر محسنی", "Doctor", "doctor"),
            ]
        ]
    elif step in ("formal", "friendly", "doctor"):
        db.get_cfg(cid).update(persona=step, f_tone=step == "doctor")
        db.save_cfg(cid)
        db.audit(cid, update.effective_user.id, "setup", reason=step)
        text = tr(
            cid,
            "تنظیمات ذخیره شد. /settings برای مدیریت، /privacy برای کنترل داده‌ها",
            "Ready. Use /settings for moderation and /privacy for data controls.",
        )
        kb = [[Btn(tr(cid, "تنظیمات", "Settings"), callback_data=f"s|{cid}|m|main|")]]
    else:
        return
    if update.callback_query:
        from telegram.error import BadRequest

        try:
            return await update.callback_query.edit_message_text(text, reply_markup=Kb(kb))
        except BadRequest:
            return
    await send(context, cid, text, reply_markup=Kb(kb))


def register():
    from mohseni import registry as bot
    from mohseni.messaging import say, send

    if "setup" in bot.COMMANDS:
        return

    @bot.cmd("setup", ["راه اندازی", "راه‌اندازی"], "any")
    async def setup(update, context, a):
        await wizard(update, context)

    @bot.cmd("language", ["زبان ربات"], "any")
    async def language(update, context, a):
        cid = update.effective_chat.id
        if a.raw not in ("fa", "en"):
            return await say(update, context, "/language fa · /language en")
        db.get_cfg(cid)["language"] = a.raw
        db.save_cfg(cid)
        await say(update, context, tr(cid, "زبان فارسی شد.", "English enabled."))

    @bot.cmd("preview", ["پیش نمایش", "پیش‌نمایش"], "any")
    async def preview_command(update, context, a):
        cid = update.effective_chat.id
        sample = a.raw or getattr(update.message.reply_to_message, "text", None)
        if not sample:
            return await say(update, context, "/preview example.org")
        result = preview(sample, db.get_cfg(cid))
        await say(
            update,
            context,
            tr(cid, "آزمایش فیلترهای متن", "Text filter preview")
            + f" · {result['rule'] or '—'} → {result['action']}",
        )

    @bot.cmd("privacy", ["حریم خصوصی"])
    async def privacy(update, context, a):
        cid = update.effective_chat.id
        cfg = db.get_cfg(cid)
        info = tr(
            cid,
            "نام، پروفایل اختیاری، فعالیت و امتیاز تا حذف ذخیره می‌شوند. تصمیم‌های مدیریتی جدا می‌مانند. با فعال شدن AI، حداکثر ۱۰ پیام اخیر و نام فرستنده برای پاسخ و خلاصه به Gemini یا Groq می‌روند. خاموش کردن، حافظه را پاک می‌کند.",
            "Names, optional profiles, activity and scores stay until erased. Moderation records remain. When AI is on, up to 10 recent messages and sender names may go to Gemini or Groq for replies and summaries. Disabling clears memory.",
        )
        await say(
            update,
            context,
            info
            + f"\nAI {'✓' if cfg['f_ai'] else '○'} · Word count {'✓' if cfg['count_words'] else '○'}\n/mydata · /forget",
        )

    @bot.cmd("mydata", ["داده های من", "داده‌های من"])
    async def mydata(update, context, a):
        cid, uid = update.effective_chat.id, update.effective_user.id
        data = {
            "Group": db.chat_title(cid),
            "Account": uid,
            "Name": db.user_name(uid),
            "Aliases": db.get_names(cid, uid),
            "Birth": db.get_birth(cid, uid),
            "Gender": db.get_gender(cid, uid),
            "Messages": db.user_stats(cid, uid),
            "Points": db.user_points(cid, uid),
            "Word count": db.q(
                "SELECT coalesce(sum(n),0) FROM wordcount WHERE chat_id=? AND user_id=?", (cid, uid)
            ).fetchone()[0],
        }
        sent = await send(context, uid, "\n".join(f"{k} · {escape(str(v))}" for k, v in data.items()))
        if not sent:
            await say(
                update, context, tr(cid, "ابتدا در پیوی /start را بزنید.", "Send /start in private first.")
            )

    @bot.cmd("forget", ["حذف داده های من", "حذف داده‌های من"])
    async def forget(update, context, a):
        cid = update.effective_chat.id
        await confirm(
            update,
            context,
            "forget",
            update.effective_user.id,
            tr(
                cid,
                "پروفایل، فعالیت و امتیاز این گروه حذف می‌شود. سوابق مدیریت باقی می‌ماند",
                "Erase profile, activity and scores in this group. Moderation records remain",
            ),
        )

    @bot.cmd("summary", ["خلاصه گفتگو", "خلاصه گفت‌وگو"], "any")
    async def summary(update, context, a):
        cid = update.effective_chat.id
        cfg = db.get_cfg(cid)
        if not cfg["f_ai"] or not ai.history(cid):
            return await say(
                update,
                context,
                tr(cid, "هوش مصنوعی خاموش است یا پیام تازه‌ای نیست.", "AI disabled or no recent messages."),
            )
        result = await ai.ask(
            update.effective_user.id,
            "Admin",
            "Summarize",
            ai.history(cid),
            language=cfg["language"],
            persona=cfg["persona"],
            summary=True,
        )
        if cfg["f_ai"]:
            await say(update, context, escape(result or tr(cid, "کمی بعد تلاش کنید.", "Try again later.")))

    @bot.cmd("audit", ["سوابق مدیریت"], "any")
    async def audit(update, context, a):
        cid = update.effective_chat.id
        rows = db.events(cid, a.raw, 10)
        if not await send(
            context,
            update.effective_user.id,
            "\n".join(
                escape(
                    f"#{r['id']} · {datetime.fromtimestamp(r['ts'], utils.TZ):%m-%d %H:%M} · {r['actor']} · {r['action']} · {r['target'] or '—'} · {r['reason']} · {r['result']}"
                )
                for r in rows
            )
            or "—",
        ):
            await say(update, context, "/start in private · ابتدا ربات را در پیوی باز کنید.")

    @bot.cmd("undo", ["بازگردانی"], "can_restrict_members")
    async def reverse(update, context, a):
        if not a.raw.isdecimal() or len(a.raw) > 18:
            return await say(update, context, "/undo 123")
        await confirm(update, context, "undo", int(a.raw), "#" + a.raw)
