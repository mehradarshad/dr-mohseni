"""Record manual and automated moderation actions."""

import asyncio
from collections import defaultdict
from contextlib import contextmanager

from telegram.error import TelegramError

from mohseni import utils
from mohseni.storage import db


@contextmanager
def recorded(cid, actor, action, uid, reason):
    try:
        yield
    except Exception:
        db.audit(cid, actor, action, uid, reason, "failed")
        raise
    else:
        db.audit(cid, actor, action, uid, reason)


async def do_mute(bot, chat_id, uid, seconds=None, *, actor="auto", reason="manual"):
    with recorded(chat_id, actor, "mute", uid, reason):
        await bot.restrict_chat_member(chat_id, uid, utils.no_perms(), until_date=utils.until(seconds))
        db.log_punish(chat_id, uid, "mute", seconds)


async def do_unmute(bot, chat_id, uid, *, actor="auto", reason="manual"):
    with recorded(chat_id, actor, "unmute", uid, reason):
        chat = await bot.get_chat(chat_id)
        await bot.restrict_chat_member(chat_id, uid, chat.permissions or utils.default_perms())
        db.clear_punish(chat_id, uid, "mute")


async def do_ban(bot, chat_id, uid, seconds=None, *, actor="auto", reason="manual"):
    with recorded(chat_id, actor, "ban", uid, reason):
        await bot.ban_chat_member(chat_id, uid, until_date=utils.until(seconds))
        db.log_punish(chat_id, uid, "ban", seconds)


async def do_unban(bot, chat_id, uid, *, actor="auto", reason="manual"):
    with recorded(chat_id, actor, "unban", uid, reason):
        await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
        db.clear_punish(chat_id, uid, "ban")


async def do_kick(bot, chat_id, uid, *, actor="auto", reason="manual"):
    with recorded(chat_id, actor, "kick", uid, reason):
        await bot.ban_chat_member(chat_id, uid)
        try:
            await bot.unban_chat_member(chat_id, uid, only_if_banned=True)
        except TelegramError:
            db.log_punish(chat_id, uid, "ban")
            db.audit(chat_id, actor, "ban", uid, "kick recovery required")
            raise


def reversible(cid):
    return {
        row[0]
        for row in db.q(
            """
        SELECT max(a.id) FROM audit a JOIN punish_log p
        ON a.target=p.user_id AND a.chat_id=p.chat_id AND p.kind=a.action
        WHERE a.chat_id=? AND a.result='ok' AND a.action IN ('mute','ban')
        AND (p.until=0 OR p.until>strftime('%s','now')+0)
        GROUP BY a.target,a.action""",
            (cid,),
        )
    }


_locks = defaultdict(asyncio.Lock)


async def undo(bot, cid, event_id, actor):
    async with _locks[cid]:
        if event_id not in reversible(cid) or not db.is_approved(cid):
            return False
        action, uid = db.q(
            "SELECT action,target FROM audit WHERE chat_id=? AND id=?", (cid, event_id)
        ).fetchone()
        reverse = do_unmute if action == "mute" else do_unban
        await reverse(bot, cid, uid, actor=actor, reason=f"undo #{event_id}")
        return True
