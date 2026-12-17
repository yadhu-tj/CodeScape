"""Resolve a search anchor, then expand its call context from stored graph edges."""

import asyncio
import json
import logging
import math
import re
from typing import Literal, Sequence

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.services":
    from ..config import BACKEND_DIR, Settings
    from ..models import Node
    from ..utils.redaction import redact_code_excerpt
else:
    from config import BACKEND_DIR, Settings
    from models import Node
    from utils.redaction import redact_code_excerpt

from .ai_provider import GeminiProvider
from .graph_context import NODE_FIELDS, get_call_context, get_node

SearchMode = Literal["live_semantic", "lexical_fallback", "replay"]
REPLAY = json.loads((BACKEND_DIR / "test_harness" / "search_replay.json").read_text(encoding="utf-8"))
MAX_COSINE_DISTANCE = 0.75
PROVIDER_TIMEOUT_SECONDS = 12
logger = logging.getLogger(__name__)


async def _lexical_matches(repo_id: int, query: str, db: AsyncSession) -> list[dict]:
    words = re.findall(r"[^\W_]+", re.sub(r"(?<=[a-z])(?=[A-Z])", " ", query).lower())
    filler = {"where", "is", "a", "the", "which", "are", "how", "does", "function", "implemented"}
    terms = list(dict.fromkeys(word for word in words if word not in filler))[:16]
    if not terms:
        terms = words[:16]
    # Match inflections such as dispatched/dispatch and validated/validate.
    terms = [re.sub(r"(?:ed|(?<!s)s)$", "", word) if len(word) > 5 else word for word in terms]
    if not terms:
        return []
    names = [Node.qualified_name.icontains(term, autoescape=True) for term in terms]
    metadata = [
        or_(Node.signature.icontains(term, autoescape=True), Node.docstring.icontains(term, autoescape=True),
            Node.route_path.icontains(term, autoescape=True))
        for term in terms
    ]
    bodies = [Node.body_text.icontains(term, autoescape=True) for term in terms]
    leaf = func.split_part(Node.qualified_name, ".", -1)
    score = sum(case((leaf.icontains(term, autoescape=True), 12), (name, 5),
                     (details, 3), (body, 1), else_=0)
                for term, name, details, body in zip(terms, names, metadata, bodies, strict=True))
    score += case((func.lower(leaf) == query.lower(), 30), else_=0)
    rows = (await db.execute(
        select(*NODE_FIELDS).where(
            Node.repo_id == repo_id, Node.kind.in_(("function", "class")), or_(*names, *metadata, *bodies),
        ).order_by((Node.qualified_name == query).desc(),
                   (func.lower(Node.qualified_name) == query.lower()).desc(), score.desc(), Node.id).limit(10)
    )).mappings()
    return [dict(row) for row in rows]


async def _vector_matches(repo_id: int, vector: Sequence[float], db: AsyncSession) -> list[dict]:
    # Materialize the repository restriction before ranking so a global HNSW
    # candidate list cannot omit matches from a small repository.
    vectors = (
        select(Node.id, Node.embedding)
        .where(Node.repo_id == repo_id, Node.kind.in_(("function", "class")), Node.embedding.is_not(None))
        .cte("repo_vectors").prefix_with("MATERIALIZED", dialect="postgresql")
    )
    distance = vectors.c.embedding.cosine_distance(vector)
    rows = (await db.execute(
        select(*NODE_FIELDS, distance.label("cosine_distance")).join(vectors, Node.id == vectors.c.id)
        .where(distance <= MAX_COSINE_DISTANCE).order_by(distance, Node.id).limit(10)
    )).mappings()
    return [dict(row) for row in rows]


def _summarizable(calls: list[dict]) -> list[dict]:
    neighbors = {}
    for call in calls:
        if call["node_id"] in neighbors:
            continue
        neighbors[call["node_id"]] = {
            "qualified_name": call["qualified_name"], "confidence": call["confidence"],
            "signature": redact_code_excerpt(call["signature"] or "")[:400],
        }
        if len(neighbors) == 8:
            break
    return list(neighbors.values())


