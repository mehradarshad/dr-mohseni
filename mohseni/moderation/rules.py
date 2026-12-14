import re

from telegram import Message
from telegram.constants import MessageEntityType as E

from mohseni import config, utils
from mohseni.storage.db import LOCK_MODES

BAD_WORDS = utils.load_words(config.ROOT / "mohseni/resources/badwords.txt")
# ═════════════════════════ تشخیص نوع پیام (قفل‌ها) ═════════════════════════
LINK_RE = re.compile(
    r"(https?://|www\.|t\.me/|telegram\.me/|\b[a-z0-9-]+\.(com|ir|org|net|me|io|info|xyz|ly|co|link|top|site|online|shop)\b)",
    re.I,
)
LONG_TEXT = 1000


def detect(msg) -> set[str]:
    """مجموعه‌ی قفل‌هایی که این پیام نقضشون می‌کنه"""
    hits = set()
    text = msg.text or msg.caption or ""
    types = {e.type for e in (msg.entities or ())} | {e.type for e in (msg.caption_entities or ())}
    if types & {E.URL, E.TEXT_LINK} or LINK_RE.search(text):
        hits.add("links")
    if E.MENTION in types or "@" in text:
        hits.add("usernames")
    if E.HASHTAG in types or re.search(r"(?<!\w)#\w+", text):
        hits.add("hashtags")
    if getattr(msg, "forward_origin", None):
        hits.add("forward")
    for key, present in (
        ("photo", msg.photo),
        ("video", msg.video),
        ("video_note", msg.video_note),
        ("voice", msg.voice),
        ("audio", msg.audio),
        ("sticker", msg.sticker),
        ("gif", msg.animation),
        ("contact", msg.contact),
        ("poll", msg.poll),
        ("game", msg.game),
        ("dice", msg.dice),
        ("via_bot", msg.via_bot),
    ):
        if present:
            hits.add(key)
    if msg.document and not msg.animation:
        hits.add("document")
    if msg.location or msg.venue:
        hits.add("location")
    if text:
        if re.search(r"[A-Za-z]", text):
            hits.add("english")
        if re.search(r"[\u0600-\u06FF]", text):
            hits.add("persian")
        if len(text) > LONG_TEXT:
            hits.add("longtext")
    if msg.text:
        hits.add("text")
    return hits


def decide(msg, cfg):
    hits = detect(msg)
    key = max((k for k in sorted(hits) if cfg["locks"].get(k)), key=cfg["locks"].get, default=None)
    if key:
        return key, LOCK_MODES[cfg["locks"][key]], cfg["lock_mute_min"]
    words = (cfg["words"] if cfg["words_on"] else []) + (BAD_WORDS if cfg["profanity_on"] else [])
    if words and utils.contains_word(msg.text or msg.caption or "", words):
        return "words", cfg["words_action"], cfg["flood_mute_min"]
    return None, "allow", 0


def preview(text, cfg):
    msg = Message.de_json(
        {"message_id": 1, "date": 1, "chat": {"id": -1, "type": "group"}, "text": text}, None
    )
    rule, action, _ = decide(msg, cfg)
    return {"rule": rule, "action": action, "matches": sorted(detect(msg))}


def valid_arguments(command, raw, reply):
    """Match the whole argument list, including a target when one is provided."""
    arg = utils.normalize(raw).strip()
    if command in {"del", "purge"}:
        return not arg or bool(re.fullmatch(r"[0-9]{1,4}", arg))
    if command in {
        "pin",
        "unpin",
        "unlockgroup",
        "resetpoints",
        "delship",
        "delautolock",
        "delautostats",
        "delwelcome",
        "dellink",
        "delrules",
        "deljoin",
    }:
        return not arg
    if command not in {
        "ban",
        "kick",
        "mute",
        "unmute",
        "unban",
        "promote",
        "demote",
        "unwarn",
        "resetwarns",
        "vip",
        "unvip",
        "lockgroup",
    }:
        return True
    if command != "lockgroup":
        if not reply or arg.startswith("@"):
            match = re.match(r"^(?:@[a-z0-9_]+|[0-9]{1,18})(?:\s+|$)", arg)
            if not match:
                return False
            arg = arg[match.end() :].strip()
    if not arg:
        return True
    if command == "promote":
        return arg in ("full", "کامل")
    if command not in {"mute", "ban", "lockgroup"}:
        return False
    if not re.fullmatch(
        r"(?:[0-9]{1,6}\s*(?:sec|min|[smhdw]|ثانیه|ث|دقیقه|دیقه|د|ساعت|ساعته|روز|روزه|هفته)\s*)+|[0-9]{1,6}",
        arg,
    ):
        return False
    seconds = utils.parse_duration(arg)
    return seconds is not None and 60 <= seconds <= 365 * 86400
