"""Repository ingestion, graph retrieval, and local symbol search."""

from collections import Counter
import asyncio
import hashlib
import logging
from pathlib import Path
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..models import ChaosRun, Edge, Node, Patch, Repo
    from ..models.repo import SnapshotCleanup
    from ..schemas.common import api_response
    from ..services.demo import recording
    from ..services.graph_context import EDGE_FIELDS, NODE_FIELDS
    from ..services.graph_rag_service import SearchMode, hybrid_graph_search
    from ..services.ingestion_service import ingest_repository
    from ..services.repository_snapshot import RepositoryInputError, discard_snapshot
else:
    from models import ChaosRun, Edge, Node, Patch, Repo
    from models.repo import SnapshotCleanup
    from schemas.common import api_response
    from services.demo import recording
    from services.graph_context import EDGE_FIELDS, NODE_FIELDS
    from services.graph_rag_service import SearchMode, hybrid_graph_search
    from services.ingestion_service import ingest_repository
    from services.repository_snapshot import RepositoryInputError, discard_snapshot

from .dependencies import DatabaseId, session


router = APIRouter(prefix="/api/v1/repos", tags=["repositories"])
REPO_FIELDS = (
    Repo.id, Repo.name, Repo.source_url, Repo.commit_sha, Repo.source_sha256, Repo.status,
    Repo.embedding_status, Repo.embedding_model, Repo.ingested_at, Repo.import_root, Repo.analysis_version,
)


class IngestionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    source: str | None = Field(default=None, min_length=1, max_length=500)
    embed: bool = False
    refresh: bool = False
    import_root: str = Field(default=".", min_length=1, max_length=350)


class SearchRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    query: str = Field(max_length=250)
    mode: SearchMode | None = None


async def _repo(db: AsyncSession, repo_id: int) -> dict:
    row = (await db.execute(select(*REPO_FIELDS).where(Repo.id == repo_id))).mappings().one_or_none()
    if row is None:
        raise HTTPException(404, "Repository not found")
    return dict(row)


@router.post("", status_code=201)
async def create_repo(request: Request, payload: IngestionRequest | None = None,
                      db: AsyncSession = Depends(session)):
    payload = payload or IngestionRequest()
    if request.app.state.settings.DEMO_MODE:
        if payload.refresh or payload.source or payload.embed or payload.import_root != ".":
            raise HTTPException(409, "Demo mode only opens the recorded showcase.")
        run = await db.scalar(recording())
        if run is None:
            raise HTTPException(409, "Run python -m backend.utils.seed_demo before opening the demo.")
        return api_response(await _repo(db, run.repo_id), "Opened recorded showcase")
    try:
        repo = await ingest_repository(
            payload.source, db, settings=request.app.state.settings, embed=payload.embed,
            import_root=payload.import_root, refresh=payload.refresh,
        )
    except RepositoryInputError as exc:
        raise HTTPException(400, str(exc)) from None
    data = {field.key: getattr(repo, field.key) for field in REPO_FIELDS}
    return api_response(data, "Repository ingested", status_code=201)


def require_live(request: Request):
    if request.app.state.settings.DEMO_MODE:
        raise HTTPException(409, "Recorded demo snapshots are read-only.")


