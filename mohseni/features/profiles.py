import asyncio
import logging
import re
from html import escape

from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb
from telegram.error import TelegramError

from mohseni import utils
from mohseni.messaging import mention_uids, mt, plain, reply, send
from mohseni.storage import db
from mohseni.utils import fa

log = logging.getLogger(__name__)
_N = utils.normalize
# ═════════════════════════ اسم / جنسیت / گروه‌های تگ ═════════════════════════
ALL_W = {_N(w) for w in ("همه", "همگی", "all", "everyone")}
HINT_TAG = (
    "🏷 <b>تگ کردن</b>\n• <code>تگ علی</code>\n• چند نفر: بین اسم‌ها «و» بذار → <code>تگ علی و رضا</code>\n"
    "• <code>تگ همه</code> (مدیر)\n"
    "روی یه پیام ریپلای کنی، زیر همون پیام تگ می‌کنم. اسم‌ها رو با «تنظیم اسم ...» ثبت کن."
)


def _lookup(chat_id, cand):
    if cand in ALL_W:
        return "ALL"
    if cand.startswith("@"):
        row = db.by_username(cand)
        return [row[0]] if row else None
    ts = db.get_tagset(chat_id, cand)
    if ts is not None:
        return ts
    return db.users_by_nick(chat_id, cand) or None


def resolve_parts(chat_id, parts):
    """اسم‌ها (جداشده با «و») → (آیدی‌ها، ناشناخته‌ها، «همه»؟)"""
    uids, unknown, want_all = [], [], False
    for part in parts:
        r = _lookup(chat_id, _N(part))
        if r is None:
            unknown.append(part)
        elif r == "ALL":
            want_all = True
        else:
            uids += r
    return list(dict.fromkeys(uids)), unknown, want_all


TAG_BATCH = 6  # هر پیام 6 نفر


async def tag_ids(context, chat_id, ids, header="", reply_to=None, compact=False):
    """منشن دسته‌ای (هر پیام 6 نفر)؛ همهٔ پیام‌ها روی «پیام اصلی» ریپلای می‌شن"""
    ids = list(dict.fromkeys(ids))
    chunks = [ids[i : i + TAG_BATCH] for i in range(0, len(ids), TAG_BATCH)]
    for n, ch in enumerate(chunks):
        body = ", ".join(plain(u) if compact else mt(u) for u in ch)  # بین اسم‌ها «,»
        await send(context, chat_id, (header + "\n" if n == 0 and header else "") + body, reply_to=reply_to)
        if n < len(chunks) - 1:
            await asyncio.sleep(1.2)


async def c_tag(update, context, a):
    chat, msg, user = update.effective_chat, update.effective_message, update.effective_user
    cfg = db.get_cfg(chat.id)
    if not cfg["f_tags"]:
        return
    parts = [
        p.strip() for p in re.split(r"\s+و\s+", " ".join(a.list)) if p.strip()
    ]  # فقط «و» جداکنندهٔ اسم‌هاست
    r = msg.reply_to_message
    to = (r or msg).message_id
    if not parts:
        if r and r.from_user and not r.from_user.is_bot:
            return await tag_ids(context, chat.id, [r.from_user.id], reply_to=to)
        if a.slash:
            await reply(update, context, HINT_TAG)
        return
    uids, unknown, want_all = resolve_parts(chat.id, parts)
    if want_all:
        if not await utils.can(context.bot, chat.id, user.id):
            await reply(update, context, "فقط مدیران می‌توانند همه را تگ کنند.")
        else:
            await tag_ids(
                context,
                chat.id,
                db.chat_user_ids(chat.id, 90),
                f"📣 <b>{escape(user.full_name)}</b> همه رو صدا کرد:",
                to,
                compact=True,
            )
        return
    if uids:
        await tag_ids(context, chat.id, uids[:40], reply_to=to)
    if unknown:
        if any(len(u.split()) > 1 for u in unknown):
            await reply(
                update,
                context,
                "🤔 برای تگ <b>چند نفر</b> بین اسم‌ها «و» بذار؛ مثلاً: <code>تگ علی و رضا</code>",
            )
        else:
            await reply(
                update,
                context,
                f"🤔 این اسم رو نمی‌شناسم: <b>{escape(' ، '.join(unknown))}</b>\n"
                "اول ثبتش کن: <code>تنظیم اسم علی</code> (ربات فقط کسایی رو می‌شناسه که توی گروه پیام داده باشن).",
            )
    elif not uids:
        await reply(update, context, "هیچ‌کس با این مشخصات پیدا نشد.")


