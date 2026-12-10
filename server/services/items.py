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


def show_exchange(master: Any, base: dict[str, Any]) -> dict[str, Any]:
    """item/show_exchange: the shop screen joins master item_exchange rows with limit_list / release_id_array; an empty list
    for a row it expects crashed the client. ponytail: every exchange listed as released and never used."""
    ids = master.exchange_ids()
    return {**base, "limit_list": [{"item_exchange_id": i, "exchange_count": 0} for i in ids], "release_id_array": ids}


def list_items(db_path: Path, viewer_id: int) -> list[dict[str, int]]:
    with db_session(db_path) as conn:
        return [{"item_id": r["item_id"], "number": r["number"]}
                for r in conn.execute("SELECT item_id, number FROM user_items WHERE viewer_id = ? ORDER BY item_id", (viewer_id,))]


def _exchange_entries(req: dict[str, Any]) -> list[tuple[int, int]]:
    """(exchange_id, count) pairs. Key names are unconfirmed, so: a list of dicts = multi, else the request itself."""
    lists = [v for v in req.values() if isinstance(v, list) and v and isinstance(v[0], dict)]
    out = []
    for r in lists[0] if lists else [req]:
        ex = next((int(v) for k, v in r.items() if isinstance(v, int) and "exchange" in k and k.endswith("id")), 0)
        n = next((int(v) for k, v in r.items() if isinstance(v, int) and ("num" in k or "count" in k)), 1)
        if ex:
            out.append((ex, max(1, n)))
    return out


def exchange(db_path: Path, master: Any, viewer_id: int, req: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """item/exchange[_multi] (shop buy): grant the master item_exchange reward. ponytail: purchase is free (cost columns
    unconfirmed); charge use_item/coin here once the item_exchange cost columns are known."""
    gained = []
    for ex, n in _exchange_entries(req):
        row = master.exchange_row(ex) or {}
        item, per = int(row.get("item_id") or 0), int(row.get("item_num") or 1)
        if item and master.has_id("item_data", item):  # cards/cloth rewards need their own tables: skipped
            grant_item(db_path, viewer_id, item, per * n, "add")
            gained.append({"item_id": item, "number": per * n})
    rs = dict(base.get("reward_summary_info") or {})
    rs["add_item_list"] = gained
    out = {**base, "reward_summary_info": rs}
    # Schema default use_item_info is item 0: the client looks it up in master and dies. Report a real item (cost item if findable).
    cost = _cost_item(req, master, [e[0] for e in _exchange_entries(req)])
    with db_session(db_path) as conn:
        owned = [r["item_id"] for r in conn.execute("SELECT item_id FROM user_items WHERE viewer_id = ? ORDER BY number DESC", (viewer_id,))]
    use = cost or (gained[0]["item_id"] if gained else 0) or (owned[0] if owned else 0)
    if use:
        with db_session(db_path) as conn:
            r = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, use)).fetchone()
        one = {"item_id": use, "number": r["number"] if r else 0}
        if "use_item_info_array" in out:
            out["use_item_info_array"] = [one]
        else:
            out["use_item_info"] = one
    return out


def _cost_item(req: dict[str, Any], master: Any, exchange_ids: list[int]) -> int:
    """Cost item id: request key like use_item_id/cost_item_id first, else a cost-ish item column of the item_exchange row. Unconfirmed names."""
    import re

    pat = re.compile(r"(use|cost|pay|spend).*item.*id|item.*(use|cost|pay|spend).*id")
    for k, v in req.items():
        if isinstance(v, int) and v > 0 and pat.search(k):
            return v
    for ex in exchange_ids:
        row = master.exchange_row(ex) or {}
        for k, v in row.items():
            if isinstance(v, int) and v > 0 and pat.search(k):
                return v
    return 0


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
