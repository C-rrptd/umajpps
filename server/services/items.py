"""Item / gold granting."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso


def grant_item(db_path: Path, viewer_id: int, item_id: int, amount: int, mode: str = "set") -> dict[str, Any]:
    amount = max(0, min(2_000_000_000, int(amount)))
    with db_session(db_path) as conn:
        if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
            raise KeyError(f"Account not found: {viewer_id}")
        row = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, item_id)).fetchone()
        new = amount if mode == "set" else (row["number"] if row else 0) + amount
        new = min(2_000_000_000, new)
        conn.execute(
            "INSERT INTO user_items (viewer_id, item_id, number) VALUES (?, ?, ?) "
            "ON CONFLICT(viewer_id, item_id) DO UPDATE SET number = excluded.number",
            (viewer_id, item_id, new),
        )
    return {"viewer_id": viewer_id, "item_id": item_id, "number": new}


def set_gold(db_path: Path, master: Any, viewer_id: int, amount: int) -> dict[str, Any]:
    """Gold = accounts.coin (coin_info.coin) AND every master item named like money, so whichever the client reads is set."""
    amount = max(0, min(2_000_000_000, int(amount)))
    with db_session(db_path) as conn:
        cur = conn.execute("UPDATE accounts SET coin = ?, updated_at = ? WHERE viewer_id = ?", (amount, utc_now_iso(), viewer_id))
        if cur.rowcount == 0:
            raise KeyError(f"Account not found: {viewer_id}")
    money_ids = master.find_money_item_ids()
    for i in money_ids:
        grant_item(db_path, viewer_id, i, amount, "set")
    return {"viewer_id": viewer_id, "coin": amount, "money_item_ids": money_ids}
