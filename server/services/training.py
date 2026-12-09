"""Configurable SingleMode (Career/Training) simulation service."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services.variables import get_variable

# command_id -> (primary_stat, base_gain, secondary_stat, sec_gain, base_vital_delta, skill_pt_gain)
TRAINING_COMMANDS: dict[int, tuple[str, int, str | None, int, int, int]] = {
    101: ("speed", 12, "power", 6, -20, 4),
    102: ("stamina", 12, "guts", 6, -21, 4),
    103: ("power", 12, "stamina", 6, -22, 4),
    104: ("guts", 11, "speed", 5, -22, 4),
    105: ("wiz", 10, "speed", 3, 5, 6),
    201: ("rest", 0, None, 0, 50, 0),
    301: ("outing", 0, None, 0, 20, 0),
}


def _row_to_chara_info(row) -> dict[str, Any]:
    return {
        "single_mode_chara_id": row["single_mode_chara_id"],
        "card_id": row["card_id"],
        "chara_grade": 1,
        "speed": row["speed"],
        "stamina": row["stamina"],
        "power": row["power"],
        "wiz": row["wiz"],
        "guts": row["guts"],
        "vital": row["vital"],
        "max_speed": 1200,
        "max_stamina": 1200,
        "max_power": 1200,
        "max_wiz": 1200,
        "max_guts": 1200,
        "max_vital": row["max_vital"],
        "motivation": row["motivation"],
        "fans": row["fans"],
        "rarity": 3,
        "skill_point": row["skill_point"],
        "turn": row["turn"],
        "status": row["status"],
    }


def start_run(
    db_path: Path,
    viewer_id: int,
    card_id: int = 100101,
    scenario_id: int = 1,
    seed: int = 42,
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO single_mode_runs
            (viewer_id, card_id, scenario_id, turn, max_turn, speed, stamina, power, guts, wiz,
             vital, max_vital, motivation, fans, skill_point, status, seed, state_json, updated_at)
            VALUES (?, ?, ?, 1, 72, 100, 100, 100, 100, 100, 100, 100, 3, 1, 120, 'active', ?, '{}', ?)
            """,
            (viewer_id, card_id, scenario_id, seed, now),
        )
        run_id = cur.lastrowid
        row = conn.execute(
            "SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ?",
            (run_id,),
        ).fetchone()
        return {
            "single_mode_start_common": {
                "chara_info": _row_to_chara_info(row),
                "turn": row["turn"],
            }
        }


def exec_command(
    db_path: Path,
    viewer_id: int,
    single_mode_chara_id: int,
    command_id: int,
) -> dict[str, Any]:
    if command_id not in TRAINING_COMMANDS:
        raise ValueError(f"Unsupported command_id: {command_id}")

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
        primary, base_gain, secondary, sec_gain, vital_delta, sp_gain = TRAINING_COMMANDS[command_id]

        stats = {
            "speed": row["speed"],
            "stamina": row["stamina"],
            "power": row["power"],
            "guts": row["guts"],
            "wiz": row["wiz"],
        }
        vital = row["vital"]
        max_vital = row["max_vital"]
        motivation = row["motivation"]
        skill_point = row["skill_point"]
        result_state = 0  # 0 = success, 1 = fail

        if primary in stats:
            # Failure check when vital < 50
            fail_prob = base_fail * max(0.0, (50 - vital) / 50.0) if vital < 50 else 0.0
            if rng.random() < fail_prob:
                result_state = 1
                stats[primary] = max(1, stats[primary] - 5)
                motivation = max(1, motivation - 1)
                vital = max(0, vital - 10)
            else:
                stats[primary] = min(1200, stats[primary] + max(1, int(round(base_gain * stat_mult))))
                if secondary:
                    stats[secondary] = min(
                        1200, stats[secondary] + max(1, int(round(sec_gain * stat_mult)))
                    )
                if vital_delta < 0:
                    vital = max(0, vital + int(round(vital_delta * vital_mult)))
                else:
                    vital = min(max_vital, vital + vital_delta)
                skill_point += sp_gain
        elif primary == "rest":
            vital = min(max_vital, vital + vital_delta)
        elif primary == "outing":
            vital = min(max_vital, vital + vital_delta)
            motivation = min(5, motivation + 1)

        new_turn = min(row["max_turn"], row["turn"] + 1)
        conn.execute(
            """
            UPDATE single_mode_runs
            SET turn = ?, speed = ?, stamina = ?, power = ?, guts = ?, wiz = ?,
                vital = ?, motivation = ?, skill_point = ?, updated_at = ?
            WHERE single_mode_chara_id = ?
            """,
            (
                new_turn,
                stats["speed"],
                stats["stamina"],
                stats["power"],
                stats["guts"],
                stats["wiz"],
                vital,
                motivation,
                skill_point,
                now,
                single_mode_chara_id,
            ),
        )
        updated = conn.execute(
            "SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ?",
            (single_mode_chara_id,),
        ).fetchone()
        return {
            "chara_info": _row_to_chara_info(updated),
            "command_result": {
                "command_id": command_id,
                "sub_id": 0,
                "result_state": result_state,
            },
            "gain_parameter_info": {
                "gain_partner_support_effect_array": [],
                "effected_command_id_array": [command_id],
            },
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

        rank_score = int(
            row["speed"] + row["stamina"] + row["power"] + row["guts"] + row["wiz"] + row["skill_point"] * 2
        )
        conn.execute(
            "UPDATE single_mode_runs SET status = 'finished', updated_at = ? WHERE single_mode_chara_id = ?",
            (now, single_mode_chara_id),
        )
        cur = conn.execute(
            """
            INSERT INTO trained_charas
            (viewer_id, card_id, speed, stamina, power, guts, wiz, rank_score, fans, skill_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                viewer_id,
                row["card_id"],
                row["speed"],
                row["stamina"],
                row["power"],
                row["guts"],
                row["wiz"],
                rank_score,
                row["fans"],
                json.dumps([]),
                now,
            ),
        )
        trained_id = cur.lastrowid
        conn.execute(
            "UPDATE accounts SET fan = fan + ?, updated_at = ? WHERE viewer_id = ?",
            (row["fans"], now, viewer_id),
        )
        return {
            "trained_chara_id": trained_id,
            "rank_score": rank_score,
            "fans": row["fans"],
        }
