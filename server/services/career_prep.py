"""Screens shown before a career starts: pre_single_mode/index (parent picker + borrowable friend support card).

The player's own horses come from trained_chara/load (see veterans.py). This only adds what a lone private server lacks:
lenders. Without at least one borrowable support card the client refuses to start a career ("no cards to borrow").
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from server import schema
from server.db import db_session
from server.master_data import MasterDataStore

FRIEND_VIEWER_BASE = 900_000_000  # far above real viewer ids; friend n is FRIEND_VIEWER_BASE + n
LENT_CARDS = 4
MAX_LIMIT_BREAK = 4
_FALLBACK_SUPPORT = (30001, 30002, 30003, 30004)  # last resort: no owned card and no master.mdb to ask
_HONOR_ID = 100101  # every account's default epithet; an unknown id would break the profile popup


def _lent_cards(db_path: Path, viewer_id: int, master: MasterDataStore | None) -> list[int]:
    with db_session(db_path) as conn:
        owned = [r["support_card_id"] for r in conn.execute(
            "SELECT support_card_id FROM user_support_cards WHERE viewer_id = ? ORDER BY limit_break_count DESC, support_card_id LIMIT ?",
            (viewer_id, LENT_CARDS))]
    return (owned or (master.support_card_ids(LENT_CARDS) if master is not None else []) or list(_FALLBACK_SUPPORT))[:LENT_CARDS]


def friend_support(db_path: Path, viewer_id: int, master: MasterDataStore | None, schema_path: Path) -> dict[str, Any]:
    """One synthetic lender per card, each lending that card at max limit break."""
    now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    circle = schema.default_of("Gallop.CircleInfoAtFriend", schema_path)
    circle_user = schema.default_of("Gallop.CircleUser", schema_path)
    summaries, cards = [], []
    for n, cid in enumerate(_lent_cards(db_path, viewer_id, master), start=1):
        fvid = FRIEND_VIEWER_BASE + n
        summaries.append({
            "viewer_id": fvid, "name": f"Friend {n}", "honor_data": {"honor_id": _HONOR_ID, "honor_data_step_array": []},
            "last_login_time": now, "leader_chara_id": 1001, "support_card_id_array": [cid], "comment": "", "fan": 0,
            "directory_level": 1, "rank_score": 0, "team_stadium_win_count": 0, "single_mode_play_count": 0,
            "team_evaluation_point": 0, "best_team_evaluation_point": 0, "friend_state": 0, "circle_info": circle,
            "circle_user": circle_user, "user_support_card": {"support_card_id": cid, "exp": 0, "limit_break_count": MAX_LIMIT_BREAK},
            "leader_chara_dress_id": 100101, "user_trained_chara_array": [], "state": 0,
        })
        cards.append({"viewer_id": fvid, "support_card_id": cid, "exp": 0, "limit_break_count": MAX_LIMIT_BREAK,
                      "favorite_flag": 0, "stock": 1, "possess_time": now})
    return {"summary_user_info_array": summaries, "support_card_data_array": cards}


def build(endpoint: str, db_path: Path, master: MasterDataStore | None, viewer_id: int, base: dict[str, Any]) -> dict[str, Any]:
    """Fill the schema-default reply `base` for the pre_single_mode endpoints."""
    schema_path = db_path.parent / "response_schema.json"
    friends = friend_support(db_path, viewer_id, master, schema_path)
    if endpoint == "pre_single_mode/friend_support_card_reload":
        return {**base, **friends}
    if endpoint == "pre_single_mode/index":
        return {**base, "friend_support_card_data": friends}
    return base  # get_succession_trained_chara: nobody else to borrow parents from; own horses arrive via trained_chara/load
