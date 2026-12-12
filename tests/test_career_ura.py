"""URA careers must carry a filled ura_data_set (command and partner rows), not the all-empty schema default."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def _client(tmp: Path) -> tuple[TestClient, int]:
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite")
    (tmp / "response_schema.json").write_bytes(Path("data/response_schema.json").read_bytes())
    c = TestClient(create_app(cfg))
    c.__enter__()
    return c, c.post("/umamusume/tool/signup", json={"device_id": "x"}).json()["data_headers"]["viewer_id"]


def test_ura_start_and_load_fill_ura_data_set(tmp_path: Path) -> None:
    c, vid = _client(tmp_path)
    try:
        start = c.post("/umamusume/single_mode/start", json={"viewer_id": vid, "start_chara": {"card_id": 100101, "scenario_id": 1, "support_card_ids": [30001, 30002]}}).json()["data"]
        ura = start["ura_data_set"]
        assert {(r["command_type"], r["command_id"]) for r in ura["command_info_array"]} >= {(1, 101), (1, 106), (3, 301), (7, 701), (8, 801)}
        assert [r["target_id"] for r in ura["evaluation_info_array"]] == [1, 2]
        load = c.post("/umamusume/single_mode/load", json={"viewer_id": vid}).json()["data"]
        assert load["ura_data_set"]["command_info_array"] == ura["command_info_array"]
    finally:
        c.__exit__(None, None, None)
