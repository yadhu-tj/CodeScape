import asyncio
from contextlib import suppress

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..models import ChaosRun, Patch
    from ..schemas.common import api_response
    from ..services.checkout_demo_service import _patch_data, _run_data
    from ..services.patch_service import DraftRequest, PatchUnavailable, draft_patch
else:
    from models import ChaosRun, Patch
    from schemas.common import api_response
    from services.checkout_demo_service import _patch_data, _run_data
    from services.patch_service import DraftRequest, PatchUnavailable, draft_patch

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/runs", tags=["runs"])


@router.get("/{run_id}")
async def read_run(run_id: DatabaseId, db: AsyncSession = Depends(session)):
    run = await db.get(ChaosRun, run_id)
    if run is None:
        raise HTTPException(404, "Run not found")
    patch = await db.scalar(select(Patch).where(Patch.run_id == run_id).order_by(Patch.id))
    return api_response(_run_data(run, _patch_data(patch) if patch is not None else None))


@router.post("/{run_id}/patch", status_code=201)
async def create_patch(
    run_id: DatabaseId, request: Request, options: DraftRequest | None = None, db: AsyncSession = Depends(session),
):
    try:
        patch = await draft_patch(run_id, options or DraftRequest(), request.app.state.settings, db)
    except PatchUnavailable as error:
        raise HTTPException(409, str(error)) from None
    if patch is None:
        raise HTTPException(404, "Run not found")
    return api_response(patch, "Patch ready for review", 201)


@router.websocket("/{run_id}/stream")
async def stream_run(websocket: WebSocket, run_id: DatabaseId, after_seq: int = Query(0, ge=0, le=2_147_483_647)):
    state = websocket.app.state
    origin = websocket.headers.get("origin")
    origins = {item.strip() for item in state.settings.CORS_ORIGINS.split(",")}
    if origin and origin not in origins:
        await websocket.close(code=1008)
        return
    async with state.database.sessions() as db:
        if await db.get(ChaosRun, run_id) is None:
            await websocket.close(code=1008)
            return
    await websocket.accept()

    async def wait_for_disconnect():
        while (await websocket.receive())["type"] != "websocket.disconnect":
            pass

    disconnect = asyncio.create_task(wait_for_disconnect())
    events = state.log_stream.subscribe(run_id, after_seq)
    pending = None
    try:
        while True:
            pending = asyncio.create_task(anext(events))
            await asyncio.wait({disconnect, pending}, return_when=asyncio.FIRST_COMPLETED)
            if disconnect.done():
                break
            await websocket.send_json(pending.result())
    except (WebSocketDisconnect, StopAsyncIteration):
        pass
    finally:
        for task in (disconnect, pending):
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError, StopAsyncIteration, WebSocketDisconnect):
                    await task
        await events.aclose()
