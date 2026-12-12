"""Every career call of every scenario: single_mode/<call> and single_mode_<scenario>/<call> (festa, ramen, onsen, ...).

dump.cs: each scenario has its own request class (SingleModeFestaStartRequest ...) that wraps the SAME common object
(single_mode_start_request_common, single_mode_exec_command_request_common ...) and answers with the same common reply plus
one <scenario>_data_set. So one handler per call serves all scenarios; the data set comes from the schema defaults.
The client never sends single_mode_chara_id after start: the run is the account's newest active one.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services import training, veterans


def _common(req: dict[str, Any]) -> dict[str, Any]:
    """The *_request_common object the scenario request wraps, else the request itself (older flat callers/tests)."""
    return next((v for k, v in req.items() if k.endswith("_request_common") and isinstance(v, dict)), req)


def _active(db_path: Path, vid: int, req: dict[str, Any]) -> Any:
    rid = int(_common(req).get("single_mode_chara_id") or req.get("single_mode_chara_id") or 0)
    with db_session(db_path) as conn:
        if rid:
            return conn.execute("SELECT * FROM single_mode_runs WHERE single_mode_chara_id = ? AND viewer_id = ?", (rid, vid)).fetchone()
        return conn.execute("SELECT * FROM single_mode_runs WHERE viewer_id = ? AND status = 'active' "
                            "ORDER BY single_mode_chara_id DESC LIMIT 1", (vid,)).fetchone()


def _state(db_path: Path, row: Any, master: Any) -> dict[str, Any]:
    return {"chara_info": training._chara_info(row, db_path, master), "home_info": training._command_info(row, db_path),
            "race_condition_array": [], "unchecked_event_array": []}


def _start(db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any]:
    common = _common(req)
    pick = common.get("start_chara") or req.get("start_chara") or common  # the pick: card, decks, parents, scenario
    with db_session(db_path) as conn:  # a new career replaces an unfinished one, like the real "give up and start"
        conn.execute("UPDATE single_mode_runs SET status = 'abandoned' WHERE viewer_id = ? AND status = 'active'", (vid,))
        # Private server: a start costs no TP. TP never recovers here (max_recovery_time 0), so charging use_tp emptied it after
        # a few careers and the client then refused START on its own, before sending anything. Keep the account at full TP.
        conn.execute("UPDATE accounts SET tp = MAX(tp, 100) WHERE viewer_id = ?", (vid,))
    res = training.start_run(db_path, viewer_id=vid, card_id=int(pick.get("card_id") or 100101),
                             scenario_id=int(pick.get("scenario_id") or 1), seed=int(pick.get("seed") or 42), start=pick, master=master)
    with db_session(db_path) as conn:
        tp = conn.execute("SELECT tp FROM accounts WHERE viewer_id = ?", (vid,)).fetchone()
    if tp:
        res["single_mode_start_common"]["tp_info"] = {"current_tp": tp["tp"], "max_tp": 100, "max_recovery_time": 0}
    _add_parents(db_path, master, vid, pick, res["single_mode_start_common"])
    return res


def _add_parents(db_path: Path, master: Any, vid: int, pick: dict[str, Any], common: dict[str, Any]) -> None:
    """Inheritance parents must reach the client inside add_trained_chara_array: the career screen resolves
    succession_trained_chara_id_1/2 there, and a parent it cannot find (empty array) leaves the start frozen. Own horses and
    borrowed ones (rental_succession_trained_chara) both go in; an id that exists nowhere is zeroed instead of left dangling."""
    rental = (pick.get("rental_succession_trained_chara") or {}).get("trained_chara_id")
    ids = {int(i) for i in (pick.get("succession_trained_chara_id_1"), pick.get("succession_trained_chara_id_2"), rental) if i}
    found: dict[int, dict[str, Any]] = {}
    with db_session(db_path) as conn:
        owners = {r["trained_chara_id"]: r["viewer_id"] for r in conn.execute(
            f"SELECT trained_chara_id, viewer_id FROM trained_charas WHERE trained_chara_id IN ({','.join('?' * len(ids))})", tuple(ids))} if ids else {}
    for owner in set(owners.values()):
        for t in veterans.trained_chara_list(db_path, owner, master):
            if t["trained_chara_id"] in ids and t["trained_chara_id"] not in found:
                found[t["trained_chara_id"]] = {**t, "viewer_id": owner, **({} if owner == vid else {"owner_viewer_id": owner, "owner_trained_chara_id": t["trained_chara_id"]})}
    common["add_trained_chara_array"] = list(found.values())
    ci = common["chara_info"]
    for k in ("succession_trained_chara_id_1", "succession_trained_chara_id_2"):
        if ci[k] not in found:
            ci[k] = 0


def _gain_skills(db_path: Path, row: Any, req: dict[str, Any]) -> None:
    st = json.loads(row["state_json"] or "{}")
    skills = {s["skill_id"]: s for s in st.get("skills", [])}
    for g in _common(req).get("gain_skill_info_array") or []:
        if isinstance(g, dict) and g.get("skill_id"):
            skills[int(g["skill_id"])] = {"skill_id": int(g["skill_id"]), "level": int(g.get("level") or 1)}
    st["skills"] = list(skills.values())
    with db_session(db_path) as conn:
        conn.execute("UPDATE single_mode_runs SET state_json = ?, updated_at = ? WHERE single_mode_chara_id = ?",
                     (json.dumps(st), utc_now_iso(), row["single_mode_chara_id"]))


FESTA_CALLS = {"start", "load", "exec_command", "check_event", "check_point", "race_entry", "race_out", "continue", "gain_skills",
               "change_short_cut", "attach_advice", "festa_live", "finish_claw_crane"}
TRAIN_CMDS = (101, 105, 102, 103, 106)


def _festa_evaluation(master: Any, info: dict[str, Any] | None, members: Any) -> list[dict[str, Any]]:
    """One row per support slot (target_id = slot position), like ura_data_set. The old rows put every act member at target_id 0:
    hundreds of rows, all target_id 0; the start reply grew 8.7 KB -> 19.5 KB and the client sent nothing after it (suspected: duplicate keys).
    shortcut: without chara_info (tests) the old per-member rows are kept; act_type 0 when a card's chara has no act_member row."""
    if info is None:
        return [{"target_id": 0, "chara_id": m["chara_id"], "act_type": m["act_type"]} for m in members]
    act_of: dict[int, int] = {}
    for m in members:
        act_of.setdefault(int(m["chara_id"]), int(m["act_type"]))
    rows = []
    for s in info.get("support_card_array", []):
        try:
            r = master.row("SELECT chara_id FROM support_card_data WHERE id = ?", (int(s["support_card_id"]),))
        except Exception:  # no master loaded (tests): the row still exists, its chara is unknown
            r = None
        cid = int((r or {}).get("chara_id") or 0)
        rows.append({"target_id": s["position"], "chara_id": cid, "act_type": act_of.get(cid, 0)})
    return rows


