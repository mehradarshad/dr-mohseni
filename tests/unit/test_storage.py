from types import SimpleNamespace

import pytest

from mohseni.storage import db


def test_pending_and_revoked_stay_closed():
    db.ensure_chat(SimpleNamespace(id=-1, title="previous"))
    db.ensure_chat(SimpleNamespace(id=-2, title="pending"))
    db.approve(-1)
    db.unapprove(-1)
    for _ in range(2):
        db.init()
        assert not db.is_approved(-1)
        assert not db.is_approved(-2)


def test_profile_scoped():
    db.set_birth(-1, 11, 1370, 1, 1)
    db.set_gender(-1, 11, "m")
    db.set_nick(-1, 11, "A")
    assert not db.get_birth(-2, 11)
    assert not db.get_gender(-2, 11)
    assert not db.display_name(11, -2)


def test_rollback_import():
    with pytest.raises(OverflowError):
        db.bulk_import(-1, {(3, "abc"): 1}, {(3, "2026-01-01"): 2}, {3: ("a", 10**30)}, 100, "sig")
    assert db.word_stats(-1, "abc")[0] == 0
    assert not db.kv_get("wc_import_-1")
    assert db.stats_totals(-1)[0] == 0


def test_legacy_profiles_quarantined():
    db.q("INSERT INTO births VALUES(1,1370,1,1)")
    db.q("INSERT INTO nicks VALUES(-3,1,'test')")
    db.q("PRAGMA user_version=0")
    db.init()
    assert not db.get_birth(-3, 1)
    assert db.get_nick(-3, 1) == "test"
    db.del_nick(-3, 1)
    db.init()
    assert not db.get_nick(-3, 1)


def test_social_tools_keep_defaults_and_existing_choices_across_upgrade():
    keys = (
        "f_ship",
        "f_inactive",
        "f_lowchat",
        "f_silence",
        "f_price",
        "f_info",
        "f_tags",
        "f_t_movie",
        "f_t_anime",
        "f_t_pets",
        "f_t_jokes",
    )
    assert all(db.get_cfg(-1)[key] for key in keys)
    for cid, enabled in ((-1, True), (-2, False)):
        cfg = db.get_cfg(cid)
        cfg.update(dict.fromkeys(keys, enabled), f_ai=True, f_birth=True)
        db.save_cfg(cid)
    db.q("PRAGMA user_version=0")
    db.init()
    for cid, enabled in ((-1, True), (-2, False)):
        cfg = db.get_cfg(cid)
        assert all(cfg[key] is enabled for key in keys)
        assert not any(cfg[key] for key in ("public_stats", "f_ai", "f_birth"))
