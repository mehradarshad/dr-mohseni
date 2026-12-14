from mohseni import utils

HANDLED: dict[int, float] = {}  # آپدیت‌هایی که router به‌عنوان دستور مصرف کرده (تا fun.on_text دوباره جواب نده)
# ═════════════════════════ دستورها ═════════════════════════
COMMANDS: dict[str, tuple] = {}
ALIASES: list[tuple[list[str], str]] = []


def cmd(name, fa_names=(), right=None):
    """ثبت دستور: right=None → همه؛ 'any' → هر ادمین؛ یا نام دسترسی مثل can_restrict_members"""

    def deco(fn):
        if name in COMMANDS:
            raise ValueError(f"Duplicate command /{name}")
        COMMANDS[name] = (fn, right)
        for a in fa_names:
            ALIASES.append((utils.normalize(a).split(), name))
        return fn

    return deco
