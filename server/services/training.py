"""Configurable SingleMode (career) simulation, in the shape the JP client reads.

Command ids are the client's own: 101 speed, 105 stamina, 102 power, 103 guts, 106 wisdom, 301 outing, 701 rest, 801 race
(taken from a real JP home_info). Earlier builds used 102 = stamina ... 105 = wisdom, so the buttons trained the wrong stat and
106 raised "Unsupported command_id".
Not simulated: race programs, events, skills/hints, support-card training partners (their commands show none).
"""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services.variables import get_variable

MAX_TURN = 78  # URA: 72 + the three finals
STATS = ("speed", "stamina", "power", "guts", "wiz")
TARGET = {"speed": 1, "stamina": 2, "power": 3, "guts": 4, "wiz": 5}  # params_inc_dec_info_array target_type; 30 = skill pt, 10 = vital
# command_id -> (primary, base_gain, secondary, sec_gain, vital_delta, skill_pt_gain)
TRAINING_COMMANDS: dict[int, tuple[str, int, str | None, int, int, int]] = {
    101: ("speed", 12, "power", 6, -20, 4),
    105: ("stamina", 12, "guts", 6, -21, 4),
    102: ("power", 12, "stamina", 6, -22, 4),
    103: ("guts", 11, "speed", 5, -22, 4),
    106: ("wiz", 10, "speed", 3, 5, 6),
}
REST, OUTING, RACE = 701, 301, 801
_FRIEND_SLOT = 6


def _state(row: Any) -> dict[str, Any]:
    try:
        return json.loads(row["state_json"] or "{}")
    except ValueError:
        return {}


def _fail_rate(vital: int, base_fail: float) -> int:
    return int(round(min(1.0, base_fail * max(0.0, (50 - vital) / 50.0)) * 100)) if vital < 50 else 0


def _command_info(row: Any, db_path: Path) -> dict[str, Any]:
    mult = float(get_variable(db_path, "training.stat_gain_multiplier"))
    vmult = float(get_variable(db_path, "training.vital_cost_multiplier"))
    fail = _fail_rate(row["vital"], float(get_variable(db_path, "training.base_failure_rate")))
    cmds = []
    for cid in (101, 105, 102, 103, 106):
        primary, gain, secondary, sec_gain, vdelta, sp = TRAINING_COMMANDS[cid]
        inc = [{"target_type": TARGET[primary], "value": max(1, round(gain * mult))}]
        if secondary:
            inc.append({"target_type": TARGET[secondary], "value": max(1, round(sec_gain * mult))})
        inc += [{"target_type": 30, "value": sp}, {"target_type": 10, "value": round(vdelta * vmult) if vdelta < 0 else vdelta}]
        cmds.append({"command_type": 1, "command_id": cid, "is_enable": 1, "training_partner_array": [], "tips_event_partner_array": [],
                     "params_inc_dec_info_array": inc, "failure_rate": fail, "level": 1, "sub_command_partner_array": []})
    for ctype, cid, enabled in ((3, OUTING, 1), (4, 401, 0), (7, REST, 1), (8, RACE, 0)):
        cmds.append({"command_type": ctype, "command_id": cid, "is_enable": enabled, "training_partner_array": [], "tips_event_partner_array": [],
                     "params_inc_dec_info_array": [], "failure_rate": 0, "level": 1, "sub_command_partner_array": []})
    return {"command_info_array": cmds, "race_entry_restriction": 1, "disable_command_id_array": [], "disable_command_info_array": [],
            "available_continue_num": 0, "available_free_continue_num": 0, "free_continue_num": 0, "free_continue_time": 0,
            "continue_unlock_flag": False, "shortened_race_state": 0, "special_home_id": 0, "disable_race_turn_array": []}


