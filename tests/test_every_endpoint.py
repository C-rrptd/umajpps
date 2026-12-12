"""Every real JP endpoint (data/jp/response_schema.json) answers 200 with the real reply shape, careers included."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app

EPS = sorted(json.loads(Path("data/jp/response_schema.json").read_text(encoding="utf-8"))["endpoints"])


def test_every_endpoint_answers(tmp_path: Path) -> None:
    cfg = Settings(db_path=tmp_path / "t.db", backup_dir=tmp_path / "b", asset_override_dir=tmp_path / "o", asset_backup_dir=tmp_path / "ab",
                   master_mdb_path=tmp_path / "none.mdb", meta_sqlite_path=tmp_path / "none.sqlite")
    (tmp_path / "response_schema.json").write_bytes(Path("data/response_schema.json").read_bytes())
    with TestClient(create_app(cfg), raise_server_exceptions=False) as c:
        vid = c.post("/umamusume/tool/signup", json={"device_id": "x"}).json()["data_headers"]["viewer_id"]
        c.post("/umamusume/single_mode_pioneer/start", json={"viewer_id": vid, "single_mode_start_request_common": {"start_chara": {"card_id": 100101, "scenario_id": 11}}})
        bad = []
        for ep in EPS:
            r = c.post(f"/umamusume/{ep}", json={"viewer_id": vid, "sid": "s"})
            if r.status_code != 200 or r.json().get("response_code") != 1 or not isinstance(r.json().get("data"), dict):
                bad.append((ep, r.status_code, r.text[:120]))
        assert not bad, bad


def test_festa_start_carries_festa_data_set(tmp_path: Path) -> None:
    from server.services import career

    class M:
        def rows(self, sql, args=()):
            return [{"act_type": 1}, {"act_type": 2}] if "act_info" in sql else [{"act_type": 1, "chara_id": 1009}]

    d = career.festa_data_set(M())
    assert [a["act_type"] for a in d["act_info_array"]] == [1, 2] and d["evaluation_info_array"][0]["chara_id"] == 1009
    assert d["command_info_array"] and all(c["predict_gain_act_gauge_array"] for c in d["command_info_array"])


def test_setters_stick_and_getters_replay(tmp_path: Path) -> None:
    from server.services import persist
    from server.db import init_db

    db = tmp_path / "p.db"
    init_db(db)
    persist.apply(db, 1, "user/set_profile_card_info", {"profile_card_info": {"a": 1}, "sid": "s"}, {})
    out = persist.apply(db, 1, "user/get_profile_card_info", {}, {"profile_card_info": None, "other": 0})
    assert out == {"profile_card_info": {"a": 1}, "other": 0}
