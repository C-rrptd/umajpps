"""Trainee / support card upgrades (dump.cs request classes; costs from master.mdb).

card/talent_strengthen  CardTalentStrengthenRequest(card_id, talent_level, new_talent_level) -> card_data, item_data_array
                        cost: card_talent_level_upgrade_item (by card_data.talent_group_id) + card_talent_upgrade_money_num
card/rarity_upgrade     CardRarityUpgradeRequest(card_id, new_rarity, now_rarity)         -> card_data, piece_data
card/unlock             CardUnlockRequest(card_id)                                         -> reward_summary_info, piece_data
                        cost: need_piece_num_data by rarity (25 / 50 / 150 pieces of the card)
card/skill_upgrade      CardSkillUpgradeRequest(card_id, skill_id, skill_level, new_skill_level) -> card_data, item_data_array
                        cost: card_talent_hint_upgrade (rarity, level)
support_card/sell       SellSupportCardInfo[](support_card_id, stock) -> support_card_data.exchange_item_id x exchange_item_num each
support_card/change_lock (support_card_id, lock_flag) -> support_card_id, is_locked

Refusals raise ValueError (nothing spent). Money = accounts.coin and every money item, kept equal like admin set_gold.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services import pieces as pieces_svc


def _items_of(row: dict[str, Any] | None, n: int) -> list[tuple[int, int]]:
    """(item_id, num) pairs from master columns item_id_1/item_num_1 .. item_id_n/item_num_n."""
    if not row:
        return []
    return [(int(row[f"item_id_{i}"]), int(row[f"item_num_{i}"])) for i in range(1, n + 1)
            if row.get(f"item_id_{i}") and row.get(f"item_num_{i}")]


def _pay(conn: Any, master: Any, vid: int, costs: list[tuple[int, int]], money: int) -> list[dict[str, int]]:
    """Spend items and money, or raise ValueError when anything is short. Returns the touched items' new counts."""
    need: dict[int, int] = {}
    for i, n in costs:
        need[i] = need.get(i, 0) + n
    for i, n in need.items():
        r = conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (vid, i)).fetchone()
        if (r["number"] if r else 0) < n:
            raise ValueError(f"Not enough item {i}: need {n}")
    money_ids = master.find_money_item_ids() if money else []
    if money:
        acc = conn.execute("SELECT coin FROM accounts WHERE viewer_id = ?", (vid,)).fetchone()
        if acc is None or acc["coin"] < money:
            raise ValueError(f"Not enough money: need {money}")
        conn.execute("UPDATE accounts SET coin = coin - ?, updated_at = ? WHERE viewer_id = ?", (money, utc_now_iso(), vid))
        for i in money_ids:
            conn.execute("UPDATE user_items SET number = MAX(0, number - ?) WHERE viewer_id = ? AND item_id = ?", (money, vid, i))
    for i, n in need.items():
        conn.execute("UPDATE user_items SET number = number - ? WHERE viewer_id = ? AND item_id = ?", (n, vid, i))
    ids = list(need) + list(money_ids)
    return [{"item_id": r["item_id"], "number": r["number"]} for i in ids
            for r in conn.execute("SELECT item_id, number FROM user_items WHERE viewer_id = ? AND item_id = ?", (vid, i))]


def card_skills(conn: Any, vid: int, card_id: int) -> list[dict[str, int]]:
    r = conn.execute("SELECT v FROM user_kv WHERE viewer_id = ? AND k = ?", (vid, f"card_skill:{card_id}")).fetchone()
    return json.loads(r["v"]) if r else []


def _card(conn: Any, vid: int, card_id: int) -> dict[str, Any]:
    r = conn.execute("SELECT * FROM user_cards WHERE viewer_id = ? AND card_id = ?", (vid, card_id)).fetchone()
    if r is None:
        raise ValueError(f"Card not owned: {card_id}")
    return {"card_id": r["card_id"], "rarity": r["rarity"], "talent_level": r["talent_level"],
            "skill_data_array": card_skills(conn, vid, card_id), "create_time": r["created_at"]}


