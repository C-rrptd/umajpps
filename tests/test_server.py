"""End-to-end tests for Umamusume JP Private Server."""

from __future__ import annotations

import os
from pathlib import Path

import msgpack
from fastapi.testclient import TestClient

from server.codec import decode_request, encode_response
from server.config import Settings
from server.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    cfg = Settings(
        db_path=tmp_path / "test.db",
        backup_dir=tmp_path / "backups",
        asset_override_dir=tmp_path / "overrides",
        asset_backup_dir=tmp_path / "asset_backups",
        master_mdb_path=Path(os.getenv(
            "UMAPS_MASTER_MDB_PATH",
            "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby_Jpn/UmamusumePrettyDerby_Jpn_Data/Persistent/master/master.mdb",
        )),
        meta_sqlite_path=Path("C:/Users/C_rrptd/Desktop/hach/meta_decrypted.sqlite"),
        asset_dir=Path(
            "C:/Program Files (x86)/Steam/steamapps/common/UmamusumePrettyDerby_Jpn/UmamusumePrettyDerby_Jpn_Data/Persistent/dat"
        ),
    )
    app = create_app(cfg)
    return TestClient(app)


def test_codec_msgpack_and_aes_roundtrip() -> None:
    payload = {"viewer_id": 100000001, "gacha_id": 1, "draw_num": 10}
    iv = b"0123456789abcdef"
    body, media_type = encode_response(payload, fmt="msgpack", aes_iv=iv)
    assert media_type == "application/octet-stream"
    decoded, fmt = decode_request(body, aes_iv=iv)
    assert fmt == "msgpack"
    assert decoded == payload


