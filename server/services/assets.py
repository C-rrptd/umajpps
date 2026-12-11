"""Local asset manifest, bundle resolver, and real-time asset swapper."""

from __future__ import annotations

import filecmp
import hashlib
import shutil
from pathlib import Path
from typing import Any

from server.db import db_session, utc_now_iso
from server.master_data import MasterDataStore


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _disk_bundle_path(asset_dir: Path, bundle_hash: str) -> Path:
    candidate = asset_dir / bundle_hash[:2] / bundle_hash
    if candidate.exists():
        return candidate
    flat = asset_dir / bundle_hash
    return flat if flat.exists() else candidate


def resolve_local_asset(
    master: MasterDataStore,
    asset_dir: Path,
    asset_hash_or_name: str,
    db_path: Path | None = None,
) -> dict[str, Any]:
    meta = master.lookup_asset(asset_hash_or_name)
    bundle_hash = meta["h"] if meta else asset_hash_or_name

    # Check active override first
    if db_path is not None and db_path.exists():
        with db_session(db_path) as conn:
            swap = conn.execute(
                "SELECT * FROM asset_swaps WHERE asset_hash = ? OR asset_name = ?",
                (bundle_hash, asset_hash_or_name),
            ).fetchone()
            if swap is not None:
                ov_path = Path(swap["override_path"])
                if ov_path.exists() and ov_path.is_file():
                    return {
                        "query": asset_hash_or_name,
                        "meta": meta,
                        "local_path": str(ov_path),
                        "exists": True,
                        "swapped": True,
                        "size_bytes": ov_path.stat().st_size,
                        "sha256": swap["override_sha256"],
                    }

    candidate = _disk_bundle_path(asset_dir, bundle_hash)
    exists = candidate.exists() and candidate.is_file()
    return {
        "query": asset_hash_or_name,
        "meta": meta,
        "local_path": str(candidate) if exists else None,
        "exists": exists,
        "swapped": False,
        "size_bytes": candidate.stat().st_size if exists else 0,
        "sha256": _sha256_file(candidate) if exists else None,
    }


def list_swaps(db_path: Path) -> list[dict[str, Any]]:
    with db_session(db_path) as conn:
        rows = conn.execute("SELECT * FROM asset_swaps ORDER BY updated_at DESC").fetchall()
        return [dict(r) for r in rows]


def swap_asset(
    db_path: Path,
    master: MasterDataStore,
    asset_dir: Path,
    override_dir: Path,
    backup_dir: Path,
    asset_hash_or_name: str,
    file_bytes: bytes,
    apply_to_disk: bool = True,
    actor: str = "admin",
) -> dict[str, Any]:
    meta = master.lookup_asset(asset_hash_or_name)
    bundle_hash = meta["h"] if meta else asset_hash_or_name
    asset_name = meta["n"] if meta else asset_hash_or_name
    category = meta["m"] if meta else "custom"

    override_dir.mkdir(parents=True, exist_ok=True)
    backup_dir.mkdir(parents=True, exist_ok=True)
    override_path = override_dir / bundle_hash
    override_path.write_bytes(file_bytes)
    override_sha = _sha256_file(override_path)

    disk_path = _disk_bundle_path(asset_dir, bundle_hash)
    backup_path = backup_dir / f"{bundle_hash}.orig"
    orig_sha: str | None = None
    applied = 0

    if apply_to_disk and disk_path.exists() and disk_path.is_file():
        if not backup_path.exists():
            shutil.copy2(disk_path, backup_path)
        orig_sha = _sha256_file(backup_path)
        shutil.copy2(override_path, disk_path)
        applied = 1

    now = utc_now_iso()
    with db_session(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO asset_swaps
            (asset_hash, asset_name, category, override_path, backup_path, original_sha256, override_sha256, applied_to_disk, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                bundle_hash,
                asset_name,
                category,
                str(override_path),
                str(backup_path) if backup_path.exists() else None,
                orig_sha,
                override_sha,
                applied,
                now,
            ),
        )
        conn.execute(
            """
            INSERT INTO config_audit_log (actor, action, target_key, old_value, new_value, created_at)
            VALUES (?, 'swap_asset', ?, ?, ?, ?)
            """,
            (actor, asset_name, orig_sha, override_sha, now),
        )
        row = conn.execute(
            "SELECT * FROM asset_swaps WHERE asset_hash = ?",
            (bundle_hash,),
        ).fetchone()
        return dict(row)


def restore_asset(
    db_path: Path,
    asset_dir: Path,
    asset_hash: str,
    actor: str = "admin",
) -> dict[str, Any]:
    now = utc_now_iso()
    with db_session(db_path) as conn:
        swap = conn.execute(
            "SELECT * FROM asset_swaps WHERE asset_hash = ?",
            (asset_hash,),
        ).fetchone()
        if swap is None:
            raise KeyError(f"No active swap for asset_hash: {asset_hash}")

        if swap["applied_to_disk"] and swap["backup_path"]:
            bkp = Path(swap["backup_path"])
            disk_path = _disk_bundle_path(asset_dir, asset_hash)
            if bkp.exists():
                disk_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(bkp, disk_path)

        ov = Path(swap["override_path"])
        if ov.exists():
            ov.unlink()

        conn.execute("DELETE FROM asset_swaps WHERE asset_hash = ?", (asset_hash,))
        conn.execute(
            """
            INSERT INTO config_audit_log (actor, action, target_key, old_value, new_value, created_at)
            VALUES (?, 'restore_asset', ?, ?, 'restored', ?)
            """,
            (actor, swap["asset_name"], swap["override_sha256"], now),
        )
        return {"status": "restored", "asset_hash": asset_hash, "asset_name": swap["asset_name"]}


def playable_gacha_ids(master: MasterDataStore, asset_dir: Path) -> set[int]:
    """Banner ids whose movie files are all in the game's dat folder.

    Earlier builds copied another banner's movie over missing ones. Such a copy (wrong size for the manifest AND
    byte-identical to another movie) is renamed to *.bad and counts as missing.
    """
    rows = master.gacha_movies()
    files = {r["h"]: _disk_bundle_path(asset_dir, r["h"]) for r in rows}
    expected = {r["h"]: r["l"] for r in rows}  # from the same query: lookup_asset() scans the whole manifest each call
    sizes = {h: f.stat().st_size for h, f in files.items() if f.is_file()}
    fakes = [
        h for h, size in sizes.items()
        if size != expected[h]
        and any(o != h and s == size and filecmp.cmp(files[h], files[o], shallow=False) for o, s in sizes.items())
    ]
    for h in fakes:
        files[h].replace(files[h].with_name(h + ".bad"))
        del sizes[h]
    ok: dict[int, bool] = {}
    for r in rows:
        g = r["g"]
        ok[g] = ok.get(g, True) and sizes.get(r["h"], 0) == (expected[r["h"]] or sizes.get(r["h"], 0) or -1)
    return {g for g, good in ok.items() if good}


def banner_missing(master: MasterDataStore, asset_dir: Path, banner_ids: list[int]) -> dict[int, list[str]]:
    """{banner id: manifest names whose file is absent or the wrong size in dat}; banners with nothing missing are left out."""
    wanted = set(banner_ids)
    out: dict[int, list[str]] = {}
    for r in master.gacha_movies():
        if r["g"] not in wanted:
            continue
        f = _disk_bundle_path(asset_dir, r["h"])
        if not f.is_file() or (r["l"] and f.stat().st_size != r["l"]):
            out.setdefault(r["g"], []).append(r["n"])
    return out
