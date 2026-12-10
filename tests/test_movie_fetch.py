"""gacha/index downloads missing banner movies from the CDN into dat instead of dropping the banner."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient

from server.config import Settings
from server.main import create_app
from server.services import movie_fetch


def _client(tmp: Path, cdn_version: str = "10021450") -> TestClient:
    meta = tmp / "meta.sqlite"
    con = sqlite3.connect(meta)
    con.execute("CREATE TABLE a (i INTEGER, n TEXT, d TEXT, g INTEGER, l INTEGER, c INTEGER, h TEXT, m TEXT, k INTEGER, s INTEGER)")
    con.execute("CREATE TABLE c (n TEXT, h TEXT)")
    con.execute("INSERT INTO a VALUES (0, 'movie/m/gacha/222/gacha_222_1.usm', NULL, 0, 5, 0, 'AB123', 'movie', 0, 0)")
    con.commit()
    con.close()
    dat = tmp / "dat"
    dat.mkdir()
    cfg = Settings(db_path=tmp / "t.db", backup_dir=tmp / "b", asset_override_dir=tmp / "o", asset_backup_dir=tmp / "ab",
                   master_mdb_path=tmp / "none.mdb", meta_sqlite_path=meta, asset_dir=dat, cdn_version=cdn_version)
    return TestClient(create_app(cfg))


def _ids(c: TestClient) -> list[int]:
    return [g["id"] for g in c.post("/umamusume/gacha/index", json={"viewer_id": 1}).json()["data"]["gacha_info_list"]]


def _reset() -> None:
    movie_fetch._status.clear()
    movie_fetch._queue.clear()


def test_missing_movie_is_fetched_into_dat(tmp_path: Path, monkeypatch) -> None:
    _reset()
    urls: list[str] = []
    monkeypatch.setattr(movie_fetch, "_get", lambda url: urls.append(url) or b"12345")
    with _client(tmp_path) as c:
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "222"})
        _ids(c)  # queues the download, never blocks
        assert movie_fetch.wait_for(["AB123"], 5)
        assert _ids(c) == [222]
        assert (tmp_path / "dat" / "AB" / "AB123").read_bytes() == b"12345"
        assert urls[0].endswith("/dl/resources/Generic/AB/AB123")


def test_wrong_size_download_is_never_written(tmp_path: Path, monkeypatch) -> None:
    _reset()
    monkeypatch.setattr(movie_fetch, "_get", lambda url: b"123")  # manifest says 5 bytes
    with _client(tmp_path) as c:
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "222"})
        _ids(c)  # must not crash; the banner is simply not playable yet
        assert not (tmp_path / "dat" / "AB" / "AB123").exists()


def test_movies_fetched_without_cdn_version(tmp_path: Path, monkeypatch) -> None:
    """Movie paths are hash-addressed: no UMAPS_CDN_VERSION needed. Gating on it left banners movie-less -> kicked to title."""
    _reset()
    monkeypatch.setattr(movie_fetch, "_get", lambda url: b"12345")
    with _client(tmp_path, cdn_version="") as c:
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "222"})
        _ids(c)
        assert movie_fetch.wait_for(["AB123"], 5)
        assert _ids(c) == [222]
        assert (tmp_path / "dat" / "AB" / "AB123").read_bytes() == b"12345"


def test_dl_resources_proxied_without_cdn_version(tmp_path: Path, monkeypatch) -> None:
    """Client movie/bundle downloads arrive at /dl/resources/<folder>/<xx>/<hash> (Tempest hook): proxy them without a version."""
    import httpx

    seen = []

    async def fake_get(self, url, params=None):
        seen.append(url)
        return httpx.Response(200, content=b"mov")

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)
    with _client(tmp_path, cdn_version="") as c:
        r = c.get("/dl/resources/Generic/ZZ/ZZ999")
        assert r.status_code == 200 and r.content == b"mov"
        assert seen == ["https://prd-storage-game-umamusume.akamaized.net/dl/resources/Generic/ZZ/ZZ999"]
        assert c.get("/dl/00000000/manifests/x").status_code == 404


def test_announce_movie_is_fetched_too(tmp_path: Path, monkeypatch) -> None:
    """The gacha top also plays movie/m/announce/announce_<id>_*.usm; missing -> "video load failed -> title"."""
    _reset()
    monkeypatch.setattr(movie_fetch, "_get", lambda url: b"12345" if url.endswith("AB123") else b"123")
    with _client(tmp_path) as c:
        con = sqlite3.connect(tmp_path / "meta.sqlite")
        con.execute("INSERT INTO a VALUES (0, 'movie/m/announce/announce_0000222_1_1.usm', NULL, 0, 3, 0, 'CD456', 'movie', 0, 0)")
        con.commit()
        con.close()
        c.put("/admin/api/variables/gacha.active_banner_id", json={"value": "222"})
        _ids(c)
        assert movie_fetch.wait_for(["AB123", "CD456"], 5)
        assert _ids(c) == [222]
        assert (tmp_path / "dat" / "CD" / "CD456").read_bytes() == b"123"
