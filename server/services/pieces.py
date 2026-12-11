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
