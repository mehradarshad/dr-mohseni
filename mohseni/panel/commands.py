import logging
import re
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.constants import ChatMemberStatus as S
from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import say, send
from mohseni.panel import telegram as panel
from mohseni.registry import cmd
from mohseni.storage import db
from mohseni.utils import fa

log = logging.getLogger(__name__)


# ── فیلتر کلمات ──
def _split_words(raw):
    return [w for w in (utils.normalize(x).strip() for x in re.split(r"[,،\n]", raw)) if w]


@cmd("filter", ["فیلتر"], "can_delete_messages")
async def c_filter(update, context, a):
    ws = _split_words(a.raw)
    if not ws:
        return await say(update, context, "مثال: <code>فیلتر کلمه1, کلمه2</code>")
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    cfg["words"] = list(dict.fromkeys(cfg["words"] + ws))
    cfg["words_on"] = True
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, f"🔤 {fa(len(ws))} کلمه به فیلتر اضافه شد و فیلتر کلمات روشن شد.")


@cmd("unfilter", ["حذف فیلتر"], "can_delete_messages")
async def c_unfilter(update, context, a):
    ws = set(_split_words(a.raw))
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    cfg["words"] = [w for w in cfg["words"] if w not in ws]
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "✅ حذف شد.")


@cmd("filters", ["لیست فیلتر", "فیلترها"], "any")
async def c_filters(update, context, a):
    ws = db.get_cfg(update.effective_chat.id)["words"]
    await say(update, context, "🔤 <b>کلمات فیلتر</b>\n" + ("، ".join(escape(w) for w in ws) or "خالیه"))


# ── تنظیمات ──
@cmd("settings", ["تنظیمات", "ستینگ", "setting", "پنل"], "any")
async def c_settings(update, context, a):
    text, kb = panel.render(update.effective_chat.id, "home")
    await say(update, context, text, reply_markup=kb)


def _text_arg(update, a):
    r = update.effective_message.reply_to_message
    return a.raw.strip() or ((r.text or r.caption or "").strip() if r else "")


@cmd("setwelcome", ["تنظیم خوشامد", "تنظیم خوش آمد", "تنظیم خوش‌آمد"], "any")
async def c_setwelcome(update, context, a):
    text = _text_arg(update, a)
    if not text:
        return await say(
            update,
            context,
            "مثال: <code>تنظیم خوشامد سلام {mention} به {group} خوش اومدی!</code>\nمتغیرها: {mention} {name} {group} {id}",
        )
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    cfg["welcome_text"], cfg["welcome_on"] = text, True
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "👋 متن خوش‌آمدگویی سیو و فعال شد.")


@cmd("setrules", ["تنظیم قوانین"], "any")
async def c_setrules(update, context, a):
    text = _text_arg(update, a)
    if not text:
        return await say(update, context, "متن قوانین رو بعد از دستور بنویس یا روی یه پیام ریپلای کن.")
    cid = update.effective_chat.id
    db.get_cfg(cid)["rules"] = text
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "📜 قوانین سیو شد.")


@cmd("rules", ["قوانین"])
async def c_rules(update, context, a):
    rules = db.get_cfg(update.effective_chat.id)["rules"]
    await say(
        update, context, f"📜 <b>قوانین گروه</b>\n{escape(rules)}" if rules else "هنوز قانونی ثبت نشده."
    )


@cmd("setlink", ["تنظیم لینک"], "any")
async def c_setlink(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["link"] = a.raw.strip()
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "🔗 لینک گروه سیو شد.")


@cmd("link", ["لینک"])
async def c_link(update, context, a):
    link = db.get_cfg(update.effective_chat.id)["link"]
    if not link:
        try:
            link = (await context.bot.get_chat(update.effective_chat.id)).invite_link or ""
        except TelegramError:
            link = ""
    await say(
        update,
        context,
        f"🔗 {escape(link)}" if link else "لینکی ثبت نشده (ادمین‌ها با <code>/setlink</code> ثبت کنن).",
    )


@cmd("setchannel", [], "can_restrict_members")
async def c_setchannel(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    x = a.list[0] if a.list else ""
    if x.lower() in ("off", "خاموش", ""):
        cfg["fjoin_on"] = False
        db.save_cfg(cid)
        db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
        return await say(update, context, "📢 جوین اجباری خاموش شد.")
    if not x.startswith("@"):
        return await say(
            update, context, "یوزرنیم کانال رو با @ بنویس؛ مثال: <code>/setchannel @mychannel</code>"
        )
    try:
        me = await context.bot.get_chat_member(x, context.bot.id)
        if me.status not in (S.ADMINISTRATOR, S.OWNER):
            return await say(update, context, "❌ اول منو توی کانال ادمین کن.")
    except TelegramError:
        return await say(update, context, "❌ کانال پیدا نشد یا ربات توش عضو/ادمین نیست.")
    cfg["fjoin_channel"], cfg["fjoin_on"] = x, True
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, f"📢 جوین اجباری روی {escape(x)} فعال شد.")


@cmd("delwelcome", ["حذف خوشامد", "حذف تنظیم خوشامد", "حذف خوش آمد"], "any")
async def c_delwelcome(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["welcome_on"] = False
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "👋 خوش‌آمدگویی حذف (خاموش) شد.")


