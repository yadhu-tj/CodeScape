"""Repository ingestion, graph retrieval, and local symbol search."""

from collections import Counter

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.routes":
    from ..models import Edge, Node, Repo
    from ..schemas.common import api_response
    from ..services.demo import recording
    from ..services.graph_context import EDGE_FIELDS, NODE_FIELDS
    from ..services.graph_rag_service import SearchMode, hybrid_graph_search
    from ..services.ingestion_service import ingest_repository
    from ..services.repository_snapshot import RepositoryInputError
else:
    from models import Edge, Node, Repo
    from schemas.common import api_response
    from services.demo import recording
    from services.graph_context import EDGE_FIELDS, NODE_FIELDS
    from services.graph_rag_service import SearchMode, hybrid_graph_search
    from services.ingestion_service import ingest_repository
    from services.repository_snapshot import RepositoryInputError

from .dependencies import session


router = APIRouter(prefix="/api/v1/repos", tags=["repositories"])
REPO_FIELDS = (
    Repo.id, Repo.name, Repo.source_url, Repo.commit_sha, Repo.source_sha256, Repo.status,
    Repo.embedding_status, Repo.embedding_model, Repo.ingested_at,
)


class IngestionRequest(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    source: str | None = Field(default=None, min_length=1, max_length=500)
    embed: bool = False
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
        if payload.source or payload.embed or payload.import_root != ".":
            raise HTTPException(409, "Demo mode only opens the recorded showcase.")
        run = await db.scalar(recording())
        if run is None:
            raise HTTPException(409, "Run python -m backend.utils.seed_demo before opening the demo.")
        return api_response(await _repo(db, run.repo_id), "Opened recorded showcase")
    try:
        repo = await ingest_repository(
            payload.source, db, settings=request.app.state.settings, embed=payload.embed,
            import_root=payload.import_root,
        )
    except RepositoryInputError as exc:
        raise HTTPException(400, str(exc)) from None
    data = {field.key: getattr(repo, field.key) for field in REPO_FIELDS}
    return api_response(data, "Repository ingested", status_code=201)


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
