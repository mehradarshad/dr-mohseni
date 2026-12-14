import logging
import re
from datetime import timedelta
from html import escape

from telegram.constants import ChatMemberStatus as S
from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import mention, say, send, user_mention
from mohseni.registry import cmd
from mohseni.storage import db
from mohseni.utils import fa

log = logging.getLogger(__name__)
from mohseni.moderation.members import target


# ── اطلاعات و آمار ──
async def say_long(update, context, text):
    """متن بلند رو تکه‌تکه می‌فرسته (تلگرام بیشتر از ~4000 کاراکتر نمی‌ذاره)"""
    for i, chunk in enumerate(_split(text)):
        if i == 0:
            await say(update, context, chunk)
        else:
            await send(context, update.effective_chat.id, chunk, reply_to=update.effective_message.message_id)


async def send_long(context, chat_id, text):
    for chunk in _split(text):
        await send(context, chat_id, chunk)


def _split(text, limit=3800):
    chunks, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit:
            chunks.append(cur)
            cur = ""
        cur += line + "\n"
    chunks.append(cur)
    return [c.rstrip("\n") for c in chunks if c.strip()]


def _rank_lines(rows):
    medals = ["🥇", "🥈", "🥉"]
    return [
        f"{medals[i] if i < 3 and c else str(i + 1) + '.'} {escape(str(db.display_name(u) or n))} — {c}"
        for i, (u, n, c) in enumerate(rows)
    ]


def stats_text(chat_id, day, label, limit=None):
    """آمار همهٔ اعضا (نه فقط نفرات برتر)"""
    total, users = db.stats_totals(chat_id, day)
    rows = db.stats_everyone(chat_id, day or "0000-00-00")
    cfg = db.get_cfg(chat_id)
    if cfg["language"] == "en":
        names = "\n".join(_rank_lines(rows)) if cfg["public_stats"] else ""
        return f"📊 <b>Group activity</b>\nMessages · {total}\nActive members · {users}\n{names}"
    if not cfg["public_stats"]:
        return (
            f"📊 <b>آمار گروه — {label}</b>\n💬 تعداد پیام‌ها: {total}\n👥 اعضا: {len(rows)} (فعال: {users})"
        )
    return (
        f"📊 <b>آمار گروه — {label}</b>\n💬 تعداد پیام‌ها: {total}\n👥 اعضا: {len(rows)} (فعال: {users})\n\n"
        + ("\n".join(_rank_lines(rows)) or "هنوز آماری ثبت نشده.")
    )


@cmd("stats", ["آمار", "امار"])
async def c_stats(update, context, a):
    cid = update.effective_chat.id
    allt = any(x in ("all", "کل") for x in a.list)
    await say_long(
        update, context, stats_text(cid, None if allt else utils.today(), "کل" if allt else "امروز")
    )


def _since(days):
    return (utils.now_local().date() - timedelta(days=days)).isoformat()


def range_text(chat_id, since, label, limit=None):
    total, users = db.stats_total_range(chat_id, since)
    rows = db.stats_everyone(chat_id, since)
    cfg = db.get_cfg(chat_id)
    if cfg["language"] == "en":
        names = "\n".join(_rank_lines(rows)) if cfg["public_stats"] else ""
        return f"📊 <b>Group activity</b>\nMessages · {total}\nActive members · {users}\n{names}"
    if not cfg["public_stats"]:
        return (
            f"📊 <b>آمار گروه — {label}</b>\n💬 تعداد پیام‌ها: {total}\n👥 اعضا: {len(rows)} (فعال: {users})"
        )
    return (
        f"📊 <b>آمار گروه — {label}</b>\n💬 تعداد پیام‌ها: {total}\n👥 اعضا: {len(rows)} (فعال: {users})\n\n"
        + ("\n".join(_rank_lines(rows)) or "هنوز آماری ثبت نشده.")
    )


@cmd("stats_all", ["آمار کل"])
async def c_stats_all(update, context, a):
    await say_long(update, context, stats_text(update.effective_chat.id, None, "کل"))


@cmd("stats_week", ["آمار هفتگی"])
async def c_stats_week(update, context, a):
    await say_long(update, context, range_text(update.effective_chat.id, _since(6), "7 روز اخیر"))


@cmd("stats_user", ["آمار کاربر"])
async def c_stats_user(update, context, a):
    t = await target(update, context, a, allow_admin=True, self_default=True)
    if not t:
        return
    cid, uid = update.effective_chat.id, t[0]
    if (
        uid != update.effective_user.id
        and not db.get_cfg(cid)["public_stats"]
        and not await utils.actor_can(update, context)
    ):
        return
    await say(
        update,
        context,
        utils.report(
            mention(uid, t[1]),
            f"امروز: {db.user_stats_range(cid, uid, utils.today())} پیام",
            f"7 روز اخیر: {db.user_stats_range(cid, uid, _since(6))} پیام",
            f"کل: {db.user_stats_range(cid, uid, '0000-00-00')} پیام",
            f"رتبه: {db.user_rank(cid, uid)}",
        ),
    )


