"""Run IG1's reviewed checkout test and verify its authored candidate."""

import ast
import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime
from difflib import unified_diff
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

if __package__ == "backend.services":
    from ..config import BACKEND_DIR, Settings
    from ..models import ChaosRun, Node, Patch, Repo
else:
    from config import BACKEND_DIR, Settings
    from models import ChaosRun, Node, Patch, Repo

from .repository_snapshot import RepositoryInputError, acquire_snapshot, snapshot_content_hash
from .sandbox_service import SandboxSetupError, SandboxTimeout, run_sandbox, sandbox_image


ASSETS = BACKEND_DIR / "test_harness" / "ig1"
CONTRACT = json.loads((ASSETS / "checkout_validation.v1.json").read_text(encoding="utf-8"))
TEST_FILE = "test_checkout_validation_contract.py"
REPORTER_FILE = "codescape_pytest_reporter.py"
TEST_PATH = "/workspace/authored/" + TEST_FILE
BASELINE_PATH = "/workspace/repo/tests/test_payflow.py"
BASELINE_IDS = {
    "repo/tests/test_payflow.py::" + name for name in (
        "test_valid_signature", "test_wrong_well_formed_signature",
        "test_checkout_calculation", "test_user_profile_lookup",
    )
}
ORACLE_IDS = {
    "authored/" + TEST_FILE + "::" + name for name in (
        "test_missing_price_returns_validation_error",
        "test_zero_price_is_valid", "test_default_quantity_is_one",
    )
}
MISSING_PRICE_ID = "authored/" + TEST_FILE + "::test_missing_price_returns_validation_error"
RATIONALE = "Raise a checkout validation error when an item omits its required price."


class CheckoutCaseUnavailable(Exception):
    """The selected graph or patch does not match the reviewed checkout case."""


class InvalidAuthoredTest(Exception):
    """The authored test contains invalid Python syntax."""


def supports_checkout_case(node: dict, source_sha256: str | None) -> bool:
    return (
        source_sha256 == CONTRACT["source_sha256"]
        and node["file_path"] == CONTRACT["file"]
        and node["qualified_name"] == CONTRACT["symbol"]
        and node["kind"] == "function"
    )


def _hash(data: bytes) -> str:
    return sha256(data).hexdigest()


def _suite(evidence: dict, expected_ids: set[str]) -> tuple[str, dict]:
    report = evidence.get("pytest")
    if report is None:
        raise SandboxSetupError(evidence.get("infrastructure_error", "The pytest report is missing."))
    collected, phases, errors = (
        report.get("collected"), report.get("phases"), report.get("collection_errors"),
    )
    if not all(isinstance(part, list) for part in (collected, phases, errors)):
        raise SandboxSetupError("The pytest report has an invalid structure.")
    if any(not isinstance(node_id, str) for node_id in collected):
        raise SandboxSetupError("The pytest report has invalid test IDs.")
    if errors or (not collected and report["exit_code"] == 5):
        return "setup", {}
    if set(collected) != expected_ids or len(collected) != len(expected_ids):
        raise SandboxSetupError("The collected tests differ from the reviewed suite.")
    by_id = {node_id: {} for node_id in expected_ids}
    for record in phases:
        if not isinstance(record, dict):
            raise SandboxSetupError("A pytest phase record is invalid.")
        node_id, phase, outcome = record.get("node_id"), record.get("phase"), record.get("outcome")
        if (not isinstance(node_id, str) or node_id not in by_id
                or phase not in ("setup", "call", "teardown")
                or outcome not in ("passed", "failed", "skipped") or phase in by_id[node_id]):
            raise SandboxSetupError("The pytest phase records do not match the reviewed suite.")
        by_id[node_id][phase] = record
    if any("setup" not in test or "teardown" not in test for test in by_id.values()):
        raise SandboxSetupError("The pytest report is missing lifecycle phases.")
    if any(test[phase]["outcome"] != "passed"
           for test in by_id.values() for phase in ("setup", "teardown")):
        return "setup", {}
    if any("call" not in test for test in by_id.values()):
        raise SandboxSetupError("The pytest report is missing executed tests.")
    calls = {node_id: test["call"] for node_id, test in by_id.items()}
    outcomes = {call["outcome"] for call in calls.values()}
    if outcomes == {"passed"} and report["exit_code"] == 0:
        return "passed", calls
    if outcomes <= {"passed", "failed"} and "failed" in outcomes and report["exit_code"] == 1:
        return "failed", calls
    if "skipped" in outcomes:
        return "setup", {}
    raise SandboxSetupError("Pytest phase outcomes do not match the container exit.")


