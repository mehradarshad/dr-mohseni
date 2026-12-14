import os
import socket

import pytest

os.environ.update(
    MOHSENI_OFFLINE="1",
    DB_PATH=":memory:",
    TIMEZONE="Asia/Tehran",
    OWNER_IDS="",
    OWNER_USERNAME="",
    BOT_TOKEN="",
    GEMINI_API_KEY="",
    GROQ_API_KEY="",
    AI_PROXY="",
    TMDB_API_KEY="",
)


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    from mohseni import app, utils
    from mohseni.features import common, fun
    from mohseni.integrations import ai
    from mohseni.storage import db

    def deny(*args, **kwargs):
        raise AssertionError("Unexpected external network access")

    monkeypatch.setattr(socket, "getaddrinfo", deny)
    monkeypatch.setattr(socket.socket, "connect", deny)
    monkeypatch.setattr(db, "DB_PATH", str(tmp_path / "test.db"))
    monkeypatch.setattr(utils, "OWNER_IDS", set())
    for cache in [
        utils._admins,
        ai._clients,
        ai._cool,
        ai._hist,
        common._cd,
        fun._cmd_log,
        app.HANDLED,
        app._flood,
        app._notified,
    ]:
        cache.clear()
    db.init()
    yield
    db.close()
