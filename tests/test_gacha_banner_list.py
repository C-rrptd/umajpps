"""gacha/index lists chosen + extra + running movie banners; movie-less ones go last."""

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


def test_default_prefers_banner_with_movie(tmp_path: Path) -> None:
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


def test_multi_banner_list_movie_first_and_extras(tmp_path: Path) -> None:
    with _client(tmp_path, ["movie/m/gacha/222/a.usm", "movie/m/gacha/333/a.usm"]) as c:
        m = c.app.state.master
        m.running_gacha_with_movie = lambda now, limit=8: [333, 222]
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "999"})  # chosen, no movie
        c.put("/admin/api/gacha/extra-banners", json={"ids": [222, 444]})
        assert _ids(c) == [222, 333, 999, 444]  # movie banners first, no-movie (chosen/extra) last, deduped


def test_shop_exchange_grants_item_and_item_index_lists_it(tmp_path: Path) -> None:
    import msgpack
    with _client(tmp_path, []) as c:
        m = c.app.state.master
        m.exchange_row = lambda i: {"item_id": 7, "item_num": 3} if i == 5 else None
        m.has_id = lambda t, i: True
        vid = c.post("/umamusume/tool/signup", content=msgpack.packb({"device_id": "x", "name": "t"}),
                     headers={"Content-Type": "application/x-msgpack"})
        vid = msgpack.unpackb(vid.content, raw=False)["data_headers"]["viewer_id"]
        r = c.post("/umamusume/item/exchange", json={"viewer_id": vid, "item_exchange_id": 5, "exchange_num": 2}).json()["data"]
        assert r["reward_summary_info"]["add_item_list"] == [{"item_id": 7, "number": 6}]
        assert r["use_item_info"]["item_id"] != 0  # item 0 crashes the client
        assert {"item_id": 7, "number": 6} in c.post("/umamusume/item/index", json={"viewer_id": vid}).json()["data"]["item_list"]


def test_only_playable_non_stamp_banners_and_fake_movies_quarantined(tmp_path: Path) -> None:
    from server.master_data import MasterDataStore
    from server.services import assets

    meta = tmp_path / "meta.sqlite"
    con = sqlite3.connect(meta)
    con.execute("CREATE TABLE a (i INTEGER, n TEXT, d TEXT, g INTEGER, l INTEGER, c INTEGER, h TEXT, m TEXT, k INTEGER, s INTEGER)")
    con.executemany("INSERT INTO a VALUES (0, ?, NULL, 0, ?, 0, ?, 'movie', 0, 0)",
                    [("movie/m/gacha/111/g.usm", 5, "AAAA"), ("movie/m/gacha/222/g.usm", 9, "BBBB"), ("movie/m/gacha/333/g.usm", 4, "CCCC")])
    con.commit()
    con.close()
    master = tmp_path / "master.mdb"
    con = sqlite3.connect(master)
    con.execute("CREATE TABLE gacha_stamp_sheet (gacha_id INTEGER)")
    con.execute("INSERT INTO gacha_stamp_sheet VALUES (333)")
    con.commit()
    con.close()
    dat = tmp_path / "dat"
    for h, body in (("AAAA", b"movie"), ("BBBB", b"movie")):  # BBBB is a copy of AAAA with the wrong size
        (dat / h[:2]).mkdir(parents=True)
        (dat / h[:2] / h).write_bytes(body)
    m = MasterDataStore(master, meta)
    assert m.stampsheet_gacha_ids() == {333}
    assert assets.playable_gacha_ids(m, dat) == {111}
    assert (dat / "BB" / "BBBB.bad").is_file() and (dat / "AA" / "AAAA").is_file()


def test_play_as_applies_to_gacha_exec(tmp_path: Path) -> None:
    with _client(tmp_path, []) as c:
        a = c.post("/umamusume/tool/signup", json={"device_id": "a"}).json()["data_headers"]["viewer_id"]
        b = c.post("/umamusume/tool/signup", json={"device_id": "b"}).json()["data_headers"]["viewer_id"]
        assert a != b
        c.put("/admin/api/variables/account.active_viewer_id", json={"value": str(b)})
        r = c.post("/umamusume/gacha/exec", json={"viewer_id": a, "gacha_id": 1, "draw_num": 1}).json()
        assert r["data_headers"]["viewer_id"] == b


def test_show_exchange_keeps_release_list_empty(tmp_path: Path) -> None:
    # A non-empty release_id_array opens DialogItemExchangeSatisfyConditionList, whose Setup throws ArgumentNullException (client trace).
    with _client(tmp_path, []) as c:
        d = c.post("/umamusume/item/show_exchange", json={"viewer_id": 1}).json()["data"]
        assert d.get("release_id_array", []) == []
