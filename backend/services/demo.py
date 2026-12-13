"""Read-only access to the reviewed signature recording."""
import json
from fastapi import HTTPException
from sqlalchemy import select

if __package__ == "backend.services":
    from ..config import BACKEND_DIR
    from ..models import ChaosRun, Patch, Repo
else:
    from config import BACKEND_DIR
    from models import ChaosRun, Patch, Repo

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
    data = dict(_patch_data(patch), replay=True)
    if not reveal:
        data.update(status="proposed", verification_report=None)
    return data
