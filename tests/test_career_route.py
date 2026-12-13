import sqlite3

from server.master_data import MasterDataStore
from server.services.training import _route


def test_route_from_master(tmp_path):
    db = tmp_path / "master.mdb"
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE single_mode_route (id INTEGER, scenario_id INTEGER, chara_id INTEGER, race_set_id INTEGER, priority INTEGER)")
    c.execute("CREATE TABLE single_mode_route_race (id INTEGER, race_set_id INTEGER, scenario_group_id INTEGER, turn INTEGER)")
    c.execute("INSERT INTO single_mode_route VALUES (2, 0, 1006, 1006, 0)")
    c.executemany("INSERT INTO single_mode_route_race VALUES (?, ?, ?, ?)",
                  [(11, 1006, 100, 12), (12, 1006, 100, 24), (19, 1006, 701, 74), (22, 1009, 100, 12)])
    c.commit()
    c.close()
    master = MasterDataStore(db, tmp_path / "meta.sqlite")
    assert _route(master, 100603, 15) == (2, [11, 12])
    assert _route(master, 100603, 1) == (2, [11, 12, 19])
    assert _route(master, 999901, 1) == (0, [])
    assert _route(None, 100603, 1) == (0, [])


def test_start_reply_carries_route(tmp_path):
    from server.db import init_db
    from server.services import auth, career
    from server.services.variables import seed_default_variables

    test_route_from_master(tmp_path)  # builds the master.mdb
    db = tmp_path / "s.db"
    init_db(db)
    seed_default_variables(db)
    vid = auth.signup(db, udid="t", name="t")["viewer_id"]
    master = MasterDataStore(tmp_path / "master.mdb", tmp_path / "meta.sqlite")
    req = {"single_mode_start_request_common": {"start_chara": {"card_id": 100603, "scenario_id": 15}}}
    ci = career.handle("single_mode_festa/start", db, master, vid, req)["single_mode_start_common"]["chara_info"]
    assert (ci["route_id"], ci["route_race_id_array"]) == (2, [11, 12])
