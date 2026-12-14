import time

from mohseni import utils
from mohseni.storage import db


async def reconcile_lock(bot, cid, cfg, now):
    expired = bool(cfg["lock_until"] and cfg["lock_until"] <= time.time())
    if expired:
        cfg.update(manual_lock=False, lock_until=0)
        db.save_cfg(cid)
    night = cfg["autolock_on"] and utils.in_window(
        now.hour * 60 + now.minute, cfg["autolock_from"], cfg["autolock_to"]
    )
    desired = bool(cfg["manual_lock"] or cfg["lock_until"] or night)
    if cfg["group_locked"] == desired:
        return
    await (utils.lock_group if desired else utils.unlock_group)(bot, cid, cfg)
    db.save_cfg(cid)
    db.audit(cid, "scheduler", "lock" if desired else "unlock", reason="timer" if expired else "schedule")
    if cfg["language"] == "en":
        return "Group locked." if desired else "Group unlocked."
    if desired:
        return "🔒 قفل گروه فعال شد."
    return "🔓 قفل گروه تموم شد؛ گروه باز شد." if expired else "🔓 گروه باز شد."