def _checkout_failure(outcome: str, calls: dict) -> bool:
    if outcome != "failed":
        return False
    expected = calls[MISSING_PRICE_ID]
    if (expected["outcome"] != "failed" or expected.get("exception") != "KeyError"
            or expected.get("message") != "'price_cents'"):
        return False
    frames = expected.get("frames")
    return (
        isinstance(frames, list) and bool(frames) and isinstance(frames[-1], dict)
        and frames[-1].get("path") == "/workspace/repo/" + CONTRACT["file"]
        and frames[-1].get("function") == "checkout_total"
        and all(call["outcome"] == "passed" for node_id, call in calls.items() if node_id != MISSING_PRICE_ID)
    )


@contextmanager
def _stage(repo: Path, settings: Settings, report: dict):
    workspace = settings.EPHEMERAL_RUNS_PATH
    workspace.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="checkout-", dir=workspace) as directory:
        root = Path(directory).resolve()
        assets = root / "authored"
        assets.mkdir()
        assets.chmod(0o755)
        files = {name: (ASSETS / name).read_bytes() for name in (TEST_FILE, REPORTER_FILE)}
        try:
            ast.parse(files[TEST_FILE], filename=TEST_FILE)
        except SyntaxError as error:
            raise InvalidAuthoredTest(f"The authored checkout test has invalid syntax at line {error.lineno}.") from None
        fingerprints = {name: _hash(data) for name, data in files.items()}
        if fingerprints[TEST_FILE] != CONTRACT["oracle_sha256"]:
            raise CheckoutCaseUnavailable("The checkout test differs from the reviewed contract.")
        for name, data in files.items():
            (assets / name).write_bytes(data)
            (assets / name).chmod(0o644)
        if snapshot_content_hash(repo, settings.REPOS_STORAGE_PATH) != CONTRACT["source_sha256"]:
            raise CheckoutCaseUnavailable("The stored repository differs from the reviewed checkout snapshot.")
        snapshot = acquire_snapshot(str(repo), root / "snapshot", settings.REPOS_STORAGE_PATH, settings.REPOS_GIT_HOSTS)
        if snapshot.source_sha256 != CONTRACT["source_sha256"]:
            raise CheckoutCaseUnavailable("The prepared snapshot differs from the reviewed checkout snapshot.")
        snapshot.path.chmod(0o755)
        for item in snapshot.path.rglob("*"):
            item.chmod(0o755 if item.is_dir() else 0o644)
        report["artifact_sha256"] = fingerprints
        report["dependency_manifest_sha256"] = _hash((BACKEND_DIR / "sandbox-requirements.txt").read_bytes())
        try:
            yield snapshot.path, assets, root
        finally:
            report["integrity_ok"] = (
                {name: _hash((assets / name).read_bytes()) for name in files} == fingerprints
                and snapshot_content_hash(snapshot.path, snapshot.path.parent) == snapshot.source_sha256
                and snapshot_content_hash(repo, settings.REPOS_STORAGE_PATH) == snapshot.source_sha256
            )
            if not report["integrity_ok"]:
                raise SandboxSetupError("Source or test files changed during the sandbox run.")


def _authored_patch(source: Path, start_line: int, end_line: int) -> tuple[str, str, bytes]:
    original = (source / CONTRACT["file"]).read_bytes().decode("utf-8")
    lines = original.splitlines(keepends=True)
    current = "".join(lines[start_line - 1:end_line])
    assignment = '        price = item["price_cents"]'
    if not current.startswith("def checkout_total(") or current.count(assignment) != 1:
        raise CheckoutCaseUnavailable("The recorded checkout source span does not match the authored candidate.")
    replacement = current.replace(
        assignment,
        '        if "price_cents" not in item:\n            raise ValueError("Price is required")\n' + assignment,
        1,
    )
    amended = "".join([*lines[:start_line - 1], replacement, *lines[end_line:]])
    ast.parse(amended)
    diff = "".join(unified_diff(
        lines, amended.splitlines(keepends=True),
        fromfile="a/" + CONTRACT["file"], tofile="b/" + CONTRACT["file"],
    ))
    return replacement.rstrip("\n"), diff, amended.encode("utf-8")


