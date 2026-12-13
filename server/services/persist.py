"""Generic memory for the many save/set/update endpoints that only need to "stick".

A setter (set_*, save_*, update_*, change_*, register*, add_*) stores its request fields per category (the part before "/").
Any other call of the category (index, load, get_*) answers with the schema default, with every field the setters stored laid
over the matching default field of the same type. Endpoints with a real handler never get here.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session

SETTERS = ("set_", "save_", "update_", "change_", "register", "add_")
ENVELOPE = {"viewer_id", "sid", "device", "device_id", "device_name", "graphics_device_name", "graphics_device_type",
            "graphics_device_version", "ip_address", "platform_os_version", "carrier", "keychain", "locale", "dmm_viewer_id",
            "dmm_onetime_token", "steam_id", "steam_session_auth_ticket", "button_info"}


def _same(a: Any, b: Any) -> bool:
    return b is None or a is None or (isinstance(a, bool) == isinstance(b, bool) and (
        (isinstance(a, (int, float)) and isinstance(b, (int, float))) or type(a) is type(b)))


def apply(db_path: Path, vid: int, endpoint: str, req: dict[str, Any], data: dict[str, Any]) -> dict[str, Any]:
    cat, _, call = endpoint.partition("/")
    if not vid or not call or not isinstance(data, dict) or endpoint.startswith(("tool/", "single_mode")):
        return data
    key = f"persist:{cat}"
    try:
        with db_session(db_path) as conn:
            row = conn.execute("SELECT v FROM user_kv WHERE viewer_id = ? AND k = ?", (vid, key)).fetchone()
            kept = json.loads(row["v"]) if row else {}
            if call.startswith(SETTERS):
                kept.update({k: v for k, v in req.items() if k not in ENVELOPE})
                conn.execute("INSERT INTO user_kv (viewer_id, k, v) VALUES (?, ?, ?) ON CONFLICT(viewer_id, k) DO UPDATE SET v = excluded.v",
                             (vid, key, json.dumps(kept)))
    except Exception:  # memory is best effort: the game still gets its ack
        return data
    return {**data, **{k: kept[k] for k in data if k in kept and _same(kept[k], data[k])}}


# --- read_info/index: what the client reports as read/seen, so bubbles and badges stop reappearing ---
# request key -> response key (same name without the add_ prefix)
KINDS = {
    "add_home_story_data_array": "home_story_data_array",
    "add_short_episode_data_array": "short_episode_data_array",
    "add_home_poster_data_array": "home_poster_data_array",
    "add_tutorial_guide_data_array": "tutorial_guide_data_array",
    "add_released_episode_data_array": "released_episode_data_array",
    "add_home_banner_data_array": "home_banner_data_array",
    "product_open_data_array": "product_open_data_array",
}
_DDL = "CREATE TABLE IF NOT EXISTS read_items (viewer_id INTEGER, kind TEXT, item TEXT, PRIMARY KEY (viewer_id, kind, item))"


def record_read(db_path: Path, viewer_id: int, req: dict[str, Any]) -> None:
    with db_session(db_path) as conn:
        conn.execute(_DDL)
        for rk, kind in KINDS.items():
            for it in req.get(rk) or []:
                conn.execute("INSERT OR IGNORE INTO read_items VALUES (?, ?, ?)", (viewer_id, kind, json.dumps(it, sort_keys=True)))


def load_read(db_path: Path, viewer_id: int) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {k: [] for k in KINDS.values()}
    with db_session(db_path) as conn:
        conn.execute(_DDL)
        for r in conn.execute("SELECT kind, item FROM read_items WHERE viewer_id = ? ORDER BY rowid", (viewer_id,)):
            out[r["kind"]].append(json.loads(r["item"]))
    return out
