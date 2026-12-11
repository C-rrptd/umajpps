"""Scenario URL families (single_mode_<x>/...) must reach the career code, not the all-zero default."""
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def test_scenario_start_and_command(tmp_path):
    cfg = Settings(db_path=tmp_path / "t.db", backup_dir=tmp_path / "b")
    with TestClient(create_app(cfg)) as c:
        vid = c.post("/umamusume/tool/signup", json={"device_id": "x"}).json()["data_headers"]["viewer_id"]
        for fam in ("single_mode", "single_mode_onsen", "single_mode_ramen", "single_mode_mecha"):
            body = {"viewer_id": vid, "start_chara": {"card_id": 100101, "scenario_id": 1, "support_card_ids": [30001]}}
            r = c.post(f"/umamusume/{fam}/start", json=body).json()
            assert r["data"]["single_mode_start_common"]["chara_info"]["card_id"] == 100101, fam
            r = c.post(f"/umamusume/{fam}/exec_command", json={"viewer_id": vid, "command_id": 101}).json()
            assert r["data"]["chara_info"]["turn"] == 2, fam
