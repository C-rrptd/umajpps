"""Upgrade endpoints persist; a duplicate gacha trainee pays out the goddess statue (item 115)."""
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.services import gacha, jp_features as jp
from server.services.auth import login
from server.db import db_session


def _app(tmp_path):
    cfg = Settings(db_path=tmp_path / "t.db", master_mdb_path=tmp_path / "none.mdb", meta_sqlite_path=tmp_path / "none.sqlite")
    return create_app(cfg), cfg


def test_upgrade_endpoints_persist(tmp_path):
    app, cfg = _app(tmp_path)
    with TestClient(app) as c:
        vid = login(cfg.db_path)["viewer_id"]
        with db_session(cfg.db_path) as conn:
            conn.execute("INSERT OR REPLACE INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at) VALUES (?, 100101, 3, 1, 'x')", (vid,))
        ctx = jp.Ctx(cfg.db_path, app.state.master, "0")
        up = jp.HANDLERS["card/rarity_upgrade"](ctx, vid, {"card_id": 100101})
        assert up["card_data"]["rarity"] == 4
        assert jp.HANDLERS["card/talent_strengthen"](ctx, vid, {"card_id": 100101})["card_data"]["talent_level"] == 2
        sk = jp.HANDLERS["card/skill_upgrade"](ctx, vid, {"card_id": 100101, "skill_id": 200011})
        assert sk["card_data"]["skill_data_array"] == [{"skill_id": 200011, "level": 2}]
        try:
            jp.HANDLERS["card/rarity_upgrade"](ctx, vid, {"card_id": 999})
            raise AssertionError("unowned card must be refused")
        except ValueError:
            pass


def test_duplicate_trainee_gives_statue(tmp_path):
    app, cfg = _app(tmp_path)
    with TestClient(app):
        vid = login(cfg.db_path)["viewer_id"]
        with db_session(cfg.db_path) as conn:
            conn.execute("UPDATE accounts SET fcoin = 100000 WHERE viewer_id = ?", (vid,))
        r1 = gacha.exec_gacha(cfg.db_path, app.state.master, vid, 1, 10, seed=1)
        r2 = gacha.exec_gacha(cfg.db_path, app.state.master, vid, 1, 10, seed=1)  # same seed: every card is now a duplicate
        dup = [x for x in r2["gacha_result_list"] if not x["new_flag"] and x["card_type"] == 1]
        assert dup and all(x["common_item_id"] == 115 and x["convert_common_item_num"] > 0 for x in dup)
        assert any(i["item_id"] == 115 for i in r2["item_list"])
