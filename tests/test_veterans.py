import json
from pathlib import Path

from server import db
from server.master_data import MasterDataStore
from server.services import auth, player, veterans
from server.services.variables import seed_default_variables


def test_new_account_gets_parents_once(tmp_path: Path) -> None:
    d = tmp_path / "p.db"
    db.init_db(d)
    seed_default_variables(d)
    vid = auth.signup(d, udid="u", name="n")["viewer_id"]
    m = MasterDataStore(tmp_path / "none", tmp_path / "none")
    first = player.get_player_snapshot(d, vid, "1", m)["trained_chara"]
    assert len({t["card_id"] // 100 for t in first}) >= 3
    assert veterans.trained_chara_list(d, vid, m) == first  # no reseed
    schema = Path(__file__).resolve().parent.parent / "data" / "response_schema.json"
    want = {n for n, _ in json.loads(schema.read_text(encoding="utf-8"))["Gallop.TrainedChara"]}
    assert set(first[0]) == want  # exactly the fields the client deserializes


def test_signup_seeds_parents_before_first_login(tmp_path: Path) -> None:
    from server.db import db_session

    d = tmp_path / "p.db"
    db.init_db(d)
    seed_default_variables(d)
    vid = auth.signup(d, udid="u", name="n")["viewer_id"]
    with db_session(d) as conn:
        assert conn.execute("SELECT COUNT(DISTINCT card_id / 100) FROM trained_charas WHERE viewer_id = ?", (vid,)).fetchone()[0] >= 3
