import logging
import re
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import safe_delete, send
from mohseni.storage import db
from mohseni.utils import fa

log = logging.getLogger(__name__)
_N = utils.normalize
from mohseni.features.common import cooldown, is_owner, owner_targets


def secret_render(chat_id: int):
    chats, users, msgs = db.stats_overview()
    approved = "✅ تأییدشده" if db.is_approved(chat_id) else "⏳ تأییدنشده"
    text = (
        f"👑 <b>پنل مالک ربات</b>\n"
        f"گروه فعلی: «{escape(db.chat_title(chat_id))}» ({approved})\n\n"
        f"📊 <b>آمار کل ربات:</b>\n"
        f"• گروه‌های ثبت‌شده: {fa(chats)}\n"
        f"• کاربران شناخته‌شده: {fa(users)}\n"
        f"• کل پیام‌های ثبت‌شده: {fa(msgs)}\n\n"
        "دستورهای پیوی مالک: <code>گروه ها</code> | <code>گزارش نام_گروه</code> | <code>خروج آیدی</code>"
    )
    rows = [
        [
            Btn("📊 بروزرسانی آمار", callback_data=f"h|{chat_id}|i|"),
            Btn("✖️ بستن", callback_data=f"h|{chat_id}|x|"),
        ]
    ]
    return text, Kb(rows)


async def c_secret(update, context, a):
    user, msg = update.effective_user, update.effective_message
    if not is_owner(user):
        return  # برای غیرمالک کاملاً ساکت
    cid = update.effective_chat.id
    await safe_delete(msg)
    text, kb = secret_render(cid)
    try:
        await context.bot.send_message(user.id, text, parse_mode="HTML", reply_markup=kb)
    except TelegramError:
        await send(context, cid, "برای دریافت پنل، ابتدا در پیوی /start را بزنید.", ttl=30)


async def secret_cb(update, context):
    q = update.callback_query
    if not is_owner(q.from_user) or q.message.chat.type != "private":
        return await q.answer()
    _, chat_id, kind, _arg = (q.data + "|").split("|")[:4]
    chat_id = int(chat_id)
    if kind == "x":
        await q.answer()
        return await safe_delete(q.message)
    if kind == "i":
        chats, users, msgs = db.stats_overview()
        await q.answer(f"گروه‌ها: {chats} | کاربران: {users} | پیام‌ها: {msgs}")
    else:
        await q.answer()
    text, kb = secret_render(chat_id)
    try:
        await q.edit_message_text(text, reply_markup=kb, parse_mode="HTML")
    except TelegramError:
        pass


# ═════════════════════════ گروه‌های مجاز + گزارش گروه‌ها (فقط صاحب ربات) ═════════════════════════


async def chat_report(bot, chat_id, detailed=True) -> list[str]:
    """گزارش یه گروه: اطلاعات، اضافه‌کننده، ادمین‌ها، و کسایی که ربات دیده (اسم، یوزرنیم، آیدی)"""
    title, typ, uname, count, admins = db.chat_title(chat_id), "", "", "؟", []
    try:
        ch = await bot.get_chat(chat_id)
        title, typ, uname = ch.title or title, ch.type, ch.username or ""
    except Exception:  # noqa: BLE001
        pass
    try:
        count = await bot.get_chat_member_count(chat_id)
    except Exception:  # noqa: BLE001
        pass
    try:
        admins = list(await bot.get_chat_administrators(chat_id))
    except Exception:  # noqa: BLE001
        admins = []
    lines = [
        f"💬 <b>{escape(title)}</b>",
        f"🆔 <code>{chat_id}</code> | {typ} | " + (f"@{uname}" if uname else "خصوصی"),
        "✅ تأییدشده" if db.is_approved(chat_id) else "⏳ تأییدنشده",
        f"👥 تعداد اعضا: {count}",
    ]
    ad = db.adders(chat_id)
    lines.append(
        "➕ ربات رو اضافه کرده: "
        + (
            "، ".join(f"{escape(n)} (@{u or '—'} | <code>{i}</code>)" for i, n, u, _ in ad)
            if ad
            else "ثبت نشده (قبل از این آپدیت اضافه شده)"
        )
    )
    if admins:
        lines += ["", "🛡 <b>ادمین‌ها</b>"]
        for a in admins:
            lines.append(
                f"• {escape(a.user.full_name)} @{a.user.username or '—'} <code>{a.user.id}</code> "
                f"{'👑' if a.status == 'creator' else ''}{escape(getattr(a, 'custom_title', None) or '')}"
            )
    if detailed:
        known = db.known_users(chat_id)
        lines += ["", f"👤 <b>کسایی که ربات دیده</b> ({len(known)} نفر)"]
        for uid, name, un, seen in known:
            lines.append(f"• {escape(name or '—')} @{un or '—'} <code>{uid}</code>")
    chunks, cur = [], ""
    for line in lines:
        if len(cur) + len(line) > 3500:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    chunks.append(cur)
    return chunks


async def _leave_job(context):
    cid = context.job.data
    if not db.is_approved(cid):
        try:
            await context.bot.leave_chat(cid)
        except TelegramError:
            pass


