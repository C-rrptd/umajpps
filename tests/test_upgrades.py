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