def _route(master: Any, card_id: int, scenario_id: int) -> tuple[int, list[int]]:
    """Career goals from master.mdb: (single_mode_route.id, single_mode_route_race ids). The real JP start reply fills route_race_id_array.
    scenario_group_id 100 = the character's own goals, 701 = the URA finals. Finals of other scenarios are not identified yet."""
    if master is None:
        return 0, []
    route = master.row("SELECT id, race_set_id FROM single_mode_route WHERE chara_id = ? AND scenario_id IN (?, 0) "
                       "ORDER BY scenario_id DESC, priority LIMIT 1", (card_id // 100, scenario_id))
    if not route:
        return 0, []
    races = master.rows("SELECT id FROM single_mode_route_race WHERE race_set_id = ? AND scenario_group_id IN (100, ?) ORDER BY turn, id",
                        (route["race_set_id"], 701 if scenario_id == 1 else 100))
    return route["id"], [r["id"] for r in races]


def _chara_info(row: Any, db_path: Path, master: Any = None) -> dict[str, Any]:
    st = _state(row)
    info = master.trained_card_info(row["card_id"], 0) if master is not None else {}
    supports = []
    for n, sid in enumerate(st.get("support_card_ids", []), start=1):
        supports.append({"position": n, "support_card_id": sid, "limit_break_count": st.get("limit_breaks", {}).get(str(sid), 0), "exp": st.get("exps", {}).get(str(sid), 0),
                         "owner_viewer_id": 0, "rental_type": 0, "is_rental": False})
    friend = st.get("friend") or {}
    if friend.get("support_card_id") and len(supports) < 6:
        supports.append({"position": len(supports) + 1, "support_card_id": friend["support_card_id"], "limit_break_count": friend.get("limit_break_count", 4),
                         "exp": 0, "owner_viewer_id": int(friend.get("friend_viewer_id") or 0), "rental_type": 1, "is_rental": True})
    route_id, route_races = _route(master, row["card_id"], row["scenario_id"])
    out: dict[str, Any] = {
        "single_mode_chara_id": row["single_mode_chara_id"], "card_id": row["card_id"], "chara_grade": 1,
        **{s: row[s] for s in STATS}, "vital": row["vital"],
        **{f"max_{s}": 1200 for s in STATS}, **{f"default_max_{s}": 1200 for s in STATS},
        "max_vital": row["max_vital"], "motivation": row["motivation"], "fans": row["fans"], "rarity": st.get("rarity", info.get("rarity", 3)),
        "race_program_id": 0, "reserve_race_program_id": 0, "race_running_style": info.get("running_style", 0), "is_short_race": 0,
        **{k: info.get(k, 7) for k in ("proper_ground_turf", "proper_ground_dirt", "proper_distance_short", "proper_distance_mile",
                                       "proper_distance_middle", "proper_distance_long", "proper_running_style_nige", "proper_running_style_senko",
                                       "proper_running_style_sashi", "proper_running_style_oikomi")},
        "talent_level": st.get("talent_level", 1), "skill_array": st.get("skills", []), "disable_skill_id_array": [], "skill_tips_array": [],
        "support_card_array": supports, "succession_trained_chara_id_1": st.get("parent1", 0), "succession_trained_chara_id_2": st.get("parent2", 0),
        "turn": row["turn"], "skill_point": row["skill_point"], "short_cut_state": 1, "state": 0, "playing_state": 1,
        "scenario_id": row["scenario_id"], "route_id": route_id, "start_time": st.get("start_time", row["updated_at"]),
        "evaluation_info_array": [{"target_id": s["position"], "training_partner_id": s["position"], "evaluation": 0, "is_outing": 0,
                                   "story_step": 0, "is_appear": 1, "group_outing_info_array": []} for s in supports],
        "training_level_info_array": [{"command_id": c, "level": 1} for c in (101, 102, 103, 105, 106)],
        "nickname_id_array": [], "chara_effect_id_array": [], "route_race_id_array": route_races, "guest_outing_info_array": [], "skill_upgrade_info_array": [],
        "is_non_short_cut_unchecked_event": 0,
    }
    return out


def _common(row: Any, db_path: Path, master: Any = None) -> dict[str, Any]:
    return {"chara_info": _chara_info(row, db_path, master), "race_condition_array": [], "race_random_program_array": [],
            "home_info": _command_info(row, db_path), "unchecked_event_array": [],
            "tp_info": {"current_tp": 100, "max_tp": 100, "max_recovery_time": 0}, "user_item_array": [], "add_trained_chara_array": [],
            "mission_list": [], "story_event_mission_list": [], "story_event_chara_bonus_list": []}


def start_run(
    db_path: Path,
    viewer_id: int,
    card_id: int = 100101,
    scenario_id: int = 1,
    seed: int = 42,
    start: dict[str, Any] | None = None,
    master: Any = None,
) -> dict[str, Any]:
    """`start` is the client's start_chara: support_card_ids (6), friend_support_card_info, succession_trained_chara_id_1/2."""
    start = start or {}
    now = utc_now_iso()
    friend = start.get("friend_support_card_info") if isinstance(start.get("friend_support_card_info"), dict) else {}
    supports = [int(s) for s in (start.get("support_card_ids") or []) if s][:6]
    with db_session(db_path) as conn:
        rows = conn.execute("SELECT support_card_id, limit_break_count, exp FROM user_support_cards WHERE viewer_id = ?", (viewer_id,)).fetchall()
        owned = {r["support_card_id"]: r["limit_break_count"] for r in rows}
        exps = {str(r["support_card_id"]): r["exp"] for r in rows}
        card = conn.execute("SELECT rarity, talent_level FROM user_cards WHERE viewer_id = ? AND card_id = ?", (viewer_id, card_id)).fetchone()
        state = {"support_card_ids": supports, "exps": {str(s): exps.get(str(s), 0) for s in supports}, "limit_breaks": {str(s): owned.get(s, 0) for s in supports},
                 "friend": {"friend_viewer_id": int(friend.get("friend_viewer_id") or 0), "support_card_id": int(friend.get("support_card_id") or 0), "limit_break_count": 4},
                 "parent1": int(start.get("succession_trained_chara_id_1") or 0), "parent2": int(start.get("succession_trained_chara_id_2") or 0),
                 "talent_level": int(start.get("talent_level") or (card["talent_level"] if card else 1)), "start_time": now}
        if card:  # the owned card's upgraded stars, not the master default
            state["rarity"] = card["rarity"]
        cur = conn.execute(
            """
            INSERT INTO single_mode_runs
            (viewer_id, card_id, scenario_id, turn, max_turn, speed, stamina, power, guts, wiz,
             vital, max_vital, motivation, fans, skill_point, status, seed, state_json, updated_at)
            VALUES (?, ?, ?, 1, ?, 100, 100, 100, 100, 100, 100, 100, 3, 1, 120, 'active', ?, ?, ?)
            """,
            (viewer_id, card_id, scenario_id, MAX_TURN, seed, json.dumps(state), now),
        )
        row = conn.execute("SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ?", (cur.lastrowid,)).fetchone()
        return {"single_mode_start_common": _common(row, db_path, master)}


def load_run(db_path: Path, viewer_id: int, master: Any = None) -> dict[str, Any] | None:
    """The newest unfinished run in single_mode/load shape, or None."""
    with db_session(db_path) as conn:
        row = conn.execute("SELECT * FROM single_mode_runs WHERE viewer_id = ? AND status = 'active' ORDER BY single_mode_chara_id DESC LIMIT 1", (viewer_id,)).fetchone()
    return _common(row, db_path, master) if row else None


def exec_command(
    db_path: Path,
    viewer_id: int,
    single_mode_chara_id: int,
    command_id: int,
    master: Any = None,
) -> dict[str, Any]:
    if command_id not in TRAINING_COMMANDS and command_id not in (REST, OUTING):
        # races/events are not simulated: answer with the unchanged turn instead of an HTTP 500 ("Communication error")
        with db_session(db_path) as conn:
            row = conn.execute("SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ? AND viewer_id = ?", (single_mode_chara_id, viewer_id)).fetchone()
        if row is None:
            raise KeyError(f"Training run not found: {single_mode_chara_id}")
        return {"chara_info": _chara_info(row, db_path, master), "race_condition_array": [], "home_info": _command_info(row, db_path),
                "command_result": {"command_id": command_id, "sub_id": 0, "result_state": 0}, "unchecked_event_array": []}

    stat_mult = float(get_variable(db_path, "training.stat_gain_multiplier"))
    vital_mult = float(get_variable(db_path, "training.vital_cost_multiplier"))
    base_fail = float(get_variable(db_path, "training.base_failure_rate"))
    now = utc_now_iso()

    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ? AND viewer_id = ?",
            (single_mode_chara_id, viewer_id),
        ).fetchone()
        if row is None:
            raise KeyError(f"Training run not found: {single_mode_chara_id}")
        if row["status"] != "active":
            raise ValueError("Training run is already finished")

        rng = random.Random(int(row["seed"]) + int(row["turn"]) * 31 + command_id)
        stats = {s: row[s] for s in STATS}
        vital, max_vital, motivation, skill_point = row["vital"], row["max_vital"], row["motivation"], row["skill_point"]
        result_state = 2  # 2 = success, 1 = failure (single_mode_training_effect.result_state)

        if command_id in TRAINING_COMMANDS:
            primary, base_gain, secondary, sec_gain, vital_delta, sp_gain = TRAINING_COMMANDS[command_id]
            fail_prob = _fail_rate(vital, base_fail) / 100.0
            if rng.random() < fail_prob:
                result_state = 1
                stats[primary] = max(1, stats[primary] - 5)
                motivation = max(1, motivation - 1)
                vital = max(0, vital - 10)
            else:
                stats[primary] = min(1200, stats[primary] + max(1, int(round(base_gain * stat_mult))))
                if secondary:
                    stats[secondary] = min(1200, stats[secondary] + max(1, int(round(sec_gain * stat_mult))))
                vital = max(0, vital + int(round(vital_delta * vital_mult))) if vital_delta < 0 else min(max_vital, vital + vital_delta)
                skill_point += sp_gain
        elif command_id == REST:
            vital = min(max_vital, vital + 50)
        else:  # outing
            vital = min(max_vital, vital + 20)
            motivation = min(5, motivation + 1)

        new_turn = min(row["max_turn"], row["turn"] + 1)
        conn.execute(
            """
            UPDATE single_mode_runs
            SET turn = ?, speed = ?, stamina = ?, power = ?, guts = ?, wiz = ?,
                vital = ?, motivation = ?, skill_point = ?, updated_at = ?
            WHERE single_mode_chara_id = ?
            """,
            (new_turn, stats["speed"], stats["stamina"], stats["power"], stats["guts"], stats["wiz"], vital, motivation, skill_point, now, single_mode_chara_id),
        )
        updated = conn.execute("SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ?", (single_mode_chara_id,)).fetchone()
        return {
            "chara_info": _chara_info(updated, db_path, master),
            "race_condition_array": [],
            "home_info": _command_info(updated, db_path),
            "command_result": {"command_id": command_id, "sub_id": 1, "result_state": result_state},
            "gain_parameter_info": {"gain_partner_support_effect_array": [], "effected_command_id_array": [command_id]},
            "not_up_parameter_info": {}, "not_down_parameter_info": {}, "gain_partner_support_effect_array": [],
            "unchecked_event_array": [],
        }


def finish_run(
    db_path: Path,
    viewer_id: int,
    single_mode_chara_id: int,
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ? AND viewer_id = ?",
            (single_mode_chara_id, viewer_id),
        ).fetchone()
        if row is None:
            raise KeyError(f"Training run not found: {single_mode_chara_id}")

        rank_score = int(row["speed"] + row["stamina"] + row["power"] + row["guts"] + row["wiz"] + row["skill_point"] * 2)
        conn.execute("UPDATE single_mode_runs SET status = 'finished', updated_at = ? WHERE single_mode_chara_id = ?", (now, single_mode_chara_id))
        cur = conn.execute(
            """
            INSERT INTO trained_charas
            (viewer_id, card_id, speed, stamina, power, guts, wiz, rank_score, fans, skill_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (viewer_id, row["card_id"], row["speed"], row["stamina"], row["power"], row["guts"], row["wiz"], rank_score, row["fans"], json.dumps([]), now),
        )
        trained_id = cur.lastrowid
        conn.execute("UPDATE accounts SET fan = fan + ?, updated_at = ? WHERE viewer_id = ?", (row["fans"], now, viewer_id))
        return {"trained_chara_id": trained_id, "rank_score": rank_score, "fans": row["fans"]}
