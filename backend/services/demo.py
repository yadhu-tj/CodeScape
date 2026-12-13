"""Read-only access to the reviewed signature recording."""
import json
from datetime import datetime
from fastapi import HTTPException
from sqlalchemy import select

if __package__ == "backend.services":
    from ..config import BACKEND_DIR
    from ..models import ChaosRun, Patch, Repo, RunEvent
else:
    from config import BACKEND_DIR
    from models import ChaosRun, Patch, Repo, RunEvent

from .checkout_demo_service import _patch_data

KEY = "payflow.verify_signature.v1"
MODEL = "codescape-token-hash-768-v1"
RECORD = json.loads((BACKEND_DIR / "test_harness/signature_replay.json").read_text(encoding="utf-8"))


def recording():
    return (select(ChaosRun, Patch).join(Patch, Patch.run_id == ChaosRun.id)
            .join(Repo, Repo.id == ChaosRun.repo_id)
            .where(ChaosRun.seed_key == KEY, Patch.seed_key == KEY,
                   Patch.node_id == ChaosRun.node_id,
                   Repo.source_sha256 == RECORD["report"]["source_sha256"]))


def replay_events(node_id):
    record = RECORD
    start, end = (datetime.fromisoformat(record[k]) for k in ("started_at", "finished_at"))
    events = [(start, "chaos_test_started", {"node_id": node_id, "mode": "replay"})]
    events.extend((datetime.fromisoformat(ts), "container_log", {"line": line}) for ts, line in record["logs"])
    events.append((end, "chaos_test_completed", {"node_id": node_id, "status": "completed",
                                                 "classification": "CONFIRMED_DEFECT"}))
    return [(ts, name, dict(payload, replay=True)) for ts, name, payload in events]


async def validated_events(db, run):
    rows = (await db.scalars(select(RunEvent).where(
        RunEvent.run_id == run.id).order_by(RunEvent.seq))).all()
    expected = replay_events(run.node_id)
    if run.seed_key != KEY or len(rows) != len(expected) or any(
        (row.seq, row.ts, row.event, row.payload) != (seq, *item)
        for seq, (row, item) in enumerate(zip(rows, expected), 1)
    ):
        raise HTTPException(409, "Incomplete or changed replay. Run python -m backend.utils.seed_demo.")
    return rows


async def recorded_patch(db, condition, reveal=False):
    pair = (await db.execute(recording().where(condition))).one_or_none()
    if not pair:
        raise HTTPException(409, "No recording for this selection. Run the Phase 7 seeder.")
    run, patch = pair
    if (run.status != "completed" or run.classification != "CONFIRMED_DEFECT"
            or run.blamed_node_id != run.node_id or patch.rationale != RECORD["rationale"]
            or patch.status != "verified" or patch.unified_diff != RECORD["unified_diff"]
            or patch.replacement_code != RECORD["replacement_code"]
            or patch.verification_report != RECORD["verification_report"]
            or run.report != RECORD["report"] or run.test_code != RECORD["test_code"]):
        raise HTTPException(409, "Recording changed. Reseed before replay.")
    await validated_events(db, run)
    data = dict(_patch_data(patch), replay=True)
    if not reveal:
        data.update(status="proposed", verification_report=None)
    return data