async def hybrid_graph_search(repo: dict, query: str, db: AsyncSession,
                              mode: SearchMode, settings: Settings) -> dict:
    query = query.strip()
    if not query:
        raise ValueError("Enter a search query.")
    repo_id = repo["id"]
    provider = None
    matches = []
    explanation = "Matched stored symbol names, metadata, or source text."
    try:
        if mode == "live_semantic" and settings.DEMO_MODE:
            mode = "replay"
        if mode == "replay":
            normalized = " ".join(query.casefold().rstrip("?.!").split())
            record = REPLAY["queries"].get(normalized) if repo["source_sha256"] == REPLAY["source_sha256"] else None
            if record is not None:
                row = (await db.execute(select(*NODE_FIELDS).where(
                    Node.repo_id == repo_id, Node.qualified_name == record["anchor"],
                    Node.kind.in_(("function", "class")),
                ).order_by(Node.id).limit(1))).mappings().one_or_none()
                if row is not None:
                    matches = [dict(row)]
                    explanation = record["explanation"]
            if not matches:
                mode = "lexical_fallback"
                explanation = "No reviewed replay matches this query and snapshot. Searched stored symbols locally."
        elif mode == "live_semantic":
            ready = repo["embedding_status"] == "ready" and repo["embedding_model"] == settings.GEMINI_EMBEDDING_MODEL
            if ready and settings.AI_PROVIDER == "gemini" and settings.GEMINI_API_KEY:
                try:
                    provider = GeminiProvider(settings)
                    async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
                        vectors = await provider.embed_texts([redact_code_excerpt(query)])
                    if (len(vectors) != 1 or len(vectors[0]) != settings.EMBEDDING_DIMENSIONS
                            or not all(map(math.isfinite, vectors[0])) or not any(vectors[0])):
                        raise ValueError("The provider returned an invalid query vector.")
                except Exception as exc:
                    logger.info("Query embedding unavailable (%s).", type(exc).__name__)
                    explanation = "Query embedding was unavailable. Searched stored symbols locally."
                else:
                    matches = await _vector_matches(repo_id, vectors[0], db)
                    explanation = (
                        "Ranked repository symbols by cosine distance."
                        if matches else "No stored vector met the similarity threshold. Searched stored symbols locally."
                    )
            else:
                explanation = "Compatible embeddings or a hosted provider are unavailable. Searched stored symbols locally."
            if not matches:
                mode = "lexical_fallback"
        if mode == "lexical_fallback":
            matches = await _lexical_matches(repo_id, query, db)

        anchor = matches[0] if matches else None
        context = await get_call_context(anchor["id"], repo_id, db) if anchor else {
            "callers": [], "callees": [], "unresolved_calls": [], "unresolved_touch_count": 0,
        }
        summary = None
        if provider is not None and mode == "live_semantic" and anchor:
            source = await get_node(anchor["id"], db, include_source=True)
            if source is not None:
                excerpt = {
                    "qualified_name": source["qualified_name"], "complexity": source["complexity"],
                    "signature": redact_code_excerpt(source["signature"] or "")[:400],
                    "body_text": redact_code_excerpt(source["body_text"])[:6_000],
                    "unresolved_call_count": context["unresolved_touch_count"],
                }
                try:
                    async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
                        summary = await provider.summarize_graph_context(
                            redact_code_excerpt(query), excerpt, _summarizable(context["callers"]),
                            _summarizable(context["callees"]),
                        )
                except Exception as exc:
                    logger.info("Graph summary unavailable (%s).", type(exc).__name__)
        return {"search_mode": mode, "explanation": explanation, "anchor_node": anchor,
                "secondary_matches": matches[1:], "ai_summary": summary, **context}
    finally:
        if provider is not None:
            try:
                async with asyncio.timeout(PROVIDER_TIMEOUT_SECONDS):
                    await provider.close()
            except Exception as exc:
                logger.info("Graph search provider cleanup failed (%s).", type(exc).__name__)
