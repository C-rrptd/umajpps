"""Persist what the client reports as read/seen (read_info/index) so bubbles and badges stop reappearing."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session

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


def record(db_path: Path, viewer_id: int, req: dict[str, Any]) -> None:
    with db_session(db_path) as conn:
        conn.execute(_DDL)
        for rk, kind in KINDS.items():
            for it in req.get(rk) or []:
                conn.execute("INSERT OR IGNORE INTO read_items VALUES (?, ?, ?)", (viewer_id, kind, json.dumps(it, sort_keys=True)))


def load(db_path: Path, viewer_id: int) -> dict[str, list[Any]]:
    out: dict[str, list[Any]] = {k: [] for k in KINDS.values()}
    with db_session(db_path) as conn:
        conn.execute(_DDL)
        for r in conn.execute("SELECT kind, item FROM read_items WHERE viewer_id = ? ORDER BY rowid", (viewer_id,)):
            out[r["kind"]].append(json.loads(r["item"]))
    return out