async def c_tagall(update, context, a):
    a.list = ["همه"]
    await c_tag(update, context, a)


async def _target_user(update, context, who_is_admin):
    """هدف تنظیم (اسم/جنسیت/تولد): خودت، یا با ریپلای یه نفر دیگه (برای دیگران باید ادمین باشی)"""
    msg, user = update.effective_message, update.effective_user
    r = msg.reply_to_message
    if r and r.from_user and not r.from_user.is_bot and r.from_user.id != user.id:
        if not who_is_admin and not await utils.can(context.bot, update.effective_chat.id, user.id):
            await reply(
                update,
                context,
                "🛡 برای تنظیم این مورد برای کس دیگه باید ادمین باشی. برای خودت: بدون ریپلای بنویس.",
            )
            return None
        db.touch_user(r.from_user)
        return r.from_user.id, r.from_user.full_name
    return user.id, user.full_name


# ── پروفایل: اسم + جنسیت + تاریخ تولد، حتی چندتا توی یه پیام ──
GENDERS = {
    "m": "m",
    "male": "m",
    "f": "f",
    "female": "f",
    "دختر": "f",
    "دخترم": "f",
    "زن": "f",
    "خانم": "f",
    "پسر": "m",
    "پسرم": "m",
    "مرد": "m",
    "آقا": "m",
    "اقا": "m",
}
PROFILE_RE = re.compile(
    r"(?<!\S)(?:تنظیم\s+)?(تاریخ\s+تولد|اسم|نام|جنسیت|تولد)(?:\s+من)?(?=\s|$|[:=])\s*[:=]?\s*"
)
PROFILE_KEY = {"اسم": "name", "نام": "name", "جنسیت": "gender", "تولد": "birth", "تاریخ تولد": "birth"}
BDAY_RE = re.compile(r"^(\d{4})[/\-.](\d{1,2})[/\-.](\d{1,2})$")
BDAY_FORMAT = "🎂 قالب درست: <code>1388/05/12</code> (سال/ماه/روز، شمسی)"
FA_LABEL = {"name": "اسم", "gender": "جنسیت", "birth": "تاریخ تولد"}


def parse_profile(nt: str) -> dict:
    ms = list(PROFILE_RE.finditer(nt))
    out = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(nt)
        out[PROFILE_KEY[re.sub(r"\s+", " ", m.group(1))]] = nt[m.end() : end].strip()
    return out


def bday_hint(raw: str) -> str:
    """اگه کاربر تاریخ رو اشتباه نوشته، بهش می‌گیم چه ساختاری درسته"""
    raw = raw.replace(" ", "")
    if re.fullmatch(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2}", raw) or re.fullmatch(
        r"\d{2}[/\-.]\d{1,2}[/\-.]\d{1,2}", raw
    ):
        return "🤔 سال رو <b>4 رقمی</b> بنویس؛ مثلاً 1390 نه 90.\n" + BDAY_FORMAT
    if re.fullmatch(r"\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}", raw):
        return "🤔 ترتیب باید <b>سال/ماه/روز</b> باشه (سال اول).\n" + BDAY_FORMAT
    m = BDAY_RE.match(raw)
    if m and int(m.group(1)) >= 1700:
        return "🤔 تاریخ <b>شمسی</b> بنویس نه میلادی.\n" + BDAY_FORMAT
    if m:
        return "🤔 این تاریخ وجود نداره؛ ماه 1 تا 12، روز 1 تا 31 (از مهر تا اسفند 30).\n" + BDAY_FORMAT
    return BDAY_FORMAT


