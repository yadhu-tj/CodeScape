"""Source inspection and static impact analysis for persisted symbols."""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..models import Repo
    from ..schemas.common import api_response
    from ..services.blast_radius_service import MAX_BLAST_RADIUS_DEPTH, BlastRadiusTimeout, compute_blast_radius
    from ..services.checkout_demo_service import CheckoutCaseUnavailable, start_checkout_run, supports_checkout_case
    from ..services.graph_context import get_call_context, get_node
else:
    from models import Repo
    from schemas.common import api_response
    from services.blast_radius_service import MAX_BLAST_RADIUS_DEPTH, BlastRadiusTimeout, compute_blast_radius
    from services.checkout_demo_service import CheckoutCaseUnavailable, start_checkout_run, supports_checkout_case
    from services.graph_context import get_call_context, get_node

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/nodes", tags=["nodes"])


@router.get("/{node_id}")
async def inspect_node(node_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    node = await get_node(node_id, db, include_source=True)
    if node is None:
        raise HTTPException(404, "Node not found")
    calls = await get_call_context(node_id, node["repo_id"], db)
    source_hash = await db.scalar(select(Repo.source_sha256).where(Repo.id == node["repo_id"]))
    checkout_case = not request.app.state.settings.DEMO_MODE and supports_checkout_case(node, source_hash)
    return api_response({**node, **calls, "checkout_case": checkout_case})


@router.get("/{node_id}/blast-radius")
async def blast_radius(
    node_id: DatabaseId,
    max_depth: int = Query(6, ge=1, le=MAX_BLAST_RADIUS_DEPTH),
    include_unresolved: bool = False,
    db: AsyncSession = Depends(session),
):
    try:
        result = await compute_blast_radius(node_id, max_depth, include_unresolved, db)
    except BlastRadiusTimeout:
        raise HTTPException(503, "Impact traversal timed out. Try a smaller max_depth.") from None
    if result is None:
        raise HTTPException(404, "Node not found")
    return api_response(result)


@router.post("/{node_id}/chaos-runs", status_code=201)
async def create_checkout_run(node_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    try:
        run = await start_checkout_run(node_id, db, request.app.state.settings)
    except CheckoutCaseUnavailable as error:
        raise HTTPException(409, str(error)) from None
    if run is None:
        raise HTTPException(404, "Node not found")
    return api_response(run, "Checkout run recorded", status_code=201)
