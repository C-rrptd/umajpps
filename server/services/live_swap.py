"""Concert (live) character/voice swapper.

Rules map a "from" chara id to a "to" chara id. Applied two ways:
  * on the fly: /dl/ requests for an asset whose name carries the from-id are answered with the to-id's asset
  * to disk: copy the to-id assets over the from-id files in Persistent/dat (for already-cached bundles)
Every asset name that passes through /dl/ is scanned for chara ids, feeding the "seen on stage" list.
"""

from __future__ import annotations

import re
import time
from collections import OrderedDict
from pathlib import Path
from typing import Any

from server.db import db_session
from server.services import assets

# chr1001_00_..., bdy1001_..., hed1001_..., voi_1001, /1001/, snd_voi_live_1001_xx
_ID_PAT = re.compile(r"(?<![0-9])(1[0-9]{3}|9[0-9]{3})(?:[0-9]{2})?(?![0-9])")
# Live voices are sound/l/<song>/..._chara_<id>_NN and the song id can equal a chara id, so only the chara_ token counts.
_LIVE_VOICE = re.compile(r"(?<=chara_)(\d{4})(?=_)")
SEEN: "OrderedDict[int, dict[str, Any]]" = OrderedDict()


def _ids(name: str) -> list[int]:
    pat = _LIVE_VOICE if name.startswith("sound/l/") else _ID_PAT
    return [int(m.group(1)) for m in pat.finditer(name)]


def note_seen(name: str, charas: dict[int, str]) -> None:
    if not any(k in name for k in ("chara", "chr", "bdy", "hed", "sound", "live", "voi")):
        return
    for cid in _ids(name):
        if charas and cid not in charas:
            continue
        SEEN[cid] = {"id": cid, "name": charas.get(cid, ""), "asset": name, "t": time.time()}
        SEEN.move_to_end(cid)
    while len(SEEN) > 60:
        SEEN.popitem(last=False)


def get_swaps(db_path: Path) -> dict[int, int]:
    with db_session(db_path) as conn:
        return {r["from_id"]: r["to_id"] for r in conn.execute("SELECT from_id, to_id FROM live_swaps WHERE enabled = 1")}


def list_swaps(db_path: Path) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        return [dict(r) for r in conn.execute("SELECT from_id, to_id, enabled FROM live_swaps ORDER BY from_id")]


def set_swap(db_path: Path, from_id: int, to_id: int) -> None:
    with db_session(db_path) as conn:
        conn.execute("INSERT INTO live_swaps (from_id, to_id, enabled) VALUES (?, ?, 1) "
                     "ON CONFLICT(from_id) DO UPDATE SET to_id = excluded.to_id, enabled = 1", (from_id, to_id))


def delete_swap(db_path: Path, from_id: int) -> None:
    with db_session(db_path) as conn:
        conn.execute("DELETE FROM live_swaps WHERE from_id = ?", (from_id,))


def rewrite_name(name: str, swaps: dict[int, int]) -> str:
    if not swaps:
        return name

    def sub(m: re.Match[str]) -> str:
        cid = int(m.group(1))
        return str(swaps[cid]) + m.group(0)[len(m.group(1)):] if cid in swaps else m.group(0)

    return (_LIVE_VOICE if name.startswith("sound/l/") else _ID_PAT).sub(sub, name)


def apply_to_disk(db_path: Path, master: Any, asset_dir: Path, override_dir: Path, backup_dir: Path, limit: int = 5000) -> dict[str, Any]:
    swaps = get_swaps(db_path)
    done, missing, errors = 0, 0, []
    conn = master._connect_ro(master.meta_sqlite_path)
    if conn is None:
        return {"applied": 0, "missing": 0, "errors": ["meta_decrypted.sqlite not found"]}
    try:
        for from_id, to_id in swaps.items():
            rows = conn.execute("SELECT n, h FROM a WHERE n LIKE ? AND n NOT LIKE '//%' LIMIT ?", (f"%{from_id}%", limit)).fetchall()
            for r in rows:
                new_name = rewrite_name(r["n"], {from_id: to_id})
                if new_name == r["n"]:
                    continue
                src = assets.resolve_local_asset(master, asset_dir, new_name, db_path=db_path)
                if not src["exists"]:
                    missing += 1
                    continue
                try:
                    assets.swap_asset(db_path, master, asset_dir, override_dir, backup_dir, r["h"],
                                      Path(src["local_path"]).read_bytes(), apply_to_disk=True, actor="live_swap")
                    done += 1
                except Exception as exc:  # noqa: BLE001
                    errors.append(f"{r['n']}: {exc}")
    finally:
        conn.close()
    return {"applied": done, "counterpart_not_downloaded": missing, "errors": errors[:10]}
