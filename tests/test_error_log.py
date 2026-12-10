"""A crashing handler must leave a traceback in server_requests.log; unhandled-endpoint bookkeeping must not 500 the game."""

from __future__ import annotations

import shutil
from pathlib import Path

import msgpack
from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def _cfg(tmp: Path) -> Settings:
    shutil.copy(Path(__file__).parent.parent / "data" / "response_schema.json", tmp)
    return Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                    master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite", asset_dir=tmp / "dat")


def test_handler_exception_is_logged(tmp_path: Path) -> None:
    with TestClient(create_app(_cfg(tmp_path)), raise_server_exceptions=False) as c:
        c.app.state.master.get_summary = lambda: 1 / 0
        assert c.get("/health").status_code == 500
    log = (tmp_path / "server_requests.log").read_text(encoding="utf-8")
    assert "GET /health -> EXCEPTION" in log and "ZeroDivisionError" in log


def test_bookkeeping_failure_does_not_break_catch_all(tmp_path: Path, monkeypatch) -> None:
    from server.services import stubs

    monkeypatch.setattr(stubs, "note_unhandled", lambda *a: (_ for _ in ()).throw(RuntimeError("database is locked")))
    with TestClient(create_app(_cfg(tmp_path))) as c:
        body = msgpack.packb({"viewer_id": 1, "add_voice_data_array": [{"chara_id": 1001, "data_id": 12}]}, use_bin_type=True)
        r = c.post("/umamusume/note/save_voice", content=body, headers={"Content-Type": "application/x-msgpack"})
        assert r.status_code == 200
