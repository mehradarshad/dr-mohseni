"""Offline checks for independent failure paths in the Telegram application."""

import asyncio
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from telegram.error import TelegramError

from mohseni import app as bot
from mohseni import utils
from mohseni.integrations import ai
from mohseni.storage import db
from tests.fakes.telegram import ADMIN, CALLS, CHAT, USER, Fake, calls, cbq, feed, msg, texts


@pytest.fixture
def session():
    def run(test):
        async def exercise():
            db.approve(CHAT)
            cfg = db.get_cfg(CHAT)
            cfg.update(f_silence=False, f_inactive=False, f_lowchat=False)
            app = bot.build_app("123:ABC", request=Fake())
            await app.initialize()
            CALLS.clear()
            try:
                await test(app, cfg)
            finally:
                await app.shutdown()

        asyncio.run(exercise())

    return run


@pytest.mark.parametrize(
    "line",
    [
        "کیک تولد خیلی خوب بود",
        "ببند در رو",
        "آزاد شد؟",
        "حذف پیام کار نمی‌کند",
        "بن به نظر من اشتباهه",
        "سکوت ۰",
        "سکوت 8s",
        "/mute nonsense",
    ],
)
def test_conversation_is_not_a_command(session, line):
    async def case(app, cfg):
        await feed(app, msg(ADMIN, line, reply_to=msg(USER, "hi")["message"]))
        assert not any(
            calls(method)
            for method in (
                "restrictChatMember",
                "banChatMember",
                "deleteMessage",
                "deleteMessages",
                "unbanChatMember",
            )
        )

    session(case)


def test_kick_requires_author_and_one_use(session):
    async def case(app, cfg):
        await feed(app, msg(ADMIN, "کیک", reply_to=msg(USER, "hi")["message"]))
        assert not calls("banChatMember")
        key = calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        await feed(app, cbq(key, uid=USER))
        assert not calls("banChatMember")
        await feed(app, cbq(key))
        await feed(app, cbq(key))
        assert len(calls("banChatMember")) == 1

    session(case)


def test_automatic_ban_visible_and_reversible(session):
    async def case(app, cfg):
        cfg["locks"]["links"] = 4
        await feed(app, msg(ADMIN, "/preview https://example.org"))
        assert "links → ban" in texts()[-1]
        assert not db.events(CHAT)
        assert not calls("banChatMember")

        await feed(app, msg(USER, "https://example.org"))
        assert db.list_punish(CHAT, "ban") == [(USER, 0)]
        row = db.events(CHAT)[0]
        assert row["action"] == "ban" and row["actor"] == "auto"
        await feed(app, msg(ADMIN, "/audit ban"))
        private_log = calls("sendMessage")[-1]
        assert private_log["chat_id"] == ADMIN
        assert f"#{row['id']}" in private_log["text"]

        await feed(app, msg(ADMIN, f"/undo {row['id']}"))
        key = calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        await feed(app, cbq(key, uid=USER))
        assert not calls("unbanChatMember")
        await feed(app, cbq(key))
        await feed(app, cbq(key))
        assert len(calls("unbanChatMember")) == 1
        assert not db.list_punish(CHAT, "ban")
        assert db.events(CHAT)[0]["action"] == "unban"

    session(case)


def test_captcha_send_failure_rolls_back(session):
    async def case(app, cfg):
        cfg["captcha_on"] = True
        with patch.object(type(app.bot), "send_message", side_effect=TelegramError("timeout")):
            await feed(app, msg(USER, new_chat_members=[dict(id=8, first_name="New", is_bot=False)]))
        assert len(calls("restrictChatMember")) == 2
        assert calls("restrictChatMember")[0]["until_date"]
        assert not db.captcha_get(CHAT, 8)

    session(case)


def test_captcha_failed_release_retries_without_kick(session):
    async def case(app, cfg):
        cfg["captcha_on"] = True
        await feed(app, msg(USER, new_chat_members=[dict(id=8, first_name="New", is_bot=False)]))
        data = cbq(f"cp|{CHAT}|8", uid=8)
        data["callback_query"]["message"]["message_id"] = db.captcha_get(CHAT, 8)[0]
        with patch.object(type(app.bot), "restrict_chat_member", side_effect=TelegramError("timeout")):
            await feed(app, data)
        assert db.captcha_get(CHAT, 8)[0] == 0
        assert not calls("banChatMember")
        assert "✅" not in calls("answerCallbackQuery")[-1]["text"]

    session(case)


