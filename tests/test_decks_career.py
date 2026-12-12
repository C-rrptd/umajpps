"""Card-select softlock: decks must exist, persist, and be echoed in full; career commands must use the client's real ids."""

from __future__ import annotations

import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from server import jp_schema
from server.config import Settings
from server.main import create_app


def _client(tmp: Path) -> TestClient:
    shutil.copy(Path(__file__).resolve().parent.parent / "data" / "response_schema.json", tmp / "response_schema.json")
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite", asset_dir=tmp / "dat")
    return TestClient(create_app(cfg))


def _signup(c: TestClient) -> int:
    return c.post("/umamusume/tool/signup", json={"device_id": "u-1"}).json()["data_headers"]["viewer_id"]


def test_load_index_has_ten_decks_in_real_shape(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        d = c.post("/umamusume/load/index", json={"viewer_id": vid}).json()["data"]
        decks = d["support_card_deck_array"]
        assert [x["deck_id"] for x in decks] == list(range(1, 11))
        assert all(len(x["support_card_id_array"]) == 6 and isinstance(x["friend_support_card_info"], dict) for x in decks)


def test_change_party_persists_and_echoes_every_deck(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        r = c.post("/umamusume/support_card_deck/change_party",
                   json={"viewer_id": vid, "support_card_deck_array": [{"deck_id": 3, "support_card_id_array": [30001, 30002, 30003, 0, 0, 0]}]}).json()["data"]
        assert len(r["support_card_deck_array"]) == 10 and r["support_card_deck_array"][2]["support_card_id_array"][:3] == [30001, 30002, 30003]
        assert r["rental_deck_info"]["rental_deck_id"] == 0  # filled from the JP shape, never null
        again = c.post("/umamusume/load/index", json={"viewer_id": vid}).json()["data"]["support_card_deck_array"]
        assert again[2]["support_card_id_array"][:3] == [30001, 30002, 30003]


def test_change_name_keeps_cards(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        c.post("/umamusume/support_card_deck/change_party", json={"viewer_id": vid, "support_card_deck_array": [{"deck_id": 1, "support_card_id_array": [30001, 0, 0, 0, 0, 0]}]})
        r = c.post("/umamusume/support_card_deck/change_name", json={"viewer_id": vid, "deck_id": 1, "name": "Mine"}).json()["data"]["support_card_deck"]
        assert r["name"] == "Mine" and r["support_card_id_array"][0] == 30001


def test_career_uses_real_command_ids(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        st = c.post("/umamusume/single_mode/start", json={"viewer_id": vid, "start_chara": {
            "card_id": 100101, "scenario_id": 1, "support_card_ids": [30001, 30002, 0, 0, 0, 0], "succession_trained_chara_id_1": 1, "succession_trained_chara_id_2": 2}}).json()["data"]
        common = st["single_mode_start_common"]
        ci = common["chara_info"]
        assert [s["support_card_id"] for s in ci["support_card_array"]] == [30001, 30002]
        assert {c["command_id"] for c in common["home_info"]["command_info_array"]} >= {101, 102, 103, 105, 106, 301, 701}

        def run(cmd: int) -> dict:
            return c.post("/umamusume/single_mode/exec_command", json={"viewer_id": vid, "single_mode_chara_id": ci["single_mode_chara_id"], "command_id": cmd})

        before = ci["stamina"]
        r = run(105)  # 105 is STAMINA in the client (earlier builds trained power here)
        assert r.status_code == 200 and r.json()["data"]["chara_info"]["stamina"] > before
        assert run(106).status_code == 200  # wisdom: was "Unsupported command_id"
        assert run(701).status_code == 200 and run(301).status_code == 200
        assert run(801).status_code == 200  # race: unchanged state, never a 500
        resumed = c.post("/umamusume/single_mode/load", json={"viewer_id": vid}).json()["data"]
        assert resumed["single_mode_load_common"]["chara_info"]["turn"] == 5  # dump.cs: SingleModeLoadCommon is nested


def test_jp_shape_fills_unwired_endpoints(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = _signup(c)
        d = c.post("/umamusume/schedule_book/index", json={"viewer_id": vid}).json()["data"]
        want = jp_schema.default_for("schedule_book/index")
        assert want and set(want) <= set(d)  # every field the real JP reply has


def test_conform_keeps_handler_values_and_flips_list_dict() -> None:
    sch = {"t": "map", "f": {"a": {"t": "int", "d": 0}, "m": {"t": "map", "f": {"x": {"t": "str", "d": ""}}}}}
    assert jp_schema._conform({"a": 5, "m": []}, sch) == {"a": 5, "m": {"x": ""}}


def test_common_define_sends_gacha_movie_load_timeout(tmp_path: Path) -> None:
    """The client reads 0 when this field is missing and drops a banner's movie at once (\"no movie\" on banner switch)."""
    c = _client(tmp_path)
    with c:
        vid = _signup(c)
        d = c.post("/umamusume/load/index", json={"viewer_id": vid}).json()["data"]
        assert d["common_define"]["gacha_movie_load_timeout"] >= 1000
