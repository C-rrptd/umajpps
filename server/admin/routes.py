"""Admin API and HTML dashboard routes."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from server.db import backup_db, db_session, restore_db
from server.services import assets, gacha, player, variables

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


class GrantCardBody(BaseModel):
    card_id: int
    rarity: int = 3
    actor: str = "admin"


class RestoreBody(BaseModel):
    filename: str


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
            "banners": [{**b, "has_movie": b["id"] in movies if movies else None} for b in master.list_gacha_banners(limit=150)],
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
        ids = m.all_chara_ids() if body.all else [body.chara_id]
        if not ids or (not body.all and not m.has_id("chara_data", body.chara_id)):
            raise HTTPException(400, f"Unknown character id {body.chara_id}: not in master chara_data")
        with db_session(request.app.state.settings.db_path) as conn:
            if conn.execute("SELECT 1 FROM accounts WHERE viewer_id = ?", (viewer_id,)).fetchone() is None:
                raise HTTPException(404, f"Account not found: {viewer_id}")
            conn.executemany("INSERT OR IGNORE INTO user_charas (viewer_id, chara_id) VALUES (?, ?)", [(viewer_id, i) for i in ids])
        return {"granted": len(ids)}

    @router.post("/api/accounts/{viewer_id}/cards")
    def add_card(viewer_id: int, body: GrantCardBody, request: Request) -> dict[str, str]:
        m = request.app.state.master
        if not (m.has_id("card_data", body.card_id) or m.has_id("support_card_data", body.card_id)):
            raise HTTPException(400, f"Unknown card id {body.card_id}: not in master card_data or support_card_data")
        player.grant_card(
            request.app.state.settings.db_path,
            viewer_id=viewer_id,
            card_id=body.card_id,
            rarity=body.rarity,
            actor=body.actor,
        )
        return {"status": "granted"}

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

    from server.admin.extra import register_extra

    register_extra(router)
    return router
