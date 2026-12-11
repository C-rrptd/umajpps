"""JP endpoints the client calls that had no real handler (the catch-all answered with empty defaults or `{}`).

Each handler takes (ctx, vid, req) and returns the reply data. State lives in SQLite (user_kv, circles, circle_members), so a
restart keeps it. Reply shapes follow data/jp/response_schema.json and the field lists in the reference server
(maplehugs/umamusume_apworld, AGPL-3.0); the code here is written for this project, not copied.

shortcut: circles are local only (accounts on this server); chat, scouting and requests are not simulated, their replies are
the empty-but-valid shapes from the JP schema. Upgrade when a second account needs to join the same circle.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from server.db import db_session, utc_now_iso

MAX_NAME, MAX_COMMENT = 20, 200
JOIN_CLOSED = 3  # ponytail: join_style encoding unconfirmed; only "not closed" matters for the local list


@dataclass
class Ctx:
    db_path: Path
    master: Any
    res_ver: str


# ---- tiny per-account key/value store -------------------------------------------------------------------------------------

def kv_get(db_path: Path, vid: int, key: str, default: Any) -> Any:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT v FROM user_kv WHERE viewer_id = ? AND k = ?", (vid, key)).fetchone()
    if r is None:
        return default
    try:
        return json.loads(r["v"])
    except ValueError:
        return default


def kv_set(db_path: Path, vid: int, key: str, value: Any) -> None:
    with db_session(db_path) as conn:
        conn.execute("INSERT INTO user_kv (viewer_id, k, v) VALUES (?, ?, ?) ON CONFLICT(viewer_id, k) DO UPDATE SET v = excluded.v",
                     (vid, key, json.dumps(value, ensure_ascii=False)))


# ---- tool / card / note ---------------------------------------------------------------------------------------------------

def pre_download_version(ctx: Ctx, vid: int, req: dict) -> dict:
    # naming any other version makes the client start a download this server cannot serve
    return {"resource_version": ctx.res_ver}


def release_card_array(ctx: Ctx, vid: int, req: dict) -> dict:
    # a MISSING key reaches the client as a null list and crashes the scout screen, so always send a list
    return {"release_card_array": ctx.master.release_card_ids()}


def save_voice(ctx: Ctx, vid: int, req: dict) -> dict:
    heard = kv_get(ctx.db_path, vid, "note.voices", {})
    now = utc_now_iso()
    for v in req.get("add_voice_data_array") or []:
        if isinstance(v, dict) and v.get("chara_id") is not None and v.get("data_id") is not None:
            heard.setdefault(f"{int(v['chara_id'])}:{int(v['data_id'])}", now)
    kv_set(ctx.db_path, vid, "note.voices", heard)
    return {"state": 0, "practice_race_id": 0}


def scenario_record(ctx: Ctx, vid: int, req: dict) -> dict:
    return {"scenario_record_array": []}  # shortcut: no per-scenario ranking kept yet


# ---- live theater ---------------------------------------------------------------------------------------------------------

def theater_index(ctx: Ctx, vid: int, req: dict) -> dict:
    last = kv_get(ctx.db_path, vid, "theater.checked", 0)
    import time

    kv_set(ctx.db_path, vid, "theater.checked", int(time.time()))
    return {"live_theater_save_info_array": kv_get(ctx.db_path, vid, "theater.saves", []), "live_theater_last_checked_time": last or int(time.time())}


def theater_live_start(ctx: Ctx, vid: int, req: dict) -> dict:
    info = req.get("live_theater_save_info") or {}
    if info.get("music_id") is not None:
        saves = [s for s in kv_get(ctx.db_path, vid, "theater.saves", []) if s.get("music_id") != info["music_id"]]
        saves.append(info)
        kv_set(ctx.db_path, vid, "theater.saves", saves)
    return {"live_theater_save_info": info}


def preset_index(ctx: Ctx, vid: int, req: dict) -> dict:
    return {"preset_array": kv_get(ctx.db_path, vid, "theater.presets", [])}


def preset_update(ctx: Ctx, vid: int, req: dict) -> dict:
    presets = kv_get(ctx.db_path, vid, "theater.presets", [])
    inc = req.get("preset") or {}
    pid = int(inc.get("preset_id") or 0)
    entry = next((p for p in presets if p.get("preset_id") == pid), None) if pid else None
    if entry is None:
        entry = {"preset_id": max((p.get("preset_id") or 0 for p in presets), default=0) + 1}
        presets.append(entry)
    entry["preset_name"] = str(inc.get("preset_name") or "")[:32]
    entry["member_info_array"] = inc.get("member_info_array") or []
    kv_set(ctx.db_path, vid, "theater.presets", presets)
    return {}


# ---- circles (local) ------------------------------------------------------------------------------------------------------

def _circle_row(db_path: Path, cid: int) -> dict | None:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT c.*, (SELECT COUNT(*) FROM circle_members m WHERE m.circle_id = c.circle_id) AS member_num "
                         "FROM circles c WHERE c.circle_id = ?", (cid,)).fetchone()
    return dict(r) if r else None


def _info(c: dict) -> dict:
    return {"circle_id": c["circle_id"], "leader_viewer_id": c["leader_viewer_id"], "name": c["name"], "comment": c["comment"],
            "member_num": c["member_num"], "join_style": c["join_style"], "policy": c["policy"], "make_time": c["make_time"]}


def _member(db_path: Path, vid: int) -> dict | None:
    with db_session(db_path) as conn:
        r = conn.execute("SELECT * FROM circle_members WHERE viewer_id = ?", (vid,)).fetchone()
    if r is None:
        return None
    return {"viewer_id": r["viewer_id"], "circle_id": r["circle_id"], "membership": r["membership"], "join_time": r["join_time"],
            "penalty_end_time": "0000-00-00 00:00:00", "item_request_end_time": "0000-00-00 00:00:00", "last_check_post_id": 0,
            "ranking_result_check_time": "0000-00-00 00:00:00"}


def circle_make(ctx: Ctx, vid: int, req: dict) -> dict:
    name = str(req.get("name") or "").strip()[:MAX_NAME]
    if not name:
        raise ValueError("circle name required")
    with db_session(ctx.db_path) as conn:
        if conn.execute("SELECT 1 FROM circle_members WHERE viewer_id = ?", (vid,)).fetchone():
            raise ValueError("already in a circle")
        cur = conn.execute("INSERT INTO circles (leader_viewer_id, name, comment, join_style, policy, make_time) VALUES (?, ?, ?, ?, ?, ?)",
                           (vid, name, str(req.get("comment") or "")[:MAX_COMMENT], int(req.get("join_style") or 0), int(req.get("policy") or 0), utc_now_iso()))
        # membership 1 = leader (ponytail: unconfirmed encoding, the client reads it only to show the leader badge)
        conn.execute("INSERT INTO circle_members (viewer_id, circle_id, membership, join_time) VALUES (?, ?, 1, ?)", (vid, cur.lastrowid, utc_now_iso()))
    c = _circle_row(ctx.db_path, cur.lastrowid)
    # CircleMakeResponse is {circle_info, circle_user}: without circle_user the client falls back to the search screen
    return {"circle_info": _info(c), "circle_user": _member(ctx.db_path, vid)}


def circle_check_join(ctx: Ctx, vid: int, req: dict) -> dict:
    return {"is_join_circle": _member(ctx.db_path, vid) is not None}


def _browse_rows(ctx: Ctx, vid: int) -> list[dict]:
    with db_session(ctx.db_path) as conn:
        rows = conn.execute("SELECT c.*, (SELECT COUNT(*) FROM circle_members m WHERE m.circle_id = c.circle_id) AS member_num "
                            "FROM circles c WHERE c.join_style != ? ORDER BY member_num DESC, c.circle_id LIMIT 30", (JOIN_CLOSED,)).fetchall()
    return [dict(r) for r in rows]


def circle_list(ctx: Ctx, vid: int, req: dict) -> dict:
    cs = _browse_rows(ctx, vid)
    return {"circle_info_array": [_info(c) for c in cs], "recommend_circle_id_array": [c["circle_id"] for c in cs[:5]],
            "circle_scout_array": []}


def circle_search(ctx: Ctx, vid: int, req: dict) -> dict:
    kw = str(req.get("keyword") or "").strip().lower()
    cs = [c for c in _browse_rows(ctx, vid) if not kw or kw in c["name"].lower()]
    return {"circle_info_array": [_info(c) for c in cs]}


def _room(ctx: Ctx, vid: int) -> dict:
    m = _member(ctx.db_path, vid)
    c = _circle_row(ctx.db_path, m["circle_id"]) if m else None
    if c is None:
        raise ValueError("not in a circle")
    with db_session(ctx.db_path) as conn:
        members = [dict(r) for r in conn.execute("SELECT * FROM circle_members WHERE circle_id = ?", (c["circle_id"],))]
    return {"circle_info": _info(c), "circle_user_array": [_member(ctx.db_path, r["viewer_id"]) for r in members]}


def circle_room(ctx: Ctx, vid: int, req: dict) -> dict:
    return _room(ctx, vid)


def circle_detail(ctx: Ctx, vid: int, req: dict) -> dict:
    cid = int(req.get("circle_id") or 0)
    if cid:
        c = _circle_row(ctx.db_path, cid)
        if c is None:
            raise ValueError("no such circle")
        with db_session(ctx.db_path) as conn:
            ids = [r["viewer_id"] for r in conn.execute("SELECT viewer_id FROM circle_members WHERE circle_id = ?", (cid,))]
        return {"circle_info": _info(c), "circle_user_array": [_member(ctx.db_path, i) for i in ids]}
    return _room(ctx, vid)


def circle_update(ctx: Ctx, vid: int, req: dict) -> dict:
    m = _member(ctx.db_path, vid)
    if m is None:
        raise ValueError("not in a circle")
    sets = {k: req[k] for k in ("comment", "join_style", "policy") if k in req}
    with db_session(ctx.db_path) as conn:
        for k, v in sets.items():
            conn.execute(f"UPDATE circles SET {k} = ? WHERE circle_id = ? AND leader_viewer_id = ?",  # k is from the tuple above
                         (str(v)[:MAX_COMMENT] if k == "comment" else int(v), m["circle_id"], vid))
    return {"circle_info": _info(_circle_row(ctx.db_path, m["circle_id"]))}


def circle_leave(ctx: Ctx, vid: int, req: dict) -> dict:
    m = _member(ctx.db_path, vid)
    if m is not None:
        with db_session(ctx.db_path) as conn:
            conn.execute("DELETE FROM circle_members WHERE viewer_id = ?", (vid,))
            if not conn.execute("SELECT 1 FROM circle_members WHERE circle_id = ?", (m["circle_id"],)).fetchone():
                conn.execute("DELETE FROM circles WHERE circle_id = ?", (m["circle_id"],))  # last member out closes the circle
    return {}


HANDLERS: dict[str, Callable[[Ctx, int, dict], dict]] = {
    "tool/get_pre_download_resource_version": pre_download_version,
    "card/get_release_card_array": release_card_array,
    "note/save_voice": save_voice,
    "note/get_scenario_record": scenario_record,
    "live_theater/index": theater_index,
    "live_theater/live_start": theater_live_start,
    "live_theater_performers_preset/index": preset_index,
    "live_theater/performers_preset_index": preset_index,
    "live_theater_performers_preset/update": preset_update,
    "live_theater/performers_preset_update": preset_update,
    "circle/make": circle_make,
    "circle/check_join": circle_check_join,
    "circle/list": circle_list,
    "circle/direct": circle_list,
    "circle/conditional_search": circle_search,
    "circle/room_enter": circle_room,
    "circle/detail": circle_detail,
    "circle/update": circle_update,
    "circle/break_up": circle_leave,
    "circle_user/leave": circle_leave,
}
