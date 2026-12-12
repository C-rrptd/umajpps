"""Trainee pieces: a duplicate trainee card turns into pieces (piece id == card id)."""

from __future__ import annotations

import sqlite3

MAX_PIECES = 2_000_000_000


def add(conn: sqlite3.Connection, viewer_id: int, piece_id: int, number: int) -> None:
    if number <= 0:
        return
    conn.execute(
        "INSERT INTO user_pieces (viewer_id, piece_id, number) VALUES (?, ?, ?) "
        "ON CONFLICT(viewer_id, piece_id) DO UPDATE SET number = MIN(?, number + excluded.number)",
        (viewer_id, piece_id, number, MAX_PIECES),
    )


def listing(conn: sqlite3.Connection, viewer_id: int) -> list[dict[str, int]]:
    """Login `piece_list` (Gallop.PieceData: piece_id, piece_num)."""
    return [
        {"piece_id": r["piece_id"], "piece_num": r["number"]}
        for r in conn.execute("SELECT piece_id, number FROM user_pieces WHERE viewer_id = ? AND number > 0 ORDER BY piece_id", (viewer_id,))
    ]


def add_item(conn: sqlite3.Connection, viewer_id: int, item_id: int, number: int) -> int:
    """Add to an item stack (capped), return the new count."""
    conn.execute(
        "INSERT INTO user_items (viewer_id, item_id, number) VALUES (?, ?, ?) "
        "ON CONFLICT(viewer_id, item_id) DO UPDATE SET number = MIN(?, number + excluded.number)",
        (viewer_id, item_id, max(0, number), MAX_PIECES),
    )
    return conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, item_id)).fetchone()[0]


def trainee_duplicate(conn: sqlite3.Connection, master, viewer_id: int, card_id: int, rarity: int) -> dict[str, int]:
    """An owned trainee drawn/exchanged again converts per master gacha_piece: piece_type 2 = common item (女神像, item 115)
    x piece_num (1 / 3 / 20 by rarity); piece_type 1 = pieces of the card. Returns the GachaResultData convert_* fields."""
    gp = master.gacha_piece(rarity)
    num = int(gp.get("piece_num") or 0)
    if int(gp.get("piece_type") or 2) == 1:
        add(conn, viewer_id, card_id, num)
        return {"piece_id": card_id, "convert_piece_num": num, "common_item_category": 0, "common_item_id": 0, "convert_common_item_num": 0}
    add_item(conn, viewer_id, int(gp["item_id"]), num)
    return {"piece_id": 0, "convert_piece_num": 0, "common_item_category": int(gp["item_category"]),
            "common_item_id": int(gp["item_id"]), "convert_common_item_num": num}
