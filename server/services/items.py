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


# Same constants player.get_player_snapshot reports at login.
MAX_TP, MAX_RP = 100, 5


def _req_item(req: dict[str, Any]) -> tuple[int, int]:
    """(item_id, count) from a client request; key names vary per endpoint, so take the first *item_id* / num-ish int."""
    item = next((int(v) for k, v in req.items() if "item_id" in k and isinstance(v, int) and v > 0), 0)
    num = next((int(v) for k, v in req.items() if k in ("num", "use_num", "item_num", "number", "exchange_num") and isinstance(v, int)), 1)
    return item, max(1, num)


def live_state(db_path: Path, viewer_id: int) -> dict[str, Any]:
    with db_session(db_path) as conn:
        acc = conn.execute("SELECT coin, fcoin, tp, rp FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone()
    if acc is None:
        raise KeyError(f"Account not found: {viewer_id}")
    return {
        "coin_info": {"coin": min(2_000_000_000, max(0, acc["coin"])), "fcoin": min(2_000_000_000, max(0, acc["fcoin"]))},
        "tp_info": {"current_tp": acc["tp"], "max_tp": MAX_TP, "max_recovery_time": 0},
        "rp_info": {"current_rp": acc["rp"], "max_rp": MAX_RP, "max_recovery_time": 0},
    }


def use_recovery(db_path: Path, viewer_id: int, req: dict[str, Any]) -> dict[str, Any]:
    """item/use_recovery_item. ponytail: any recovery item refills TP and RP to max (no master effect lookup); add it if per-item amounts matter."""
    item_id, num = _req_item(req)
    with db_session(db_path) as conn:
        cur = conn.execute("UPDATE accounts SET tp = ?, rp = ?, updated_at = ? WHERE viewer_id = ?", (MAX_TP, MAX_RP, utc_now_iso(), viewer_id))
        if cur.rowcount == 0:
            raise KeyError(f"Account not found: {viewer_id}")
        if item_id:
            conn.execute("UPDATE user_items SET number = MAX(0, number - ?) WHERE viewer_id = ? AND item_id = ?", (num, viewer_id, item_id))
    st = live_state(db_path, viewer_id)
    return {"tp_info": st["tp_info"], "rp_info": st["rp_info"]}


def overlay(db_path: Path, viewer_id: int, data: Any, req: dict[str, Any]) -> Any:
    """Schema defaults zero coin_info/tp_info/rp_info/use_item_info: the client then shows 0/0 TP (divide by zero),
    wipes the balance, or looks up item 0 in master and dies. Fill them from the account instead."""
    keys = ("coin_info", "tp_info", "rp_info", "use_item_info")
    if not isinstance(data, dict) or not any(k in data for k in keys):
        return data
    try:
        st = live_state(db_path, viewer_id)
    except KeyError:  # no such account: keep the schema defaults rather than 500
        return data
    data = dict(data)
    for k in ("coin_info", "tp_info", "rp_info"):
        if k in data:
            data[k] = st[k]
    item_id, _ = _req_item(req)
    if "use_item_info" in data and item_id:
        with db_session(db_path) as conn:
            row = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, item_id)).fetchone()
        one = {"item_id": item_id, "number": row["number"] if row else 0}
        data["use_item_info"] = [one] if isinstance(data["use_item_info"], list) else one
    return data
