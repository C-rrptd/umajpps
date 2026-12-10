"""Local asset manifest, bundle resolver, and real-time asset swapper."""

from __future__ import annotations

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


def _local_file(asset_dir: Path, cache_dir: Path, h: str) -> Path | None:
    p = _disk_bundle_path(asset_dir, h)
    if p.is_file() and p.stat().st_size > 0:
        return p
    return next((c for c in cache_dir.rglob(h) if c.is_file() and c.stat().st_size > 0), None) if cache_dir.is_dir() else None


def gacha_movie_donor(master: MasterDataStore, asset_dir: Path, cache_dir: Path, skip_hash: str = "") -> Path | None:
    """Newest-banner gacha intro movie that exists locally (Persistent/dat or the CDN cache)."""
    for m in master.gacha_movies():
        if m["h"] != skip_hash and (f := _local_file(asset_dir, cache_dir, m["h"])):
            return f
    return None


def fill_gacha_movies(master: MasterDataStore, asset_dir: Path, cache_dir: Path, gacha_ids: list[int]) -> int:
    """Banner whose movie file is missing locally: put a donor movie at its path so the client plays something instead of hanging."""
    movies = master.gacha_movies()
    done = 0
    for m in movies:
        if not any(f"movie/m/gacha/{g}/" in m["n"] for g in gacha_ids) or _local_file(asset_dir, cache_dir, m["h"]):
            continue
        donor = gacha_movie_donor(master, asset_dir, cache_dir, m["h"])
        if donor and asset_dir.is_dir():
            dst = asset_dir / m["h"][:2] / m["h"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(donor, dst)
            done += 1
    return done
