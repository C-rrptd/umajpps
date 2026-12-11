"""Trained characters ("inheritance uma"). Career mode needs two as parents; a fresh account has none."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.master_data import MasterDataStore

STARTERS = 6  # parents cannot share the trainee's character, so give more than two
_FALLBACK = (100101, 100201, 100301, 100401, 100601, 100701)  # six distinct characters, so any trainee still leaves two parents
_APTITUDES = (
    "proper_distance_short", "proper_distance_mile", "proper_distance_middle", "proper_distance_long",
    "proper_running_style_nige", "proper_running_style_senko", "proper_running_style_sashi",
    "proper_running_style_oikomi", "proper_ground_turf", "proper_ground_dirt",
)


def seed(conn: Any, viewer_id: int, master: MasterDataStore | None) -> None:
    owned = [r["card_id"] for r in conn.execute("SELECT card_id FROM user_cards WHERE viewer_id = ? ORDER BY card_id", (viewer_id,))]
    picked: dict[int, int] = {}  # chara_id -> card_id (card_id = chara_id * 100 + variant)
    for card_id in [*owned, *_FALLBACK]:
        picked.setdefault(card_id // 100, card_id)
    now = utc_now_iso()
    conn.executemany(
        "INSERT INTO trained_charas (viewer_id, card_id, speed, stamina, power, guts, wiz, rank_score, fans, skill_json, created_at)"
        " VALUES (?, ?, 600, 600, 600, 600, 600, 6000, 10000, '[]', ?)",
        [(viewer_id, card_id, now) for card_id in list(picked.values())[:STARTERS]],
    )


def trained_chara_list(db_path: Path, viewer_id: int, master: MasterDataStore | None) -> list[dict[str, Any]]:
    """Every trained character in the client's Gallop.TrainedChara shape; seeds starters when the account has none."""
    with db_session(db_path) as conn:
        if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
            return []
        query = "SELECT * FROM trained_charas WHERE viewer_id = ? ORDER BY trained_chara_id"
        rows = conn.execute(query, (viewer_id,)).fetchall()
        if not rows:
            seed(conn, viewer_id, master)
            rows = conn.execute(query, (viewer_id,)).fetchall()

    out = []
    for i, r in enumerate(rows):
        card = master.trained_card_info(r["card_id"], r["rank_score"]) if master is not None else {}
        out.append({
            "viewer_id": viewer_id,
            "trained_chara_id": r["trained_chara_id"],
            "owner_viewer_id": viewer_id,
            "owner_trained_chara_id": r["trained_chara_id"],
            "use_type": 0,
            "card_id": r["card_id"],
            "name": "",
            **{k: r[k] for k in ("stamina", "speed", "power", "guts", "wiz", "fans", "rank_score")},
            "rank": card.get("rank", 1),
            **{k: card.get(k, 7) for k in _APTITUDES},  # 7 = A
            "succession_num": 0,
            "is_locked": 0,
            "rarity": card.get("rarity", 3),
            "talent_level": 1,
            "chara_grade": 1,
            "running_style": card.get("running_style", 2),
            "nickname_id": 0,
            "wins": 0,
            "total_skill_pt": 0,
            "skill_array": [],
            "support_card_list": [],
            "is_saved": 1,
            "race_result_list": [],
            "win_saddle_id_array": [],
            "nickname_id_array": [],
            "factor_info_array": [{"factor_id": (i % 5 + 1) * 100 + 3, "level": 0}],  # 3-star blue factor, one stat each
            "factor_extend_array": [],
            "succession_chara_array": [],
            "scenario_data_array": [],
            "scenario_id": 1,
            "create_time": r["created_at"],
        })
    return out
