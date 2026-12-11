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
        assert _ids(c) == [222, 333]  # no-movie banners (chosen 999, extra 444) are dropped: switching to one = "video load failed"


def test_banner_without_local_movie_file_is_not_listed(tmp_path: Path, monkeypatch) -> None:
    from server.services import assets

    (tmp_path / "dat").mkdir()
    with _client(tmp_path, ["movie/m/gacha/222/a.usm", "movie/m/gacha/333/a.usm"]) as c:
        c.app.state.master.running_gacha_with_movie = lambda now, limit=8: []
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "222"})
        c.put("/admin/api/gacha/extra-banners", json={"ids": [333]})
        monkeypatch.setattr(assets, "playable_gacha_ids", lambda m, d: {222})  # 333 is in the manifest but not downloaded
        assert _ids(c) == [222]
        monkeypatch.setattr(assets, "playable_gacha_ids", lambda m, d: set())
        assert _ids(c) == [222]  # nothing playable: one banner, so there is nothing to switch to


def test_shop_exchange_grants_item_and_item_index_lists_it(tmp_path: Path) -> None:
    import msgpack
    with _client(tmp_path, []) as c:
        m = c.app.state.master
        m.exchange_row = lambda i: {"change_item_category": 11, "change_item_id": 7, "change_item_num": 3, "pay_item_id": 0, "pay_item_num": 0} if i == 5 else None
        m.has_id = lambda t, i: True
        vid = c.post("/umamusume/tool/signup", content=msgpack.packb({"device_id": "x", "name": "t"}),
                     headers={"Content-Type": "application/x-msgpack"})
        vid = msgpack.unpackb(vid.content, raw=False)["data_headers"]["viewer_id"]
        r = c.post("/umamusume/item/exchange", json={"viewer_id": vid, "item_exchange_id": 5, "exchange_num": 2}).json()["data"]
        assert r["reward_summary_info"]["add_item_list"] == [{"item_id": 7, "number": 6}]
        assert r["use_item_info"]["item_id"] != 0  # item 0 crashes the client
        assert {"item_id": 7, "number": 6} in c.post("/umamusume/item/index", json={"viewer_id": vid}).json()["data"]["item_list"]


def test_exchange_ticket_buys_support_card_and_spends_ticket(tmp_path: Path) -> None:
    """Real master row 5523002: pay 1x item 356 (SSR exchange ticket), get support card 30002. Old code read item_id/item_num, which item_exchange lacks."""
    from server.db import db_session
    from server.services import items

    with _client(tmp_path, []) as c:
        m = c.app.state.master
        # signup already grants support 30001 and trainees 100101/100201/100301, so use ids outside that starter set
        rows = {5523002: {"change_item_category": 51, "change_item_id": 30002, "change_item_num": 1, "pay_item_id": 356, "pay_item_num": 1},
                5523900: {"change_item_category": 50, "change_item_id": 100401, "change_item_num": 1, "pay_item_id": 356, "pay_item_num": 1}}
        m.exchange_row = rows.get
        m.has_id = lambda t, i: True
        vid = c.post("/umamusume/tool/signup", json={"device_id": "t"}).json()["data_headers"]["viewer_id"]
        items.grant_item(tmp_path / "t.db", vid, 356, 100)

        def buy(ex: int) -> dict:
            return c.post("/umamusume/item/exchange", json={"viewer_id": vid, "item_exchange_id": ex, "exchange_num": 1}).json()["data"]

        r = buy(5523002)
        sc = r["reward_summary_info"]["add_support_card_list"]
        assert [s["support_card_id"] for s in sc] == [30002] and sc[0]["stock"] == 1
        assert r["use_item_info"] == {"item_id": 356, "number": 99}  # ticket spent, and it is what the client is told changed
        r = buy(5523002)  # second copy: limit-breaks the card (0 -> 1), not a new card and not just stock
        assert r["reward_summary_info"]["add_support_card_list"] == []
        assert r["reward_summary_info"]["add_support_card_limit_break_array"] == [
            {"support_card_id": 30002, "before_limit_break_count": 0, "after_limit_break_count": 1, "is_send_stock": False, "is_send_present": False}]
        r = buy(5523900)
        assert [x["card_id"] for x in r["reward_summary_info"]["add_card_list"]] == [100401]
        assert r["use_item_info"] == {"item_id": 356, "number": 97}
        with db_session(tmp_path / "t.db") as conn:
            assert tuple(conn.execute("SELECT limit_break_count, stock FROM user_support_cards WHERE viewer_id = ? AND support_card_id = 30002", (vid,)).fetchone()) == (1, 1)
            assert conn.execute("SELECT 1 FROM user_cards WHERE viewer_id = ? AND card_id = 100401", (vid,)).fetchone()


