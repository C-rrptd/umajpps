"""Endpoint wiring: runtime overrides + unhandled-endpoint tracking (so menus can be wired without code edits)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso

# Best-effort empty payloads for menu endpoints that otherwise return {} and make the client stall/crash on null arrays.
KNOWN: dict[str, dict[str, Any]] = {
    "home/get_home_info": {},
    "item/index": {"item_list": []},
    "shop/index": {"shop_item_array": [], "user_shop_item_array": []},
    "circle/index": {"circle_info": {}, "circle_user": {}},
    "team_stadium/index": {},
    "daily_race/index": {"daily_race_info_array": []},
    "legend_race/index": {"legend_race_info_array": []},
    "story_event/index": {},
    "live_theater/index": {"live_theater_save_info_array": []},
    "friend/index": {"friend_info_array": [], "follow_num": 0, "follower_num": 0},
    "chara/get_chara_list": {"chara_list": []},
    "tutorial/index": {},
}


def get_db_override(db_path: Path, endpoint: str) -> dict[str, Any] | None:
    """Only a reply pasted into the Endpoints tab (no built-in guesses)."""
    with db_session(db_path) as conn:
        r = conn.execute("SELECT response_json FROM endpoint_overrides WHERE endpoint = ? AND enabled = 1", (endpoint,)).fetchone()
    if r:
        try:
            return json.loads(r["response_json"])
        except ValueError:
            return None
    return None


def get_override(db_path: Path, endpoint: str) -> dict[str, Any] | None:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT response_json FROM endpoint_overrides WHERE endpoint = ? AND enabled = 1", (endpoint,)).fetchone()
    if r:
        try:
            return json.loads(r["response_json"])
        except ValueError:
            return None
    return KNOWN.get(endpoint)


def note_unhandled(db_path: Path, endpoint: str, req: dict[str, Any]) -> None:
    keys = ",".join(sorted(k for k in req if k not in ("viewer_id", "sid")))[:300]
    with db_session(db_path) as conn:
        conn.execute(
            "INSERT INTO unhandled_endpoints (endpoint, hits, last_seen, last_keys) VALUES (?, 1, ?, ?) "
            "ON CONFLICT(endpoint) DO UPDATE SET hits = hits + 1, last_seen = excluded.last_seen, last_keys = excluded.last_keys",
            (endpoint, utc_now_iso(), keys),
        )


def list_unhandled(db_path: Path) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        un = [dict(r) for r in conn.execute("SELECT * FROM unhandled_endpoints ORDER BY last_seen DESC LIMIT 200")]
        ov = {r["endpoint"]: r for r in conn.execute("SELECT * FROM endpoint_overrides")}
    for u in un:
        u["override"] = ov[u["endpoint"]]["response_json"] if u["endpoint"] in ov else (json.dumps(KNOWN[u["endpoint"]]) if u["endpoint"] in KNOWN else "")
    return un


def set_override(db_path: Path, endpoint: str, response_json: str) -> None:
    json.loads(response_json)  # validate
    with db_session(db_path) as conn:
        conn.execute("INSERT INTO endpoint_overrides (endpoint, response_json, enabled) VALUES (?, ?, 1) "
                     "ON CONFLICT(endpoint) DO UPDATE SET response_json = excluded.response_json, enabled = 1", (endpoint, response_json))


def delete_override(db_path: Path, endpoint: str) -> None:
    with db_session(db_path) as conn:
        conn.execute("DELETE FROM endpoint_overrides WHERE endpoint = ?", (endpoint,))
