"""Admin card / character givers accept either id kind and always do something."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.db import db_session
from server.main import create_app


class FakeMaster:
    """Card 100401 belongs to character 1004; 1005's first card is 100501; 30019 is a support card."""

    def all_chara_ids(self) -> list[int]:
        return [1004, 1005]

    def resolve_chara_id(self, i: int) -> int | None:
        return {1004: 1004, 1005: 1005, 100401: 1004, 100501: 1005}.get(i)

    def resolve_gacha_target(self, i: int) -> dict | None:
        return {100401: {"card_type": 1, "card_id": 100401, "rarity": 3}, 1005: {"card_type": 1, "card_id": 100501, "rarity": 3},
                30019: {"card_type": 2, "card_id": 30019, "rarity": 3}}.get(i)

    def duplicate_pieces(self, card_id: int, rarity: int | None = None) -> int:
        return 20


def _setup(tmp: Path) -> tuple[TestClient, Path, int]:
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite")
    app = create_app(cfg)
    c = TestClient(app)
    c.__enter__()
    app.state.master = FakeMaster()
    vid = c.post("/umamusume/tool/signup", json={"device_id": "x", "name": "T"}).json()["data_headers"]["viewer_id"]
    return c, cfg.db_path, vid


def test_character_giver_accepts_a_card_id(tmp_path: Path) -> None:
    c, db, vid = _setup(tmp_path)
    try:
        assert c.post(f"/admin/api/accounts/{vid}/charas", json={"chara_id": 100401}).status_code == 200
        with db_session(db) as conn:
            assert conn.execute("SELECT chara_id FROM user_charas WHERE viewer_id = ? AND chara_id = 1004", (vid,)).fetchone()
        assert c.post(f"/admin/api/accounts/{vid}/charas", json={"chara_id": 999999}).status_code == 400
    finally:
        c.__exit__(None, None, None)


def test_card_giver_accepts_chara_id_and_duplicates_still_give(tmp_path: Path) -> None:
    c, db, vid = _setup(tmp_path)
    try:
        r = c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 1005}).json()
        assert r["status"] == "granted" and r["card_id"] == 100501
        r = c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 1005}).json()
        assert r["status"] == "duplicate" and "20 pieces" in r["message"]
        c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 30019, "mlb": False})
        assert c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 30019, "mlb": False}).json()["status"] == "duplicate"
        with db_session(db) as conn:
            assert conn.execute("SELECT number FROM user_pieces WHERE piece_id = 100501").fetchone()[0] == 20
            assert tuple(conn.execute("SELECT limit_break_count, stock FROM user_support_cards WHERE support_card_id = 30019").fetchone()) == (1, 1)  # duplicate = one limit break
    finally:
        c.__exit__(None, None, None)


def test_support_card_giver_gives_mlb_by_default(tmp_path: Path) -> None:
    c, db, vid = _setup(tmp_path)
    try:
        r = c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 30019}).json()
        assert r["status"] == "granted" and "MLB" in r["message"]
        with db_session(db) as conn:
            assert conn.execute("SELECT limit_break_count FROM user_support_cards WHERE support_card_id = 30019").fetchone()[0] == 4
        # an owned card at 0 limit breaks is raised straight to MLB
        with db_session(db) as conn:
            conn.execute("UPDATE user_support_cards SET limit_break_count = 0 WHERE support_card_id = 30019")
        assert c.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 30019}).json()["status"] == "duplicate"
        with db_session(db) as conn:
            assert conn.execute("SELECT limit_break_count FROM user_support_cards WHERE support_card_id = 30019").fetchone()[0] == 4
        assert c.post("/admin/api/accounts/999/cards", json={"card_id": 30019}).status_code == 404
    finally:
        c.__exit__(None, None, None)
