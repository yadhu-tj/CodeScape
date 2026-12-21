"""Source inspection and static impact analysis for persisted symbols."""

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..models import ChaosRun, Repo
    from ..schemas.common import api_response
    from ..services.demo import recorded_patch, recording
    from ..services.blast_radius_service import MAX_BLAST_RADIUS_DEPTH, BlastRadiusTimeout, compute_blast_radius
    from ..services.checkout_demo_service import CheckoutCaseUnavailable, start_checkout_run, supports_checkout_case
    from ..services.graph_context import get_call_context, get_node
    from ..services.triage_service import ChaosRequest, process_run, reviewed_baseline, supports_signature_case
else:
    from models import ChaosRun, Repo
    from schemas.common import api_response
    from services.demo import recorded_patch, recording
    from services.blast_radius_service import MAX_BLAST_RADIUS_DEPTH, BlastRadiusTimeout, compute_blast_radius
    from services.checkout_demo_service import CheckoutCaseUnavailable, start_checkout_run, supports_checkout_case
    from services.graph_context import get_call_context, get_node
    from services.triage_service import ChaosRequest, process_run, reviewed_baseline, supports_signature_case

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
    replay = request.app.state.settings.DEMO_MODE and await db.scalar(
        recording().where(ChaosRun.node_id == node_id)) is not None
    signature_case = (replay or not request.app.state.settings.DEMO_MODE) and supports_signature_case(node, source_hash)
    baseline = None if request.app.state.settings.DEMO_MODE else reviewed_baseline(node, source_hash)
    return api_response({
        **node, **calls, "checkout_case": checkout_case, "signature_case": signature_case,
        "reviewed_baseline": baseline, "replay": replay,
    })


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
async def create_chaos_run(
    node_id: DatabaseId, request: Request, background: BackgroundTasks,
    options: ChaosRequest | None = None, db: AsyncSession = Depends(session),
):
    state = request.app.state
    settings = state.settings
    node = await get_node(node_id, db)
    if node is None:
        raise HTTPException(404, "Node not found")
    repo = await db.get(Repo, node["repo_id"], with_for_update={"read": True})
    if repo is None:
        raise HTTPException(404, "Snapshot was deleted.")
    signature_case = supports_signature_case(node, repo.source_sha256)
    if settings.DEMO_MODE:
        run = await db.scalar(recording().where(ChaosRun.node_id == node_id))
        if not run or not signature_case or (options and (options.mode != "reviewed" or options.import_root != ".")):
            raise HTTPException(409, "Only the recorded signature regression is available in demo mode.")
        await recorded_patch(db, ChaosRun.id == run.id)
        return api_response({"id": run.id, "run_id": run.id, "status": "queued", "replay": True},
                            "Opening recorded run", 202)
    baseline = reviewed_baseline(node, repo.source_sha256)
    if options is None and baseline:
        options = ChaosRequest(mode="reviewed_baseline")
    if options is not None or signature_case:
        options = options or ChaosRequest()
        if settings.DEMO_MODE or node["kind"] not in ("function", "method", "route") or not repo.source_sha256:
            raise HTTPException(409, "Live runs require an ingested function in live mode.")
        if options.mode == "reviewed" and (not signature_case or options.import_root != "."):
            raise HTTPException(409, "The selected source and import root do not match the reviewed contract.")
        if options.mode == "reviewed_baseline" and (not baseline or options.import_root != "."):
            raise HTTPException(409, "The selected symbol and import root have no reviewed baseline.")
        if options.mode == "generated" and (settings.AI_PROVIDER != "gemini" or not settings.GEMINI_API_KEY):
            raise HTTPException(409, "Generated tests require a configured Gemini provider.")
        queued = ChaosRun(repo_id=repo.id, node_id=node_id, status="queued")
        db.add(queued)
        await db.commit()
        background.add_task(process_run, queued.id, options, settings, state.database, state.log_stream)
        return api_response({"id": queued.id, "run_id": queued.id, "status": queued.status}, "Chaos run queued", 202)
    try:
        run = await start_checkout_run(node_id, db, settings)
    except CheckoutCaseUnavailable as error:
        raise HTTPException(409, str(error)) from None
    if run is None:
        raise HTTPException(404, "Node not found")
    return api_response(run, "Checkout run recorded", status_code=201)