_pend_names: dict = {}


def _light(text: str) -> str:
    """نرمال‌سازی سبک (فقط رقم و ی/ک) که «آ» و نیم‌فاصله رو نگه می‌داره؛ برای نمایش اسم با املای خودش"""
    return re.sub(r"\s+", " ", text.translate(utils.FA2EN).replace("ي", "ی").replace("ك", "ک")).strip()


async def c_profile(update, context, a):
    chat, msg = update.effective_chat, update.effective_message
    if a.slash:
        command = a.alias.partition("@")[0].lower()
        field = {"/setname": "name", "/setgender": "gender", "/setbirth": "birth"}[command]
        data = {field: _N(a.raw)}
        disp_data = {field: _light(a.raw)}
    else:
        data = parse_profile(_N(msg.text or ""))
        disp_data = parse_profile(_light(msg.text or ""))
    if not data:
        return
    t = await _target_user(update, context, False)
    if not t:
        return
    uid, done, dups, errs = t[0], [], [], []
    if uid != update.effective_user.id and ("gender" in data or "birth" in data):
        return await reply(update, context, "اطلاعات شخصی فقط توسط خود فرد ثبت می‌شود.")
    if "name" in data:
        name, disp = data["name"][:24], (disp_data.get("name") or data["name"])[:24]
        if not name or name.startswith("@"):
            errs.append("🏷 مثال: <code>تنظیم اسم علی</code>")
        else:
            cur = db.get_names(chat.id, uid)
            if any(n == name for n, _ in cur):
                dups.append("اسم")
            elif not cur:
                db.add_name(chat.id, uid, name, disp)
                done.append("name")
            else:
                await ask_name_choice(update, context, uid, name, disp, cur)
    if "gender" in data:
        g = GENDERS.get(data["gender"].split()[0]) if data["gender"] else None
        if not g:
            errs.append("⚧ مثال: <code>تنظیم جنسیت دختر</code> یا <code>تنظیم جنسیت پسر</code>")
        elif db.get_gender(chat.id, uid) == g:
            dups.append("جنسیت")
        else:
            db.set_gender(chat.id, uid, g)
            done.append("gender")
    if "birth" in data:
        raw = data["birth"]
        m = BDAY_RE.match(raw.replace(" ", ""))
        if m and utils.valid_jalali(*map(int, m.groups())):
            val = tuple(map(int, m.groups()))
            if db.get_birth(chat.id, uid) and tuple(db.get_birth(chat.id, uid)) == val:
                dups.append("تاریخ تولد")
            else:
                db.set_birth(chat.id, uid, *val)
                done.append("birth")
        else:
            errs.append(bday_hint(raw))

    def join(labels):
        return labels[0] if len(labels) == 1 else "، ".join(labels[:-1]) + " و " + labels[-1]

    lines = []
    if done:
        lines.append(join([FA_LABEL[k] for k in done]) + " ثبت شد.")
    if dups:
        lines.append(join(dups) + " قبلاً همین ثبت شده بود.")
    if lines:
        await reply(update, context, utils.report(plain(uid), *lines))
    for e in errs:
        await reply(update, context, e)


async def ask_name_choice(update, context, uid, name, disp, cur):
    """کاربر از قبل اسم داره → با دکمه می‌پرسیم: جایگزین؟ اضافه؟ یا بی‌خیال"""
    import uuid

    tok = uuid.uuid4().hex[:8]
    _pend_names[tok] = dict(
        chat=update.effective_chat.id, uid=uid, name=name, disp=disp, by=update.effective_user.id
    )
    if len(cur) < 2:
        rows = [
            [
                Btn("➕ اضافه به قبلی", callback_data=f"nm|{tok}|add"),
                Btn("♻️ جایگزین", callback_data=f"nm|{tok}|r0"),
            ]
        ]
    else:
        rows = [
            [Btn(f"♻️ جای «{cur[0][1]}»", callback_data=f"nm|{tok}|r0")],
            [Btn(f"♻️ جای «{cur[1][1]}»", callback_data=f"nm|{tok}|r1")],
        ]
    rows.append([Btn("✖️ پشیمون شدم", callback_data=f"nm|{tok}|no")])
    had = " و ".join(f"«{escape(d)}»" for _, d in cur)
    await reply(
        update,
        context,
        utils.report(plain(uid), f"قبلاً اسم {had} براش ثبت شده بود.", f"با «{escape(disp)}» چیکار کنم؟"),
        reply_markup=Kb(rows),
    )


