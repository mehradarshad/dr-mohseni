import re
from datetime import datetime

from mohseni import utils

_N = utils.normalize


def _flat(t):
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        return "".join(
            x if isinstance(x, str) else str(x.get("text", "")) if isinstance(x, dict) else "" for x in t
        )
    return ""


def aggregate_export(j: dict, cutoff: int | None):
    """خروجی JSON تلگرام دسکتاپ → شمارنده‌ها (تابع خالص؛ توی ترد جدا هم اجرا می‌شه)"""
    words, counts, users, first_ts, n = {}, {}, {}, None, 0
    for m in j.get("messages", []):
        fid = str(m.get("from_id", ""))
        if m.get("type") != "message" or not fid.startswith("user"):
            continue
        try:
            uid = int(fid[4:])
            ts = int(
                m.get("date_unixtime")
                or datetime.fromisoformat(m["date"]).replace(tzinfo=utils.TZ).timestamp()
            )
            if not (0 < uid < 2**63):
                continue
            day = datetime.fromtimestamp(ts, utils.TZ).strftime("%Y-%m-%d")
        except (ValueError, KeyError, TypeError, OverflowError, OSError):
            continue
        if cutoff and ts >= cutoff:
            continue
        first_ts = ts if first_ts is None else min(first_ts, ts)
        counts[(uid, day)] = counts.get((uid, day), 0) + 1
        prev = users.get(uid)
        users[uid] = (str(m.get("from") or (prev[0] if prev else uid))[:128], max(ts, prev[1] if prev else 0))
        for w in re.findall(r"\w+", _N(_flat(m.get("text")))):
            if len(w) <= 30 and not w.isdigit():
                words[(uid, w)] = words.get((uid, w), 0) + 1
        n += 1
    return words, counts, users, first_ts, n