async def alert_owner(context, chat, who, headline):
    owners = owner_targets()
    if not owners:  # صاحبی شناخته‌شده نیست → امن‌ترین کار رفتنه
        try:
            await context.bot.leave_chat(chat.id)
        except TelegramError:
            pass
        return
    chunks = await chat_report(context.bot, chat.id, detailed=False)
    whos = f"{escape(who.full_name)} (@{who.username or '—'} | <code>{who.id}</code>)" if who else "نامشخص"
    head = f"🚨 <b>{headline}</b>\n👤 {whos}\n\n"
    kb = Kb(
        [
            [
                Btn("✅ بمون", callback_data=f"ap|{chat.id}|y"),
                Btn("🚪 برو بیرون", callback_data=f"ap|{chat.id}|n"),
            ]
        ]
    )
    for o in owners:
        try:
            for i, c in enumerate(chunks):
                await context.bot.send_message(
                    o,
                    (head if i == 0 else "") + c,
                    parse_mode="HTML",
                    reply_markup=kb if i == len(chunks) - 1 else None,
                )
        except TelegramError as e:
            log.warning("owner alert failed: %s", e)
    if context.job_queue and not context.job_queue.get_jobs_by_name(f"leave{chat.id}"):
        context.job_queue.run_once(
            _leave_job, 600, data=chat.id, name=f"leave{chat.id}"
        )  # 10 دیقه بدون تأیید = خروج


async def on_bot_added(context, chat, adder) -> bool:
    """True = گروه مجازه. وگرنه ربات ساکت می‌مونه، به صاحبش خبر می‌ده و اگه تأیید نشه می‌ره"""
    if adder:
        db.add_adder(chat.id, adder.id, adder.full_name, adder.username)
    if db.is_approved(chat.id) or (adder and is_owner(adder)):
        db.approve(chat.id)
        return True
    await alert_owner(context, chat, adder, "ربات به یه گروه جدید اضافه شد")
    return False


async def on_unapproved(update, context):
    chat = update.effective_chat
    if cooldown(("unap", chat.id), 6 * 3600):
        await alert_owner(context, chat, update.effective_user, "ربات توی یه گروهِ تأییدنشده پیام دریافت کرد")


async def approve_cb(update, context):
    q = update.callback_query
    _, cid, act = q.data.split("|")
    cid = int(cid)
    if not is_owner(q.from_user):
        return await q.answer("⛔️ فقط صاحب ربات", show_alert=True)
    for j in context.job_queue.get_jobs_by_name(f"leave{cid}") if context.job_queue else []:
        j.schedule_removal()
    if act == "y":
        db.approve(cid)
        await q.answer("✅ تأیید شد")
        await send(
            context, cid, "👋 سلام! برای راه‌اندازی /setup را بزنید.  بنویس <b>تنظیمات</b> یا <b>راهنما</b>."
        )
        txt = "✅ تأیید شد؛ ربات توی گروه می‌مونه."
    else:
        db.unapprove(cid)
        try:
            await context.bot.leave_chat(cid)
        except TelegramError:
            pass
        await q.answer("🚪 رفت")
        txt = "🚪 ربات از گروه رفت."
    try:
        await q.edit_message_reply_markup(None)
        await q.message.reply_text(txt)
    except TelegramError:
        pass


async def owner_private(update, context):
    """پیوی ربات، فقط برای صاحب: «گروه ها» ، «گزارش <بخشی از اسم گروه>» ، «خروج <آیدی گروه>»"""
    msg, user = update.message, update.effective_user
    if not msg or not msg.text or not is_owner(user):
        return
    nt = _N(msg.text)
    if nt in ("گروه ها", "گروهها", "لیست گروه ها", "گروه"):
        rows = []
        for cid, title in db.all_chats():
            try:
                n = await context.bot.get_chat_member_count(cid)
            except TelegramError:
                n = "؟"
            rows.append(
                f"{'✅' if db.is_approved(cid) else '⏳'} <b>{escape(title or '—')}</b> — <code>{cid}</code> — {n} عضو"
            )
        return await msg.reply_html("🛰 <b>گروه‌های ربات</b>\n" + ("\n".join(rows) or "هیچی"))
    m = re.match(r"^گزارش(?: گروه)? (.+)$", nt)
    if m:
        q = m.group(1).replace(" ", "")
        hits = [(c, t) for c, t in db.all_chats() if q in _N(t or "").replace(" ", "")]
        if not hits:
            return await msg.reply_html("چیزی با این اسم پیدا نشد؛ «گروه ها» رو بزن تا لیست رو ببینی.")
        for cid, _t in hits[:5]:
            for c in await chat_report(context.bot, cid, detailed=True):
                await msg.reply_html(c)
        return
    m = re.match(r"^خروج (-?\d+)$", nt)
    if m:
        try:
            await context.bot.leave_chat(int(m.group(1)))
            db.unapprove(int(m.group(1)))
            await msg.reply_html("🚪 رفتم.")
        except TelegramError as e:
            await msg.reply_html(f"نشد: {escape(str(e))}")
