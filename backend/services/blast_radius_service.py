"""Trace static callers in PostgreSQL and assemble the impact response."""

import ast
import asyncio
from collections import defaultdict
from pathlib import PurePosixPath

from sqlalchemy import Integer, any_, bindparam, case, exists, func, select, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

if __package__ == "backend.services":
    from ..models import Edge, Node
else:
    from models import Edge, Node

from .graph_context import EDGE_FIELDS, NODE_FIELDS, RESOLVED_CALL, UNRESOLVED_CALL, get_node


MAX_BLAST_RADIUS_DEPTH = 12
TRAVERSAL_TIMEOUT_SECONDS = 5
COMPLETENESS_NOTE = (
    "Static calls show potential impact. Unresolved call sites are counted from the target and all "
    "impacted callers, including tests. Unknown incoming callers cannot be counted."
)

# The recursive UNION also collapses duplicate call sites for the same path.
# Individual call sites are attached to the distinct traversed pairs below.
REVERSE_CALLS = text("""
    WITH RECURSIVE caller_paths(caller_id, callee_id, depth, visited_path) AS (
        SELECT edge.src_node_id, edge.dst_node_id, 1,
               ARRAY[CAST(:node_id AS integer), edge.src_node_id]
        FROM edges AS edge
        JOIN nodes AS caller ON caller.id = edge.src_node_id AND caller.repo_id = :repo_id
        WHERE edge.repo_id = :repo_id AND edge.kind = 'calls'
          AND edge.confidence IN ('confirmed', 'probable')
          AND edge.dst_node_id = :node_id AND edge.src_node_id <> :node_id
        UNION
        SELECT edge.src_node_id, edge.dst_node_id, path.depth + 1,
               array_append(path.visited_path, edge.src_node_id)
        FROM caller_paths AS path
        JOIN edges AS edge ON edge.dst_node_id = path.caller_id
        JOIN nodes AS caller ON caller.id = edge.src_node_id AND caller.repo_id = :repo_id
        WHERE edge.repo_id = :repo_id AND edge.kind = 'calls'
          AND edge.confidence IN ('confirmed', 'probable')
          AND path.depth < :max_depth
          AND NOT (edge.src_node_id = ANY(path.visited_path))
    )
    SELECT caller_id, callee_id, min(depth) AS depth
    FROM caller_paths
    GROUP BY caller_id, callee_id
    """).bindparams(
        bindparam("node_id", type_=Integer),
        bindparam("repo_id", type_=Integer),
        bindparam("max_depth", type_=Integer),
    )


class BlastRadiusTimeout(Exception):
    """The database did not finish the walk within its allotted time."""


def _is_test(file_path: str) -> bool:
    path = PurePosixPath(file_path)
    return (
        "tests" in path.parts[:-1] or path.name == "conftest.py"
        or path.name.startswith("test_") or path.name.endswith("_test.py")
    )


def _entrypoint_kind(node: dict, file_source: str | None) -> str | None:
    if node["route_path"] is not None:
        return "http"
    if node["kind"] != "file":
        return None
    if PurePosixPath(node["file_path"]).name == "__main__.py":
        return "cli"
    if not file_source:
        return None
    try:
        statements = ast.parse(file_source).body
    except (SyntaxError, RecursionError):
        return None
    for statement in statements:
        if not isinstance(statement, ast.If) or not isinstance(statement.test, ast.Compare):
            continue
        comparison = statement.test
        if len(comparison.ops) != 1 or not isinstance(comparison.ops[0], ast.Eq):
            continue
        operands = [comparison.left, comparison.comparators[0]]
        if (any(isinstance(operand, ast.Name) and operand.id == "__name__" for operand in operands)
                and any(isinstance(operand, ast.Constant) and operand.value == "__main__"
                        for operand in operands)):
            return "main"
    return None