def _evidence() -> dict:
    return {
        "authored": True, "contract": CONTRACT, "source_sha256": CONTRACT["source_sha256"],
        "import_roots": ["/workspace/repo"], "baseline_test_ids": sorted(BASELINE_IDS),
    }


def _run_checkout(
    repo: Path, start_line: int, end_line: int, settings: Settings,
) -> tuple[str, str | None, dict, tuple[str, str] | None]:
    report = _evidence()
    try:
        report["reproductions"] = []
        with _stage(repo, settings, report) as (source, assets, _):
            docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
            report["image_id"] = image
            timeout = settings.SANDBOX_TIMEOUT_SECONDS
            report["baseline"] = run_sandbox(docker, image, source, assets, [BASELINE_PATH], timeout)
            baseline, _ = _suite(report["baseline"], BASELINE_IDS)
            if baseline != "passed":
                return "failed", "SETUP_FAILURE", report, None
            matches, outcomes = [], []
            for _ in range(2):
                execution = run_sandbox(docker, image, source, assets, [TEST_PATH], timeout)
                report["reproductions"].append(execution)
                outcome, calls = _suite(execution, ORACLE_IDS)
                outcomes.append(outcome)
                matches.append(_checkout_failure(outcome, calls))
            if "setup" in outcomes:
                return "failed", "SETUP_FAILURE", report, None
            if all(matches):
                replacement, diff, amended = _authored_patch(source, start_line, end_line)
                report["candidate_sha256"] = _hash(amended)
                return "completed", "CONFIRMED_DEFECT", report, (replacement, diff)
            classification = "PASSED" if outcomes == ["passed", "passed"] else "LOW_CONFIDENCE_DEFECT"
            return "completed", classification, report, None
    except InvalidAuthoredTest as error:
        report["validation_error"] = str(error)
        return "failed", "INVALID_GENERATION", report, None
    except SandboxTimeout as error:
        report["timeout"] = str(error)
        return "failed", "TIMEOUT", report, None
    except (SandboxSetupError, CheckoutCaseUnavailable, RepositoryInputError,
            OSError, SyntaxError, subprocess.SubprocessError) as error:
        report["infrastructure_error"] = str(error) if isinstance(error, (SandboxSetupError, CheckoutCaseUnavailable)) else (
            "Unable to prepare or inspect the local sandbox."
        )
        return "failed", None, report, None


def _verify_checkout(
    repo: Path, start_line: int, end_line: int, settings: Settings,
    prior: dict, replacement: str, diff: str,
) -> tuple[bool, dict]:
    report = _evidence()
    try:
        with _stage(repo, settings, report) as (source, assets, root):
            docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
            report["image_id"] = image
            if (image != prior["image_id"] or report["artifact_sha256"] != prior["artifact_sha256"]
                    or report["dependency_manifest_sha256"] != prior["dependency_manifest_sha256"]):
                raise SandboxSetupError("The image or evidence files changed after reproduction.")
            expected_replacement, expected_diff, amended = _authored_patch(source, start_line, end_line)
            candidate_hash = _hash(amended)
            if (replacement, diff, prior.get("candidate_sha256")) != (expected_replacement, expected_diff, candidate_hash):
                raise SandboxSetupError("The saved candidate differs from the authored checkout patch.")
            candidate = root / "checkout.py"
            candidate.write_bytes(amended)
            candidate.chmod(0o644)
            report["candidate_sha256"] = candidate_hash
            report["verification"] = run_sandbox(
                docker, image, source, assets, [BASELINE_PATH, TEST_PATH], settings.SANDBOX_TIMEOUT_SECONDS,
                overlay=(candidate, CONTRACT["file"]),
            )
            if _hash(candidate.read_bytes()) != candidate_hash:
                raise SandboxSetupError("The candidate changed during execution.")
            outcome, _ = _suite(report["verification"], BASELINE_IDS | ORACLE_IDS)
            verified = outcome == "passed"
        return verified, report
    except (SandboxSetupError, SandboxTimeout, CheckoutCaseUnavailable, RepositoryInputError, InvalidAuthoredTest,
            OSError, SyntaxError, subprocess.SubprocessError) as error:
        report["infrastructure_error"] = (
            str(error) if isinstance(error, (SandboxSetupError, SandboxTimeout, CheckoutCaseUnavailable, InvalidAuthoredTest))
            else "Unable to prepare or inspect the local verification sandbox."
        )
        return False, report


