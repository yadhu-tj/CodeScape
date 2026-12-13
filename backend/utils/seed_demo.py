"""Run from the project root with python -m backend.utils.seed_demo."""
import asyncio
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from hashlib import sha256
from pathlib import Path
import re

from sqlalchemy import delete, select, text
from sqlalchemy.dialects.postgresql import insert

from ..config import Settings
from ..database import Database
from ..models import ChaosRun, Edge, Node, Patch, Repo, RunEvent
from ..services.demo import KEY, MODEL, RECORD, replay_events
from ..services.ingestion_service import store_graph
from ..services.patch_service import prepare_candidate
from ..services.python_graph import analyze_snapshot
from ..services.repository_snapshot import acquire_snapshot, discard_snapshot, snapshot_content_hash
from ..services.triage_service import REVIEWED_SNAPSHOT


def token_vector(symbol):
    """Offline 768-bin token counts. Never label these as Gemini embeddings."""
    vector = [0.0] * 768
    for token in re.findall(r"[a-z0-9]+", symbol.lower()):
        vector[int.from_bytes(sha256(token.encode()).digest()[:4], "big") % len(vector)] += 1
    return vector


async def upsert(db, model, **values):
    statement = insert(model).values(seed_key=KEY, **values)
    return await db.scalar(statement.on_conflict_do_update(
        index_elements=[model.seed_key], set_=values).returning(model.id))


async def bind_recording(db, repo):
    nodes = (await db.scalars(select(Node).where(Node.repo_id == repo.id))).all()
    target, = [node for node in nodes if node.qualified_name == "services.auth.verify_signature"]
    record = RECORD
    replacement, diff, candidate = prepare_candidate(
        Path(repo.local_path), vars(target), ".", record["replacement_code"])
    verification = record["verification_report"]
    if (record["report"]["source_sha256"] != REVIEWED_SNAPSHOT
            or verification["source_sha256"] != REVIEWED_SNAPSHOT
            or sha256(candidate).hexdigest() != verification["candidate_sha256"]
            or diff != record["unified_diff"]
            or sha256(record["test_code"].encode()).hexdigest() != record["report"]["artifact_sha256"]["test_chaos.py"]):
        raise ValueError("Recording does not match the reviewed fixture.")
    if repo.embedding_status == "disabled" or repo.embedding_model == MODEL:
        for node in nodes:
            if node.kind in ("function", "class"):
                node.embedding = token_vector(node.qualified_name + " " + (node.docstring or ""))
        repo.embedding_status, repo.embedding_model = "ready", MODEL

    start, end, verified = (datetime.fromisoformat(record[k]) for k in ("started_at", "finished_at", "verified_at"))
    run_id = await upsert(db, ChaosRun, repo_id=repo.id, node_id=target.id, blamed_node_id=target.id,
                          classification="CONFIRMED_DEFECT", status="completed", test_code=record["test_code"],
                          report=record["report"], started_at=start, finished_at=end, log_ref="run_events:" + KEY)
    patch_id = await upsert(db, Patch, run_id=run_id, node_id=target.id, replacement_code=replacement,
                            unified_diff=diff, rationale=record["rationale"], status="verified",
                            verification_report=verification, created_at=end, verified_at=verified)
    events = replay_events(target.id)
    await db.execute(delete(RunEvent).where(RunEvent.run_id == run_id))
    db.add_all(RunEvent(run_id=run_id, seq=i, ts=ts, event=event, payload=payload)
               for i, (ts, event, payload) in enumerate(events, 1))
    return dict(repo_id=repo.id, node_id=target.id, run_id=run_id, patch_id=patch_id, events=len(events))


async def graph_matches(db, repo):
    graph = await asyncio.to_thread(analyze_snapshot, Path(repo.local_path), ".")
    await asyncio.to_thread(graph.resolve_references)
    nodes = (await db.scalars(select(Node).where(Node.repo_id == repo.id).order_by(Node.id))).all()
    if len(nodes) != len(graph.symbols):
        return False
    for node, symbol in zip(nodes, graph.symbols, strict=True):
        if any(getattr(node, key) != value for key, value in asdict(symbol).items()):
            return False
    expected = Counter(
        (nodes[e.source].id, nodes[e.destination].id if e.destination is not None else None,
         e.kind, e.confidence, e.line, e.expression) for e in graph.references
    )
    actual = await db.execute(select(
        Edge.src_node_id, Edge.dst_node_id, Edge.kind, Edge.confidence,
        Edge.call_site_line, Edge.raw_callee_expr,
    ).where(Edge.repo_id == repo.id))
    return expected == Counter(map(tuple, actual))


async def seed(database, settings):
    snapshot = None
    storage = settings.REPOS_STORAGE_PATH
    try:
        async with database.sessions.begin() as db:
            await db.execute(text("SELECT pg_advisory_xact_lock(732017)"))
            repo = await db.scalar(select(Repo).where(
                Repo.name == "payflow-core", Repo.source_sha256 == REVIEWED_SNAPSHOT,
            ).order_by(Repo.id.desc()).limit(1).with_for_update())
            if repo and snapshot_content_hash(Path(repo.local_path), storage) != REVIEWED_SNAPSHOT:
                raise ValueError("Re-ingest the bundled fixture before seeding.")
            # Preserve old snapshots and live run history when rebuilding a stale graph.
            if repo is None or not await graph_matches(db, repo):
                snapshot = acquire_snapshot(None, storage, settings.REPOS_IMPORT_ROOT, settings.REPOS_GIT_HOSTS)
                if snapshot.source_sha256 != REVIEWED_SNAPSHOT:
                    raise ValueError("Bundled fixture has changed.")
                repo = await store_graph(snapshot, analyze_snapshot(snapshot.path, "."), db, "disabled")
            return await bind_recording(db, repo)
    except Exception:
        if snapshot:
            discard_snapshot(snapshot.path, storage)
        raise


async def main():
    settings = Settings(DEMO_MODE=True)
    database = Database(settings)
    try:
        await database.init_db()
        print(await seed(database, settings))
    finally:
        await database.dispose()


if __name__ == "__main__":
    asyncio.run(main())