def test_ticket_banner_in_extras_is_not_listed(tmp_path: Path) -> None:
    """Admin extra 20032 (type 13 ticket banner) was listed and the session died; known ticket banners are dropped, unknown ids (newer master) stay."""
    with _client(tmp_path, []) as c:
        m = c.app.state.master
        m.running_gacha_with_movie = lambda now, limit=8: []
        m.ticket_gacha_ids = lambda: {20032}
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "30486"})  # not in this master: must stay
        c.put("/admin/api/gacha/extra-banners", json={"ids": [20032, 50255]})
        assert _ids(c) == [30486, 50255]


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


def test_truncated_movie_file_is_not_playable(tmp_path: Path) -> None:
    from server.services import assets

    with _client(tmp_path, ["movie/m/gacha/222/gacha_222_1.usm"]) as c:  # manifest says 1 byte
        f = tmp_path / "dat" / "H" / "H"
        f.parent.mkdir(parents=True)
        f.write_bytes(b"xxxxx")  # wrong size = partial/corrupt download -> client "video load failed"
        assert assets.playable_gacha_ids(c.app.state.master, tmp_path / "dat") == set()
        f.write_bytes(b"x")
        assert assets.playable_gacha_ids(c.app.state.master, tmp_path / "dat") == {222}


def test_support_duplicates_cap_at_mlb_then_stock(tmp_path: Path) -> None:
    from server.db import db_session
    from server.services import items

    with _client(tmp_path, []) as c:
        c.app.state.master.exchange_row = {5523002: {"change_item_category": 51, "change_item_id": 30002, "change_item_num": 1, "pay_item_id": 356, "pay_item_num": 1}}.get
        c.app.state.master.has_id = lambda t, i: True
        vid = c.post("/umamusume/tool/signup", json={"device_id": "t"}).json()["data_headers"]["viewer_id"]
        items.grant_item(tmp_path / "t.db", vid, 356, 100)
        for _ in range(5):  # 1 new + 4 limit breaks
            c.post("/umamusume/item/exchange", json={"viewer_id": vid, "item_exchange_id": 5523002, "exchange_num": 1})
        r = c.post("/umamusume/item/exchange", json={"viewer_id": vid, "item_exchange_id": 5523002, "exchange_num": 1}).json()["data"]["reward_summary_info"]
        assert r["add_support_card_limit_break_array"] == [] and r["add_support_card_num_array"] == [{"support_card_id": 30002, "number": 1, "item_type": 51}]
        with db_session(tmp_path / "t.db") as conn:
            assert tuple(conn.execute("SELECT limit_break_count, stock FROM user_support_cards WHERE viewer_id = ? AND support_card_id = 30002", (vid,)).fetchone()) == (4, 2)


def test_admin_grant_all_support_cards_and_mlb(tmp_path: Path) -> None:
    from server.db import db_session

    with _client(tmp_path, []) as c:
        c.app.state.master.all_support_card_ids = lambda: [30001, 30002, 30003]
        vid = c.post("/umamusume/tool/signup", json={"device_id": "t"}).json()["data_headers"]["viewer_id"]  # owns 30001 at LB 0
        assert c.post(f"/admin/api/accounts/{vid}/support_cards", json={"all": True, "mlb": True}).json() == {"granted": 2, "maxed": 3}  # signup already owns 3 starters at LB 0
        with db_session(tmp_path / "t.db") as conn:
            rows = conn.execute("SELECT support_card_id, limit_break_count FROM user_support_cards WHERE viewer_id = ? AND support_card_id IN (30001, 30002, 30003)", (vid,)).fetchall()
        assert {r[0]: r[1] for r in rows} == {30001: 4, 30002: 4, 30003: 4}


def test_hidden_banner_never_listed_even_if_extra(tmp_path: Path) -> None:
    with _client(tmp_path, ["movie/m/gacha/30001/gacha_30001_1.usm", "movie/m/gacha/30002/gacha_30002_1.usm"]) as c:
        c.put("/admin/api/gacha/extra-banners", json={"ids": [30001, 30002]})
        assert set(_ids(c)) == {30001, 30002}
        c.put("/admin/api/gacha/hidden-banners", json={"ids": [30002]})
        assert _ids(c) == [30001]
        assert c.get("/admin/api/overview").json()["hidden_banner_ids"] == [30002]


def test_exclusive_lock_lists_only_the_pick(tmp_path: Path) -> None:
    with _client(tmp_path, ["movie/m/gacha/30001/gacha_30001_1.usm", "movie/m/gacha/30002/gacha_30002_1.usm"]) as c:
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "30001"})
        c.put("/admin/api/gacha/extra-banners", json={"ids": []})
        c.put("/admin/api/gacha/exclusive", json={"on": True})
        assert _ids(c) == [30001]
        assert c.get("/admin/api/overview").json()["gacha_exclusive"] is True
