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
    kind: str = "trainee"  # "trainee" | "support"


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
