"""Festa/any career start with inheritance parents: parents travel in add_trained_chara_array, unknown ids are zeroed."""
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def test_start_returns_parents(tmp_path):
    cfg = Settings(db_path=tmp_path / "t.db", backup_dir=tmp_path / "b")
    with TestClient(create_app(cfg)) as c:
        vid = c.post("/umamusume/tool/signup", json={"device_id": "x"}).json()["data_headers"]["viewer_id"]
        ids = [t["trained_chara_id"] for t in c.post("/umamusume/trained_chara/load", json={"viewer_id": vid}).json()["data"]["trained_chara_array"]][:2]
        for fam in ("single_mode", "single_mode_festa"):
            body = {"viewer_id": vid, "single_mode_start_request_common": {"start_chara": {
                "card_id": 100101, "scenario_id": 15, "succession_trained_chara_id_1": ids[0], "succession_trained_chara_id_2": 999999}}}
            sc = c.post(f"/umamusume/{fam}/start", json=body).json()["data"]["single_mode_start_common"]
            assert [t["trained_chara_id"] for t in sc["add_trained_chara_array"]] == [ids[0]], fam
            assert sc["chara_info"]["succession_trained_chara_id_1"] == ids[0] and sc["chara_info"]["succession_trained_chara_id_2"] == 0