def test_manual_lock_survives_daytime_schedule(session, monkeypatch):
    async def case(app, cfg):
        cfg.update(autolock_on=True, autolock_from="23:00", autolock_to="07:00")
        monkeypatch.setattr(utils, "now_local", lambda: datetime(2026, 1, 1, 12, tzinfo=utils.TZ))
        await feed(app, msg(ADMIN, "قفل گروه 30"))
        await bot.tick(SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
        assert cfg["group_locked"] and cfg["manual_lock"]
        assert len(calls("setChatPermissions")) == 1

    session(case)


def test_scheduler_skips_revoked(session):
    async def case(app, cfg):
        cfg.update(report_on=True, report_time=utils.now_local().strftime("%H:%M"))
        db.save_cfg(CHAT)
        db.unapprove(CHAT)
        await bot.tick(SimpleNamespace(bot=app.bot, job_queue=app.job_queue))
        assert not calls("sendMessage")

    session(case)


def test_ai_lifecycle_and_summary(session):
    async def case(app, cfg):
        await feed(app, msg(USER, "private content"))
        assert ai.history(CHAT) == []
        await feed(app, cbq(f"s|{CHAT}|t|f_ai|ai"))
        await feed(app, msg(USER, "public content"))
        with patch.object(ai, "ask", new_callable=AsyncMock, return_value="summary") as ask:
            await feed(app, msg(ADMIN, "/summary"))
            assert "public content" in str(ask.await_args)
            assert "private content" not in str(ask.await_args)
            assert ask.await_args.kwargs["summary"]
        await feed(app, cbq(f"s|{CHAT}|t|f_ai|ai"))
        assert ai.history(CHAT) == []

    session(case)


def test_ai_error_hides_key(monkeypatch, caplog):
    monkeypatch.setenv("GEMINI_API_KEY", "fake-test-secret")

    async def fail(self, url, params, json):
        return httpx.Response(400, request=httpx.Request("POST", url, params=params))

    monkeypatch.setattr(httpx.AsyncClient, "post", fail)
    asyncio.run(ai.ask(17, "x", "hi", []))
    assert "400" in caplog.text and "fake-test-secret" not in caplog.text


def test_forget_is_scoped(session):
    async def case(app, cfg):
        db.set_nick(CHAT, USER, "A")
        db.set_nick(-2, USER, "B")
        db.add_warn(CHAT, USER)
        await feed(app, msg(USER, "/forget"))
        key = calls("sendMessage")[-1]["reply_markup"]["inline_keyboard"][0][0]["callback_data"]
        await feed(app, cbq(key, uid=USER))
        assert db.get_nick(CHAT, USER) is None and db.get_nick(-2, USER) == "B"
        assert db.get_warns(CHAT, USER) == 1

    session(case)


def test_english(session):
    async def case(app, cfg):
        await feed(app, msg(ADMIN, "/language en"))
        await feed(app, msg(USER, "/help"))
        assert "Dr. Mohseni" in texts()[-1]
        await feed(app, msg(USER, "doctor"))
        assert "doctor" in texts()[-1]

    session(case)


def test_profile_slash_commands(session):
    async def case(app, cfg):
        await feed(app, msg(USER, "/setname آرام"))
        await feed(app, msg(USER, "/setgender female"))
        await feed(app, msg(USER, "/setbirth ۱۳۷۰/۰۱/۱۲"))
        assert db.get_names(CHAT, USER)[0][1] == "آرام"
        assert db.get_gender(CHAT, USER) == "f"
        assert tuple(db.get_birth(CHAT, USER)) == (1370, 1, 12)
        await feed(app, msg(ADMIN, "/setgender male", reply_to=msg(USER, "hi")["message"]))
        assert db.get_gender(CHAT, USER) == "f"

    session(case)
