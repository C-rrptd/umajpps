"""Configurable, seeded Gacha execution service."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.master_data import MasterDataStore
from server.services import pieces as pieces_svc
from server.services.variables import get_variable


def _base(kind: str) -> tuple[int, str]:
    """Trainee slots are rows 1-10, support slots rows 11-20; each set has its own change-all flag."""
    return (10, "gacha.slot_all_support") if kind == "support" else (0, "gacha.slot_all")


def load_slots(db_path: Path, kind: str = "trainee") -> tuple[list[int], bool]:
    off, key = _base(kind)
    with db_session(db_path) as conn:
        rows = {r["slot"]: r["target_id"] for r in conn.execute("SELECT slot, target_id FROM gacha_slots")}
        allf = conn.execute("SELECT value FROM admin_kv WHERE key = ?", (key,)).fetchone()
    return [int(rows.get(off + i, 0)) for i in range(1, 11)], bool(allf and allf["value"] == "1")


def save_slots(db_path: Path, slots: list[int], change_all: bool, kind: str = "trainee") -> None:
    off, key = _base(kind)
    with db_session(db_path) as conn:
        for i, t in enumerate((list(slots) + [0] * 10)[:10], 1):
            conn.execute("INSERT INTO gacha_slots (slot, target_id) VALUES (?, ?) "
                         "ON CONFLICT(slot) DO UPDATE SET target_id = excluded.target_id", (off + i, int(t or 0)))
        conn.execute("INSERT INTO admin_kv (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, "1" if change_all else "0"))


def get_extra_ids(db_path: Path, key: str = "gacha.extra_ids") -> list[int]:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT value FROM admin_kv WHERE key = ?", (key,)).fetchone()
    return [int(x) for x in (r["value"] if r else "").replace(" ", "").split(",") if x.isdigit()]


def set_extra_ids(db_path: Path, ids: list[int], key: str = "gacha.extra_ids") -> None:
    with db_session(db_path) as conn:
        conn.execute("INSERT INTO admin_kv (key, value) VALUES (?, ?) "
                     "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, ",".join(str(i) for i in ids)))


def get_flag(db_path: Path, key: str) -> bool:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT value FROM admin_kv WHERE key = ?", (key,)).fetchone()
    return bool(r and r["value"] == "1")


def set_flag(db_path: Path, key: str, on: bool) -> None:
    with db_session(db_path) as conn:
        conn.execute("INSERT INTO admin_kv (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, "1" if on else "0"))


EXCLUSIVE_KEY = "gacha.exclusive"  # list only the picked banner + extras: no auto-added running banners, so one pick = no switching
HIDDEN_KEY = "gacha.hidden_ids"  # banners that never appear, even when running or picked as extras


def exec_gacha(
    db_path: Path,
    master: MasterDataStore,
    viewer_id: int,
    gacha_id: int,
    draw_num: int = 10,
    seed: int | None = None,
) -> dict[str, Any]:
    if draw_num not in (1, 10):
        raise ValueError("draw_num must be 1 or 10")

    ssr_rate = float(get_variable(db_path, "gacha.ssr_rate"))
    sr_rate = float(get_variable(db_path, "gacha.sr_rate"))
    single_cost = int(get_variable(db_path, "gacha.single_cost"))
    total_cost = single_cost * draw_num

    rng_seed = seed if seed is not None else random.SystemRandom().randint(1, 2_000_000_000)
    rng = random.Random(rng_seed)

    pool = master.get_gacha_pool(gacha_id)
    by_rarity: dict[int, list[dict[str, Any]]] = {1: [], 2: [], 3: []}
    for entry in pool:
        r = int(entry.get("rarity", 1))
        by_rarity.setdefault(r if r in (1, 2, 3) else 1, []).append(entry)

    def pick_from_rarity(rarity: int) -> dict[str, Any]:
        bucket = by_rarity.get(rarity) or pool
        return rng.choice(bucket)

    # a support banner (card_type 2) uses the support slot set, everything else the trainee set
    want = 2 if master.gacha_card_type(gacha_id) == 2 else 1
    slots, slot_all = load_slots(db_path, "support" if want == 2 else "trainee")
    now = utc_now_iso()
    with db_session(db_path) as conn:
        acc = conn.execute(
            "SELECT coin, fcoin FROM accounts WHERE viewer_id = ?",
            (viewer_id,),
        ).fetchone()
        if acc is None:
            raise KeyError(f"Account not found: {viewer_id}")
        if acc["fcoin"] < total_cost:
            raise ValueError(f"Insufficient carats: need {total_cost}, have {acc['fcoin']}")

        new_fcoin = acc["fcoin"] - total_cost
        conn.execute(
            "UPDATE accounts SET fcoin = ?, updated_at = ? WHERE viewer_id = ?",
            (new_fcoin, now, viewer_id),
        )

        results: list[dict[str, Any]] = []
        added_cards: list[dict[str, Any]] = []
        got_items: dict[int, int] = {}
        got_pieces: dict[int, int] = {}
        for idx in range(draw_num):
            roll = rng.random()
            # Guarantee at least SR on 10th pull of a 10-pull
            if draw_num == 10 and idx == 9 and roll >= (ssr_rate + sr_rate):
                target_rarity = 2
            elif roll < ssr_rate:
                target_rarity = 3
            elif roll < ssr_rate + sr_rate:
                target_rarity = 2
            else:
                target_rarity = 1

            picked = pick_from_rarity(target_rarity)
            forced = slots[0] if slot_all else slots[idx]
            fixed = master.resolve_gacha_target(forced) if forced else None
            if fixed and fixed["card_type"] == want:  # a trainee id in a support slot would hand out the wrong card type
                picked = {"card_id": fixed["card_id"], "card_type": fixed["card_type"]}
                target_rarity = max(1, min(3, fixed["rarity"]))
            card_id = int(picked["card_id"])
            card_type = int(picked.get("card_type", 1))
            new_flag = 0
            conv = {"piece_id": 0, "convert_piece_num": 0, "common_item_category": 0, "common_item_id": 0, "convert_common_item_num": 0}
            extra = 0

            if card_type == 1:
                rarity = master.card_default_rarity(card_id) or target_rarity  # stars of the card itself, not the roll
                exists = conn.execute(
                    "SELECT 1 FROM user_cards WHERE viewer_id = ? AND card_id = ?",
                    (viewer_id, card_id),
                ).fetchone()
                if exists is None:
                    new_flag = 1
                    conn.execute(
                        """
                        INSERT INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at)
                        VALUES (?, ?, ?, 1, ?)
                        """,
                        (viewer_id, card_id, master.valid_card_rarity(card_id, rarity), now),
                    )
                    added_cards.append({"card_id": card_id, "rarity": rarity, "talent_level": 1, "skill_data_array": [], "create_time": now})
                else:  # duplicate trainee -> goddess statues (master gacha_piece)
                    conv = pieces_svc.trainee_duplicate(conn, master, viewer_id, card_id, rarity)
                    if conv["common_item_id"]:
                        got_items[conv["common_item_id"]] = got_items.get(conv["common_item_id"], 0) + conv["convert_common_item_num"]
                    if conv["convert_piece_num"]:
                        got_pieces[card_id] = got_pieces.get(card_id, 0) + conv["convert_piece_num"]
                extra = master.gacha_additional_pieces(gacha_id, 1, card_id, rarity)  # banner bonus pieces, new or not
                if extra:
                    pieces_svc.add(conn, viewer_id, card_id, extra)
                    got_pieces[card_id] = got_pieces.get(card_id, 0) + extra
                    conv["piece_id"] = card_id
            else:
                exists = conn.execute(
                    "SELECT stock FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?",
                    (viewer_id, card_id),
                ).fetchone()
                if exists is None:
                    new_flag = 1
                    conn.execute(
                        """
                        INSERT INTO user_support_cards
                        (viewer_id, support_card_id, exp, limit_break_count, favorite_flag, stock, possess_time)
                        VALUES (?, ?, 0, 0, 0, 1, ?)
                        """,
                        (viewer_id, card_id, now),
                    )
                else:  # a duplicate support card is a spare copy (stock) for limit breaking, nothing converts
                    conn.execute(
                        "UPDATE user_support_cards SET stock = stock + 1 WHERE viewer_id = ? AND support_card_id = ?",
                        (viewer_id, card_id),
                    )

            results.append(
                {
                    "card_type": card_type,
                    "card_id": card_id,
                    **conv,
                    "additional_piece_num": extra,
                    "new_flag": new_flag,
                    "win_prize": target_rarity,
                }
            )

        conn.execute(
            """
            INSERT INTO gacha_history (viewer_id, gacha_id, draw_num, seed, results_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (viewer_id, gacha_id, draw_num, rng_seed, json.dumps(results), now),
        )

        owned = {i: conn.execute("SELECT number FROM user_items WHERE viewer_id = ? AND item_id = ?", (viewer_id, i)).fetchone()[0] for i in got_items}
        return {
            "gacha_result_list": results,
            "bonus_item_array": [],
            "coin_info": {"coin": acc["coin"], "fcoin": new_fcoin},
            # the client adds these to its own inventory: without them statues/pieces only show after a relog
            "reward_summary_info": {"add_item_list": [{"item_id": i, "number": n} for i, n in got_items.items()],
                                    "add_piece_list": [{"piece_id": p, "piece_num": n} for p, n in got_pieces.items()],
                                    "add_card_list": added_cards},
            "item_list": [{"item_type": 0, "item_id": i, "item_num": n} for i, n in owned.items()],
            "limit_item_info": None,
            "continuous_daily_gacha_state": 0,
            "continuous_daily_gacha_count": 0,
            "seed": rng_seed,
        }