def _piece_left(conn: Any, vid: int, piece_id: int) -> list[dict[str, int]]:
    r = conn.execute("SELECT number FROM user_pieces WHERE viewer_id = ? AND piece_id = ?", (vid, piece_id)).fetchone()
    return [{"piece_id": piece_id, "piece_num": r["number"] if r else 0}]


def _need_pieces(master: Any, rarity: int) -> int:
    r = master.row("SELECT piece_num FROM need_piece_num_data WHERE rarity = ?", (rarity,)) or master.row(
        "SELECT piece_num FROM need_piece_num_data ORDER BY rarity DESC LIMIT 1")
    return int(r["piece_num"]) if r else 0


def talent_strengthen(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    cid, new = int(req.get("card_id") or 0), int(req.get("new_talent_level") or 0)
    with db_session(db_path) as conn:
        cur = _card(conn, vid, cid)["talent_level"]
        if new <= cur:
            raise ValueError(f"Talent level already {cur}")
        group = (master.row("SELECT talent_group_id FROM card_data WHERE id = ?", (cid,)) or {}).get("talent_group_id", cid)
        cost = master.row("SELECT * FROM card_talent_level_upgrade_item WHERE talent_group_id = ? AND talent_level = ? "
                          "AND upgrade_talent_level = ?", (group, cur, new))
        money = sum(int(r["money_num"]) for r in master.rows(
            "SELECT money_num FROM card_talent_upgrade_money_num WHERE talent_level > ? AND talent_level <= ?", (cur, new)))
        left = _pay(conn, master, vid, _items_of(cost, 13), money)
        conn.execute("UPDATE user_cards SET talent_level = ? WHERE viewer_id = ? AND card_id = ?", (new, vid, cid))
        return {"card_data": _card(conn, vid, cid), "item_data_array": left}


def rarity_upgrade(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    cid, new = int(req.get("card_id") or 0), int(req.get("new_rarity") or 0)
    with db_session(db_path) as conn:
        cur = _card(conn, vid, cid)["rarity"]
        if new <= cur or new > 5:
            raise ValueError(f"Cannot raise rarity {cur} -> {new}")
        # ponytail: need_piece_num_data only has rarity 1-3 rows; stars past 3 reuse the last row. The client computes its own
        # price before sending and refuses without enough pieces, so the charge is capped at what is owned.
        need = sum(_need_pieces(master, r) for r in range(cur, new))
        have = conn.execute("SELECT number FROM user_pieces WHERE viewer_id = ? AND piece_id = ?", (vid, cid)).fetchone()
        have = have["number"] if have else 0
        if have <= 0 and need > 0:
            raise ValueError(f"No pieces of {cid}")
        conn.execute("UPDATE user_pieces SET number = number - ? WHERE viewer_id = ? AND piece_id = ?", (min(have, need), vid, cid))
        conn.execute("UPDATE user_cards SET rarity = ? WHERE viewer_id = ? AND card_id = ?", (master.valid_card_rarity(cid, new), vid, cid))
        return {"card_data": _card(conn, vid, cid), "piece_data": _piece_left(conn, vid, cid)}


def unlock(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    cid = int(req.get("card_id") or 0)
    rarity = master.card_default_rarity(cid) or 3
    need = _need_pieces(master, rarity)
    now = utc_now_iso()
    with db_session(db_path) as conn:
        if conn.execute("SELECT 1 FROM user_cards WHERE viewer_id = ? AND card_id = ?", (vid, cid)).fetchone():
            raise ValueError(f"Card already owned: {cid}")
        have = conn.execute("SELECT number FROM user_pieces WHERE viewer_id = ? AND piece_id = ?", (vid, cid)).fetchone()
        if (have["number"] if have else 0) < need:
            raise ValueError(f"Not enough pieces of {cid}: need {need}")
        conn.execute("UPDATE user_pieces SET number = number - ? WHERE viewer_id = ? AND piece_id = ?", (need, vid, cid))
        conn.execute("INSERT INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at) VALUES (?, ?, ?, 1, ?)", (vid, cid, rarity, now))
        card = _card(conn, vid, cid)
        return {"reward_summary_info": {"add_card_list": [card]}, "piece_data": _piece_left(conn, vid, cid)}


def skill_upgrade(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    cid, sid = int(req.get("card_id") or 0), int(req.get("skill_id") or 0)
    cur, new = int(req.get("skill_level") or 0), int(req.get("new_skill_level") or 0)
    if not sid or new <= cur:
        raise ValueError("Nothing to upgrade")
    with db_session(db_path) as conn:
        rarity = _card(conn, vid, cid)["rarity"]
        costs: list[tuple[int, int]] = []
        money = 0
        for lv in range(max(1, cur), new):  # one row per level step; a card-specific row wins over the generic card_id 0 one
            r = master.row("SELECT * FROM card_talent_hint_upgrade WHERE card_id IN (?, 0) AND rarity = ? AND talent_level = ? "
                           "ORDER BY card_id DESC LIMIT 1", (cid, min(rarity, 3), lv))
            costs += _items_of(r, 6)
            money += int((r or {}).get("money_num") or 0)
        left = _pay(conn, master, vid, costs, money)
        skills = {s["skill_id"]: s for s in card_skills(conn, vid, cid)}
        skills[sid] = {"skill_id": sid, "level": new}
        conn.execute("INSERT INTO user_kv (viewer_id, k, v) VALUES (?, ?, ?) ON CONFLICT(viewer_id, k) DO UPDATE SET v = excluded.v",
                     (vid, f"card_skill:{cid}", json.dumps(list(skills.values()))))
        return {"card_data": _card(conn, vid, cid), "item_data_array": left}


def support_sell(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    got: dict[int, int] = {}
    with db_session(db_path) as conn:
        for s in req.get("sell_support_card_info_array") or []:
            sid, n = int(s.get("support_card_id") or 0), int(s.get("stock") or 0)
            r = conn.execute("SELECT stock FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?", (vid, sid)).fetchone()
            if r is None or n <= 0 or r["stock"] < n:
                raise ValueError(f"Not enough copies of {sid}")
            conn.execute("UPDATE user_support_cards SET stock = stock - ? WHERE viewer_id = ? AND support_card_id = ?", (n, vid, sid))
            m = master.row("SELECT exchange_item_id, exchange_item_num FROM support_card_data WHERE id = ?", (sid,)) or {}
            if m.get("exchange_item_id"):
                got[int(m["exchange_item_id"])] = got.get(int(m["exchange_item_id"]), 0) + int(m["exchange_item_num"]) * n
        for i, n in got.items():
            conn.execute("INSERT INTO user_items (viewer_id, item_id, number) VALUES (?, ?, ?) ON CONFLICT(viewer_id, item_id) "
                         "DO UPDATE SET number = MIN(2000000000, number + excluded.number)", (vid, i, n))
    return {"reward_info_array": [{"item_type": 0, "item_id": i, "item_num": n} for i, n in got.items()],
            "reward_summary_info": {"add_item_list": [{"item_id": i, "number": n} for i, n in got.items()]}}


def support_lock(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    sid, flag = int(req.get("support_card_id") or 0), int(req.get("lock_flag") or 0)
    with db_session(db_path) as conn:
        conn.execute("UPDATE user_support_cards SET favorite_flag = ? WHERE viewer_id = ? AND support_card_id = ?", (flag, vid, sid))
    return {"support_card_id": sid, "is_locked": flag}


HANDLERS = {
    "card/talent_strengthen": talent_strengthen,
    "card/rarity_upgrade": rarity_upgrade,
    "card/unlock": unlock,
    "card/skill_upgrade": skill_upgrade,
    "support_card/sell": support_sell,
    "support_card/change_lock": support_lock,
}