async def name_cb(update, context):
    q = update.callback_query
    _, tok, act = q.data.split("|")
    p = _pend_names.get(tok)
    if not p or not q.message or p["chat"] != q.message.chat.id:
        return await q.answer("این درخواست قدیمی شده.", show_alert=True)
    if q.from_user.id != p["by"] and not await utils.can(context.bot, p["chat"], q.from_user.id):
        return await q.answer("این دکمه مال کسی هست که اسم رو زده 🙂", show_alert=True)
    _pend_names.pop(tok, None)
    cid, uid = p["chat"], p["uid"]
    if act == "no":
        txt = "باشه، تغییری نکرد."
    elif act == "add":
        db.add_name(cid, uid, p["name"], p["disp"])
        txt = f"«{escape(p['disp'])}» به اسم قبلی اضافه شد."
    else:
        db.add_name(cid, uid, p["name"], p["disp"], replace_pos=0 if act == "r0" else 1)
        txt = f"اسم با «{escape(p['disp'])}» جایگزین شد."
    await q.answer()
    try:
        await q.edit_message_text(utils.report(plain(uid), txt), parse_mode="HTML")
    except TelegramError:
        pass


async def _del_profile(update, context, what):
    t = await _target_user(update, context, False)
    if not t:
        return
    uid, cid = t[0], update.effective_chat.id
    ok = {
        "name": lambda: db.del_nick(cid, uid),
        "gender": lambda: db.del_gender(cid, uid),
        "birth": lambda: db.del_birth(cid, uid),
    }[what]()
    await reply(
        update,
        context,
        utils.report(plain(uid), f"{FA_LABEL[what]} حذف شد." if ok else f"{FA_LABEL[what]} ثبت نشده بود."),
    )


async def c_delname(update, context, a):
    nm = _N(" ".join(x for x in a.list if not x.startswith("@")))
    if not nm:
        return await _del_profile(update, context, "name")  # «حذف اسم» = همهٔ اسم‌ها
    t = await _target_user(update, context, False)
    if t:
        ok = db.remove_name(update.effective_chat.id, t[0], nm)
        await reply(
            update,
            context,
            utils.report(
                plain(t[0]), f"اسم «{escape(nm)}» حذف شد." if ok else f"اسمی به نام «{escape(nm)}» نداشت."
            ),
        )


async def c_delgender(update, context, a):
    await _del_profile(update, context, "gender")


async def c_delbirth(update, context, a):
    await _del_profile(update, context, "birth")


def mentioned_uids(msg) -> list[int]:
    out = []
    for e in list(msg.entities or ()) + list(msg.caption_entities or ()):
        if e.type == "text_mention" and e.user:
            db.touch_user(e.user)
            out.append(e.user.id)
        elif e.type == "mention":
            row = db.by_username(msg.parse_entity(e) if msg.text else msg.parse_caption_entity(e))
            if row:
                out.append(row[0])
    return list(dict.fromkeys(out))


async def c_setgroup(update, context, a):
    """«تنظیم فلان» روی پیامی که چند نفر توش منشن شدن → گروه تگ «فلان»"""
    chat, r = update.effective_chat, update.effective_message.reply_to_message
    name = _N(" ".join(a.list)).strip()[:24]
    if not r or not name:
        if a.slash:
            await reply(
                update,
                context,
                "👥 اول چند نفر رو توی یه پیام منشن کن (@یوزرنیم)، بعد روی همون پیام ریپلای کن و بنویس: <code>تنظیم اسم_گروه</code>",
            )
        return
    uids = mentioned_uids(r)
    if not uids:
        return await reply(
            update,
            context,
            "🤷 توی پیامی که ریپلای کردی کسی منشن نشده (فقط کسایی که قبلاً توی گروه پیام دادن شناخته می‌شن).",
        )
    db.set_tagset(chat.id, name, uids)
    await reply(
        update,
        context,
        utils.report(
            plain(update.effective_user.id), f"گروه تگ «{escape(name)}» با {fa(len(uids))} نفر ثبت شد."
        ),
    )