@cmd("setautostats", ["تنظیم آمار خودکار"], "any")
async def c_setautostats(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    for x in a.list:
        x2 = x.translate(utils.FA2EN)
        m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", x2)
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            cfg["report_time"] = f"{int(m.group(1)):02d}:{m.group(2)}"
        elif utils.normalize(x) in ("هفتگی", "weekly"):
            cfg["report_kind"] = "weekly"
        elif utils.normalize(x) in ("روزانه", "daily"):
            cfg["report_kind"] = "daily"
        elif utils.normalize(x) in ("کل", "all", "همه"):
            cfg["report_kind"] = "all"
    cfg["report_on"] = True
    n = utils.now_local()
    cfg["report_last"] = (
        utils.today() if n.hour * 60 + n.minute >= utils.hm_to_min(cfg["report_time"]) else ""
    )
    db.save_cfg(cid)
    kind = utils.REPORT_KIND.get(cfg["report_kind"], "روزانه")
    await say(update, context, f"📊 آمار خودکار ({kind}) ساعت {cfg['report_time']} تنظیم شد.")


@cmd("delautostats", ["حذف آمار خودکار"], "any")
async def c_delautostats(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["report_on"] = False
    db.save_cfg(cid)
    await say(update, context, "📊 آمار خودکار خاموش شد.")


@cmd("autostatus", ["وضعیت آمار خودکار"], "any")
async def c_autostatus(update, context, a):
    cfg = db.get_cfg(update.effective_chat.id)
    kind = utils.REPORT_KIND.get(cfg["report_kind"], "روزانه")
    await say(
        update,
        context,
        "📊 <b>آمار خودکار</b>\n"
        + (f"🟢 روشنه — {kind} ساعت {cfg['report_time']}" if cfg["report_on"] else "⚫️ خاموشه")
        + "\nتنظیم: <code>تنظیم آمار خودکار 22:30 [روزانه|هفتگی|کل]</code> — خاموش: <code>حذف آمار خودکار</code>",
    )


@cmd("top", ["برترین ها", "برترینها", "برترین‌ها", "فعالترین ها", "فعال ترین ها"])
async def c_top(update, context, a):
    await say_long(update, context, stats_text(update.effective_chat.id, None, "کل"))


@cmd("me", ["آمار من", "امار من", "آمارمن"])
async def c_me(update, context, a):
    uid = update.effective_user.id
    cid = update.effective_chat.id
    today, total = db.user_stats(cid, uid)
    if db.get_cfg(cid)["language"] == "en":
        return await say(update, context, f"Today · {today} messages\nAll time · {total} messages")
    await say(
        update,
        context,
        f"📈 {mention(uid, update.effective_user.full_name)}\nپیام‌های امروز: {fa(today)}\nکل پیام‌ها: {fa(total)}",
    )


@cmd("id", ["آیدی", "ایدی", "id"])
async def c_id(update, context, a):
    t = await target(update, context, a, allow_admin=True, self_default=True)
    if t:
        await say(
            update,
            context,
            f"🆔 کاربر: <code>{t[0]}</code>\n💬 گروه: <code>{update.effective_chat.id}</code>",
        )


@cmd("info", ["اطلاعات", "اینفو"])
async def c_info(update, context, a):
    t = await target(update, context, a, allow_admin=True, self_default=True)
    if not t:
        return
    cid = update.effective_chat.id
    if (
        t[0] != update.effective_user.id
        and not db.get_cfg(cid)["public_stats"]
        and not await utils.actor_can(update, context)
    ):
        return
    try:
        st = (await context.bot.get_chat_member(cid, t[0])).status
    except TelegramError:
        st = "نامشخص"
    today, total = db.user_stats(cid, t[0])
    await say(
        update,
        context,
        f"👤 {mention(t[0], t[1])}\n🆔 <code>{t[0]}</code>\n📌 وضعیت: {st}\n"
        f"⚠️ اخطار: {fa(db.get_warns(cid, t[0]))}\n💬 پیام: {fa(today)} امروز / {fa(total)} کل",
    )


@cmd("admins", ["ادمین ها", "ادمینها", "ادمین‌ها", "لیست ادمین"])
async def c_admins(update, context, a):
    ad = await utils.admins_of(context.bot, update.effective_chat.id)
    lines = [
        f"• {mention(u, m.user.full_name)}" + (" 👑" if m.status == S.OWNER else "")
        for u, m in ad.items()
        if not m.user.is_bot
    ]
    await say(update, context, "👮 <b>ادمین‌های گروه</b>\n" + "\n".join(lines))


@cmd("report", ["ریپورت", "گزارش"])
async def c_report(update, context, a):
    ad = await utils.admins_of(context.bot, update.effective_chat.id)
    tags = "".join(
        f'<a href="tg://user?id={u}">\u2063</a>' for u, m in ad.items() if not m.user.is_bot
    )  # منشن نامرئی
    await say(
        update,
        context,
        f"🚨 {user_mention(update.effective_user)} یه گزارش ثبت کرد؛ ادمینا یه نگاه بندازن.{tags}",
    )
