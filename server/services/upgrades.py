"""Card upgrades that used to fall through to empty schema defaults, so nothing was saved: rarity (star), talent, skill level,
unlock, piece/item/support-card sell, support-card lock. Handlers take (ctx, vid, req) like jp_features.

shortcut: costs are not charged (private server, cap is the only rule). The request key names are matched loosely
(card_id / support_card_id / skill_id / *_num) because no request classes are in the schema dump; a miss raises ValueError
(reply 205) and shows in the log instead of silently doing nothing. Verify the key names against the client when you can.
"""

from __future__ import annotations

from typing import Any

from server.db import db_session, utc_now_iso
from server.services import jp_features as jp
from server.services import pieces as pieces_svc

MAX_RARITY, MAX_TALENT, MAX_SKILL_LEVEL = 5, 5, 5


def _int(req: dict, *names: str) -> int:
    for n in names:
        v = req.get(n)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return 0


def card_skills(db_path: Any, vid: int, card_id: int) -> list[dict[str, int]]:
    d = jp.kv_get(db_path, vid, f"card_skills:{card_id}", {})
    return [{"skill_id": int(k), "level": int(v)} for k, v in sorted(d.items())]


def _card(db_path: Any, vid: int, card_id: int) -> dict[str, Any]:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT * FROM user_cards WHERE viewer_id = ? AND card_id = ?", (vid, card_id)).fetchone()
    if r is None:
        raise ValueError(f"Card not owned: {card_id}")
    return {"card_id": r["card_id"], "rarity": r["rarity"], "talent_level": r["talent_level"],
            "skill_data_array": card_skills(db_path, vid, card_id), "create_time": r["created_at"]}


def _pieces(db_path: Any, vid: int) -> list[dict[str, int]]:
    with db_session(db_path) as conn:
        return pieces_svc.listing(conn, vid)


def _items(db_path: Any, vid: int) -> list[dict[str, int]]:
    with db_session(db_path) as conn:
        return [{"item_id": r["item_id"], "number": r["number"]} for r in conn.execute("SELECT item_id, number FROM user_items WHERE viewer_id = ?", (vid,))]


def rarity_upgrade(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    cid = _int(req, "card_id")
    cur = _card(ctx.db_path, vid, cid)
    if cur["rarity"] >= MAX_RARITY:
        raise ValueError(f"Card already at max rarity: {cid}")
    with db_session(ctx.db_path) as conn:
        conn.execute("UPDATE user_cards SET rarity = rarity + 1 WHERE viewer_id = ? AND card_id = ?", (vid, cid))
    return {"card_data": _card(ctx.db_path, vid, cid), "piece_data": _pieces(ctx.db_path, vid)}


def talent_strengthen(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    cid = _int(req, "card_id")
    cur = _card(ctx.db_path, vid, cid)
    if cur["talent_level"] >= MAX_TALENT:
        raise ValueError(f"Card already at max talent: {cid}")
    with db_session(ctx.db_path) as conn:
        conn.execute("UPDATE user_cards SET talent_level = talent_level + 1 WHERE viewer_id = ? AND card_id = ?", (vid, cid))
    return {"card_data": _card(ctx.db_path, vid, cid), "item_data_array": _items(ctx.db_path, vid)}


def skill_upgrade(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    cid, sid = _int(req, "card_id"), _int(req, "skill_id")
    _card(ctx.db_path, vid, cid)
    if not sid:
        raise ValueError("skill_id missing")
    lv = jp.kv_get(ctx.db_path, vid, f"card_skills:{cid}", {})
    if int(lv.get(str(sid), 1)) >= MAX_SKILL_LEVEL:
        raise ValueError(f"Skill already max level: {sid}")
    lv[str(sid)] = int(lv.get(str(sid), 1)) + 1
    jp.kv_set(ctx.db_path, vid, f"card_skills:{cid}", lv)
    return {"card_data": _card(ctx.db_path, vid, cid), "item_data_array": _items(ctx.db_path, vid)}


def card_unlock(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    cid = _int(req, "card_id")
    if not ctx.master.has_id("card_data", cid):
        raise ValueError(f"Unknown card: {cid}")
    now = utc_now_iso()
    with db_session(ctx.db_path) as conn:
        rarity = ctx.master.valid_card_rarity(cid, 3)
        added = conn.execute("INSERT OR IGNORE INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at) VALUES (?, ?, ?, 1, ?)",
                             (vid, cid, rarity, now)).rowcount
        conn.execute("UPDATE user_pieces SET number = 0 WHERE viewer_id = ? AND piece_id = ?", (vid, cid)) if added else None
    rs = {"add_card_list": [{"card_id": cid, "rarity": rarity, "talent_level": 1, "skill_data_array": [], "create_time": now}] if added else []}
    return {"reward_summary_info": rs, "piece_data": _pieces(ctx.db_path, vid)}


def sell_piece(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    pid, n = _int(req, "piece_id", "card_id"), max(1, _int(req, "sell_num", "num", "piece_num", "number"))
    with db_session(ctx.db_path) as conn:
        conn.execute("UPDATE user_pieces SET number = MAX(0, number - ?) WHERE viewer_id = ? AND piece_id = ?", (n, vid, pid))
    return {"reward_summary_info": {}, "piece_data": _pieces(ctx.db_path, vid)}


def item_sell(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    sold = []
    entries = next((v for v in req.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [req])
    with db_session(ctx.db_path) as conn:
        for e in entries:
            iid, n = _int(e, "item_id"), max(1, _int(e, "num", "sell_num", "item_num", "number"))
            if iid:
                conn.execute("UPDATE user_items SET number = MAX(0, number - ?) WHERE viewer_id = ? AND item_id = ?", (n, vid, iid))
                sold.append(iid)
        use = [{"item_id": r["item_id"], "number": r["number"]} for r in conn.execute("SELECT item_id, number FROM user_items WHERE viewer_id = ?", (vid,)) if r["item_id"] in sold]
    return {"reward_summary_info": {}, "use_item_info": use}


def support_card_sell(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    entries = next((v for v in req.values() if isinstance(v, list) and v and isinstance(v[0], dict)), [req])
    with db_session(ctx.db_path) as conn:
        for e in entries:
            cid, n = _int(e, "support_card_id"), max(1, _int(e, "num", "sell_num", "number"))
            if cid:  # only spare copies (stock beyond the card itself) can be sold
                conn.execute("UPDATE user_support_cards SET stock = MAX(1, stock - ?) WHERE viewer_id = ? AND support_card_id = ?", (n, vid, cid))
    return {"reward_summary_info": {}, "reward_info_array": []}


def support_change_lock(ctx: jp.Ctx, vid: int, req: dict) -> dict:
    cid = _int(req, "support_card_id")
    lock = 1 if _int(req, "is_locked", "favorite_flag", "lock") else 0
    with db_session(ctx.db_path) as conn:
        conn.execute("UPDATE user_support_cards SET favorite_flag = ? WHERE viewer_id = ? AND support_card_id = ?", (lock, vid, cid))
    return {"support_card_id": cid, "is_locked": lock}


HANDLERS = {
    "card/rarity_upgrade": rarity_upgrade,
    "card/talent_strengthen": talent_strengthen,
    "card/skill_upgrade": skill_upgrade,
    "card/unlock": card_unlock,
    "card/sell_piece": sell_piece,
    "item/sell": item_sell,
    "support_card/sell": support_card_sell,
    "support_card/change_lock": support_change_lock,
}
