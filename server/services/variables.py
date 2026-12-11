"""Configurable game variables with validation and audit history."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso

DEFAULT_VARIABLES: list[dict[str, Any]] = [
    {
        "key": "client.gacha_movie_load_timeout",
        "value_type": "int",
        "default_value": "30000",
        "min_value": "1",
        "max_value": "3600000",
        "description": "common_define.gacha_movie_load_timeout. 0 (field missing) makes the gacha screen give up on a banner's movie at once -> \"no movie\" when switching banners. Unit unknown to the client dump, so this is large for either seconds or ms.",
    },
    {
        "key": "gacha.ssr_rate",
        "value_type": "float",
        "default_value": "0.03",
        "min_value": "0.0",
        "max_value": "1.0",
        "description": "3-star / SSR pull probability (0.0 - 1.0).",
    },
    {
        "key": "gacha.sr_rate",
        "value_type": "float",
        "default_value": "0.18",
        "min_value": "0.0",
        "max_value": "1.0",
        "description": "2-star / SR pull probability (0.0 - 1.0).",
    },
    {
        "key": "gacha.single_cost",
        "value_type": "int",
        "default_value": "150",
        "min_value": "0",
        "max_value": "10000",
        "description": "Carat cost per single gacha pull.",
    },
    {
        "key": "training.stat_gain_multiplier",
        "value_type": "float",
        "default_value": "1.0",
        "min_value": "0.1",
        "max_value": "20.0",
        "description": "Multiplier applied to training stat gains.",
    },
    {
        "key": "training.vital_cost_multiplier",
        "value_type": "float",
        "default_value": "1.0",
        "min_value": "0.0",
        "max_value": "5.0",
        "description": "Multiplier applied to training energy/vital cost.",
    },
    {
        "key": "training.base_failure_rate",
        "value_type": "float",
        "default_value": "0.10",
        "min_value": "0.0",
        "max_value": "1.0",
        "description": "Base failure probability when vital is below 50%.",
    },
    {
        "key": "race.reward_multiplier",
        "value_type": "float",
        "default_value": "1.0",
        "min_value": "0.1",
        "max_value": "50.0",
        "description": "Multiplier applied to fan and skill-point race rewards.",
    },
    {
        "key": "account.starter_fcoin",
        "value_type": "int",
        "default_value": "15000",
        "min_value": "0",
        "max_value": "10000000",
        "description": "Initial free carats granted to new accounts.",
    },
    {
        "key": "account.active_viewer_id",
        "value_type": "int",
        "default_value": "0",
        "min_value": "0",
        "max_value": "2147483647",
        "description": "Selected account viewer_id to play as (0 = use client viewer_id).",
    },
    {
        "key": "gacha.active_banner_id",
        "value_type": "int",
        "default_value": "0",
        "min_value": "0",
        "max_value": "9999999",
        "description": "Active gacha banner ID from master.mdb (0 = default).",
    },
    {
        "key": "event.active_story_event_id",
        "value_type": "int",
        "default_value": "0",
        "min_value": "0",
        "max_value": "9999999",
        "description": "Active story event ID from master.mdb (0 = none).",
    },
]


def seed_default_variables(db_path: Path) -> None:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        for var in DEFAULT_VARIABLES:
            conn.execute(
                """
                INSERT OR IGNORE INTO game_variables
                (key, value_type, default_value, current_value, min_value, max_value, description, version, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?)
                """,
                (
                    var["key"],
                    var["value_type"],
                    var["default_value"],
                    var["default_value"],
                    var["min_value"],
                    var["max_value"],
                    var["description"],
                    now,
                ),
            )


def _cast_value(raw: str, value_type: str) -> Any:
    if value_type == "int":
        return int(raw)
    if value_type == "float":
        return float(raw)
    if value_type == "bool":
        return raw.lower() in ("1", "true", "yes", "on")
    if value_type == "json":
        return json.loads(raw)
    return raw


def _validate_value(raw: str, row: sqlite3.Row) -> Any:
    vtype = row["value_type"]
    val = _cast_value(raw, vtype)
    if vtype in ("int", "float"):
        if row["min_value"] is not None and val < _cast_value(row["min_value"], vtype):
            raise ValueError(f"{row['key']} must be >= {row['min_value']}")
        if row["max_value"] is not None and val > _cast_value(row["max_value"], vtype):
            raise ValueError(f"{row['key']} must be <= {row['max_value']}")
    return val


def get_variable(db_path: Path, key: str) -> Any:
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT value_type, current_value FROM game_variables WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Unknown game variable: {key}")
        return _cast_value(row["current_value"], row["value_type"])


def list_variables(db_path: Path) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute("SELECT * FROM game_variables ORDER BY key").fetchall()
        return [dict(r) for r in rows]


def update_variable(
    db_path: Path,
    key: str,
    new_value: str,
    actor: str = "admin",
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM game_variables WHERE key = ?",
            (key,),
        ).fetchone()
        if row is None:
            raise KeyError(f"Unknown game variable: {key}")
        _validate_value(str(new_value), row)
        old_val = row["current_value"]
        new_ver = int(row["version"]) + 1
        conn.execute(
            "UPDATE game_variables SET current_value = ?, version = ?, updated_at = ? WHERE key = ?",
            (str(new_value), new_ver, now, key),
        )
        conn.execute(
            """
            INSERT INTO config_audit_log (actor, action, target_key, old_value, new_value, created_at)
            VALUES (?, 'update_variable', ?, ?, ?, ?)
            """,
            (actor, key, old_val, str(new_value), now),
        )
        updated = conn.execute(
            "SELECT * FROM game_variables WHERE key = ?",
            (key,),
        ).fetchone()
        return dict(updated)


def get_audit_log(db_path: Path, limit: int = 50) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM config_audit_log ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [dict(r) for r in rows]
