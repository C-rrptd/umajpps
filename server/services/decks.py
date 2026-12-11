"""Support-card decks. The client edits a deck, sends support_card_deck/change_party and expects the FULL deck list back.

An empty list in load/index or a no-op change_party reply leaves the card picker with no deck to bind to: the UI freezes and no
career can be started. So an account always has the 10 real JP decks, and every edit is stored.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session

DECK_COUNT = 10
SLOTS = 6
_NAME = "デッキ{}"  # the real JP default names


def _clean(cards: Any) -> list[int]:
    ids = [int(c) if isinstance(c, (int, float, str)) and str(c).lstrip("-").isdigit() else 0 for c in (cards or [])][:SLOTS]
    return ids + [0] * (SLOTS - len(ids))


def _ensure(conn: Any, viewer_id: int) -> None:
    conn.executemany(
        "INSERT OR IGNORE INTO support_card_decks (viewer_id, deck_id, name, cards_json) VALUES (?, ?, ?, ?)",
        [(viewer_id, i, _NAME.format(i), json.dumps([0] * SLOTS)) for i in range(1, DECK_COUNT + 1)],
    )


def _row(r: Any) -> dict[str, Any]:
    return {
        "deck_id": r["deck_id"], "name": r["name"], "support_card_id_array": _clean(json.loads(r["cards_json"])),
        "campaign_rental_support_card_id_array": [],
        "friend_support_card_info": {"friend_viewer_id": 0, "friend_support_card_id": 0, "exp": 0, "position": 0},
    }


def list_decks(db_path: Path, viewer_id: int) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        _ensure(conn, viewer_id)
        return [_row(r) for r in conn.execute("SELECT * FROM support_card_decks WHERE viewer_id = ? ORDER BY deck_id", (viewer_id,))]


def change_party(db_path: Path, viewer_id: int, req: dict[str, Any]) -> dict[str, Any]:
    """Store every deck in the request; the reply carries all decks. training_roadmap_support_card_deck stays [] as in the real JP reply."""
    updates = req.get("support_card_deck_array") or ([req["support_card_deck"]] if isinstance(req.get("support_card_deck"), dict) else [])
    with db_session(db_path) as conn:
        _ensure(conn, viewer_id)
        for u in updates:
            did = int(u.get("deck_id") or 0)
            if did < 1:
                continue
            conn.execute(
                "INSERT INTO support_card_decks (viewer_id, deck_id, name, cards_json) VALUES (?, ?, ?, ?) "
                "ON CONFLICT(viewer_id, deck_id) DO UPDATE SET cards_json = excluded.cards_json",
                (viewer_id, did, _NAME.format(did), json.dumps(_clean(u.get("support_card_id_array")))),
            )
    return {"support_card_deck_array": list_decks(db_path, viewer_id)}


def change_name(db_path: Path, viewer_id: int, req: dict[str, Any]) -> dict[str, Any]:
    did, name = int(req.get("deck_id") or 1), str(req.get("name") or "")[:20]
    with db_session(db_path) as conn:
        _ensure(conn, viewer_id)
        conn.execute("UPDATE support_card_decks SET name = ? WHERE viewer_id = ? AND deck_id = ?", (name or _NAME.format(did), viewer_id, did))
    return {"support_card_deck": next((d for d in list_decks(db_path, viewer_id) if d["deck_id"] == did), list_decks(db_path, viewer_id)[0])}


def deck_cards(db_path: Path, viewer_id: int, deck_id: int) -> list[int]:
    return next((d["support_card_id_array"] for d in list_decks(db_path, viewer_id) if d["deck_id"] == deck_id), [0] * SLOTS)