FESTA_PARTS = {"command": ("command_info_array", "command_gain_act_gauge_array"), "evaluation": ("evaluation_info_array",),
               "act": ("festa_info", "act_info_array")}


def festa_data_set(master: Any, info: dict[str, Any] | None = None, parts: set[str] | None = None) -> dict[str, Any]:
    """festa_data_set (Great Food Festival, scenario 15) from master single_mode_15_act_info / act_member. The capture has no festa
    call, so the schema default was all zero: no act types, no commands, and the client never left the start screen.
    ponytail: need_act_gauge 100, max_act_level 5 and gauge gains 0 are placeholders (no master column found); real values need a capture."""
    acts = [r["act_type"] for r in master.rows("SELECT act_type FROM single_mode_15_act_info ORDER BY act_type")] or [1, 2, 3, 4, 5]
    members = master.rows("SELECT act_type, chara_id FROM single_mode_15_act_member ORDER BY act_type, priority DESC")
    gains = [{"act_type": a, "gain_act_gauge": 0} for a in acts]
    full = {
        "festa_info": {"summer_camp_remain_turn_num": 0, "max_act_level": 5, "act_training_step": 0},
        "command_info_array": [{"command_type": 1, "command_id": c, "params_inc_dec_info_array": [], "predict_gain_act_gauge_array": gains,
                                "is_upper_training_event_occurred": False} for c in TRAIN_CMDS],
        "evaluation_info_array": _festa_evaluation(master, info, members),
        "advice_info_array": [],
        "act_info_array": [{"act_type": a, "act_gauge": 0, "level": 1, "need_act_gauge": 100, "act_training_state": 0, "advice_id": 0,
                            "friend_outing_gain_act_level": 0} for a in acts],
        "check_point_result_array": [],
        "command_gain_act_gauge_array": [{"command_type": 1, "predict_gain_act_gauge_array": gains}],
        "not_up_parameter_info": {"is_overflow_act_gauge_event_gain": False, "is_overflow_act_level_event_gain": False, "not_level_up_act_type_array": []},
        "auto_setting_info": {"auto_call_preset_id": 0, "preset_array": []},
    }
    if parts is None:
        return full
    keep = {k for p in parts for k in FESTA_PARTS.get(p, ())}
    return {k: v for k, v in full.items() if k in keep}


def _chara_info_of(res: dict[str, Any]) -> dict[str, Any]:
    """chara_info of a career reply: top level (exec_command ...) or inside the *_common wrapper (start, load)."""
    if isinstance(res.get("chara_info"), dict):
        return res["chara_info"]
    return next((v["chara_info"] for v in res.values() if isinstance(v, dict) and isinstance(v.get("chara_info"), dict)), {})