def _patch_data(patch: Patch) -> dict:
    return {
        "id": patch.id, "status": patch.status, "unified_diff": patch.unified_diff,
        "rationale": patch.rationale, "verification_report": patch.verification_report,
    }


def _run_data(run: ChaosRun, patch: dict | None) -> dict:
    return {"id": run.id, "status": run.status, "classification": run.classification,
            "test_code": run.test_code, "report": run.report, "patch": patch}


async def read_checkout_run(run_id: int, db: AsyncSession) -> dict | None:
    row = (await db.execute(
        select(ChaosRun, Patch).outerjoin(Patch, Patch.run_id == ChaosRun.id).where(ChaosRun.id == run_id)
    )).one_or_none()
    if row is None:
        return None
    run, patch = row
    if not run.report or run.report.get("contract") != CONTRACT:
        return None
    return _run_data(run, _patch_data(patch) if patch is not None else None)


async def start_checkout_run(node_id: int, db: AsyncSession, settings: Settings) -> dict | None:
    row = (await db.execute(
        select(Node, Repo).join(Repo, Node.repo_id == Repo.id).where(Node.id == node_id)
    )).one_or_none()
    if row is None:
        return None
    node, repo = row
    if settings.DEMO_MODE or not supports_checkout_case(
        {"file_path": node.file_path, "qualified_name": node.qualified_name, "kind": node.kind}, repo.source_sha256,
    ):
        raise CheckoutCaseUnavailable("Live authored runs are available for the reviewed payflow-core checkout case.")
    started = datetime.now(UTC)
    status, classification, report, candidate = await asyncio.to_thread(
        _run_checkout, Path(repo.local_path), node.start_line, node.end_line, settings,
    )
    run = ChaosRun(
        repo_id=repo.id, node_id=node.id, started_at=started, finished_at=datetime.now(UTC),
        status=status, classification=classification, report=report,
        test_code=(ASSETS / TEST_FILE).read_text(encoding="utf-8"),
        blamed_node_id=node.id if classification == "CONFIRMED_DEFECT" else None,
    )
    db.add(run)
    await db.flush()
    patch = None
    if candidate is not None:
        replacement, diff = candidate
        record = Patch(
            run_id=run.id, node_id=node.id, status="proposed", replacement_code=replacement,
            unified_diff=diff, rationale=RATIONALE,
        )
        db.add(record)
        await db.flush()
        patch = _patch_data(record)
    await db.commit()
    return _run_data(run, patch)


async def verify_checkout_patch(patch_id: int, db: AsyncSession, settings: Settings) -> dict | None:
    async with db.begin():
        row = (await db.execute(
            select(Patch, ChaosRun, Node, Repo)
            .join(ChaosRun, Patch.run_id == ChaosRun.id)
            .join(Node, Patch.node_id == Node.id)
            .join(Repo, Node.repo_id == Repo.id)
            .where(Patch.id == patch_id).with_for_update(of=Patch)
        )).one_or_none()
        if row is None:
            return None
        patch, run, node, repo = row
        if (settings.DEMO_MODE or run.classification != "CONFIRMED_DEFECT"
                or run.node_id != node.id or run.repo_id != repo.id
                or not run.report or run.report.get("contract") != CONTRACT
                or not supports_checkout_case(
                    {"file_path": node.file_path, "qualified_name": node.qualified_name, "kind": node.kind},
                    repo.source_sha256,
                )):
            raise CheckoutCaseUnavailable("The patch is outside the reviewed checkout case.")
        if patch.status == "verified":
            return _patch_data(patch)
        verified, report = await asyncio.to_thread(
            _verify_checkout, Path(repo.local_path), node.start_line, node.end_line, settings,
            run.report, patch.replacement_code, patch.unified_diff,
        )
        patch.status = "verified" if verified else "failed"
        patch.verification_report = report
        patch.verified_at = datetime.now(UTC) if verified else None
        return _patch_data(patch)
