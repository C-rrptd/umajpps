"""Grant all + MLB, then both manual limit break endpoints."""

from pathlib import Path

from server.db import db_session
from tests.test_admin_givers import _setup


def test_grant_all_mlb_and_limit_break(tmp_path: Path) -> None:
    c, db, vid = _setup(tmp_path)
    try:
        c.app.state.master.all_support_card_ids = lambda: [30001, 30002]
        c.app.state.master.limit_break_cost = lambda cid: (144, 1)
        c.app.state.master.has_id = lambda table, i: True
        assert c.post(f"/admin/api/accounts/{vid}/support_cards", json={}).status_code == 200

        def card(cid: int):
            with db_session(db) as conn:
                return tuple(conn.execute("SELECT limit_break_count, stock FROM user_support_cards WHERE viewer_id=? AND support_card_id=?", (vid, cid)).fetchone())

        assert card(30001)[0] == 4
        with db_session(db) as conn:
            conn.execute("UPDATE user_support_cards SET limit_break_count=0, stock=1 WHERE viewer_id=?", (vid,))

        def lb(url: str, **body):
            return c.post(f"/umamusume/{url}", json={"viewer_id": vid, **body}).json()

        r = lb("support_card/limit_break", support_card_id=30001, material_support_card_num=1)
        assert r["data"]["support_card_data"]["limit_break_count"] == 1 and card(30001) == (1, 0)
        r = lb("support_card/limit_break", support_card_id=30001, material_support_card_num=1)
        assert r["data_headers"]["result_code"] == 205 and card(30001) == (1, 0)  # no spare copy
        r = lb("support_card/limit_break", support_card_id=30002, material_support_card_num=0)
        assert r["data_headers"]["result_code"] == 205 and card(30002)[0] == 0  # no crystal
        c.post(f"/admin/api/accounts/{vid}/items", json={"item_id": 144, "amount": 2})
        r = lb("support_card/limit_break_item", support_card_id=30002, limit_break_item_id=144, limit_break_count=1)
        assert r["data"]["support_card_data"]["limit_break_count"] == 1
        r = lb("support_card/limit_break", support_card_id=30002, material_support_card_num=0)
        assert r["data"]["support_card_data"]["limit_break_count"] == 2
    finally:
        c.__exit__(None, None, None)
