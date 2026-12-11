"""Authentication and session management."""

from __future__ import annotations

import secrets
import uuid
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services import veterans
from server.services.variables import get_variable


def _grant_starter_roster(conn, viewer_id: int, now: str) -> None:
    starter_cards = [(100101, 3, 1), (100201, 2, 1), (100301, 2, 1)]
    for card_id, rarity, talent in starter_cards:
        conn.execute(
            """
            INSERT OR IGNORE INTO user_cards (viewer_id, card_id, rarity, talent_level, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (viewer_id, card_id, rarity, talent, now),
        )
    starter_supports = [(30001, 0), (20001, 0), (10001, 0)]
    for sc_id, lb in starter_supports:
        conn.execute(
            """
            INSERT OR IGNORE INTO user_support_cards
            (viewer_id, support_card_id, exp, limit_break_count, favorite_flag, stock, possess_time)
            VALUES (?, ?, 0, ?, 0, 1, ?)
            """,
            (viewer_id, sc_id, lb, now),
        )


def pre_signup() -> dict[str, Any]:
    return {"attestation_status": 0}


def signup(
    db_path: Path,
    udid: str | None = None,
    name: str = "Trainer",
    viewer_id: int | None = None,
) -> dict[str, Any]:
    now = utc_now_iso()
    udid = udid or str(uuid.uuid4())
    auth_key = secrets.token_hex(24)
    sid = secrets.token_hex(16)
    starter_fcoin = int(get_variable(db_path, "account.starter_fcoin"))

    with db_session(db_path) as conn:
        existing = None
        if viewer_id and viewer_id > 0:
            existing = conn.execute(
                "SELECT viewer_id, auth_key, sid FROM accounts WHERE viewer_id = ?",
                (viewer_id,),
            ).fetchone()
        else:
            existing = conn.execute(
                "SELECT viewer_id, auth_key, sid FROM accounts WHERE udid = ?",
                (udid,),
            ).fetchone()
        if existing is not None:
            return {
                "viewer_id": existing["viewer_id"],
                "auth_key": existing["auth_key"],
                "sid": existing["sid"],
            }

        if viewer_id and viewer_id > 0:
            conn.execute(
                "DELETE FROM accounts WHERE udid = ? AND viewer_id != ?",
                (udid, viewer_id),
            )
            conn.execute(
                """
                INSERT INTO accounts (viewer_id, udid, auth_key, sid, name, fcoin, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (viewer_id, udid, auth_key, sid, name, starter_fcoin, now, now),
            )
            assigned_id = viewer_id
        else:
            cur = conn.execute(
                """
                INSERT INTO accounts (udid, auth_key, sid, name, fcoin, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (udid, auth_key, sid, name, starter_fcoin, now, now),
            )
            assigned_id = cur.lastrowid
        _grant_starter_roster(conn, assigned_id, now)
        veterans.seed(conn, assigned_id, None)  # career mode needs two parents; without them the account is softlocked
        return {
            "viewer_id": assigned_id,
            "auth_key": auth_key,
            "sid": sid,
        }


def login(db_path: Path, viewer_id: int | None = None, udid: str | None = None) -> dict[str, Any]:
    now = utc_now_iso()
    new_sid = secrets.token_hex(16)
    with db_session(db_path) as conn:
        row = None
        if viewer_id and viewer_id > 0:
            row = conn.execute(
                "SELECT * FROM accounts WHERE viewer_id = ?",
                (viewer_id,),
            ).fetchone()
        if row is None and udid and not (viewer_id and viewer_id > 0):
            row = conn.execute(
                "SELECT * FROM accounts WHERE udid = ?",
                (udid,),
            ).fetchone()
        if row is None:
            return signup(db_path, udid=udid, viewer_id=viewer_id)

        conn.execute(
            "UPDATE accounts SET sid = ?, updated_at = ? WHERE viewer_id = ?",
            (new_sid, now, row["viewer_id"]),
        )
        return {
            "viewer_id": row["viewer_id"],
            "auth_key": row["auth_key"],
            "sid": new_sid,
        }
