"""JP endpoints that used to fall through to empty defaults: state persists, shapes are what the client reads."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.services import movie_fetch


def _client(tmp: Path) -> tuple[TestClient, int]:
    meta = tmp / "meta.sqlite"
    con = sqlite3.connect(meta)
    con.execute("CREATE TABLE a (i INTEGER, n TEXT, d TEXT, g INTEGER, l INTEGER, c INTEGER, h TEXT, m TEXT, k INTEGER, s INTEGER)")
    con.execute("CREATE TABLE c (n TEXT, h TEXT)")
    con.commit()
    con.close()
    mdb = tmp / "master.mdb"
    con = sqlite3.connect(mdb)
    con.execute("CREATE TABLE card_data (id INTEGER, chara_id INTEGER, default_rarity INTEGER)")
    con.executemany("INSERT INTO card_data VALUES (?, ?, 3)", [(100101, 1001), (100201, 1002), (9000001, 9000)])
    con.commit()
    con.close()
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=mdb, meta_sqlite_path=meta, asset_dir=tmp / "dat")
    c = TestClient(create_app(cfg))
    c.__enter__()
    vid = c.post("/umamusume/tool/signup", json={"device_id": "x", "name": "T"}).json()["data_headers"]["viewer_id"]
    return c, vid


def _post(c: TestClient, ep: str, vid: int, **body):
    return c.post(f"/umamusume/{ep}", json={"viewer_id": vid, **body}).json()


def test_release_cards_pre_download_and_voice(tmp_path: Path) -> None:
    c, vid = _client(tmp_path)
    try:
        assert _post(c, "card/get_release_card_array", vid)["data"]["release_card_array"] == [100101, 100201]  # trial-card band excluded
        assert _post(c, "tool/get_pre_download_resource_version", vid)["data"]["resource_version"] == "00000000"
        d = _post(c, "note/save_voice", vid, add_voice_data_array=[{"chara_id": 1001, "data_id": 5}])["data"]
        assert d["state"] == 0 and d["practice_race_id"] == 0
    finally:
        c.__exit__(None, None, None)


def test_live_theater_saves_and_presets_persist(tmp_path: Path) -> None:
    c, vid = _client(tmp_path)
    try:
        assert _post(c, "live_theater/index", vid)["data"]["live_theater_save_info_array"] == []
        _post(c, "live_theater/live_start", vid, live_theater_save_info={"music_id": 1001, "x": 1})
        _post(c, "live_theater/live_start", vid, live_theater_save_info={"music_id": 1001, "x": 2})  # same song replaces
        assert [{k: v for k, v in e.items() if k in ("music_id", "x")} for e in _post(c, "live_theater/index", vid)["data"]["live_theater_save_info_array"]] == [{"music_id": 1001, "x": 2}]  # + the class fields dumpshape completes
        _post(c, "live_theater_performers_preset/update", vid, preset={"preset_id": 0, "preset_name": "A", "member_info_array": [1]})
        _post(c, "live_theater_performers_preset/update", vid, preset={"preset_id": 1, "preset_name": "B", "member_info_array": [2]})
        assert _post(c, "live_theater_performers_preset/index", vid)["data"]["preset_array"] == [{"preset_id": 1, "preset_name": "B", "member_info_array": [2]}]
    finally:
        c.__exit__(None, None, None)


def test_circle_make_list_leave(tmp_path: Path) -> None:
    c, vid = _client(tmp_path)
    try:
        assert _post(c, "circle/check_join", vid)["data"]["is_join_circle"] is False
        r = _post(c, "circle/make", vid, name="Team Uma", comment="hi", join_style=0, policy=1)
        assert r["data_headers"]["result_code"] == 1
        assert r["data"]["circle_info"]["name"] == "Team Uma" and r["data"]["circle_user"]["viewer_id"] == vid  # circle_user opens the circle screen
        assert _post(c, "circle/check_join", vid)["data"]["is_join_circle"] is True
        assert _post(c, "circle/make", vid, name="Again")["data_headers"]["result_code"] == 205  # already in one
        assert [x["name"] for x in _post(c, "circle/list", vid)["data"]["circle_info_array"]] == ["Team Uma"]
        room = _post(c, "circle/room_enter", vid)["data"]
        assert room["circle_info"]["member_num"] == 1 and room["circle_user_array"][0]["viewer_id"] == vid
        _post(c, "circle_user/leave", vid)
        assert _post(c, "circle/check_join", vid)["data"]["is_join_circle"] is False
        assert _post(c, "circle/list", vid)["data"]["circle_info_array"] == []  # last member out closes it
        assert _post(c, "circle/make", vid, name="")["data_headers"]["result_code"] == 205
    finally:
        c.__exit__(None, None, None)


def test_prefetch_all_banner_movies_reports_progress(tmp_path: Path, monkeypatch) -> None:
    movie_fetch._status.clear()
    movie_fetch._queue.clear()
    monkeypatch.setattr(movie_fetch, "_get", lambda url: b"12345")
    c, vid = _client(tmp_path)
    try:
        (tmp_path / "dat").mkdir()
        con = sqlite3.connect(tmp_path / "meta.sqlite")
        con.execute("INSERT INTO a VALUES (0, 'movie/m/gacha/222/gacha_222_1.usm', NULL, 0, 5, 0, 'AB123', 'movie', 0, 0)")
        con.commit()
        con.close()
        c.app.state.master.regular_gacha_ids = lambda: {222}
        r = c.post("/admin/api/banners/prefetch", json={"ids": [222]}).json()
        assert r["banners"] == 1 and r["files_queued"] == 1
        assert movie_fetch.wait_for(["AB123"], 5)
        s = c.get("/admin/api/banners/prefetch").json()
        assert s["total_files"] == 1 and s["missing"] == 0
    finally:
        c.__exit__(None, None, None)
