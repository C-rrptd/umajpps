"""Admin API and HTML dashboard routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from server.db import backup_db, db_session, restore_db, utc_now_iso
from server.services import assets, gacha, items, live_swap, player, stubs, variables
from server.services import pieces as pieces_svc

TEMPLATE_PATH = Path(__file__).parent / "templates" / "dashboard.html"


class VariableUpdateBody(BaseModel):
    value: str
    actor: str = "admin"


class CurrencyUpdateBody(BaseModel):
    coin: int | None = None
    fcoin: int | None = None
    tp: int | None = None
    actor: str = "admin"


class GrantCharaBody(BaseModel):
    chara_id: int = 0  # 0 with all=true
    all: bool = False


class GrantSupportBody(BaseModel):
    all: bool = True  # grant every support card the account lacks
    mlb: bool = True  # then limit-break every owned support card to MLB


class GrantCardBody(BaseModel):
    card_id: int
    rarity: int = 3
    mlb: bool = True  # support cards: give (or raise an owned one to) max limit break; false = plain card / one limit break per duplicate
    actor: str = "admin"


class RestoreBody(BaseModel):
    filename: str


class ItemBody(BaseModel):
    item_id: int
    amount: int
    mode: str = "set"


class GoldBody(BaseModel):
    amount: int


class SlotsBody(BaseModel):
    slots: list[int]
    change_all: bool = False
    kind: str = "trainee"  # "trainee" | "support"


class SwapBody(BaseModel):
    from_id: int
    to_id: int


class OverrideBody(BaseModel):
    endpoint: str
    response_json: str


def build_admin_router() -> APIRouter:
    router = APIRouter(prefix="/admin", tags=["admin"])

    @router.get("", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        return HTMLResponse(TEMPLATE_PATH.read_text(encoding="utf-8"))

    @router.get("/api/overview")
    def overview(request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        master = request.app.state.master
        backups = sorted(
            [p.name for p in settings.backup_dir.glob("*.db")],
            reverse=True,
        )
        movies = master.gacha_movie_ids()
        return {
            "accounts": player.list_accounts(settings.db_path),
            "active_viewer_id": int(variables.get_variable(settings.db_path, "account.active_viewer_id")),
            "active_banner_id": int(variables.get_variable(settings.db_path, "gacha.active_banner_id")),
            "extra_banner_ids": gacha.get_extra_ids(settings.db_path),
            "active_event_id": int(variables.get_variable(settings.db_path, "event.active_story_event_id")),
            "gacha_exclusive": gacha.get_flag(settings.db_path, gacha.EXCLUSIVE_KEY),
            "hidden_banner_ids": gacha.get_extra_ids(settings.db_path, gacha.HIDDEN_KEY),
            "banners": [{**b, "has_movie": b["id"] in movies if movies else None} for b in master.list_gacha_banners(limit=5000)],  # all of them: old banners must be pickable
            "events": master.list_story_events(limit=100),
            "variables": variables.list_variables(settings.db_path),
            "audit_log": variables.get_audit_log(settings.db_path, limit=30),
            "master_summary": master.get_summary(),
            "manifests": master.list_manifests(limit=20),
            "backups": backups,
        }

    @router.put("/api/accounts/active/{viewer_id}")
    def set_active_account(viewer_id: int, request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        return variables.update_variable(
            settings.db_path,
            key="account.active_viewer_id",
            new_value=str(viewer_id),
            actor="admin",
        )

    @router.put("/api/variables/{key}")
    def set_variable(key: str, body: VariableUpdateBody, request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        try:
            return variables.update_variable(
                settings.db_path, key=key, new_value=body.value, actor=body.actor
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/accounts")
    def create_account(request: Request, name: str = "Trainer") -> dict[str, Any]:
        from server.services import auth

        return auth.signup(request.app.state.settings.db_path, name=name)

    @router.put("/api/accounts/{viewer_id}/currency")
    def edit_currency(
        viewer_id: int, body: CurrencyUpdateBody, request: Request
    ) -> dict[str, Any]:
        settings = request.app.state.settings
        try:
            return player.update_player_currency(
                settings.db_path,
                viewer_id=viewer_id,
                coin=body.coin,
                fcoin=body.fcoin,
                tp=body.tp,
                actor=body.actor,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/accounts/{viewer_id}/charas")
    def add_chara(viewer_id: int, body: GrantCharaBody, request: Request) -> dict[str, int]:
        m = request.app.state.master
        # a trainee card id (100101) from the card dropdown is accepted too: it grants that card's character (1001)
        ids = m.all_chara_ids() if body.all else [m.resolve_chara_id(body.chara_id)]
        if not ids or ids[0] is None:
            raise HTTPException(400, f"Unknown character id {body.chara_id}: neither a chara_data id nor a trainee card id")
        with db_session(request.app.state.settings.db_path) as conn:
            if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
                raise HTTPException(404, f"Account not found: {viewer_id}")
            conn.executemany("INSERT OR IGNORE INTO user_charas (viewer_id, chara_id) VALUES (?, ?)", [(viewer_id, i) for i in ids])
        return {"granted": len(ids)}

    @router.post("/api/accounts/{viewer_id}/cards")
    def add_card(viewer_id: int, body: GrantCardBody, request: Request) -> dict[str, Any]:
        m = request.app.state.master
        # a character id (1001) is accepted too: it grants that character's first trainee card
        target = m.resolve_gacha_target(body.card_id)
        if target is None:
            raise HTTPException(400, f"Unknown id {body.card_id}: not a trainee card, support card or character")
        card_id, is_trainee = int(target["card_id"]), target["card_type"] == 1
        db_path = request.app.state.settings.db_path
        if not is_trainee and body.mlb:
            with db_session(db_path) as conn:
                if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
                    raise HTTPException(404, f"Account not found: {viewer_id}")
                row = conn.execute("SELECT limit_break_count FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?", (viewer_id, card_id)).fetchone()
                if row is None:
                    conn.execute("INSERT INTO user_support_cards (viewer_id, support_card_id, limit_break_count, stock, possess_time) VALUES (?, ?, ?, 1, ?)",
                                 (viewer_id, card_id, items.MAX_LB, utc_now_iso()))
                    items.maxout_support(conn, m, viewer_id)
                    return {"status": "granted", "card_id": card_id, "message": f"Granted support card {card_id} at MLB, max level"}
                conn.execute("UPDATE user_support_cards SET limit_break_count = ? WHERE viewer_id = ? AND support_card_id = ?", (items.MAX_LB, viewer_id, card_id))
                items.maxout_support(conn, m, viewer_id)
            return {"status": "duplicate", "card_id": card_id,
                    "message": "Already MLB" if row["limit_break_count"] >= items.MAX_LB else f"Already owned: limit break {row['limit_break_count']} -> {items.MAX_LB} (MLB)"}
        with db_session(db_path) as conn:
            if is_trainee:
                owned = conn.execute("SELECT 1 FROM user_cards WHERE viewer_id = ? AND card_id = ?", (viewer_id, card_id)).fetchone()
            else:
                owned = conn.execute("SELECT 1 FROM user_support_cards WHERE viewer_id = ? AND support_card_id = ?", (viewer_id, card_id)).fetchone()
            if owned and is_trainee:  # duplicate trainee -> pieces, same as a gacha pull
                n = m.duplicate_pieces(card_id)
                pieces_svc.add(conn, viewer_id, card_id, n)
                return {"status": "duplicate", "card_id": card_id, "message": f"Already owned: +{n} pieces"}
            if owned:  # duplicate support card -> one limit break (stock once MLB), same as an exchange
                r = items.add_support_copies(conn, viewer_id, card_id, 1, utc_now_iso())
                return {"status": "duplicate", "card_id": card_id,
                        "message": f"Already owned: limit break {r['before']} -> {r['after']}" if r["after"] != r["before"] else "Already MLB: +1 stock"}
        player.grant_card(db_path, viewer_id=viewer_id, card_id=card_id,
                          rarity=int(target["rarity"]) if is_trainee else body.rarity, actor=body.actor)
        return {"status": "granted", "card_id": card_id, "message": f"Granted card {card_id}"}

    @router.post("/api/accounts/{viewer_id}/support_cards")
    def grant_support_cards(viewer_id: int, body: GrantSupportBody, request: Request) -> dict[str, int]:
        ids = request.app.state.master.all_support_card_ids() if body.all else []
        if body.all and not ids:
            raise HTTPException(400, "No support_card_data in master.mdb (check UMAPS_MASTER_MDB_PATH)")
        with db_session(request.app.state.settings.db_path) as conn:
            if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
                raise HTTPException(404, f"Account not found: {viewer_id}")
            lb = items.MAX_LB if body.mlb else 0
            added = conn.executemany("INSERT OR IGNORE INTO user_support_cards (viewer_id, support_card_id, limit_break_count, stock, possess_time) VALUES (?, ?, ?, 1, ?)",
                                     [(viewer_id, i, lb, utc_now_iso()) for i in ids]).rowcount
            maxed = conn.execute("UPDATE user_support_cards SET limit_break_count = ? WHERE viewer_id = ? AND limit_break_count < ?", (items.MAX_LB, viewer_id, items.MAX_LB)).rowcount if body.mlb else 0
            if body.mlb:
                items.maxout_support(conn, request.app.state.master, viewer_id)
        return {"granted": added, "maxed": maxed}

    @router.get("/api/banners/diagnose")
    def diagnose_banners(request: Request, ids: str = "") -> dict[str, Any]:
        """Per banner: every manifest movie row, whether it is in dat at the manifest size, and what the CDN answers (HEAD).
        Open /admin/api/banners/diagnose after a "no movie" error; the first row with disk=false and a 200 cdn is the file to fetch."""
        import httpx
        from server.services import movie_fetch

        st, m = request.app.state.settings, request.app.state.master
        want = {int(x) for x in ids.split(",") if x.strip().isdigit()}
        rows = [r for r in m.gacha_movies() if not want or r["g"] in want][:60]
        out = []
        for r in rows:
            f = assets._disk_bundle_path(st.asset_dir, r["h"])
            cdn = {}
            for base in movie_fetch._hosts(st.cdn_host):
                for folder in movie_fetch._FOLDERS:
                    try:
                        cdn[f"{base}/{folder}"] = httpx.head(f"{base}/dl/resources/{folder}/{r['h'][:2]}/{r['h']}", timeout=10, follow_redirects=True).status_code
                    except httpx.HTTPError as e:
                        cdn[f"{base}/{folder}"] = type(e).__name__
            out.append({"banner": r["g"], "name": r["n"], "hash": r["h"], "manifest_size": r["l"], "fetch": movie_fetch.state_of(r["h"]),
                        "disk": f.is_file() and (not r["l"] or f.stat().st_size == r["l"]), "disk_size": f.stat().st_size if f.is_file() else 0, "cdn": cdn})
        return {"asset_dir": str(st.asset_dir), "cdn_host": st.cdn_host, "movies": out}

    @router.post("/api/banners/prefetch")
    def prefetch_banner_movies(request: Request, body: dict[str, Any] | None = None) -> dict[str, Any]:
        """Queue every missing movie of every regular banner (or body {"ids": [...]}) so switching banners never hits a missing file."""
        import time

        from server.services import movie_fetch

        st, m = request.app.state.settings, request.app.state.master
        if not st.asset_dir.is_dir():
            raise HTTPException(400, f"UMAPS_ASSET_DIR is not a folder: {st.asset_dir}")
        ids = [int(i) for i in (body or {}).get("ids", []) if str(i).isdigit()] or sorted(m.gacha_movie_ids() & m.regular_gacha_ids(), reverse=True)
        pending = movie_fetch.ensure(m, st.asset_dir, st.cdn_host, ids, limit=len(ids))
        hashes = sorted({h for hs in pending.values() for h in hs})
        return {"banners": len(ids), "files_queued": len(hashes), "status": movie_fetch.prefetch_summary(hashes), "checked_at": int(time.time())}

    @router.get("/api/banners/prefetch")
    def prefetch_status(request: Request) -> dict[str, Any]:
        """Progress of the queue: what is still missing from dat, and why any file failed."""
        from server.services import movie_fetch

        st, m = request.app.state.settings, request.app.state.master
        rows = m.gacha_movies()
        missing = [r for r in rows if not (lambda f: f.is_file() and (not r["l"] or f.stat().st_size == r["l"]))(assets._disk_bundle_path(st.asset_dir, r["h"]))]
        return {"total_files": len(rows), "missing": len(missing),
                "failed": [{"banner": r["g"], "name": r["n"], **movie_fetch.state_of(r["h"])} for r in missing if movie_fetch.state_of(r["h"])["state"] == "failed"][:40],
                "status": movie_fetch.prefetch_summary([r["h"] for r in missing])}

    @router.get("/api/assets/lookup")
    def lookup_asset(q: str, request: Request) -> dict[str, Any]:
        return assets.resolve_local_asset(
            request.app.state.master,
            request.app.state.settings.asset_dir,
            q,
            db_path=request.app.state.settings.db_path,
        )

    @router.get("/api/assets/search")
    def search_assets(
        request: Request,
        q: str = "",
        category: str = "all",
        limit: int = 40,
    ) -> dict[str, Any]:
        items = request.app.state.master.search_assets(query=q, category=category, limit=limit)
        swaps = {s["asset_hash"]: s for s in assets.list_swaps(request.app.state.settings.db_path)}
        for item in items:
            item["swapped"] = item["hash"] in swaps
        return {"items": items, "active_swaps": list(swaps.values())}

    @router.post("/api/assets/swap")
    async def swap_asset_upload(
        request: Request,
        asset_target: str = Form(...),
        apply_to_disk: bool = Form(True),
        file: UploadFile = File(...),
    ) -> dict[str, Any]:
        settings = request.app.state.settings
        content = await file.read()
        if not content:
            raise HTTPException(status_code=400, detail="Uploaded file is empty")
        return assets.swap_asset(
            db_path=settings.db_path,
            master=request.app.state.master,
            asset_dir=settings.asset_dir,
            override_dir=settings.asset_override_dir,
            backup_dir=settings.asset_backup_dir,
            asset_hash_or_name=asset_target,
            file_bytes=content,
            apply_to_disk=apply_to_disk,
        )

    @router.post("/api/assets/restore/{asset_hash}")
    def restore_asset_route(asset_hash: str, request: Request) -> dict[str, Any]:
        settings = request.app.state.settings
        try:
            return assets.restore_asset(
                db_path=settings.db_path,
                asset_dir=settings.asset_dir,
                asset_hash=asset_hash,
            )
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @router.post("/api/backups")
    def create_backup(request: Request) -> dict[str, str]:
        settings = request.app.state.settings
        dest = backup_db(settings.db_path, settings.backup_dir)
        return {"filename": dest.name}

    @router.post("/api/backups/restore")
    def restore_backup(body: RestoreBody, request: Request) -> dict[str, str]:
        settings = request.app.state.settings
        target = settings.backup_dir / Path(body.filename).name
        try:
            restore_db(target, settings.db_path)
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"status": "restored", "filename": target.name}


    def S(request: Request):  # noqa: N802
        return request.app.state.settings

    @router.get("/api/items")
    def list_items(request: Request, q: str = "", limit: int = 80) -> dict[str, Any]:
        return {"items": request.app.state.master.list_items(q, limit)}

    @router.post("/api/accounts/{viewer_id}/items")
    def grant_item(viewer_id: int, body: ItemBody, request: Request) -> dict[str, Any]:
        if not request.app.state.master.has_id("item_data", body.item_id):
            raise HTTPException(400, f"Unknown item id {body.item_id}: not in master item_data")
        try:
            return items.grant_item(S(request).db_path, viewer_id, body.item_id, body.amount, body.mode)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.post("/api/accounts/{viewer_id}/gold")
    def set_gold(viewer_id: int, body: GoldBody, request: Request) -> dict[str, Any]:
        try:
            return items.set_gold(S(request).db_path, request.app.state.master, viewer_id, body.amount)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc

    @router.get("/api/cards")
    def search_cards(request: Request, q: str = "", kind: str = "chara") -> dict[str, Any]:
        return {"cards": request.app.state.master.search_cards(q, kind)}

    @router.get("/api/charas")
    def charas(request: Request) -> dict[str, Any]:
        return {"charas": request.app.state.master.list_charas()}

    @router.get("/api/gacha/slots")
    def get_slots(request: Request, kind: str = "trainee") -> dict[str, Any]:
        slots, allf = gacha.load_slots(S(request).db_path, kind)
        master = request.app.state.master
        return {"slots": slots, "change_all": allf, "resolved": [master.resolve_gacha_target(t) if t else None for t in slots]}

    @router.put("/api/gacha/slots")
    def put_slots(body: SlotsBody, request: Request) -> dict[str, Any]:
        if body.kind not in ("trainee", "support"):
            raise HTTPException(400, "kind must be trainee or support")
        master = request.app.state.master
        want = 2 if body.kind == "support" else 1
        for t in body.slots:
            r = master.resolve_gacha_target(t) if t else True
            if r is None:
                raise HTTPException(400, f"Unknown card/chara id: {t}")
            # without master.mdb every id resolves as a trainee, so the type check only makes sense with it
            if r is not True and master.master_mdb_path.exists() and r["card_type"] != want:
                raise HTTPException(400, f"Id {t} is a {'trainee' if r['card_type'] == 1 else 'support'} card; this is the {body.kind} set")
        gacha.save_slots(S(request).db_path, body.slots, body.change_all, body.kind)
        return {"status": "saved"}

    @router.put("/api/gacha/extra-banners")
    def put_extra_banners(body: dict[str, Any], request: Request) -> dict[str, str]:
        gacha.set_extra_ids(S(request).db_path, [int(i) for i in body.get("ids", []) if int(i) > 0])
        return {"status": "saved"}

    @router.put("/api/gacha/exclusive")
    def put_exclusive(body: dict[str, Any], request: Request) -> dict[str, str]:
        gacha.set_flag(S(request).db_path, gacha.EXCLUSIVE_KEY, bool(body.get("on")))
        return {"status": "saved"}

    @router.put("/api/gacha/hidden-banners")
    def put_hidden_banners(body: dict[str, Any], request: Request) -> dict[str, str]:
        gacha.set_extra_ids(S(request).db_path, [int(i) for i in body.get("ids", []) if int(i) > 0], gacha.HIDDEN_KEY)
        return {"status": "saved"}

    @router.get("/api/live")
    def live_state(request: Request) -> dict[str, Any]:
        names = request.app.state.master._names(6)
        seen = sorted(live_swap.SEEN.values(), key=lambda x: -x["t"])
        return {"swaps": live_swap.list_swaps(S(request).db_path), "seen": seen, "names": {str(k): v for k, v in names.items()}}

    @router.put("/api/live/swaps")
    def put_swap(body: SwapBody, request: Request) -> dict[str, str]:
        live_swap.set_swap(S(request).db_path, body.from_id, body.to_id)
        return {"status": "saved"}

    @router.delete("/api/live/swaps/{from_id}")
    def del_swap(from_id: int, request: Request) -> dict[str, str]:
        live_swap.delete_swap(S(request).db_path, from_id)
        return {"status": "deleted"}

    @router.post("/api/live/apply-disk")
    def apply_disk(request: Request) -> dict[str, Any]:
        st = S(request)
        return live_swap.apply_to_disk(st.db_path, request.app.state.master, st.asset_dir, st.asset_override_dir, st.asset_backup_dir)

    @router.get("/api/endpoints")
    def endpoints(request: Request) -> dict[str, Any]:
        return {"endpoints": stubs.list_unhandled(S(request).db_path)}

    @router.put("/api/endpoints")
    def put_endpoint(body: OverrideBody, request: Request) -> dict[str, str]:
        try:
            stubs.set_override(S(request).db_path, body.endpoint, body.response_json)
        except ValueError as exc:
            raise HTTPException(400, f"Invalid JSON: {exc}") from exc
        return {"status": "saved"}

    @router.delete("/api/endpoints/{endpoint:path}")
    def del_endpoint(endpoint: str, request: Request) -> dict[str, str]:
        stubs.delete_override(S(request).db_path, endpoint)
        return {"status": "deleted"}

    return router
