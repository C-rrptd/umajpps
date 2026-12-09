"""Deterministic, seeded race simulation service."""

from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services.variables import get_variable


def simulate_race(
    db_path: Path,
    viewer_id: int,
    single_mode_chara_id: int,
    race_program_id: int = 1001,
    num_runners: int = 12,
    seed: int | None = None,
) -> dict[str, Any]:
    reward_mult = float(get_variable(db_path, "race.reward_multiplier"))
    now = utc_now_iso()

    with db_session(db_path) as conn:
        run = conn.execute(
            "SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ? AND viewer_id = ?",
            (single_mode_chara_id, viewer_id),
        ).fetchone()
        if run is None:
            raise KeyError(f"Training run not found: {single_mode_chara_id}")

        rng_seed = seed if seed is not None else int(run["seed"]) + int(run["turn"]) * 101 + race_program_id
        rng = random.Random(rng_seed)

        player_power = (
            run["speed"] * 0.35
            + run["stamina"] * 0.25
            + run["power"] * 0.20
            + run["guts"] * 0.10
            + run["wiz"] * 0.10
        ) * (0.9 + 0.05 * run["motivation"])

        runners = [{"runner_id": 0, "is_player": True, "score": player_power * rng.uniform(0.92, 1.08)}]
        base_npc = max(120.0, player_power * 0.85)
        for idx in range(1, num_runners):
            runners.append(
                {
                    "runner_id": idx,
                    "is_player": False,
                    "score": base_npc * rng.uniform(0.75, 1.15),
                }
            )

        runners.sort(key=lambda r: r["score"], reverse=True)
        placement = next(i + 1 for i, r in enumerate(runners) if r["is_player"])

        base_fans = max(500, (num_runners - placement + 1) * 400)
        fan_gain = int(round(base_fans * reward_mult))
        sp_gain = int(round(max(15, (num_runners - placement + 1) * 5) * reward_mult))

        conn.execute(
            """
            UPDATE single_mode_runs
            SET fans = fans + ?, skill_point = skill_point + ?, updated_at = ?
            WHERE single_mode_chara_id = ?
            """,
            (fan_gain, sp_gain, now, single_mode_chara_id),
        )
        result_payload = {
            "race_program_id": race_program_id,
            "placement": placement,
            "num_runners": num_runners,
            "fan_gain": fan_gain,
            "skill_point_gain": sp_gain,
            "seed": rng_seed,
            "finish_order": [r["runner_id"] for r in runners],
        }
        conn.execute(
            """
            INSERT INTO race_history
            (viewer_id, single_mode_chara_id, race_program_id, seed, placement, result_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (viewer_id, single_mode_chara_id, race_program_id, rng_seed, placement, json.dumps(result_payload), now),
        )
        return result_payload
