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
        # the client sends {"exchange_id", "count", "current_num"}; current_num is the owned stock, never the amount
        n = r["count"] if isinstance(r.get("count"), int) else next((int(v) for k, v in r.items() if isinstance(v, int) and ("num" in k or "count" in k) and k != "current_num"), 1)
        if ex:
            out.append((ex, max(1, n)))
    return out


from server.services import pieces as pieces_svc  # noqa: E402

TRAINEE_CARD, SUPPORT_CARD = 50, 51  # item_exchange.change_item_category; every other category except 102 (pieces) is an item_data id
MAX_LB = 4  # support card limit break count at MLB


def add_support_copies(conn: Any, viewer_id: int, card_id: int, n: int, now: str) -> dict[str, Any]:
    """Give `n` copies of a support card. The first copy of an unowned card is the card; every further copy is one limit break.
    Copies past MLB go to stock. Returns {new, before, after, over} (limit break counts, copies sent to stock)."""
    row = conn.execute("SELECT limit_break_count FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?", (viewer_id, card_id)).fetchone()
    new = row is None
    if new:
        conn.execute("INSERT INTO user_support_cards (viewer_id, support_card_id, stock, possess_time) VALUES (?, ?, 1, ?)", (viewer_id, card_id, now))
        n -= 1
    before = 0 if new else row["limit_break_count"]
    after = min(MAX_LB, before + n)
    over = max(0, before + n - MAX_LB)
    conn.execute("UPDATE user_support_cards SET limit_break_count = ?, stock = stock + ? WHERE viewer_id = ? AND support_card_id = ?", (after, over, viewer_id, card_id))
    return {"new": new, "before": before, "after": after, "over": over}


def maxout_support(conn: Any, master: Any, viewer_id: int | None = None) -> int:
    """MLB is not just limit_break_count 4: the client derives the card level from exp, so a granted MLB card with exp 0 sits at
    level 1. Raise exp to the total_exp of the MLB level cap (master support_card_limit/support_card_level) for every MLB card
    (one viewer, or all). Never lowers exp. Returns rows changed."""
    q = "SELECT viewer_id, support_card_id, exp FROM user_support_cards WHERE limit_break_count >= ?" + (" AND viewer_id = ?" if viewer_id else "")
    n = 0
    if not hasattr(master, "support_max_exp"):
        return 0
    for r in conn.execute(q, (MAX_LB, viewer_id) if viewer_id else (MAX_LB,)).fetchall():
        top = master.support_max_exp(r["support_card_id"], MAX_LB)
        if top and r["exp"] < top:
            conn.execute("UPDATE user_support_cards SET exp = ? WHERE viewer_id = ? AND support_card_id = ?", (top, r["viewer_id"], r["support_card_id"]))
            n += 1
    return n