def test_auth_load_gacha_training_race_and_admin(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # 1. Health & real master.mdb check
        h = client.get("/health")
        assert h.status_code == 200
        assert h.json()["status"] == "ok"

        # 2. Signup via MessagePack
        req_bytes = msgpack.packb({"device_id": "test-udid-001", "name": "TestTrainer"}, use_bin_type=True)
        r = client.post(
            "/umamusume/tool/signup",
            content=req_bytes,
            headers={"Content-Type": "application/x-msgpack"},
        )
        assert r.status_code == 200
        resp = msgpack.unpackb(r.content, raw=False)
        assert resp["data_headers"]["result_code"] == 1
        viewer_id = resp["data_headers"]["viewer_id"]
        sid = resp["data_headers"]["sid"]
        assert viewer_id >= 100000001
        assert resp["data"]["auth_key"]

        # 3. Start session, load index, and boot/home endpoints
        ss = client.post("/umamusume/tool/start_session", json={"viewer_id": viewer_id})
        assert ss.status_code == 200
        sid = ss.json()["data_headers"]["sid"]

        for ep in ("/umamusume/read_info/index", "/umamusume/present/index", "/umamusume/mission/index", "/umamusume/gacha/load"):
            assert client.post(ep, json={"viewer_id": viewer_id, "sid": sid}).status_code == 200

        r = client.post("/umamusume/load/index", json={"viewer_id": viewer_id, "sid": sid})
        assert r.status_code == 200
        snap = r.json()["data"]
        assert snap["coin_info"]["fcoin"] == 15000
        assert len(snap["card_list"]) == 3

        # 4. Gacha 10-pull (seeded)
        r = client.post(
            "/umamusume/gacha/exec",
            json={"viewer_id": viewer_id, "sid": sid, "gacha_id": 1, "draw_num": 10, "seed": 123},
        )
        assert r.status_code == 200
        g_data = r.json()["data"]
        assert len(g_data["gacha_result_list"]) == 10
        assert g_data["coin_info"]["fcoin"] == 13500

        # 5. Training start -> command -> race -> finish
        r = client.post(
            "/umamusume/single_mode/start",
            json={"viewer_id": viewer_id, "sid": sid, "card_id": 100101, "seed": 77},
        )
        assert r.status_code == 200
        run_id = r.json()["data"]["single_mode_start_common"]["chara_info"]["single_mode_chara_id"]

        r = client.post(
            "/umamusume/single_mode/exec_command",
            json={
                "viewer_id": viewer_id,
                "sid": sid,
                "single_mode_chara_id": run_id,
                "command_id": 101,
            },
        )
        assert r.status_code == 200
        assert r.json()["data"]["chara_info"]["turn"] == 2
        assert r.json()["data"]["chara_info"]["speed"] > 100

        r = client.post(
            "/umamusume/single_mode/race_sim",
            json={"viewer_id": viewer_id, "sid": sid, "single_mode_chara_id": run_id, "seed": 99},
        )
        assert r.status_code == 200
        assert 1 <= r.json()["data"]["placement"] <= 12

        r = client.post(
            "/umamusume/single_mode/finish",
            json={"viewer_id": viewer_id, "sid": sid, "single_mode_chara_id": run_id},
        )
        assert r.status_code == 200
        assert r.json()["data"]["trained_chara_id"] >= 1

        # 6. Admin variable update, validation, backup & restore
        r = client.put(
            "/admin/api/variables/training.stat_gain_multiplier",
            json={"value": "2.5"},
        )
        assert r.status_code == 200
        assert r.json()["current_value"] == "2.5"

        bad = client.put(
            "/admin/api/variables/training.stat_gain_multiplier",
            json={"value": "999.0"},
        )
        assert bad.status_code == 400

        bkp = client.post("/admin/api/backups")
        assert bkp.status_code == 200
        filename = bkp.json()["filename"]

        rst = client.post("/admin/api/backups/restore", json={"filename": filename})
        assert rst.status_code == 200

        ov = client.get("/admin/api/overview")
        assert ov.status_code == 200
        assert len(ov.json()["audit_log"]) >= 1
        assert client.get("/admin").status_code == 200

        # 7. Real master.mdb & meta_decrypted.sqlite integration
        assert h.json()["master"]["master_mdb_present"] is True
        assert h.json()["master"]["counts"]["chara_data"] >= 174
        asset = client.get("/admin/api/assets/lookup?q=//Windows")
        assert asset.status_code == 200
        assert asset.json()["meta"]["h"] == "HWHT4NXGBNV2QZS5ESSWLFTGRYC7JIF4"

        # 8. Asset search (with in-game title), real-time swap, /dl/ serving, and restore
        srch = client.get("/admin/api/assets/search?category=audio&q=snd_bgm_title&limit=5")
        assert srch.status_code == 200
        items = srch.json()["items"]
        assert len(items) >= 1
        target_hash = items[0]["hash"]

        swp = client.post(
            "/admin/api/assets/swap",
            data={"asset_target": target_hash, "apply_to_disk": "false"},
            files={"file": ("custom_bgm.awb", b"CUSTOM_AUDIO_PAYLOAD", "application/octet-stream")},
        )
        assert swp.status_code == 200
        assert swp.json()["asset_hash"] == target_hash

        dl = client.get(f"/dl/{target_hash}")
        assert dl.status_code == 200
        assert dl.content == b"CUSTOM_AUDIO_PAYLOAD"

        rst_asset = client.post(f"/admin/api/assets/restore/{target_hash}")
        assert rst_asset.status_code == 200

        # 9. Catch-all auto-ack for unimplemented game endpoints
        unk = client.post(
            "/umamusume/some/unimplemented_endpoint",
            content=msgpack.packb({"viewer_id": viewer_id, "sid": sid}, use_bin_type=True),
            headers={"Content-Type": "application/x-msgpack"},
        )
        assert unk.status_code == 200
        unk_resp = msgpack.unpackb(unk.content, raw=False)
        assert unk_resp["data_headers"]["result_code"] == 1
        assert unk_resp["data"] == {}

        # 10. Active account selector override from /admin
        created_acc = client.post("/admin/api/accounts?name=AltTrainer").json()
        alt_id = created_acc["viewer_id"]
        assert client.put(f"/admin/api/accounts/active/{alt_id}").status_code == 200
        ss_alt = client.post("/umamusume/tool/start_session", json={"viewer_id": 999999999})
        assert ss_alt.status_code == 200
        assert ss_alt.json()["data_headers"]["viewer_id"] == alt_id
        li_alt = client.post("/umamusume/load/index", json={"viewer_id": 999999999, "sid": ss_alt.json()["data_headers"]["sid"]})
        assert li_alt.status_code == 200
        assert li_alt.json()["data"]["user_info"]["name"] == "AltTrainer"


def test_response_code_and_res_version_match(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        body = msgpack.packb({"device_id": "t-1"}, use_bin_type=True)
        hdr = {"Content-Type": "application/x-msgpack", "RES-VER": "10009999"}
        r = client.post("/umamusume/tool/start_session", content=body, headers=hdr)
        resp = msgpack.unpackb(r.content, raw=False)
        assert resp["response_code"] == 1
        assert resp["data_headers"]["resource_version"] == "10009999"
        # later request with zero header keeps the learned version
        hdr["RES-VER"] = "00000000"
        r = client.post("/umamusume/load/index", content=body, headers=hdr)
        assert msgpack.unpackb(r.content, raw=False)["data_headers"]["resource_version"] == "10009999"


def test_load_index_required_objects(tmp_path: Path) -> None:
    from server.services import player
    from server.services.variables import seed_default_variables
    from server import db
    from server.services import auth
    d = tmp_path / "p.db"
    db.init_db(d); seed_default_variables(d)
    vid = auth.signup(d, udid="u", name="n")["viewer_id"]
    snap = player.get_player_snapshot(d, vid, "1")
    assert snap["rental_deck_info"]["rental_deck_id"] == 0
    assert snap["circle_data"] == {"circle_info": {}, "circle_user": {}}


def test_cloth_list_has_leader_dress(tmp_path: Path) -> None:
    from server.services import player, auth
    from server.services.variables import seed_default_variables
    from server import db
    d = tmp_path / "c.db"
    db.init_db(d); seed_default_variables(d)
    vid = auth.signup(d, udid="u2", name="n")["viewer_id"]
    snap = player.get_player_snapshot(d, vid, "1")
    assert {"cloth_id": snap["home_position_info"]["position1_cloth_id"]} in snap["cloth_list"]


def test_valid_card_rarity(tmp_path: Path) -> None:
    import sqlite3
    from server.master_data import MasterDataStore
    m = tmp_path / "m.mdb"
    c = sqlite3.connect(m)
    c.execute("create table card_rarity_data(card_id integer, rarity integer)")
    c.executemany("insert into card_rarity_data values(?,?)", [(100201, 3), (100201, 4), (100201, 5)])
    c.commit(); c.close()
    ms = MasterDataStore(m, tmp_path / "x")
    assert ms.valid_card_rarity(100201, 2) == 3   # row missing -> nearest valid
    assert ms.valid_card_rarity(100201, 4) == 4
    assert ms.valid_card_rarity(999, 2) == 2      # unknown card -> unchanged


def test_admin_items_gold_persistence_and_missing_account(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        vid = client.post("/umamusume/tool/signup", json={"device_id": "u-1"}).json()["data_headers"]["viewer_id"]

        # gold + items via admin API show up in the player snapshot
        assert client.put(f"/admin/api/accounts/{vid}/currency", json={"coin": 5000, "fcoin": 99}).status_code == 200
        assert client.put(f"/admin/api/accounts/{vid}/items", json={"item_id": 1, "number": 7}).json()["number"] == 7
        assert client.put("/admin/api/accounts/424242/items", json={"item_id": 1, "number": 1}).status_code == 404
        snap = client.post("/umamusume/load/index", json={"viewer_id": vid}).json()["data"]
        assert snap["coin_info"] == {"coin": 5000, "fcoin": 99}
        assert {"item_id": 1, "number": 7} in snap["item_list"]

        # sex / comment sent by the client survive a reload
        client.post("/umamusume/user/change_sex", json={"viewer_id": vid, "sex": 2})
        client.post("/umamusume/user/change_comment", json={"viewer_id": vid, "comment": "hi"})
        ui = client.post("/umamusume/load/index", json={"viewer_id": vid}).json()["data"]["user_info"]
        assert (ui["sex"], ui["comment"]) == (2, "hi")

        # unknown viewer_id (DB reset) is created, not an HTTP 500
        assert client.post("/umamusume/load/index", json={"viewer_id": 632021611}).status_code == 200

        # chosen banner is always in the gacha list, first
        client.put("/admin/api/variables/gacha.active_banner_id", json={"value": "50255"})
        ids = [g["id"] for g in client.post("/umamusume/gacha/load", json={"viewer_id": vid}).json()["data"]["gacha_info_list"]]
        assert ids[0] == 50255


def test_swap_from_game_asset_serves_live(tmp_path: Path) -> None:
    dat = tmp_path / "dat"
    (dat / "AA").mkdir(parents=True)
    (dat / "BB").mkdir(parents=True)
    (dat / "AA" / "AAORIG").write_bytes(b"original")
    (dat / "BB" / "BBSRC").write_bytes(b"other-asset")
    cfg = Settings(
        db_path=tmp_path / "t.db", backup_dir=tmp_path / "b", asset_override_dir=tmp_path / "o",
        asset_backup_dir=tmp_path / "ab", master_mdb_path=tmp_path / "none.mdb",
        meta_sqlite_path=tmp_path / "none.sqlite", asset_dir=dat,
    )
    with TestClient(create_app(cfg)) as client:
        assert client.get("/dl/x/AAORIG").content == b"original"
        r = client.post("/admin/api/assets/swap", data={"asset_target": "AAORIG", "source_asset": "BBSRC"})
        assert r.status_code == 200
        assert client.get("/dl/x/AAORIG").content == b"other-asset"      # served live, no restart
        assert (dat / "AA" / "AAORIG").read_bytes() == b"other-asset"     # and applied to disk
        assert client.post("/admin/api/assets/swap", data={"asset_target": "AAORIG", "source_asset": "NOPE"}).status_code == 404
        assert client.post("/admin/api/assets/swap", data={"asset_target": "AAORIG"}).status_code == 400
        client.post("/admin/api/assets/restore/AAORIG")
        assert client.get("/dl/x/AAORIG").content == b"original"


def test_grant_support_card_goes_to_support_table(tmp_path: Path) -> None:
    from server import db
    from server.services import auth, player
    from server.services.variables import seed_default_variables

    dbp = tmp_path / "t.db"
    db.init_db(dbp)
    seed_default_variables(dbp)
    vid = auth.signup(dbp, udid="u", name="T")["viewer_id"]
    player.grant_card(dbp, vid, 30013)
    with db.db_session(dbp) as c:
        assert c.execute("SELECT COUNT(*) FROM user_cards WHERE card_id = 30013").fetchone()[0] == 0
        assert c.execute("SELECT COUNT(*) FROM user_support_cards WHERE support_card_id = 30013").fetchone()[0] == 1


def test_admin_rejects_ids_missing_from_master(tmp_path: Path) -> None:
    import pytest

    with _make_client(tmp_path) as client:
        if not client.get("/health").json()["master"]["master_mdb_present"]:
            pytest.skip("master.mdb not available")
        vid = client.post("/umamusume/tool/signup", json={"device_id": "u-2"}).json()["data_headers"]["viewer_id"]
        assert client.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 999999999}).status_code == 400
        assert client.post(f"/admin/api/accounts/{vid}/items", json={"item_id": 999999999, "amount": 1}).status_code == 400
        assert client.post(f"/admin/api/accounts/{vid}/cards", json={"card_id": 30013}).status_code == 200
