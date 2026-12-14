import logging
import random
from html import escape

from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import announce, mention
from mohseni.moderation.actions import do_ban, do_kick, do_mute
from mohseni.panel import telegram as panel
from mohseni.resources import phrases
from mohseni.storage import db
from mohseni.utils import fa, fmt_dur

log = logging.getLogger(__name__)


# ═════════════════════════ قالب و لحن گزارش‌ها ═════════════════════════
def _line(chat_id, neutral, fun_lines, **kw):
    """لحن دوستانه روشنه → یکی از جمله‌های زنده؛ وگرنه جملهٔ ساده"""
    if fun_lines and db.get_cfg(chat_id)["f_tone"]:
        return random.choice(fun_lines).format(**kw)
    return neutral


def _fam(alias):
    """تشخیص سبک دستور برای هماهنگی گزارش"""
    a = utils.normalize(alias or "")
    if a.startswith("کیک"):
        return "kick"
    return ""


def t_mute(chat_id, who, secs=None, why=None, alias=""):
    if db.get_cfg(chat_id)["language"] == "en":
        return f"{who} · Muted" + (f" for {secs // 60} min" if secs else "")
    if utils.normalize(alias or "").startswith(("سکوت", "میوت", "ساکت", "ببند")):
        line = (f"{fmt_dur(secs)} " if secs else "") + "سکوت شد."
    else:
        line = _line(
            chat_id,
            "در حالت سکوت قرار گرفت" + (f" ({fmt_dur(secs)})." if secs else "."),
            phrases.MUTE_TIMED_LINES if secs else phrases.MUTE_FOREVER_LINES,
            who=who,
            dur=fmt_dur(secs) if secs else "",
        )
    return utils.report(who, line, *([f"دلیل: {escape(why)}"] if why else []))


def t_ban(chat_id, who, secs=None, why=None, alias=""):
    if db.get_cfg(chat_id)["language"] == "en":
        return f"{who} · Banned" + (f" for {secs // 60} min" if secs else "")
    line = _line(
        chat_id, "از گروه بن شد" + (f" ({fmt_dur(secs)})." if secs else "."), phrases.BAN_LINES, who=who
    )
    return utils.report(who, line, *([f"دلیل: {escape(why)}"] if why else []))


def t_kick(chat_id, who, why=None, alias=""):
    if db.get_cfg(chat_id)["language"] == "en":
        return f"{who} · Removed"
    line = (
        "کیک شد."
        if _fam(alias) == "kick"
        else _line(chat_id, "از گروه اخراج شد.", phrases.KICK_LINES, who=who)
    )
    return utils.report(who, line, *([f"دلیل: {escape(why)}"] if why else []))


def t_unmute(chat_id, who, alias=""):
    if db.get_cfg(chat_id)["language"] == "en":
        return f"{who} · Unmuted"
    line = _line(chat_id, "از سکوت درآمد.", phrases.UNMUTE_LINES, who=who)
    return utils.report(who, line)


def t_unban(chat_id, who, alias=""):
    if db.get_cfg(chat_id)["language"] == "en":
        return f"{who} · Unbanned"
    line = _line(chat_id, "بن برداشته شد.", phrases.UNBAN_LINES, who=who)
    return utils.report(who, line)


# ═════════════════════════ مجازات‌ها ═════════════════════════
async def react(bot, chat_id, mid, emoji):
    """ری‌اکشن ربات روی یه پیام (اگه گروه ری‌اکشن رو بسته باشه بی‌صدا رد می‌شه)"""
    if not mid:
        return
    try:
        await bot.set_message_reaction(chat_id, mid, reaction=emoji)
    except Exception:  # noqa: BLE001
        pass


def _tmid(update):
    r = update.effective_message.reply_to_message if update.effective_message else None
    return r.message_id if r else None


async def warn_user(context, chat_id, uid, name, why="", ttl=None, reply_to=None, alias=""):
    cfg = db.get_cfg(chat_id)
    db.audit(chat_id, getattr(context, "moderator", "auto"), "warn", uid, why or "manual")
    n, mx = db.add_warn(chat_id, uid), cfg["warn_max"]
    if utils.normalize(alias or "").startswith("گستاخ"):  # «گستاخ» → «شما به علت گستاخی 1 اخطار گرفتید.»
        text = utils.report(
            mention(uid, name), f"شما به علت گستاخی {fa(n)} اخطار گرفتید.", f"حد مجاز: {fa(mx)} اخطار"
        )
    else:
        text = utils.report(
            mention(uid, name),
            f"شما [ {fa(n)}/{fa(mx)} ] اخطار دریافت کردید.",
            *([f"دلیل: {escape(why)}"] if why else []),
        )
    if cfg["language"] == "en":
        text = f"{mention(uid, name)} · Warning {n}/{mx}"
    if n >= mx:
        act = cfg["warn_action"]
        try:
            if act == "ban":
                await do_ban(context.bot, chat_id, uid, reason="warning limit")
            elif act == "kick":
                await do_kick(context.bot, chat_id, uid, reason=why or "warning limit")
            else:
                await do_mute(context.bot, chat_id, uid, cfg["warn_mute_min"] * 60, reason="warning limit")
            db.reset_warns(chat_id, uid)
            text += f"\n›› به حد اخطار رسید ← {panel.ACT.get(act, act)}"
        except TelegramError:
            text += "\n›› (ربات برای اعمال مجازات دسترسی کافی نداره)"
    await announce(context, chat_id, text, ttl=ttl, reply_to=reply_to)


async def punish(context, chat_id, uid, name, action, why, mute_min=10):
    """اعمال مجازات خودکار (قفل‌ها، اسپم، فیلتر): delete | warn | mute | ban | kick"""
    who = mention(uid, name)
    try:
        if action == "warn":
            await warn_user(context, chat_id, uid, name, why)
        elif action == "mute":
            await do_mute(context.bot, chat_id, uid, mute_min * 60, reason=why)
            await announce(context, chat_id, t_mute(chat_id, who, mute_min * 60, why))
        elif action == "ban":
            await do_ban(context.bot, chat_id, uid, reason=why)
            await announce(context, chat_id, t_ban(chat_id, who, None, why))
        elif action == "kick":
            await do_kick(context.bot, chat_id, uid, reason=why or "warning limit")
            await announce(context, chat_id, t_kick(chat_id, who, why))
    except TelegramError as e:
        log.warning("punish %s failed in %s: %s", action, chat_id, e)
