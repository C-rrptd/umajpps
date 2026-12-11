"""FastAPI entrypoint for Umamusume JP Private Server."""

from __future__ import annotations

import asyncio
import contextvars
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse
import httpx

from server.admin.routes import build_admin_router
from server.codec import decode_request, encode_response
from server.config import Settings, get_settings
from server.db import db_session, init_db
from server.master_data import MasterDataStore
from server.models import wrap_response
from server import jp_schema, schema
from server.services import assets, auth, gacha, player, race, training
from server.services import career_prep, decks, items, jp_features, live_swap, movie_fetch, readstate, stubs, veterans
from server.services import upgrades
from server.services.variables import get_variable, seed_default_variables


jp_features.HANDLERS.update(upgrades.HANDLERS)  # card/item upgrade + sell endpoints
_ENDPOINT: contextvars.ContextVar[str] = contextvars.ContextVar("umaps_endpoint", default="")
_NO_CONFORM = ("tool/",)  # auth/bootstrap replies stay exactly as built


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        init_db(cfg.db_path)
        seed_default_variables(cfg.db_path)
        yield

    app = FastAPI(title="Umamusume JP Private Server", version="0.1.0", lifespan=lifespan)
    app.state.settings = cfg
    app.state.master = MasterDataStore(cfg.master_mdb_path, cfg.meta_sqlite_path)
    app.state.res_ver = cfg.resource_version
    app.include_router(build_admin_router())

    def _append_log(entry: str) -> None:
        for target in (
            cfg.db_path.parent / "server_requests.log",
            Path("C:/Users/C_rrptd/Desktop/umamusume_traffic.log"),
        ):
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                with target.open("a", encoding="utf-8") as f:
                    f.write(entry)
            except Exception:
                pass

    @app.middleware("http")
    async def log_requests(request: Request, call_next):
        import json
        from datetime import datetime, timezone
        import msgpack

        raw_req = await request.body()
        req_ct = request.headers.get("content-type", "")
        # Cache body on request._body so route handlers can still read await request.body()
        request._body = raw_req

        # Version match: adopt the client's own RES-VER so server never disagrees with it.
        # ponytail: a client that always sends 00000000 keeps the last learned/env value.
        hdr_ver = (request.headers.get("res-ver") or "").strip()
        if hdr_ver and hdr_ver.strip("0") and request.url.path.startswith("/umamusume"):
            app.state.res_ver = hdr_ver

        try:
            response = await call_next(request)
        except Exception:
            # a raising handler never reached the log below, so crashes (HTTP 500 -> "Communication error") were invisible
            import traceback

            _append_log(
                f"[{datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M:%S.%f')[:-3]}] "
                f"{request.method} {request.url.path} -> EXCEPTION\n{traceback.format_exc()}"
            )
            raise

        # Capture response body for logging
        resp_body = getattr(response, "body", None)
        if resp_body is None and hasattr(response, "body_iterator"):
            chunks = [chunk async for chunk in response.body_iterator]
            resp_body = b"".join(chunks)
            from starlette.responses import Response as StarletteResponse
            response = StarletteResponse(
                content=resp_body,
                status_code=response.status_code,
                headers=dict(response.headers),
                media_type=response.media_type,
            )

        def _preview(data: bytes | None, ct: str) -> str:
            if not data:
                return "<empty>"
            try:
                if "json" in ct.lower() or data.lstrip().startswith((b"{", b"[")):
                    return json.dumps(json.loads(data.decode("utf-8")), ensure_ascii=False)[:1500]
                if "msgpack" in ct.lower() or data[0] >= 0x80:
                    return json.dumps(msgpack.unpackb(data, raw=False), ensure_ascii=False, default=str)[:1500]
            except Exception:
                pass
            return f"<binary {len(data)}B hex={data[:48].hex()}>"

        ts = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        hdrs = {k: v for k, v in request.headers.items() if k.lower() not in ("host", "accept-encoding", "connection")}
        entry = (
            f"[{ts}] {request.method} {request.url.path} -> {response.status_code}\n"
            f"  HDRS: {json.dumps(hdrs, ensure_ascii=False)}\n"
            f"  SEND ({len(raw_req)}B, ct={req_ct}): {_preview(raw_req, req_ct)}\n"
            f"  RECV ({len(resp_body or b'')}B, ct={response.media_type or ''}): {_preview(resp_body, response.media_type or '')}\n"
        )
        _append_log(entry)
        return response

    async def _parse(request: Request) -> tuple[dict[str, Any], str]:
        raw = await request.body()
        ct = request.headers.get("content-type", "")
        parsed, fmt = decode_request(raw, content_type=ct)
        _ENDPOINT.set(request.url.path.removeprefix("/umamusume").strip("/"))
        # Admin "Play as": every endpoint must act on the account load/index showed, not the id the client sent.
        active = int(get_variable(cfg.db_path, "account.active_viewer_id"))
        if active > 0:
            parsed["viewer_id"] = active
        try:
            log_file = cfg.db_path.parent / "server_requests.log"
            with log_file.open("a", encoding="utf-8") as f:
                f.write(f"  REQ {request.url.path} fmt={fmt} keys={list(parsed.keys())[:10]}\n")
        except Exception:
            pass
        return parsed, fmt

    def _reply(
        viewer_id: int,
        sid: str,
        data: dict[str, Any],
        fmt: str,
        result_code: int = 1,
        error_message: str = "",
    ) -> Response:
        ep = _ENDPOINT.get()
        if result_code == 1 and ep and not ep.startswith(_NO_CONFORM):
            data = jp_schema.conform(ep, data)  # real JP reply shape: no missing fields, no null where the client wants an object
        payload = wrap_response(
            viewer_id=viewer_id,
            sid=sid,
            resource_version=app.state.res_ver,
            data=data,
            result_code=result_code,
            error_message=error_message,
        )
        body, media_type = encode_response(payload, fmt=fmt)
        return Response(content=body, media_type=media_type)

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {"status": "ok", "master": app.state.master.get_summary()}

    @app.post("/umamusume/tool/pre_signup")
    @app.post("/tool/pre_signup")
    async def tool_pre_signup(request: Request) -> Response:
        req, fmt = await _parse(request)
        return _reply(int(req.get("viewer_id", 0)), "", auth.pre_signup(), fmt)

    @app.post("/umamusume/tool/signup")
    @app.post("/tool/signup")
    async def tool_signup(request: Request) -> Response:
        req, fmt = await _parse(request)
        res = auth.signup(cfg.db_path, udid=req.get("device_id"), name=req.get("name", "Trainer"))
        return _reply(res["viewer_id"], res["sid"], {"auth_key": res["auth_key"]}, fmt)

    # shortcut: client sends tutorial steps 100/110/120/..., so 100 is mid-tutorial. 1000 is a guessed "finished" value, confirm against dump.cs.
    TUTORIAL_DONE_STEP = 1000

    def _force_tutorial_done(vid: int) -> None:
        with db_session(cfg.db_path) as conn:
            conn.execute(
                "UPDATE accounts SET tutorial_step = ? WHERE viewer_id = ? AND tutorial_step < ?",
                (TUTORIAL_DONE_STEP, vid, TUTORIAL_DONE_STEP),
            )

    def _tutorial_step(vid: int) -> int:
        with db_session(cfg.db_path) as conn:
            row = conn.execute("SELECT tutorial_step FROM accounts WHERE viewer_id = ?", (vid,)).fetchone()
        return int(row["tutorial_step"]) if row else 0

    @app.post("/umamusume/tool/start_session")
    @app.post("/tool/start_session")
    async def tool_start_session(request: Request) -> Response:
        req, fmt = await _parse(request)
        client_res_ver = app.state.res_ver
        active_vid = int(get_variable(cfg.db_path, "account.active_viewer_id"))
        target_vid = active_vid if active_vid > 0 else req.get("viewer_id")
        session = auth.login(
            cfg.db_path,
            viewer_id=target_vid,
            udid=None if active_vid > 0 else req.get("device_id"),
        )
        _force_tutorial_done(session["viewer_id"])
        payload = wrap_response(
            viewer_id=session["viewer_id"],
            sid=session["sid"],
            resource_version=client_res_ver,
            data={
                "is_tutorial": _tutorial_step(session["viewer_id"]) < TUTORIAL_DONE_STEP,
                "resource_version": client_res_ver,
                "attest": False,
                "nonce": session["sid"],
                "terms_updated": False,
                "auth_key": session["auth_key"],
            },
        )
        body, media_type = encode_response(payload, fmt=fmt)
        return Response(content=body, media_type=media_type)

    @app.post("/umamusume/tool/login")
    @app.post("/umamusume/login")
    @app.post("/login")
    async def do_login(request: Request) -> Response:
        req, fmt = await _parse(request)
        session = auth.login(
            cfg.db_path,
            viewer_id=req.get("viewer_id"),
            udid=req.get("device_id"),
        )
        snap = player.get_player_snapshot(cfg.db_path, session["viewer_id"], app.state.res_ver, app.state.master)
        snap.update(readstate.load(cfg.db_path, session["viewer_id"]))
        return _reply(session["viewer_id"], session["sid"], snap, fmt)

    @app.post("/umamusume/load/index")
    @app.post("/load/index")
    async def load_index(request: Request) -> Response:
        req, fmt = await _parse(request)
        active_vid = int(get_variable(cfg.db_path, "account.active_viewer_id"))
        vid = active_vid if active_vid > 0 else int(req.get("viewer_id", 0))
        hdr_sid = request.headers.get("sid") or req.get("sid", "")
        if vid <= 0:
            session = auth.login(cfg.db_path, udid=req.get("device_id"))
            vid = session["viewer_id"]
            sid = session["sid"]
        else:
            sid = hdr_sid
        _force_tutorial_done(vid)
        snap = player.get_player_snapshot(cfg.db_path, vid, app.state.res_ver, app.state.master)
        snap.update(readstate.load(cfg.db_path, vid))
        # same rule as gacha/index: never advertise a banner whose movie is not in dat ("no movie" error)
        m = app.state.master
        if snap.get("gacha_banner_info") and cfg.asset_dir.is_dir() and m.gacha_movie_ids():
            playable = assets.playable_gacha_ids(m, cfg.asset_dir)
            snap["gacha_banner_info"] = [b for b in snap["gacha_banner_info"] if b["id"] in playable]
        return _reply(vid, sid, snap, fmt)

    def _full(endpoint: str, data: dict) -> dict:
        """Fill every field the client expects (from data/response_schema.json) that a hand-written reply left out."""
        return schema.merge(data, schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json"))

    @app.post("/umamusume/read_info/index")
    @app.post("/read_info/index")
    async def read_info_index(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req.get("viewer_id") or request.headers.get("viewerid") or 0)
        readstate.record(cfg.db_path, vid, req)
        return _reply(vid, req.get("sid", ""), _full("read_info/index", readstate.load(cfg.db_path, vid)), fmt)

    @app.post("/umamusume/present/index")
    @app.post("/present/index")
    async def present_index(request: Request) -> Response:
        req, fmt = await _parse(request)
        return _reply(int(req.get("viewer_id", 0)), req.get("sid", ""), _full("present/index", {"present_array": [], "no_receive_count": 0}), fmt)

    @app.post("/umamusume/mission/index")
    @app.post("/mission/index")
    async def mission_index(request: Request) -> Response:
        req, fmt = await _parse(request)
        return _reply(int(req.get("viewer_id", 0)), req.get("sid", ""), _full("mission/index", {"mission_array": []}), fmt)

    @app.post("/umamusume/gacha/load")
    @app.post("/gacha/load")
    @app.post("/umamusume/gacha/index")
    @app.post("/gacha/index")
    async def gacha_load(request: Request) -> Response:
        import time

        req, fmt = await _parse(request)
        schema_path = cfg.db_path.parent / "response_schema.json"
        chosen = int(get_variable(cfg.db_path, "gacha.active_banner_id"))
        m = app.state.master
        now = int(time.time())
        # Admin pick + admin extras + every running banner (chara/support/paid) whose intro movie is in the manifest.
        running = [] if gacha.get_flag(cfg.db_path, gacha.EXCLUSIVE_KEY) and chosen > 0 else m.running_gacha_with_movie(now, 100)
        want = list(dict.fromkeys(([chosen] if chosen > 0 else []) + gacha.get_extra_ids(cfg.db_path) + running))
        hidden = set(gacha.get_extra_ids(cfg.db_path, gacha.HIDDEN_KEY))
        want = [i for i in want if i not in hidden]
        movies = m.gacha_movie_ids()
        # A banner without a movie ends in "video load failed -> back to title" the moment the client switches to it: never list one
        # next to a banner that works. If none has a movie, list only the first (nothing to switch to).
        ids = ([i for i in want if i in movies] or want[:1]) if movies else want
        if not ids:  # no running-banner data: newest chara/support banner, movie one first
            cands = [i for i in (m.latest_gacha_id(1, now), m.latest_gacha_id(2, now)) if i]
            ids = [next((i for i in cands if i in movies), None) or (cands[0] if cands else 1)]
        stamp = m.stampsheet_gacha_ids() | m.ticket_gacha_ids()  # also drops admin "extra" ticket banners, which bypass the type filters above
        ids = [i for i in ids if i not in stamp]
        if cfg.cdn_host and cfg.asset_dir.is_dir() and movies:
            # Fetch missing banner movies from the CDN into dat in the background (hash-addressed, no CDN version needed).
            # Never wait here: tens of MB outlast the client's request timeout -> "Communication error". Banners whose
            # movies are still downloading are left out below and show up on the next visit.
            movie_fetch.ensure(m, cfg.asset_dir, cfg.cdn_host, ids)
        if cfg.asset_dir.is_dir() and movies:  # list only banners the client can actually play
            playable = assets.playable_gacha_ids(m, cfg.asset_dir) - stamp
            # fallback stays on regular types: ticket/free banners hang the client
            # movie in manifest but file not on disk fails the same way: nothing playable -> one banner only, no switching
            ids = [i for i in ids if i in playable] or sorted(playable & m.regular_gacha_ids(), reverse=True) or ids[:1]
        ids = ids[:10] or [i for i in (m.latest_gacha_id(1, now), m.latest_gacha_id(2, now)) if i] or [1]  # an empty list crashes the client
        if cfg.asset_dir.is_dir() and movies:  # WARNING level on purpose: uvicorn shows it, and it names the exact file the client will fail on
            gaps = assets.banner_missing(m, cfg.asset_dir, ids)
            logging.getLogger("umaps.banners").warning("gacha/index lists %s; missing in dat: %s", ids, gaps or "nothing")
        base = schema.response_for("gacha/load", schema_path) or {}
        tmpl = schema.default_of("Gallop.GachaInfoList", schema_path) or {}
        base["gacha_info_list"] = [{**tmpl, "id": gid, "is_daily_draw_end": 0} for gid in ids]
        return _reply(
            int(req.get("viewer_id", 0)),
            request.headers.get("sid") or req.get("sid", ""),
            base,
            fmt,
        )

    @app.post("/umamusume/support_card/get_extend_master_info")
    @app.post("/support_card/get_extend_master_info")
    async def support_card_extend_master(request: Request) -> Response:
        req, fmt = await _parse(request)
        return _reply(
            int(req.get("viewer_id", 0)),
            request.headers.get("sid") or req.get("sid", ""),
            {"event_skill_info_array": [], "skill_filter_info_array": []},
            fmt,
        )

    @app.post("/umamusume/gacha/exec")
    @app.post("/gacha/exec")
    async def gacha_exec(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req["viewer_id"])
        res = gacha.exec_gacha(
            cfg.db_path,
            app.state.master,
            viewer_id=vid,
            gacha_id=int(req.get("gacha_id", 1)),
            draw_num=int(req.get("draw_num", 10)),
            seed=req.get("seed"),
        )
        res = schema.merge(res, schema.response_for("gacha/exec", cfg.db_path.parent / "response_schema.json"))
        return _reply(vid, req.get("sid", ""), res, fmt)

    @app.post("/umamusume/single_mode/start")
    @app.post("/single_mode/start")
    async def single_mode_start(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req["viewer_id"])
        common = req.get("start_chara") or req.get("single_mode_start_request_common") or req  # the JP client nests the pick under start_chara
        res = training.start_run(
            cfg.db_path,
            viewer_id=vid,
            card_id=int(common.get("card_id", 100101)),
            scenario_id=int(common.get("scenario_id", 1)),
            seed=int(common.get("seed", cfg.default_seed)),
            start=common,
            master=app.state.master,
        )
        return _reply(vid, req.get("sid", ""), _full("single_mode/start", res), fmt)

    @app.post("/umamusume/single_mode/load")
    @app.post("/single_mode/load")
    async def single_mode_load(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = _vid(req)
        res = training.load_run(cfg.db_path, vid, app.state.master) or {}
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), _full("single_mode/load", res), fmt)

    @app.post("/umamusume/support_card_deck/change_party")
    @app.post("/support_card_deck/change_party")
    async def deck_change_party(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = _vid(req)
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), decks.change_party(cfg.db_path, vid, req), fmt)

    @app.post("/umamusume/support_card_deck/change_name")
    @app.post("/support_card_deck/change_name")
    async def deck_change_name(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = _vid(req)
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), decks.change_name(cfg.db_path, vid, req), fmt)

    @app.post("/umamusume/support_card_deck/index")
    @app.post("/support_card_deck/index")
    async def deck_index(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = _vid(req)
        lenders = career_prep.friend_support(cfg.db_path, vid, app.state.master, cfg.db_path.parent / "response_schema.json")
        lenders["rental_support_card_info"] = {"rental_num": 0, "campaign_rental_support_data_id": 0}
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), lenders, fmt)

    @app.post("/umamusume/single_mode/exec_command")
    @app.post("/single_mode/exec_command")
    async def single_mode_exec_command(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req["viewer_id"])
        common = req.get("single_mode_exec_command_request_common", req)
        res = training.exec_command(
            cfg.db_path,
            viewer_id=vid,
            single_mode_chara_id=int(common.get("single_mode_chara_id") or 0),
            command_id=int(common["command_id"]),
            master=app.state.master,
        )
        return _reply(vid, req.get("sid", ""), res, fmt)

    @app.post("/umamusume/single_mode/race_sim")
    @app.post("/single_mode/race_sim")
    async def single_mode_race_sim(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req["viewer_id"])
        res = race.simulate_race(
            cfg.db_path,
            viewer_id=vid,
            single_mode_chara_id=int(req["single_mode_chara_id"]),
            race_program_id=int(req.get("race_program_id", 1001)),
            seed=req.get("seed"),
        )
        return _reply(vid, req.get("sid", ""), res, fmt)

    @app.post("/umamusume/single_mode/finish")
    @app.post("/single_mode/finish")
    async def single_mode_finish(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req["viewer_id"])
        res = training.finish_run(
            cfg.db_path,
            viewer_id=vid,
            single_mode_chara_id=int(req["single_mode_chara_id"]),
        )
        return _reply(vid, req.get("sid", ""), res, fmt)

    @app.post("/umamusume/user/change_name")
    @app.post("/user/change_name")
    async def user_change_name(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req.get("viewer_id", 0)) or int(get_variable(cfg.db_path, "account.active_viewer_id"))
        name = str(req.get("name", "")).strip()[:16] or "Trainer"
        from server.db import db_session

        with db_session(cfg.db_path) as conn:
            conn.execute("UPDATE accounts SET name = ? WHERE viewer_id = ?", (name, vid))
        snap = player.get_player_snapshot(cfg.db_path, vid, app.state.res_ver, app.state.master)
        return _reply(vid, str(req.get("sid", "")), {"user_info": snap["user_info"]}, fmt)

    @app.get("/dl/{asset_path:path}")
    async def serve_asset(asset_path: str, request: Request) -> Response:
        info = assets.resolve_local_asset(
            app.state.master,
            cfg.asset_dir,
            asset_path.split("/")[-1],
            db_path=cfg.db_path,
        )
        meta = info.get("meta")
        if meta:
            if not hasattr(app.state, "charas"):
                app.state.charas = app.state.master._names(6)
            live_swap.note_seen(meta["n"], app.state.charas)
            new_name = live_swap.rewrite_name(meta["n"], live_swap.get_swaps(cfg.db_path))
            if new_name != meta["n"]:
                alt = assets.resolve_local_asset(app.state.master, cfg.asset_dir, new_name, db_path=cfg.db_path)
                if alt["exists"] and alt["local_path"] and alt["size_bytes"] > 0:
                    return FileResponse(alt["local_path"])
        # shortcut: 0-byte local bundle (truncated download) is treated as missing so CDN proxy can refill it
        if info["exists"] and info["local_path"] and info["size_bytes"] > 0:
            return FileResponse(info["local_path"])
        # shortcut: manifests stay 404 (the hook forces manifest sync); only bundles are proxied from the CDN.
        if "/manifests/" in f"/{asset_path}":
            raise HTTPException(status_code=404, detail="Manifest not proxied")
        # Proxy + cache from the real CDN. resources/<folder>/<xx>/<hash> (bundles, movies, sound) is hash-addressed and
        # needs no version; only a version-prefixed path needs UMAPS_CDN_VERSION to swap the fake segment for the real one.
        parts = asset_path.split("/")
        if parts and parts[0] == app.state.res_ver:
            if not cfg.cdn_version:
                raise HTTPException(status_code=404, detail="Local asset not found (set UMAPS_CDN_VERSION to proxy versioned paths)")
            parts[0] = cfg.cdn_version
        rel = "/".join(parts)
        cache = cfg.db_path.parent / "dl_cache" / rel
        if cache.is_file() and cache.stat().st_size > 0:
            return FileResponse(cache)
        url = f"{cfg.cdn_host}/dl/{rel}"
        r = None
        # "Download all data" fires thousands of requests; one slow or dropped CDN reply must not abort the whole run.
        async with httpx.AsyncClient(timeout=180, follow_redirects=True) as c:
            for attempt in range(3):
                try:
                    r = await c.get(url, params=dict(request.query_params))
                except httpx.HTTPError:
                    r = None
                if r is not None and (r.status_code == 200 or r.status_code in (403, 404)):
                    break  # a real answer from the CDN: retrying will not change it
                await asyncio.sleep(1 + attempt)
        if r is None or r.status_code != 200:
            raise HTTPException(status_code=r.status_code if r else 502, detail=f"CDN fail: {url}")
        cache.parent.mkdir(parents=True, exist_ok=True)
        part = cache.with_name(cache.name + ".part")
        part.write_bytes(r.content)
        part.replace(cache)  # an interrupted write must not leave a truncated file that gets served forever
        return Response(content=r.content, media_type="application/octet-stream")

    def _vid(req: dict[str, Any]) -> int:
        """The account the client is shown (admin 'Play as'), else the id it sent."""
        active = int(get_variable(cfg.db_path, "account.active_viewer_id"))
        return active if active > 0 else int(req.get("viewer_id", 0))

    @app.post("/umamusume/item/use_recovery_item")
    @app.post("/item/use_recovery_item")
    async def item_use_recovery(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = _vid(req)
        res = items.use_recovery(cfg.db_path, vid, req)
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), _full("item/use_recovery_item", res), fmt)

    @app.post("/umamusume/tutorial/skip")
    @app.post("/tutorial/skip")
    async def tutorial_skip(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req.get("viewer_id", 0)) or int(get_variable(cfg.db_path, "account.active_viewer_id"))
        with db_session(cfg.db_path) as conn:
            conn.execute("UPDATE accounts SET tutorial_step = ? WHERE viewer_id = ?", (TUTORIAL_DONE_STEP, vid))
        snap = player.get_player_snapshot(cfg.db_path, vid, app.state.res_ver, app.state.master)
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), {"user_info": snap["user_info"]}, fmt)

    @app.post("/umamusume/tutorial/update_step")
    @app.post("/tutorial/update_step")
    async def tutorial_update_step(request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req.get("viewer_id", 0)) or int(get_variable(cfg.db_path, "account.active_viewer_id"))
        if "step" in req:  # client sends {"step": 110}, never lower the stored step
            with db_session(cfg.db_path) as conn:
                conn.execute("UPDATE accounts SET tutorial_step = MAX(tutorial_step, ?) WHERE viewer_id = ?", (int(req["step"]), vid))
        snap = player.get_player_snapshot(cfg.db_path, vid, app.state.res_ver, app.state.master)
        return _reply(vid, request.headers.get("sid") or str(req.get("sid", "")), {"user_info": snap["user_info"]}, fmt)

    @app.post("/umamusume/{endpoint:path}")
    async def catch_all_game_api(endpoint: str, request: Request) -> Response:
        req, fmt = await _parse(request)
        vid = int(req.get("viewer_id", 0))
        sid = request.headers.get("sid") or str(req.get("sid", ""))  # same as every explicit handler; the client sends it as a header
        if endpoint.startswith("user/"):
            # change_sex / change_comment / etc: client feeds the response to WorkUserData.SetUserData, so {} crashes it.
            vid = vid or int(get_variable(cfg.db_path, "account.active_viewer_id"))
            ui = player.get_player_snapshot(cfg.db_path, vid, app.state.res_ver, app.state.master)["user_info"]
            if "sex" in req:
                ui["sex"] = int(req["sex"])
            if "comment" in req:
                ui["comment"] = str(req["comment"])
            return _reply(vid, sid, {"user_info": ui}, fmt)
        # Order: pasted override (Endpoints tab) > schema defaults (client/dump_schema.py) > hand-guessed stub > {}.
        data = stubs.get_db_override(cfg.db_path, endpoint)
        family, _, call = endpoint.partition("/")
        # Each scenario has its own URL family (single_mode_onsen/start, single_mode_ramen/exec_command, ...). Without this
        # they got an all-zero default reply and the client stalled after the Start button.
        if data is None and family.startswith("single_mode") and call in ("start", "load", "exec_command"):
            if call == "start":
                common = req.get("start_chara") or req
                data = training.start_run(cfg.db_path, viewer_id=_vid(req), card_id=int(common.get("card_id", 100101)),
                                          scenario_id=int(common.get("scenario_id", 1)), seed=int(common.get("seed", cfg.default_seed)),
                                          start=common, master=app.state.master)
            elif call == "load":
                data = training.load_run(cfg.db_path, _vid(req), app.state.master) or {}
            else:
                data = training.exec_command(cfg.db_path, viewer_id=_vid(req), single_mode_chara_id=int(req.get("single_mode_chara_id") or 0),
                                             command_id=int(req["command_id"]), master=app.state.master)
        elif data is None and endpoint == "trained_chara/load":  # schema default is an empty list: it would wipe the parents
            data = schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json") or {}
            data["trained_chara_array"] = veterans.trained_chara_list(cfg.db_path, _vid(req), app.state.master)
        elif data is None and endpoint in jp_features.HANDLERS:
            try:
                data = jp_features.HANDLERS[endpoint](jp_features.Ctx(cfg.db_path, app.state.master, app.state.res_ver), _vid(req), req)
            except ValueError as exc:  # a refused action (name missing, already in a circle...): the client shows its generic error
                return _reply(vid, sid, {}, fmt, result_code=205, error_message=str(exc))
        elif data is None and endpoint.startswith("pre_single_mode/"):
            base = schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json") or {}
            data = career_prep.build(endpoint, cfg.db_path, app.state.master, _vid(req), base)
        elif data is None and endpoint in ("support_card/limit_break", "support_card/limit_break_item"):
            base = schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json") or {}
            try:
                data = items.limit_break_support(cfg.db_path, _vid(req), req, base, app.state.master)
            except ValueError as exc:
                return _reply(vid, sid, {}, fmt, result_code=205, error_message=str(exc))
        elif data is None and endpoint == "item/index":
            data = {"item_list": items.list_items(cfg.db_path, _vid(req))}
        elif data is None and endpoint in ("item/exchange", "item/exchange_multi"):
            base = schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json") or {}
            try:
                stubs.note_unhandled(cfg.db_path, endpoint, req)  # shows the request keys in the Endpoints tab
            except Exception:
                pass
            data = items.exchange(cfg.db_path, app.state.master, _vid(req), req, base)
        if data is None:
            try:
                stubs.note_unhandled(cfg.db_path, endpoint, req)
            except Exception:  # bookkeeping only (e.g. "database is locked"); the game still needs its ack
                pass
            data = schema.response_for(endpoint, cfg.db_path.parent / "response_schema.json")
            if data is None:
                data = stubs.KNOWN.get(endpoint, {})
        data = items.overlay(cfg.db_path, _vid(req), data, req)
        return _reply(vid, sid, data, fmt, result_code=1)

    return app


app = create_app()
