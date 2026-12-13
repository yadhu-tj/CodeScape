"""Measure the seeded fixture locally, with no provider, Docker or writes to existing snapshots."""
import argparse
import asyncio
from collections import Counter
import json
from math import ceil
from pathlib import Path
import platform
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from sqlalchemy import select

from ..config import BACKEND_DIR, Settings
from ..database import Database
from ..models import Edge, Node
from ..services.blast_radius_service import compute_blast_radius
from ..services.demo import RECORD, recording
from ..services.graph_rag_service import REPLAY, hybrid_graph_search
from ..services.ingestion_service import store_graph
from ..services.python_graph import analyze_snapshot
from ..services.repository_snapshot import acquire_snapshot
from .triage_controls import controls


def ratio(n, d):
    return f"{n}/{d} ({100*n/d:.1f}%)" if d else "undefined (empty denominator)"


def timings(samples):
    warm = sorted(samples[1:])
    return (f"first {samples[0]:.2f} ms, warm n={len(warm)}, median {median(warm):.2f} ms, "
            f"p95 {warm[ceil(.95*len(warm))-1]:.2f} ms")


async def evaluate(database, settings, repeats):
    root = BACKEND_DIR / "test_harness"
    truth = json.loads((root / "ground_truth.json").read_bytes())
    sites = json.loads((root / "internal_calls.json").read_bytes())
    expected = {(path, int(line), target) for path, lines in sites.items()
                for line, names in lines.items() for target in names}
    results = {}
    async with database.sessions() as db:
        run = await db.scalar(recording())
        if run is None:
            raise RuntimeError("Run python -m backend.utils.seed_demo first.")
        repo = dict(id=run.repo_id, source_sha256=run.report["source_sha256"])
        nodes = {n.id: n for n in await db.scalars(select(Node).where(Node.repo_id == run.repo_id))}
        ids = {n.qualified_name: n.id for n in nodes.values()}
        edges = (await db.scalars(select(Edge).where(Edge.repo_id == run.repo_id))).all()
        calls = [e for e in edges if e.kind == "calls"]
        predicted = {(nodes[e.src_node_id].file_path, e.call_site_line, nodes[e.dst_node_id].qualified_name)
                     for e in calls if e.dst_node_id is not None}
        hits = len(expected & predicted)
        results["Graph"] = f"{len(nodes)} nodes, {len(edges)} edges, {len(calls)} calls"
        results["Internal call precision"] = ratio(hits, len(predicted))
        results["Internal call recall"] = ratio(hits, len(expected))
        results["Reviewed call set matches"] = predicted == expected
        counts = Counter(e.confidence for e in calls)
        for key in ("confirmed", "probable", "unresolved"):
            results[key + " calls"] = ratio(counts[key], len(calls))
        fixture = truth["impact_fixture"]
        first, second = truth["cycle_fixture"]["symbols"]
        for name, depths in [(fixture["target"], fixture["upstream_minimum_depth"]), (first, {second: 1})]:
            impact = await compute_blast_radius(ids[name], 6, True, db)
            actual = {node["qualified_name"]: int(depth)
                      for depth, group in impact["impacted_nodes_by_depth"].items() for node in group}
            routes = [n["route_path"] for n in impact["impacted_entrypoints"]]
            results[name + " exact impact"] = actual == depths and routes == (
                [] if name == first else [fixture["entrypoint"]])
        for mode in ("lexical_fallback", "replay"):
            times, ranks = [], []
            for round_id in range(repeats + 1):
                for query, answer in REPLAY["queries"].items():
                    start = perf_counter()
                    response = await hybrid_graph_search(repo, query, db, mode, settings)
                    times.append((perf_counter() - start) * 1000)
                    if round_id == 0:
                        matches = [response["anchor_node"], *response["secondary_matches"]]
                        names = [m["qualified_name"] for m in matches if m]
                        ranks.append(names.index(answer["anchor"]) + 1 if answer["anchor"] in names else 99)
            for k in (1, 3):
                results[f"{mode} top {k}"] = ratio(sum(rank <= k for rank in ranks), len(ranks))
            results[mode + " search"] = timings(times[:1] + times[len(ranks):])
            if mode == "replay":
                results["Replay anchors match"] = all(rank == 1 for rank in ranks)
        # Separate probes exercise identifiers absent from the playback queries.
        for query, target in {
            "roundMoney": "utils.money.round_money",
            "signature_digest": "services.auth.signature_digest",
            "authorize payment": "services.payments.authorize_payment",
        }.items():
            answer = await hybrid_graph_search(repo, query, db, "lexical_fallback", settings)
            results[f"Lexical probe {query}"] = (answer["anchor_node"] or {}).get("qualified_name") == target
    durations = []
    for _ in range(repeats + 1):
        with TemporaryDirectory() as directory:
            async with database.sessions() as db:
                start = perf_counter()
                snapshot = acquire_snapshot(None, Path(directory), settings.REPOS_IMPORT_ROOT, "")
                if snapshot.source_sha256 != repo["source_sha256"]:
                    raise ValueError("Fixture changed. Review ground truth.")
                await store_graph(snapshot, analyze_snapshot(snapshot.path, "."), db, "disabled")
                durations.append((perf_counter() - start) * 1000)
                await db.rollback()
    results["Ingestion through DB insert"] = timings(durations)
    trials = controls()
    results["Synthetic triage accuracy"] = ratio(sum(k == v for k, v in trials.items()), len(trials))
    results["Triage controls match"] = all(k == v for k, v in trials.items())
    runs = RECORD["report"]["reproductions"]
    failures = [{c["node_id"] for c in r["pytest"]["phases"] if c["outcome"] == "failed"} for r in runs]
    results["Recorded reviewed cases failing twice"] = ratio(len(set.intersection(*failures)),
                                                               len(runs[0]["pytest"]["phases"]))
    return results


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("Use at least one warm round.")
    settings = Settings(DEMO_MODE=True)
    database = Database(settings)
    try:
        await database.init_db()
        results = await evaluate(database, settings, args.repeats)
    finally:
        await database.dispose()
    cpu = platform.processor()
    if Path("/proc/cpuinfo").exists():
        cpu = next((line.split(":")[-1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")), cpu)
    print(f"payflow-core · {platform.platform()} · {cpu} · Python {platform.python_version()} · offline")
    print("\n| Metric | Result |\n|---|---|")
    for key, value in results.items():
        print(f"| {key} | {value} |")
    if any(value is False for value in results.values()):
        raise SystemExit("Required fixture checks failed.")


if __name__ == "__main__":
    asyncio.run(main())
