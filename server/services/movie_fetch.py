"""Download missing gacha banner movies from the real CDN into the game's dat folder.

gacha/index only lists banners whose movie files are in dat (a missing movie ends in "video load failed -> title").
Instead of shrinking the list, fetch the missing files in the background so every banner plays its own video.
Movie paths are hash-addressed, so no UMAPS_CDN_VERSION is needed; only network access to UMAPS_CDN_HOST.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from server.services.assets import _disk_bundle_path

log = logging.getLogger("umaps.movies")

PREFETCH_BANNERS = int(os.getenv("UMAPS_MOVIE_PREFETCH", "10"))  # gacha/index lists at most 10 banners, so fetch for all of them  # per gacha/index call; movies are tens of MB each
RETRY_AFTER = 600  # seconds before a failed file is tried again
# shortcut: movies are assumed platform-independent (Generic); the second folder is a fallback, unverified.
_FOLDERS = ("Generic", "Windows/assetbundles")

_lock = threading.Lock()
_status: dict[str, tuple[str, float]] = {}  # hash -> (queued | running | done | failed, time)
_errors: dict[str, str] = {}  # hash -> why the last attempt failed (shown by /admin/api/banners/diagnose)
_queue: list[tuple[str, int, Path, str]] = []
_worker: threading.Thread | None = None


def _hosts(host: str) -> list[str]:
    """The configured CDN host first, then its sibling: the JP server_list names a "-game-" (in-game) and an "-app-" resource host."""
    alt = host.replace("-game-", "-app-") if "-game-" in host else host.replace("-app-", "-game-")
    return list(dict.fromkeys([host, alt]))


def _from_proxy_cache(h: str, dest: Path, size: int) -> bool:
    """A movie the client already pulled through /dl lives in data/dl_cache; move it into dat instead of downloading it twice."""
    root = Path(os.getenv("UMAPS_DL_CACHE", str(Path(__file__).resolve().parents[2] / "data" / "dl_cache")))
    for folder in _FOLDERS:
        src = root / "resources" / folder / h[:2] / h
        if src.is_file() and src.stat().st_size > 0 and (not size or src.stat().st_size == size):
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(h + ".part")
            tmp.write_bytes(src.read_bytes())
            tmp.replace(dest)
            return True
    return False


_last_get_error = threading.local()


def _get(url: str) -> bytes | None:
    try:
        r = httpx.get(url, timeout=120, follow_redirects=True)
    except httpx.HTTPError as e:
        _last_get_error.v = f"{type(e).__name__}: {e}"
        return None
    _last_get_error.v = f"HTTP {r.status_code}"
    return r.content if r.status_code == 200 else None


def _download(h: str, size: int, asset_dir: Path, host: str) -> bool:
    dest = _disk_bundle_path(asset_dir, h)
    if _from_proxy_cache(h, dest, size):
        return True
    for base in _hosts(host):
        for folder in _FOLDERS:
            url = f"{base}/dl/resources/{folder}/{h[:2]}/{h}"
            data = _get(url)
            if not data or (size and len(data) != size):  # truncated or the wrong file: never write it into dat
                why = getattr(_last_get_error, "v", "no 200 reply") if not data else f"got {len(data)} bytes, manifest says {size}"
                _errors[h] = f"{url} -> {why}"
                log.warning("movie %s: %s -> %s", h, url, why)
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(h + ".part")
            tmp.write_bytes(data)
            tmp.replace(dest)
            _errors.pop(h, None)
            return True
    return False


def _run() -> None:
    global _worker
    while True:
        with _lock:
            if not _queue:
                _worker = None
                return
            h, size, asset_dir, host = _queue.pop(0)
            _status[h] = ("running", time.time())
        ok = False
        try:
            ok = _download(h, size, asset_dir, host)
        except OSError as e:
            _errors[h] = f"disk: {e}"
            log.warning("movie %s: %s", h, e)
        with _lock:
            _status[h] = ("done" if ok else "failed", time.time())
        # WARNING level on purpose: uvicorn installs no handler for this logger, so INFO never reaches the console and failures were silent.
        (log.info if ok else log.warning)("movie %s (%s bytes expected) -> %s", h, size, "downloaded" if ok else "FAILED on every CDN folder tried")


def ensure(master: Any, asset_dir: Path, host: str, banner_ids: list[int], limit: int | None = None) -> dict[int, list[str]]:
    """Queue every missing movie file of the first `limit` banners; returns {banner_id: [hash, ...]} still to arrive."""
    by_banner: dict[int, list[dict[str, Any]]] = {}
    for r in master.gacha_movies():
        by_banner.setdefault(r["g"], []).append(r)
    pending: dict[int, list[str]] = {}
    global _worker
    now = time.time()
    with _lock:
        for b in banner_ids[: PREFETCH_BANNERS if limit is None else limit]:
            for r in by_banner.get(b, []):
                f = _disk_bundle_path(asset_dir, r["h"])
                if f.is_file() and f.stat().st_size > 0 and (not r["l"] or f.stat().st_size == r["l"]):  # truncated file counts as missing
                    continue
                pending.setdefault(b, []).append(r["h"])
                state, ts = _status.get(r["h"], ("", 0.0))
                if state in ("queued", "running") or (state == "failed" and now - ts < RETRY_AFTER):
                    continue
                _status[r["h"]] = ("queued", now)
                _queue.append((r["h"], int(r["l"] or 0), asset_dir, host))
        if _queue and _worker is None:
            _worker = threading.Thread(target=_run, name="movie-fetch", daemon=True)
            _worker.start()
    return pending


def wait_for(hashes: list[str], timeout: float) -> bool:
    """Block until every hash is downloaded (True), one failed, or the timeout passes (False)."""
    end = time.time() + timeout
    while time.time() < end:
        with _lock:
            states = [_status.get(h, ("", 0.0))[0] for h in hashes]
        if all(s == "done" for s in states):
            return True
        if any(s == "failed" for s in states):
            return False
        time.sleep(0.25)
    return False


def state_of(h: str) -> dict[str, Any]:
    """Download state of one file hash for the admin diagnose/prefetch views."""
    with _lock:
        state, ts = _status.get(h, ("", 0.0))
    return {"state": state or "idle", "error": _errors.get(h, "")}


def prefetch_summary(hashes: list[str]) -> dict[str, int]:
    with _lock:
        states = [_status.get(h, ("", 0.0))[0] for h in hashes]
    return {k: states.count(k) for k in ("queued", "running", "done", "failed")} | {"total": len(hashes)}
