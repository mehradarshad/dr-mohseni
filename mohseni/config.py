"""Load settings once, relative to the project, even under systemd or Docker."""

import logging
import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
if os.getenv("MOHSENI_OFFLINE") != "1":
    load_dotenv(ROOT / ".env")


def database_path():
    value = os.getenv("DB_PATH") or "bot.db"
    return value if value == ":memory:" else str(ROOT / Path(value).expanduser())


class Redact(logging.Formatter):
    def format(self, record):
        value = super().format(record)
        for key in (
            "BOT_TOKEN",
            "GEMINI_API_KEY",
            "GROQ_API_KEY",
            "TMDB_API_KEY",
            "NASA_API_KEY",
            "CAT_API_KEY",
            "TG_API_HASH",
            "AI_PROXY",
        ):
            secret = os.getenv(key)
            if secret:
                value = value.replace(secret, "[redacted]")
        return re.sub(r"(?i)([?&](?:api_key|key|token)=)[^&\s'\"]+", r"\1[redacted]", value)


def configure_logs():
    stream = logging.StreamHandler()
    stream.setFormatter(Redact("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[stream], force=True)
    for name in ("httpx", "httpcore", "openai"):
        logging.getLogger(name).setLevel(logging.WARNING)
