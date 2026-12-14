from telegram import InlineKeyboardButton as Btn
from telegram import InlineKeyboardMarkup as Kb

from mohseni.storage import db


def render_english(c, cfg, sec):
    def btn(label, kind, value):
        return Btn(label, callback_data=f"s|{c}|{kind}|{value}|{sec}")

    def menu(label, page):
        return btn(label, "m", page)

    rows = []
    title = "<b>Dr. Mohseni</b>"
    if sec == "home":
        rows = [[menu("Settings", "main"), menu("Help", "help")]]
    elif sec == "help":
        title += "\nReply to a member with /mute 10m, /unmute, /kick, /ban, /unban or /warn.\n/setup · /settings · /preview · /stats · /rules\n/privacy · /mydata · /forget · /summary\n/ship · /price · /weather · /wiki · /riddle · /trivia · /leaderboard"
    elif sec == "locks":
        title += " · Content filters\nTap to cycle off / delete / warn / mute / ban."
        items = [btn(f"{k} · {db.LOCK_MODES[v]}", "l", k) for k, v in cfg["locks"].items()]
        rows = [items[i : i + 2] for i in range(0, len(items), 2)]
    else:
        title += " · Group settings"
        rows = [
            [menu("Filters", "locks"), menu("Commands", "help")],
            [
                btn("Language · " + cfg["language"], "c", "language"),
                btn("Voice · " + cfg["persona"], "c", "persona"),
            ],
        ]
        for key, label in (
            ("captcha_on", "CAPTCHA"),
            ("flood_on", "Anti-spam"),
            ("welcome_on", "Welcome"),
            ("report_on", "Daily report"),
            ("f_ai", "AI · Gemini / Groq, last 10 messages"),
            ("count_words", "Count words"),
            ("import_on", "Import history"),
            ("f_ship", "Ship"),
            ("f_inactive", "Inactive reminders"),
            ("f_games", "Games"),
            ("f_info", "Utilities"),
            ("f_birth", "Birthdays"),
        ):
            rows.append([btn(("✓ " if cfg[key] else "○ ") + label, "t", key)])
    if sec not in ("home", "main"):
        rows.append([menu("Back", "home" if sec == "help" else "main")])
    rows.append([btn("Close", "x", "")])
    return title, Kb(rows)