@router.post("/{repo_id}/refresh", status_code=201)
async def refresh_repo(repo_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    require_live(request)
    async with db.begin():
        repo = await db.get(Repo, repo_id)
        if repo is None:
            raise HTTPException(404, "Snapshot not found.")
        if repo.import_root is None:
            raise HTTPException(409, "Re-import this older snapshot from its original source first.")
        payload = IngestionRequest(source=repo.source_locator, import_root=repo.import_root, refresh=True)
    return await create_repo(request, payload, db)


def managed_directory(local_path: str, storage: Path) -> Path:
    path = Path(local_path)
    if (path.parent != storage or not re.fullmatch(r"repo-[a-z0-9_]{8}", path.name)
            or path.is_symlink() or path.resolve() != path):
        raise HTTPException(409, "Snapshot path is outside managed storage or unsafe.")
    return path


async def finish_cleanup(db, storage, repo_id):
    async with db.begin():
        pending = await db.get(SnapshotCleanup, repo_id, with_for_update=True)
        if pending is None:
            return True
        try:
            path = managed_directory(pending.local_path, storage)
            if await db.scalar(select(Repo.id).where(Repo.local_path == pending.local_path)):
                return False
            await asyncio.to_thread(discard_snapshot, path, storage)
            if path.exists():
                return False
        except (OSError, HTTPException):
            return False
        await db.delete(pending)
        return True


async def resume_cleanup(database, storage):
    async with database.sessions() as db:
        async with db.begin():
            ids = list(await db.scalars(select(SnapshotCleanup.repo_id)))
        for repo_id in ids:
            if not await finish_cleanup(db, storage, repo_id):
                logging.getLogger(__name__).warning("Snapshot %s cleanup still pending", repo_id)


async def deletion_details(repo_id, db, storage, *, lock=False):
    repo = await db.get(Repo, repo_id, with_for_update={"nowait": True} if lock else None)
    if repo is None:
        raise HTTPException(404, "Snapshot not found.")
    managed_directory(repo.local_path, storage)
    if repo.embedding_status == "pending":
        raise HTTPException(409, "Wait for embedding to finish.")
    runs = select(ChaosRun.id, ChaosRun.status, ChaosRun.seed_key).where(
        ChaosRun.repo_id == repo_id).order_by(ChaosRun.id)
    patches = select(Patch.id, Patch.status, Patch.seed_key).join(
        ChaosRun, Patch.run_id == ChaosRun.id).where(ChaosRun.repo_id == repo_id).order_by(Patch.id)
    if lock:
        runs = runs.with_for_update(nowait=True)
        patches = patches.with_for_update(of=Patch, nowait=True)
    run_rows = (await db.execute(runs)).all()
    patch_rows = (await db.execute(patches)).all()
    if any(row.seed_key for row in run_rows + patch_rows):
        raise HTTPException(409, "This snapshot backs the recorded demo.")
    if any(row.status in ("queued", "running") for row in run_rows):
        raise HTTPException(409, "Wait for active runs to finish.")
    evidence = (repo.id, repo.local_path, repo.source_sha256, run_rows, patch_rows)
    return repo, {"name": repo.name, "runs": len(run_rows), "patches": len(patch_rows),
                  "confirmation": hashlib.sha256(repr(evidence).encode()).hexdigest()}


@router.get("/{repo_id}/deletion")
async def preview_delete(repo_id: DatabaseId, request: Request, db: AsyncSession = Depends(session)):
    require_live(request)
    _, details = await deletion_details(repo_id, db, request.app.state.settings.REPOS_STORAGE_PATH)
    return api_response(details)


class DeleteRequest(BaseModel):
    confirmation: str = Field(min_length=64, max_length=64)


@router.delete("/{repo_id}")
async def delete_repo(repo_id: DatabaseId, payload: DeleteRequest, request: Request,
                      db: AsyncSession = Depends(session)):
    require_live(request)
    storage = request.app.state.settings.REPOS_STORAGE_PATH
    try:
        async with db.begin():
            repo, details = await deletion_details(repo_id, db, storage, lock=True)
            if payload.confirmation != details["confirmation"]:
                raise HTTPException(409, "Snapshot evidence changed. Review deletion again.")
            db.add(SnapshotCleanup(repo_id=repo_id, local_path=repo.local_path))
            await db.delete(repo)
    except DBAPIError as exc:
        if getattr(exc.orig, "sqlstate", None) == "55P03":
            raise HTTPException(409, "Snapshot is busy. Try again later.") from None
        raise
    complete = await finish_cleanup(db, storage, repo_id)
    return api_response({"id": repo_id, "cleanup_pending": not complete})


@router.get("")
async def list_repos(request: Request, db: AsyncSession = Depends(session)):
    if request.app.state.settings.DEMO_MODE:
        run = await db.scalar(recording())
        return api_response([await _repo(db, run.repo_id)] if run else [])
    rows = (await db.execute(select(*REPO_FIELDS).order_by(Repo.id))).mappings()
    return api_response([dict(row) for row in rows])


@router.get("/{repo_id}/graph")
async def graph(repo_id: int, db: AsyncSession = Depends(session)):
    repo = await _repo(db, repo_id)
    nodes = [dict(row) for row in (await db.execute(
        select(*NODE_FIELDS).where(Node.repo_id == repo_id).order_by(Node.id)
    )).mappings()]
    edges = [dict(row) for row in (await db.execute(
        select(*EDGE_FIELDS).where(Edge.repo_id == repo_id).order_by(Edge.id)
    )).mappings()]
    return api_response({
        "repo": repo, "nodes": nodes, "edges": edges,
        "summary": {
            "node_count": len(nodes),
            "edge_count": len(edges),
            "nodes_by_kind": dict(Counter(node["kind"] for node in nodes)),
            "edges_by_kind": dict(Counter(edge["kind"] for edge in edges)),
            "calls_by_confidence": dict(Counter(
                edge["confidence"] for edge in edges if edge["kind"] == "calls"
            )),
            "route_count": sum(node["route_path"] is not None for node in nodes),
        },
    })


@router.post("/{repo_id}/search")
async def search(repo_id: int, payload: SearchRequest, request: Request, db: AsyncSession = Depends(session)):
    if not payload.query:
        raise HTTPException(400, "Enter a search query.")
    repo = await _repo(db, repo_id)
    settings = request.app.state.settings
    mode = payload.mode or ("replay" if settings.DEMO_MODE else "lexical_fallback")
    result = await hybrid_graph_search(repo, payload.query, db, mode, settings)
    return api_response(result, "Search completed" if result["anchor_node"] else "No matching symbols")
