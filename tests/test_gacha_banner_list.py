"""gacha/index lists exactly one banner, preferring one whose intro movie exists in the manifest."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app


def _client(tmp: Path, names: list[str]) -> TestClient:
    meta = tmp / "meta.sqlite"
    con = sqlite3.connect(meta)
    con.execute("CREATE TABLE a (i INTEGER, n TEXT, d TEXT, g INTEGER, l INTEGER, c INTEGER, h TEXT, m TEXT, k INTEGER, s INTEGER)")
    con.execute("CREATE TABLE c (n TEXT, h TEXT)")
    con.executemany("INSERT INTO a VALUES (0, ?, NULL, 0, 1, 0, 'H', 'movie', 0, 0)", [(n,) for n in names])
    con.commit()
    con.close()
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=meta, asset_dir=tmp / "dat")
    return TestClient(create_app(cfg))


def _ids(c: TestClient) -> list[int]:
    r = c.post("/umamusume/gacha/index", json={"viewer_id": 1}).json()["data"]["gacha_info_list"]
    return [g["id"] for g in r]


def test_default_lists_one_banner_with_movie(tmp_path: Path) -> None:
    with _client(tmp_path, ["movie/m/gacha/222/gacha_222_1.usm"]) as c:
        m = c.app.state.master
        m.latest_gacha_id = lambda t, now: {1: 111, 2: 222}[t]  # newest trainee banner has no movie
        assert m.gacha_movie_ids() == {222}
        assert _ids(c) == [222]
        m.gacha_movie_ids = lambda: set()  # no manifest info: first candidate, still only one
        assert _ids(c) == [111]


def test_chosen_banner_is_listed_alone_and_dropdown_flags_missing_movie(tmp_path: Path) -> None:
    with _client(tmp_path, ["movie/m/gacha/222/gacha_222_1.usm"]) as c:
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "30486"})
        assert _ids(c) == [30486]
        c.app.state.master.list_gacha_banners = lambda limit=100: [{"id": 222, "name": "a"}, {"id": 333, "name": "b"}]
        flags = {b["id"]: b["has_movie"] for b in c.get("/admin/api/overview").json()["banners"]}
        assert flags == {222: True, 333: False}
