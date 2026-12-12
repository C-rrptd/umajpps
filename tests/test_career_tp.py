import msgpack
from fastapi.testclient import TestClient

from server.config import Settings
from server.db import db_session
from server.main import create_app
from server.services.auth import login


def test_career_start_never_drains_tp(tmp_path):
    cfg = Settings(db_path=tmp_path / "t.db", master_mdb_path=tmp_path / "n.mdb", meta_sqlite_path=tmp_path / "n.sqlite")
    with TestClient(create_app(cfg)) as c:
        vid = login(cfg.db_path)["viewer_id"]
        for _ in range(5):  # 5 x 30 TP used to leave 0 and block the next START
            body = {"viewer_id": vid, "single_mode_start_request_common": {"use_tp": 30, "start_chara": {"card_id": 100101, "support_card_ids": [30001]}}}
            r = c.post("/umamusume/single_mode/start", content=msgpack.packb(body), headers={"content-type": "application/x-msgpack"})
            assert r.status_code == 200
        with db_session(cfg.db_path) as conn:
            assert conn.execute("SELECT tp FROM accounts WHERE viewer_id = ?", (vid,)).fetchone()["tp"] == 100
        assert (cfg.db_path.parent / "career_trace.jsonl").is_file()