async def compute_blast_radius(
    node_id: int, max_depth: int, include_unresolved: bool, db: AsyncSession,
) -> dict | None:
    if not 1 <= max_depth <= MAX_BLAST_RADIUS_DEPTH:
        raise ValueError(f"max_depth must be between 1 and {MAX_BLAST_RADIUS_DEPTH}.")
    target = await get_node(node_id, db)
    if target is None:
        return None
    repo_id = target["repo_id"]

    try:
        async with asyncio.timeout(TRAVERSAL_TIMEOUT_SECONDS):
            paths = (await db.execute(REVERSE_CALLS, {
                "node_id": node_id, "repo_id": repo_id, "max_depth": max_depth,
            })).all()
    except TimeoutError:
        raise BlastRadiusTimeout from None

    depths, traversed_pairs = {}, set()
    for caller_id, callee_id, depth in paths:
        depths[caller_id] = min(depth, depths.get(caller_id, depth))
        traversed_pairs.add((caller_id, callee_id))

    impacted_nodes, impacted_test_callers = defaultdict(list), defaultdict(list)
    entrypoints, roots = [], []
    test_ids = set()
    impacted = any_(bindparam("impacted_ids", list(depths), type_=ARRAY(Integer)))
    touched = any_(bindparam("touched_ids", [node_id, *depths], type_=ARRAY(Integer)))
    if depths:
        caller = aliased(Node)
        has_caller = exists(
            select(Edge.id).join(caller, Edge.src_node_id == caller.id)
            .where(Edge.repo_id == repo_id, caller.repo_id == repo_id,
                   Edge.dst_node_id == Node.id, *RESOLVED_CALL)
        )
        rows = (await db.execute(
            select(*NODE_FIELDS, has_caller.label("has_caller"),
                   case((Node.kind == "file", Node.body_text)).label("file_source"))
            .where(Node.repo_id == repo_id, Node.id == impacted)
            .order_by(Node.id)
        )).mappings()
        for row in sorted(rows, key=lambda row: (depths[row["id"]], row["id"])):
            node = {field.key: row[field.key] for field in NODE_FIELDS}
            depth = depths[node["id"]]
            if _is_test(node["file_path"]):
                test_ids.add(node["id"])
                impacted_test_callers[depth].append(node)
                continue
            impacted_nodes[depth].append(node)
            kind = _entrypoint_kind(node, row["file_source"])
            if kind:
                entrypoints.append({**node, "depth": depth, "entrypoint_kind": kind})
            elif not row["has_caller"]:
                roots.append({**node, "depth": depth})

    affected_edges, test_edges = [], []
    if traversed_pairs:
        edges = (await db.execute(
            select(*EDGE_FIELDS)
            .where(Edge.repo_id == repo_id, Edge.src_node_id == impacted,
                   Edge.dst_node_id == touched, *RESOLVED_CALL)
            .order_by(Edge.id)
        )).mappings()
        for row in edges:
            source, destination = row["src_node_id"], row["dst_node_id"]
            if (source, destination) in traversed_pairs:
                group = test_edges if source in test_ids or destination in test_ids else affected_edges
                group.append(dict(row))

    unresolved = (Edge.repo_id == repo_id, Edge.src_node_id == touched, *UNRESOLVED_CALL)
    result = {
        "target_node": target,
        "impacted_nodes_by_depth": dict(impacted_nodes),
        "impacted_test_callers_by_depth": dict(impacted_test_callers),
        "affected_edges": affected_edges,
        "affected_test_edges": test_edges,
        "impacted_entrypoints": entrypoints,
        "inferred_roots": roots,
        "completeness_note": COMPLETENESS_NOTE,
    }
    if include_unresolved:
        result["unresolved_calls"] = [dict(row) for row in (await db.execute(
            select(*EDGE_FIELDS).where(*unresolved).order_by(Edge.id)
        )).mappings()]
        result["unresolved_touch_count"] = len(result["unresolved_calls"])
    else:
        result["unresolved_touch_count"] = await db.scalar(select(func.count(Edge.id)).where(*unresolved))
    return result
