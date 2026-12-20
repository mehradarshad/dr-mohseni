# Dr. Mohseni 2.0.0 · Telegram Group Manager

A Persian-first Telegram bot for groups where a conversation and a moderation command can start with the same word. It understands Persian digits and spelling variants, checks permissions, and lets group admins test a rule before applying it.

[راهنمای فارسی](docs/README.fa.md) · [Architecture and data](docs/architecture.md) · [Command reference](docs/commands.md)

[**Download the 36-second animated walkthrough (MP4)**](https://github.com/mehradarshad/mehradarshad/releases/download/portfolio-demos-v1/dr-mohseni-walkthrough.mp4)

This illustrated offline scenario shows how a moderator previews a rule and reverses a ban, even when the confirmation button is tapped twice. It uses simulated data.

![An ordinary Persian sentence and a kick command follow different paths](docs/cover.png)

## Try the command parser offline

With the development dependencies installed, run the [regression cases](tests/integration/test_regressions.py) with a fake Telegram adapter. They check conversation, one-time confirmation and rule previews without a bot token.

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q tests/integration/test_regressions.py
```

## What the bot does

| Capability | Example |
|---|---|
| Persian command routing | An admin replying with «کیک تولد خیلی خوب بود» sends no kick request. «کیک» asks for confirmation tied to that admin and group. |
| Moderation | Content filters, word lists, duplicate detection, flood limits, warnings, timed restrictions, CAPTCHA and independent manual and overnight locks |
| Accountability | Search moderation records by action, actor, target or reason. Undo an active bot-issued mute or ban. Deleted messages cannot be restored. |
| Group experience | Persian and English onboarding and in-group settings, configurable formal, friendly and Doctor voices, Jalali dates, social pairings, inactivity reminders, games and scores |
| Utilities | Prices, weather, Wikipedia, cinema, anime, pets, fortunes, Hafez and astronomy. Network tools depend on their providers. |
| Optional AI | Replies to mentions and replies, plus admin summaries. Gemini is tried first and Groq is the fallback when configured. |
| Member controls | Group-scoped profiles, private data summary, confirmed erasure, optional word counts and aggregate activity reports |

English covers onboarding, the main panel, core moderation messages, AI and privacy. Persian social content, games, some utility responses and advanced controls retain their original wording.

## Run the bot

From the repository root, use Python 3.11 or newer.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

1. Create a Telegram bot, then run `cp -n .env.example .env` in a fresh checkout. Keep any existing .env file.
2. Fill in `BOT_TOKEN` and `OWNER_IDS`. Use numeric Telegram user IDs separated by commas. Owner access is global. Usernames do not grant ownership.
3. Start with `python bot.py`. Each owner should send the bot `/start` privately before inviting it. Add it as a group admin with the permissions needed for the features you enable. Approve an invitation in the owner chat if prompted.
4. Send `/setup` in the group. Review message deletion, member restrictions and pinning, then pick the language and voice. Use `/settings` for rules and `/privacy` for data controls.

### Test a rule in Telegram

In a test group, open `/settings` as an admin and set the link filter to warn. Send `/preview example.org` to check the decision using the saved settings. Then send a link from an ordinary member account and use `/audit warn` to review the recorded action in a private message.

### Optional integrations

| Environment variables | Purpose |
|---|---|
| `TIMEZONE`, `DB_PATH` | Defaults are Asia/Tehran and bot.db in the project root |
| `GEMINI_API_KEY`, `GROQ_API_KEY` | Configure either or both. An admin must also enable AI for the group. |
| `GEMINI_MODEL`, `GROQ_MODEL`, `AI_PROXY` | Provider model overrides and optional proxy |
| `TMDB_API_KEY`, `NASA_API_KEY`, `CAT_API_KEY` | Optional media services |
| `TG_API_ID`, `TG_API_HASH` | Optional local history importer using a separate Telegram user session |

### Docker Compose

After configuring .env, run `docker compose up --build -d`. The process runs as a non-root user. Compose uses its own named volume at `/data`. It does not import an existing local bot.db. Stop the local polling process before starting Compose with the same token.

### Upgrading

Back up the database with the bot stopped. The first launch migrates the schema to version 2. Existing approvals are preserved. Unapproved chats stay unapproved. Older group names migrate once. Legacy global gender and birth data are left in the database without assigning them to any group. AI and birthday announcements start off after migration. Check numeric owner IDs and re-enable only the features you want.

## Development

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
ruff check .
ruff format --check .
```

The test suite uses a fake Telegram request adapter, temporary SQLite databases and mocked external calls. GitHub Actions runs Python checks and a separate container smoke test.

See [architecture and limitations](docs/architecture.md) for storage, permissions, history imports, and data retention. See [LICENSE](LICENSE) for distribution terms.
