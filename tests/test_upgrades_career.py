"""Scenario careers (festa), goddess statues from duplicate pulls, card upgrades."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.db import db_session
from server.main import create_app
from server.services import gacha, items, pieces, upgrades


class M:  # master with the real gacha_piece / upgrade rows
    def gacha_piece(self, r): return {"piece_type": 2, "piece_num": {1: 1, 2: 3, 3: 20}[r], "item_category": 97, "item_id": 115}
    def card_default_rarity(self, c): return 3
    def valid_card_rarity(self, c, r): return r
    def gacha_additional_pieces(self, *a): return 5
    def gacha_card_type(self, g): return 1
    def get_gacha_pool(self, g): return [{"card_id": 100101, "card_type": 1, "rarity": 3, "odds": 1}]
    def resolve_gacha_target(self, t): return None
    def find_money_item_ids(self): return [59]
    def row(self, sql, args=()):
        if "need_piece_num_data" in sql: return {"piece_num": 25}
        if "card_talent_level_upgrade_item" in sql: return {"item_id_1": 10, "item_num_1": 15}
        return None
    def rows(self, sql, args=()): return [{"money_num": 20000}] if "money_num" in sql else []


def _env(tmp: Path):
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite")
    (tmp / "response_schema.json").write_bytes(Path("data/response_schema.json").read_bytes())  # the server reads it next to the db
    c = TestClient(create_app(cfg)); c.__enter__()
    return c, cfg.db_path, c.post("/umamusume/tool/signup", json={"device_id": "x"}).json()["data_headers"]["viewer_id"]


def test_duplicate_pull_gives_goddess_statues_and_bonus_pieces(tmp_path: Path) -> None:
    c, db, vid = _env(tmp_path)
    try:
        with db_session(db) as conn:
            conn.execute("UPDATE accounts SET fcoin = 100000 WHERE viewer_id = ?", (vid,))
            conn.execute("INSERT OR REPLACE INTO user_cards VALUES (?, 100101, 3, 1, 'x')", (vid,))
        out = gacha.exec_gacha(db, M(), vid, 1, 1, seed=1)
        r = out["gacha_result_list"][0]
        assert (r["common_item_id"], r["convert_common_item_num"], r["additional_piece_num"]) == (115, 20, 5)
        assert out["reward_summary_info"]["add_item_list"] == [{"item_id": 115, "number": 20}]
        with db_session(db) as conn:
            assert conn.execute("SELECT number FROM user_items WHERE item_id = 115").fetchone()[0] == 20
            assert pieces.listing(conn, vid) == [{"piece_id": 100101, "piece_num": 5}]
    finally:
        c.__exit__(None, None, None)


def test_talent_upgrade_spends_items_and_money(tmp_path: Path) -> None:
    c, db, vid = _env(tmp_path)
    try:
        with db_session(db) as conn:
            conn.execute("INSERT OR REPLACE INTO user_cards VALUES (?, 100101, 3, 1, 'x')", (vid,))
            conn.execute("UPDATE accounts SET coin = 50000 WHERE viewer_id = ?", (vid,))
            pieces.add_item(conn, vid, 10, 20)
        out = upgrades.talent_strengthen(db, M(), vid, {"card_id": 100101, "new_talent_level": 2})
        assert out["card_data"]["talent_level"] == 2
        with db_session(db) as conn:
            assert conn.execute("SELECT number FROM user_items WHERE item_id = 10").fetchone()[0] == 5
            assert conn.execute("SELECT coin FROM accounts").fetchone()[0] == 30000
        try:
            upgrades.talent_strengthen(db, M(), vid, {"card_id": 100101, "new_talent_level": 3})
            raise AssertionError("short on items must refuse")
        except ValueError:
            pass
    finally:
        c.__exit__(None, None, None)


def test_festa_career_flows_through_router(tmp_path: Path) -> None:
    c, db, vid = _env(tmp_path)
    try:
        body = {"viewer_id": vid, "single_mode_start_request_common": {"start_chara": {"card_id": 100603, "scenario_id": 15,
                "support_card_ids": [30323, 0, 0, 0, 0, 0]}, "use_tp": 30}}
        d = c.post("/umamusume/single_mode_festa/start", json=body).json()["data"]
        ci = d["single_mode_start_common"]["chara_info"]
        assert ci["card_id"] == 100603 and ci["scenario_id"] == 15 and "festa_data_set" in d
        e = c.post("/umamusume/single_mode_festa/exec_command", json={"viewer_id": vid, "single_mode_exec_command_request_common": {"command_id": 101}}).json()["data"]
        assert e["chara_info"]["turn"] == 2 and e["chara_info"]["speed"] > ci["speed"]
        assert "chara_info" in c.post("/umamusume/single_mode_festa/check_event", json={"viewer_id": vid}).json()["data"]
    finally:
        c.__exit__(None, None, None)


def test_mlb_grant_sets_max_level_exp(tmp_path: Path) -> None:
    c, db, vid = _env(tmp_path)

    class SM:
        def support_max_exp(self, sid, lb): return 118185
    try:
        with db_session(db) as conn:
            conn.execute("INSERT OR REPLACE INTO user_support_cards (viewer_id, support_card_id, limit_break_count, stock, possess_time) VALUES (?, 30001, 4, 1, 'x')", (vid,))
            assert items.maxout_support(conn, SM(), vid) >= 1
            assert items.maxout_support(conn, SM(), vid) == 0  # idempotent
            assert conn.execute("SELECT exp FROM user_support_cards WHERE support_card_id = 30001").fetchone()[0] == 118185
    finally:
        c.__exit__(None, None, None)
