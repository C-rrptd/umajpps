"""Admin API: items/gold, card search, gacha slots, live swapper, endpoint wiring."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from server.services import gacha, items, live_swap, stubs


class ItemBody(BaseModel):
    item_id: int
    amount: int
    mode: str = "set"


class GoldBody(BaseModel):
    amount: int


class SlotsBody(BaseModel):
    slots: list[int]
    change_all: bool = False


class SwapBody(BaseModel):
    from_id: int
    to_id: int


class OverrideBody(BaseModel):
    endpoint: str
    response_json: str


def register_extra(router: APIRouter) -> None:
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
    def get_slots(request: Request) -> dict[str, Any]:
        slots, allf = gacha.load_slots(S(request).db_path)
        master = request.app.state.master
        names = []
        for t in slots:
            r = master.resolve_gacha_target(t) if t else None
            names.append(r)
        return {"slots": slots, "change_all": allf, "resolved": names}

    @router.put("/api/gacha/slots")
    def put_slots(body: SlotsBody, request: Request) -> dict[str, Any]:
        master = request.app.state.master
        for t in body.slots:
            if t and master.resolve_gacha_target(t) is None:
                raise HTTPException(400, f"Unknown card/chara id: {t}")
        gacha.save_slots(S(request).db_path, body.slots, body.change_all)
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
