"""Career start needs parents the picker accepts and a card to borrow; the log showed pre_single_mode/index answered with nulls."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def _client(tmp: Path) -> TestClient:
    shutil.copy(Path(__file__).resolve().parent.parent / "data" / "response_schema.json", tmp / "response_schema.json")  # the server reads it next to the db
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite", asset_dir=tmp / "dat")
    return TestClient(create_app(cfg))


def _signup(c: TestClient) -> int:
    return c.post("/umamusume/tool/signup", json={"device_id": "u-1"}).json()["data_headers"]["viewer_id"]


def test_veterans_are_the_players_own_not_borrowed(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        rows = c.post("/umamusume/trained_chara/load", json={"viewer_id": vid}).json()["data"]["trained_chara_array"]
        assert len(rows) >= 3
        for t in rows:
            assert t["owner_viewer_id"] == 0 and t["owner_trained_chara_id"] == 0  # a real id marks the horse as lent
            assert [g["position_id"] for g in t["succession_chara_array"]] == [10, 20, 11, 12, 21, 22]
            assert all(g["card_id"] // 100 != t["card_id"] // 100 for g in t["succession_chara_array"])


def test_pre_single_mode_offers_a_borrowable_support_card(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        d = c.post("/umamusume/pre_single_mode/index", json={"viewer_id": vid, "is_get_succession_all": True}).json()["data"]
        fs = d["friend_support_card_data"]
        assert fs["summary_user_info_array"] and len(fs["summary_user_info_array"]) == len(fs["support_card_data_array"])
        for s, card in zip(fs["summary_user_info_array"], fs["support_card_data_array"]):
            assert s["viewer_id"] == card["viewer_id"] and s["user_support_card"]["support_card_id"] == card["support_card_id"]
        assert "succession_trained_chara_data" in d  # schema defaults still filled


def test_limit_break_item_raises_owned_card(tmp_path: Path) -> None:
    from server.db import db_session

    with _client(tmp_path) as c:
        vid = _signup(c)
        with db_session(tmp_path / "t.db") as conn:
            conn.execute("INSERT OR REPLACE INTO user_support_cards (viewer_id, support_card_id, exp, limit_break_count, favorite_flag, stock, possess_time)"
                         " VALUES (?, 30001, 0, 1, 0, 1, 'x')", (vid,))
        r = c.post("/umamusume/support_card/limit_break_item", json={"viewer_id": vid, "support_card_id": 30001, "limit_break_item_id": 0, "limit_break_count": 2}).json()
        assert r["data"]["support_card_data"]["limit_break_count"] == 3


def test_start_uses_the_trainee_picked_in_start_chara(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        r = c.post("/umamusume/single_mode/start", json={"viewer_id": vid, "start_chara": {"card_id": 100201, "scenario_id": 1}}).json()["data"]
        assert r["single_mode_start_common"]["chara_info"]["card_id"] == 100201
