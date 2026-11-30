"""Read persisted graph nodes and their immediate call relationships."""

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

if __package__ == "backend.services":
    from ..models import Edge, Node
else:
    from models import Edge, Node


NODE_FIELDS = (
    Node.id, Node.qualified_name, Node.kind, Node.route_path, Node.file_path,
    Node.start_line, Node.end_line, Node.signature, Node.complexity,
)
EDGE_FIELDS = (
    Edge.id, Edge.src_node_id, Edge.dst_node_id, Edge.kind, Edge.confidence,
    Edge.call_site_line, Edge.raw_callee_expr,
)
RESOLVED_CALL = (Edge.kind == "calls", Edge.confidence.in_(("confirmed", "probable")))
UNRESOLVED_CALL = (
    Edge.kind == "calls", Edge.confidence == "unresolved", Edge.dst_node_id.is_(None),
)


async def get_node(node_id: int, db: AsyncSession, *, include_source: bool = False) -> dict | None:
    fields = (*NODE_FIELDS, Node.repo_id)
    if include_source:
        fields += (Node.body_text, Node.docstring)
    row = (await db.execute(select(*fields).where(Node.id == node_id))).mappings().one_or_none()
    return dict(row) if row is not None else None


async def get_call_context(node_id: int, repo_id: int, db: AsyncSession) -> dict:
    caller = aliased(Node)
    callee = aliased(Node)
    rows = (await db.execute(
        select(*EDGE_FIELDS,
               caller.qualified_name.label("caller_name"), callee.qualified_name.label("callee_name"),
               caller.signature.label("caller_signature"), callee.signature.label("callee_signature"))
        .join(caller, Edge.src_node_id == caller.id)
        .join(callee, Edge.dst_node_id == callee.id)
        .where(Edge.repo_id == repo_id, caller.repo_id == repo_id, callee.repo_id == repo_id,
               *RESOLVED_CALL, or_(Edge.src_node_id == node_id, Edge.dst_node_id == node_id))
        .order_by(Edge.call_site_line, Edge.id)
    )).mappings()
    callers, callees = [], []
    for row in rows:
        edge = {field.key: row[field.key] for field in EDGE_FIELDS}
        if row["dst_node_id"] == node_id:
            callers.append({**edge, "node_id": row["src_node_id"], "qualified_name": row["caller_name"],
                            "signature": row["caller_signature"]})
        if row["src_node_id"] == node_id:
            callees.append({**edge, "node_id": row["dst_node_id"], "qualified_name": row["callee_name"],
                            "signature": row["callee_signature"]})
    unresolved = (await db.execute(
        select(*EDGE_FIELDS)
        .where(Edge.repo_id == repo_id, Edge.src_node_id == node_id, *UNRESOLVED_CALL)
        .order_by(Edge.call_site_line, Edge.id)
    )).mappings()
    unresolved_calls = [dict(row) for row in unresolved]
    return {
        "callers": callers,
        "callees": callees,
        "unresolved_calls": unresolved_calls,
        "unresolved_touch_count": len(unresolved_calls),
    }
