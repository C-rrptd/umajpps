"""Every career call of every scenario: single_mode/<call> and single_mode_<scenario>/<call> (festa, ramen, onsen, ...).

dump.cs: each scenario has its own request class (SingleModeFestaStartRequest ...) that wraps the SAME common object
(single_mode_start_request_common, single_mode_exec_command_request_common ...) and answers with the same common reply plus
one <scenario>_data_set. So one handler per call serves all scenarios; the data set comes from the schema defaults.
The client never sends single_mode_chara_id after start: the run is the account's newest active one.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.services import training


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
        use_tp = int(common.get("use_tp") or 0)
        if use_tp:
            conn.execute("UPDATE accounts SET tp = MAX(0, tp - ?) WHERE viewer_id = ?", (use_tp, vid))
    res = training.start_run(db_path, viewer_id=vid, card_id=int(pick.get("card_id") or 100101),
                             scenario_id=int(pick.get("scenario_id") or 1), seed=int(pick.get("seed") or 42), start=pick, master=master)
    with db_session(db_path) as conn:
        tp = conn.execute("SELECT tp FROM accounts WHERE viewer_id = ?", (vid,)).fetchone()
    if tp:
        res["single_mode_start_common"]["tp_info"] = {"current_tp": tp["tp"], "max_tp": 100, "max_recovery_time": 0}
    return res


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


def handle(endpoint: str, db_path: Path, master: Any, vid: int, req: dict[str, Any]) -> dict[str, Any] | None:
    """Reply data for a career call, or None when `endpoint` is not one."""
    family, _, call = endpoint.partition("/")
    if not (family == "single_mode" or family.startswith("single_mode_")) or not call:
        return None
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