def ura_data_set(info: dict[str, Any], master: Any) -> dict[str, Any]:
    """ura_data_set (URA, scenario 1). The schema default is all empty: no command rows and no partner rows, the same defect
    that froze festa on its start screen. Command rows mirror home_info (type, id); partner rows are the six support slots.
    shortcut: versus_event_partner_id 0 and member_state 0 (no URA versus events or partner states simulated), need a capture to fill them."""
    cmds = [(1, c) for c in TRAIN_CMDS] + [(3, 301), (4, 401), (7, 701), (8, 801)]
    members = []
    for s in info.get("support_card_array", []):
        try:
            r = master.row("SELECT chara_id FROM support_card_data WHERE id = ?", (int(s["support_card_id"]),))
        except Exception:  # no master loaded (tests): the partner row still exists, its chara is unknown
            r = None
        members.append({"target_id": s["position"], "chara_id": int((r or {}).get("chara_id") or 0), "member_state": 0})
    return {"command_info_array": [{"command_type": t, "command_id": c, "versus_event_partner_id": 0} for t, c in cmds],
            "evaluation_info_array": members, "versus_level": 0}


def handle(endpoint: str, db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any] | None:
    """Reply data for a career call, or None when `endpoint` is not one."""
    family, _, call = endpoint.partition("/")
    if not (family == "single_mode" or family.startswith("single_mode_")) or not call:
        return None
    res = _handle(endpoint, db_path, master, vid, req)
    if res is not None and family == "single_mode_festa" and call in FESTA_CALLS:
        # Only the 02:24 start (all festa_data_set fields at schema defaults) ever reached the turn screen; every start with the built-in
        # festa_data_set stalled. So default to none of it and bisect: set FESTA_PARTS=command, then command,evaluation, then command,evaluation,act.
        parts = {p for p in os.environ.get("FESTA_PARTS", "").replace(" ", "").split(",") if p}
        if parts:
            res["festa_data_set"] = festa_data_set(master, _chara_info_of(res) or None, parts)
    if res and family == "single_mode" and call != "finish" and (info := _chara_info_of(res)):
        res["ura_data_set"] = ura_data_set(info, master)
    return res


def _handle(endpoint: str, db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any] | None:
    family, _, call = endpoint.partition("/")
    if call == "start":
        return _start(db_path, master, vid, req)
    row = _active(db_path, vid, req)
    if call == "load":
        return {"single_mode_load_common": _state(db_path, row, master)} if row else {}
    if row is None:  # nothing running (finished/abandoned): an empty, well-formed reply instead of a 500
        return {}
    if call == "exec_command":
        c = _common(req)
        return training.exec_command(db_path, viewer_id=vid, single_mode_chara_id=row["single_mode_chara_id"],
                                     command_id=int(c.get("command_id") or 0), master=master)
    if call == "finish":
        res = training.finish_run(db_path, viewer_id=vid, single_mode_chara_id=row["single_mode_chara_id"])
        return {"single_mode_finish_common": {"trained_chara_id": res["trained_chara_id"], "chara_info": training._chara_info(row, db_path, master)},
                **res}
    if call == "gain_skills":
        _gain_skills(db_path, row, req)
        row = _active(db_path, vid, req)
    # check_event, race_*, continue, change_running_style, multi_race_reserve, <scenario-only calls>...: the current turn.
    # ponytail: events/races are not simulated, the turn is echoed so the client never hangs; simulate them here when needed.
    return _state(db_path, row, master)


def trace(db_path: Path, endpoint: str, req: dict[str, Any], data: dict[str, Any]) -> None:
    """One row per career call (endpoint, request keys, reply keys), newest 200 kept: after a stall the last rows name the call
    (read the career_trace table of the .db; no log file needed)."""
    try:
        with db_session(db_path) as conn:
            conn.execute("CREATE TABLE IF NOT EXISTS career_trace (id INTEGER PRIMARY KEY AUTOINCREMENT, at TEXT, endpoint TEXT, req_keys TEXT, reply_keys TEXT)")
            conn.execute("INSERT INTO career_trace (at, endpoint, req_keys, reply_keys) VALUES (?, ?, ?, ?)",
                         (utc_now_iso(), endpoint, ",".join(sorted(map(str, req)))[:400], ",".join(sorted(map(str, data)))[:400]))
            conn.execute("DELETE FROM career_trace WHERE id <= (SELECT MAX(id) - 200 FROM career_trace)")
        if endpoint.endswith("/start") or endpoint == "single_mode/start":  # the exact reply the client choked on, for offline checking
            (db_path.parent / "last_career_start.json").write_text(json.dumps({"endpoint": endpoint, "data": data}, ensure_ascii=False), encoding="utf-8")
        jl = db_path.parent / "career_trace.jsonl"
        if jl.exists() and jl.stat().st_size > 8_000_000:  # keep the newest part only
            jl.write_text("", encoding="utf-8")
        with jl.open("a", encoding="utf-8") as f:  # full bodies: upload this after a stall
            f.write(json.dumps({"at": utc_now_iso(), "endpoint": endpoint, "req": req, "reply": data}, ensure_ascii=False, default=str) + "\n")
    except Exception:  # tracing must never break a career call
        pass
