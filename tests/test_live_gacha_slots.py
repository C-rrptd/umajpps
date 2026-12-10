"""Concert voice swap keeps the song id; trainee/support gacha slot sets are independent. Synthetic data only."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.services import live_swap


def _client(tmp: Path) -> TestClient:
    cfg = Settings(
        db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
        master_mdb_path=tmp / "none.mdb", meta_sqlite_path=tmp / "none.sqlite", asset_dir=tmp / "dat",
    )
    return TestClient(create_app(cfg))


def test_live_voice_swap_changes_only_chara_token() -> None:
    n = "sound/l/1001/snd_bgm_live_1001_chara_1001_01.acb"  # song 1001, chara 1001
    assert live_swap.rewrite_name(n, {1001: 1002}) == "sound/l/1001/snd_bgm_live_1001_chara_1002_01.acb"
    assert live_swap.rewrite_name("sound/l/1004/snd_bgm_live_1004_chara_1001_01.awb", {1001: 1002}).endswith("chara_1002_01.awb")
    assert live_swap.rewrite_name("sound/l/1001/snd_bgm_live_1001_chara_1003_01.acb", {1001: 1002}).endswith("chara_1003_01.acb")
    assert live_swap.rewrite_name("3d/chara/body/bdy1001_00/x", {1001: 1002}) == "3d/chara/body/bdy1002_00/x"  # models unchanged


def test_stage_list_ignores_song_id() -> None:
    live_swap.SEEN.clear()
    live_swap.note_seen("sound/l/1001/snd_bgm_live_1001_chara_1002_01.acb", {})
    assert list(live_swap.SEEN) == [1002]


def test_trainee_and_support_slot_sets_are_separate(tmp_path: Path) -> None:
    with _client(tmp_path) as c:
        vid = c.post("/umamusume/tool/signup", json={"device_id": "s"}).json()["data_headers"]["viewer_id"]
        assert c.put("/admin/api/gacha/slots", json={"kind": "trainee", "slots": [100101, 0, 100201] + [0] * 7}).status_code == 200
        assert c.put("/admin/api/gacha/slots", json={"kind": "support", "slots": [30013] + [0] * 9, "change_all": True}).status_code == 200
        assert c.put("/admin/api/gacha/slots", json={"kind": "bogus", "slots": []}).status_code == 400
        t = c.get("/admin/api/gacha/slots?kind=trainee").json()
        s = c.get("/admin/api/gacha/slots?kind=support").json()
        assert t["slots"][:3] == [100101, 0, 100201] and t["change_all"] is False
        assert s["slots"][0] == 30013 and s["change_all"] is True and s["slots"][1] == 0

        draw = {"viewer_id": vid, "gacha_id": 1, "draw_num": 10, "seed": 7}
        ids = [g["card_id"] for g in c.post("/umamusume/gacha/exec", json=draw).json()["data"]["gacha_result_list"]]
        assert ids[0] == 100101 and ids[2] == 100201  # no master -> trainee banner -> trainee set

        m = c.app.state.master  # pretend the banner is a support banner
        m.gacha_card_type = lambda gid: 2
        m.resolve_gacha_target = lambda t: {"card_type": 2, "card_id": t, "rarity": 3}
        c.put("/admin/api/accounts/%d/currency" % vid, json={"fcoin": 100000})
        res = c.post("/umamusume/gacha/exec", json=draw).json()["data"]["gacha_result_list"]
        assert {g["card_id"] for g in res} == {30013} and all(g["card_type"] == 2 for g in res)  # change-all, support set