def exchange(db_path: Path, master: Any, viewer_id: int, req: dict[str, Any], base: dict[str, Any]) -> dict[str, Any]:
    """item/exchange[_multi] (shop buy). master item_exchange: reward = change_item_category/id/num, price = pay_item_id/num
    (an exchange ticket such as item 356 for a support card, or a shop coin).
    shortcut: payment is capped at what is owned (never blocks, never negative); piece rewards (cat 102) and a duplicate
    trainee card are skipped, add a piece table / conversion if they matter."""
    now = utc_now_iso()
    got: dict[str, list[dict[str, Any]]] = {"add_item_list": [], "add_card_list": [], "add_support_card_list": [], "add_support_card_num_array": [],
                                           "add_support_card_limit_break_array": []}
    paid = 0
    with db_session(db_path) as conn:
        for ex, n in _exchange_entries(req):
            row = master.exchange_row(ex) or {}
            cat, cid, num = int(row.get("change_item_category") or 0), int(row.get("change_item_id") or 0), int(row.get("change_item_num") or 1) * n
            pay, cost = int(row.get("pay_item_id") or 0), int(row.get("pay_item_num") or 0) * n
            if pay and cost:
                conn.execute("UPDATE user_items SET number = MAX(0, number - ?) WHERE viewer_id = ? AND item_id = ?", (cost, viewer_id, pay))
                paid = pay
            if cid <= 0:
                continue
            if cat == SUPPORT_CARD and master.has_id("support_card_data", cid):
                r = add_support_copies(conn, viewer_id, cid, num, now)
                if r["new"]:
                    got["add_support_card_list"].append({"viewer_id": viewer_id, "support_card_id": cid, "exp": 0, "limit_break_count": r["after"],
                                                         "favorite_flag": 0, "stock": 1 + r["over"], "possess_time": now})
                if r["after"] != r["before"]:  # a duplicate upgrades the card; the client plays the limit-break result from this entry
                    got["add_support_card_limit_break_array"].append({"support_card_id": cid, "before_limit_break_count": r["before"],
                                                                      "after_limit_break_count": r["after"], "is_send_stock": r["over"] > 0, "is_send_present": False})
                if r["over"] and not r["new"]:  # already MLB: the extra copies are stock
                    got["add_support_card_num_array"].append({"support_card_id": cid, "number": r["over"], "item_type": cat})
            elif cat == TRAINEE_CARD and master.has_id("card_data", cid):
                rarity = master.valid_card_rarity(cid, 3)
                copies = max(1, num)
                if conn.execute("INSERT OR IGNORE INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at) VALUES (?, ?, ?, 1, ?)",
                                (viewer_id, cid, rarity, now)).rowcount:
                    got["add_card_list"].append({"card_id": cid, "rarity": rarity, "talent_level": 1, "skill_data_array": [], "create_time": now})
                    copies -= 1  # the first copy is the card itself
                if copies > 0:  # every further copy of an owned trainee becomes pieces
                    pn = master.duplicate_pieces(cid) * copies
                    pieces_svc.add(conn, viewer_id, cid, pn)
                    got.setdefault("add_piece_list", []).append({"piece_id": cid, "piece_num": pn})
            elif cat not in (TRAINEE_CARD, SUPPORT_CARD, 102) and master.has_id("item_data", cid):
                conn.execute("INSERT INTO user_items (viewer_id, item_id, number) VALUES (?, ?, ?) "
                             "ON CONFLICT(viewer_id, item_id) DO UPDATE SET number = MIN(2000000000, number + excluded.number)", (viewer_id, cid, num))
                got["add_item_list"].append({"item_id": cid, "number": num})
    rs = {**(base.get("reward_summary_info") or {}), **got}
    out = {**base, "reward_summary_info": rs}
    # Schema default use_item_info is item 0: the client looks it up in master and dies. Report a real item (the price item if there is one).
    with db_session(db_path) as conn:
        owned = [r["item_id"] for r in conn.execute("SELECT item_id FROM user_items WHERE viewer_id = ? ORDER BY number DESC", (viewer_id,))]
    use = paid or (got["add_item_list"][0]["item_id"] if got["add_item_list"] else 0) or (owned[0] if owned else 0)
    if use:
        with db_session(db_path) as conn:
            r = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, use)).fetchone()
        one = {"item_id": use, "number": r["number"] if r else 0}
        if "use_item_info_array" in out:
            out["use_item_info_array"] = [one]
        else:
            out["use_item_info"] = one
    return out


def limit_break_support(db_path: Path, viewer_id: int, req: dict[str, Any], base: dict[str, Any], master: Any = None) -> dict[str, Any]:
    """support_card/limit_break (spare copies, or the rarity's crystal) and support_card/limit_break_item (crystal).
    ValueError = refused: a blank reply would show the card as LB0."""
    cid, item_id = int(req.get("support_card_id", 0)), int(req.get("limit_break_item_id", 0))
    dupes = int(req.get("material_support_card_num") or 0)
    n = dupes or max(1, int(req.get("limit_break_count", 1)))
    with db_session(db_path) as conn:
        card = conn.execute("SELECT * FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?", (viewer_id, cid)).fetchone()
        if card is None:
            raise ValueError(f"Support card not owned: {cid}")
        lb = min(MAX_LB, card["limit_break_count"] + n)
        used = lb - card["limit_break_count"]
        if used <= 0:
            raise ValueError(f"Support card already MLB: {cid}")
        stock = card["stock"]
        if dupes:
            if dupes < 0 or used != dupes or stock < dupes:
                raise ValueError(f"Not enough spare copies of {cid}")
            stock -= dupes
        elif "limit_break_item_id" in req:  # limit_break_item: payment is capped at what is owned, as before
            if item_id:
                conn.execute("UPDATE user_items SET number = MAX(0, number - ?) WHERE viewer_id = ? AND item_id = ?", (used, viewer_id, item_id))
        else:  # limit_break with no spare copies: pay the rarity's crystal
            price = master.limit_break_cost(cid) if master is not None else None
            if price is None:
                raise ValueError(f"No limit break item for {cid}")
            item_id, cost = price[0], price[1] * used
            have = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, item_id)).fetchone()
            if have is None or have["number"] < cost:
                raise ValueError(f"Not enough item {item_id}")
            conn.execute("UPDATE user_items SET number = number - ? WHERE viewer_id = ? AND item_id = ?", (cost, viewer_id, item_id))
        conn.execute("UPDATE user_support_cards SET limit_break_count = ?, stock = ? WHERE viewer_id = ? AND support_card_id = ?", (lb, stock, viewer_id, cid))
        if lb >= MAX_LB and master is not None:
            maxout_support(conn, master, viewer_id)
        left = conn.execute("SELECT item_id, number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, item_id)).fetchone()
    out = {**base, "support_card_data": {**dict(card), "limit_break_count": lb, "stock": stock}}
    if "limit_break_item_id" in req:
        out["item_data_array"] = [dict(left)] if left else []
    return out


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
