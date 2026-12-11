"""A duplicate trainee card becomes pieces (piece id == card id), saved and returned at login."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.db import db_session
from server.main import create_app
from server.services import items, pieces


class FakeMaster:
    def exchange_row(self, ex: int) -> dict:
        return {"change_item_category": 50, "change_item_id": 100901, "change_item_num": 1, "pay_item_id": 0, "pay_item_num": 0}

    def has_id(self, table: str, row_id: int) -> bool:
        return True

    def valid_card_rarity(self, card_id: int, rarity: int) -> int:
        return rarity

    def duplicate_pieces(self, card_id: int, rarity: int | None = None) -> int:
        return 20


def _account(tmp: Path) -> tuple[TestClient, Path, int]:
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite")
    c = TestClient(create_app(cfg))
    c.__enter__()
    r = c.post("/umamusume/tool/signup", json={"device_id": "x", "name": "T"}).json()
    return c, cfg.db_path, r["data_headers"]["viewer_id"]


def test_exchange_new_card_then_duplicates_give_pieces(tmp_path: Path) -> None:
    c, db, vid = _account(tmp_path)
    try:
        out = items.exchange(db, FakeMaster(), vid, {"exchange_id": 1, "count": 3}, {})
        rs = out["reward_summary_info"]
        assert len(rs["add_card_list"]) == 1  # first copy is the card
        assert rs["add_piece_list"] == [{"piece_id": 100901, "piece_num": 40}]  # two further copies
        out = items.exchange(db, FakeMaster(), vid, {"exchange_id": 1, "count": 1}, {})
        assert out["reward_summary_info"]["add_card_list"] == []
        with db_session(db) as conn:
            assert pieces.listing(conn, vid) == [{"piece_id": 100901, "piece_num": 60}]
        login = c.post("/umamusume/load/index", json={"viewer_id": vid, "sid": ""}).json()["data"]
        assert {"piece_id": 100901, "piece_num": 60} in login["piece_list"]
    finally:
        c.__exit__(None, None, None)


def test_piece_total_is_capped(tmp_path: Path) -> None:
    c, db, vid = _account(tmp_path)
    try:
        with db_session(db) as conn:
            pieces.add(conn, vid, 5, pieces.MAX_PIECES)
            pieces.add(conn, vid, 5, 10)
            assert pieces.listing(conn, vid) == [{"piece_id": 5, "piece_num": pieces.MAX_PIECES}]
    finally:
        c.__exit__(None, None, None)
