import logging
import time

from mohseni import utils

log = logging.getLogger(__name__)
_N = utils.normalize
# ═════════════════════════ ابزارهای کوچک ═════════════════════════
_cd: dict = {}


def cooldown(key, secs) -> bool:
    """True یعنی اجازه داری؛ و زمان ثبت می‌شه. اگه هنوز صبر لازمه False"""
    now = time.time()
    if now - _cd.get(key, 0) < secs:
        return False
    _cd[key] = now
    return True


def is_owner(user):
    return bool(user and user.id in utils.OWNER_IDS)


def owner_targets():
    return set(utils.OWNER_IDS)