@cmd("delrules", ["حذف قوانین", "حذف تنظیم قوانین"], "any")
async def c_delrules(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["rules"] = ""
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "📜 قوانین حذف شد.")


@cmd("dellink", ["حذف لینک", "حذف تنظیم لینک"], "any")
async def c_dellink(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["link"] = ""
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "🔗 لینک گروه حذف شد.")


@cmd("deljoin", ["حذف جوین", "حذف تنظیم جوین", "حذف جوین اجباری"], "can_restrict_members")
async def c_deljoin(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["fjoin_on"] = False
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "📢 جوین اجباری حذف (خاموش) شد.")


@cmd("delautolock", ["حذف قفل خودکار", "حذف قفل شبانه"], "can_restrict_members")
async def c_delautolock(update, context, a):
    cid = update.effective_chat.id
    db.get_cfg(cid)["autolock_on"] = False
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "🌙 قفل خودکار حذف (خاموش) شد.")


@cmd("setautolock", [], "can_restrict_members")
async def c_setautolock(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    if a.list and a.list[0].lower() in ("off", "خاموش"):
        cfg["autolock_on"] = False
        db.save_cfg(cid)
        db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
        return await say(update, context, "⏰ قفل زمان‌دار خاموش شد.")
    t = [x.translate(utils.FA2EN) for x in a.list[:2]]
    if len(t) < 2 or not all(utils.valid_hm(x) for x in t):
        return await say(
            update, context, "مثال: <code>/setautolock 23:00 07:00</code> (گروه از 23 تا 7 صبح قفل می‌شه)"
        )
    cfg["autolock_from"], cfg["autolock_to"], cfg["autolock_on"] = (
        utils.norm_hm(t[0]),
        utils.norm_hm(t[1]),
        True,
    )
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(
        update, context, f"⏰ قفل خودکار از {fa(cfg['autolock_from'])} تا {fa(cfg['autolock_to'])} فعال شد."
    )


@cmd("setreport", [], "any")
async def c_setreport(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    x = (a.list[0] if a.list else "").translate(utils.FA2EN)
    if x.lower() in ("off", "خاموش"):
        cfg["report_on"] = False
    elif utils.valid_hm(x):
        cfg["report_time"], cfg["report_on"] = utils.norm_hm(x), True
        cfg["report_last"] = (
            utils.today()
            if utils.now_local().hour * 60 + utils.now_local().minute >= utils.hm_to_min(cfg["report_time"])
            else ""
        )
    else:
        return await say(update, context, "مثال: <code>/setreport 22:00</code>")
    db.save_cfg(cid)
    db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
    await say(update, context, "📊 تنظیم شد." if cfg["report_on"] else "📊 گزارش روزانه خاموش شد.")


@cmd("setlog", [], "any")
async def c_setlog(update, context, a):
    cid = update.effective_chat.id
    cfg = db.get_cfg(cid)
    x = a.list[0] if a.list else ""
    if x.lstrip("-").isdigit() and len(x) <= 19 and int(x) != 0:
        if int(x) != update.effective_user.id and not await utils.can(
            context.bot, int(x), update.effective_user.id
        ):
            return await say(update, context, "در مقصد هم باید مدیر باشید.")
        cfg["log_chat"] = int(x)
        db.save_cfg(cid)
        db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
        ok = await send(
            context,
            int(x),
            f"✅ گزارش اقدامات «{escape(update.effective_chat.title or '')}» اینجا ارسال می‌شه.",
        )
        return await say(
            update,
            context,
            "📝 چت گزارش تنظیم شد." if ok else "⚠️ سیو شد ولی ربات توی اون چت نمی‌تونه پیام بده.",
        )
    if x.lower() in ("off", "خاموش"):
        cfg["log_chat"] = 0
        db.save_cfg(cid)
        db.audit(cid, update.effective_user.id, "settings", reason=a.alias)
        return await say(update, context, "📝 گزارش اقدامات خاموش شد.")
    await say(
        update,
        context,
        "مثال: <code>/setlog -1001234567890</code> (آیدی گروه/کانال گزارش؛ با دستور /id می‌تونی بگیری) یا <code>/setlog off</code>",
    )


@cmd("help", ["راهنما"])
async def c_help(update, context, a):
    text, kb = panel.render(update.effective_chat.id, "home")
    await say(update, context, text, reply_markup=kb)


async def start_private(update, context):
    url = (
        f"https://t.me/{context.bot.username}?startgroup=true&admin=delete_messages+restrict_members+"
        "pin_messages+promote_members+invite_users+change_info+manage_video_chats"
    )
    await update.effective_message.reply_html(
        "👋 Dr. Mohseni · Add me as an admin, then use /setup to choose a language.\n\nسلام! من ربات مدیریت گروه هستم.\n\nمنو به گروهت اضافه کن و ادمینم کن، بعد توی گروه بنویس <b>تنظیمات</b> یا <b>راهنما</b>.",
        reply_markup=Kb([[Btn("➕ Add to group / افزودن به گروه", url=url)]]),
    )