def _tagset_args(update, a):
    msg = update.effective_message
    name = _N(" ".join(x for x in a.list if not x.startswith("@"))).strip()
    uids = mention_uids(msg)
    r = msg.reply_to_message
    if not uids and r and r.from_user and not r.from_user.is_bot:
        uids = [r.from_user.id]
    return name, uids


async def c_tagset_add(update, context, a):
    cid = update.effective_chat.id
    name, uids = _tagset_args(update, a)
    cur = db.get_tagset(cid, name) if name else None
    if cur is None or not uids:
        return await reply(
            update,
            context,
            "👥 مثال: <code>افزودن به گروه بچه ها @علی @رضا</code> (یا روی پیام یه نفر ریپلای کن). گروه باید از قبل ساخته شده باشه.",
        )
    new = [u for u in uids if u not in cur]
    db.set_tagset(cid, name, cur + new)
    await reply(
        update,
        context,
        utils.report(
            plain(update.effective_user.id),
            f"{len(new)} نفر به گروه «{escape(name)}» اضافه شد (الان {len(cur) + len(new)} نفر).",
        ),
    )


async def c_tagset_rm(update, context, a):
    cid = update.effective_chat.id
    name, uids = _tagset_args(update, a)
    cur = db.get_tagset(cid, name) if name else None
    if cur is None or not uids:
        return await reply(
            update, context, "👥 مثال: <code>حذف از گروه بچه ها @علی</code> (یا روی پیام یه نفر ریپلای کن)"
        )
    left = [u for u in cur if u not in uids]
    if left:
        db.set_tagset(cid, name, left)
    else:
        db.del_tagset(cid, name)
    await reply(
        update,
        context,
        utils.report(
            plain(update.effective_user.id),
            f"{len(cur) - len(left)} نفر از گروه «{escape(name)}» حذف شد (الان {len(left)} نفر).",
        ),
    )


async def c_deltagset(update, context, a):
    name = _N(" ".join(a.list)).strip()
    ok = db.del_tagset(update.effective_chat.id, name) if name else False
    await reply(
        update,
        context,
        utils.report(
            plain(update.effective_user.id),
            f"گروه تگ «{escape(name)}» حذف شد." if ok else "گروهی با این اسم نداریم.",
        ),
    )


async def c_listtags(update, context, a):
    rows = db.list_tagsets(update.effective_chat.id)
    await reply(
        update,
        context,
        "🏷 <b>گروه‌های تگ</b>\n"
        + ("\n".join(f"• {escape(n)} ({fa(len(m))} نفر)" for n, m in rows) or "هنوز چیزی ثبت نشده."),
    )


# ═════════════════════════ تولد (شمسی) ═════════════════════════
async def c_births(update, context, a):
    chat = update.effective_chat
    if not db.get_cfg(chat.id)["f_birth"]:
        return await reply(update, context, "اعلام تولد خاموش است.")
    jy, jm, jd = utils.jalali_of(utils.now_local())
    rows = sorted(
        db.births_in_chat(chat.id), key=lambda r: (0 if (r[2], r[3]) >= (jm, jd) else 1, r[2], r[3])
    )[:12]
    if not rows:
        return await reply(update, context, "هنوز تولدی ثبت نشده. بنویس: <code>تنظیم تولد 1388/05/12</code>")
    lines = []
    for uid, y, m, d in rows:
        lines.append(f"🎂 {plain(uid)} — {fa(d)} {utils.JALALI_MONTHS[m - 1]}")
    await reply(update, context, "🎉 <b>تولدهای پیش‌رو</b>\n" + "\n".join(lines))
