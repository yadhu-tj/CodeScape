"""Run isolated functional tests and classify results using reviewed evidence."""

import ast
import asyncio
from contextlib import contextmanager
from datetime import UTC, datetime
from hashlib import sha256
import json
import logging
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from typing import Literal

from google.genai.errors import APIError
import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

if __package__ == "backend.services":
    from ..config import BACKEND_DIR
    from ..models import ChaosRun, Node, Repo
    from ..utils.redaction import redact_code_excerpt
else:
    from config import BACKEND_DIR
    from models import ChaosRun, Node, Repo
    from utils.redaction import redact_code_excerpt

from .ai_provider import GeminiProvider
from .checkout_demo_service import BASELINE_IDS, REPORTER_FILE
from .graph_context import get_call_context, get_node
from .repository_snapshot import RepositoryInputError, acquire_snapshot, snapshot_content_hash
from .sandbox_service import SandboxSetupError, SandboxTimeout, run_sandbox, sandbox_image, validate_suite


logger = logging.getLogger(__name__)
CONTRACT_DIR = BACKEND_DIR / "test_harness" / "contracts"
CONTRACT_FILE = CONTRACT_DIR / "verify_signature.v1.json"
CONTRACT = json.loads(CONTRACT_FILE.read_bytes())
REVIEWED_SNAPSHOT = "1f0148b81261f9703dc8982b86df5ce8309781f5bce3d2c9c019edb2ca514fe9"
TARGET_FILE = "services/auth.py"
CHAOS_FILE = "test_chaos.py"
CHAOS_PATH = "/workspace/authored/" + CHAOS_FILE
BASELINE_PATH = "/workspace/repo/tests/"
ORACLE_PREFIX = "authored/" + CHAOS_FILE + "::"
EXPECTED_FAILURES = {
    ORACLE_PREFIX + f"test_malformed_signatures_return_false[{case['sig']}]": case["seeded_exception"]
    for case in CONTRACT["known_reproduction_inputs"]
}
ORACLE_IDS = set(EXPECTED_FAILURES) | {ORACLE_PREFIX + name for name in CONTRACT["negative_controls"]}


REVIEWED_BASELINES = {
    ("services/auth.py", "services.auth.sign_payload"): "test_valid_signature",
    ("services/checkout.py", "services.checkout.CheckoutService.charge"): "test_checkout_calculation",
    ("routes/users.py", "routes.users.profile"): "test_user_profile_lookup",
    ("services/users.py", "services.users.get_user"): "test_user_profile_lookup",
}


def reviewed_baseline(node: dict, source_hash: str | None) -> str | None:
    if source_hash != REVIEWED_SNAPSHOT or node["kind"] != "function":
        return None
    return REVIEWED_BASELINES.get((node["file_path"], node["qualified_name"]))


class ChaosRequest(BaseModel):
    mode: Literal["reviewed", "reviewed_baseline", "generated"] = "reviewed"
    import_root: Literal[".", "src"] = "."


def supports_signature_case(node: dict, source_hash: str | None) -> bool:
    return (
        source_hash == REVIEWED_SNAPSHOT and node["file_path"] == TARGET_FILE
        and node["qualified_name"] == CONTRACT["qualified_symbol"] and node["kind"] == "function"
    )


def sha(data: bytes) -> str:
    return sha256(data).hexdigest()


def validate_test(code: bytes) -> None:
    tree = ast.parse(code, filename=CHAOS_FILE, feature_version=(3, 11))
    if not any(isinstance(node, ast.FunctionDef) and node.name.startswith("test_") for node in tree.body):
        raise SyntaxError("A top-level pytest test function is required.")


@contextmanager
def stage(repo: Repo, settings, code: bytes | None, evidence: dict):
    repo_path = Path(repo.local_path)
    workspace = settings.EPHEMERAL_RUNS_PATH
    workspace.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix="phase4-", dir=workspace) as directory:
        root = Path(directory).resolve()
        assets = root / "authored"
        assets.mkdir(mode=0o755)
        files = {
            REPORTER_FILE: (BACKEND_DIR / "test_harness" / "ig1" / REPORTER_FILE).read_bytes(),
        }
        if code is not None:
            files[CHAOS_FILE] = code
        if evidence["mode"] == "reviewed":
            files[CONTRACT_FILE.name] = CONTRACT_FILE.read_bytes()
            if code is None or sha(code) != CONTRACT["oracle_sha256"] or json.loads(files[CONTRACT_FILE.name]) != CONTRACT:
                raise SandboxSetupError("The test or contract differs from the reviewed fixture.")
        for name, data in files.items():
            path = assets / name
            path.write_bytes(data)
            path.chmod(0o644)
        fingerprints = {name: sha(data) for name, data in files.items()}
        evidence["artifact_sha256"] = fingerprints
        evidence["dependency_manifest_sha256"] = sha(settings.SANDBOX_DEPENDENCY_MANIFEST.read_bytes())
        if snapshot_content_hash(repo_path, settings.REPOS_STORAGE_PATH) != repo.source_sha256:
            raise SandboxSetupError("The stored repository differs from the ingested snapshot.")
        snapshot = acquire_snapshot(
            str(repo_path), root / "snapshot", settings.REPOS_STORAGE_PATH, settings.REPOS_GIT_HOSTS,
        )
        if snapshot.source_sha256 != repo.source_sha256:
            raise SandboxSetupError("The prepared repository differs from the ingested snapshot.")
        snapshot.path.chmod(0o755)
        for item in snapshot.path.rglob("*"):
            item.chmod(0o755 if item.is_dir() else 0o644)
        try:
            yield snapshot.path, assets, root
        finally:
            evidence["integrity_ok"] = (
                all(sha((assets / name).read_bytes()) == digest for name, digest in fingerprints.items())
                and snapshot_content_hash(snapshot.path, snapshot.path.parent) == repo.source_sha256
                and snapshot_content_hash(repo_path, settings.REPOS_STORAGE_PATH) == repo.source_sha256
            )
            if not evidence["integrity_ok"]:
                raise SandboxSetupError("Source or test artifacts changed during execution.")


def run_evidence(repo: Repo, options: ChaosRequest) -> dict:
    root = "/workspace/repo" + ("/src" if options.import_root == "src" else "")
    evidence = {
        "engine": "phase4", "mode": options.mode, "import_root": options.import_root,
        "import_roots": [root], "source_sha256": repo.source_sha256,
        "commit_sha": repo.commit_sha, "external_fakes": [],
    }
    if options.mode == "reviewed":
        evidence["contract"] = CONTRACT
    return evidence


def reviewed_failure(calls: dict) -> bool:
    if set(calls) != ORACLE_IDS:
        return False
    for node_id, call in calls.items():
        if node_id not in EXPECTED_FAILURES:
            if call["outcome"] != "passed":
                return False
            continue
        frames = call.get("frames")
        if (call["outcome"] != "failed" or call.get("exception") != EXPECTED_FAILURES[node_id]
                or not frames or frames[-1].get("path") != "/workspace/repo/" + TARGET_FILE
                or frames[-1].get("function") != "verify_signature"):
            return False
    return True


def target_frame_matches(frame: dict, node: dict, file_functions) -> bool:
    if frame["path"] != "/workspace/repo/" + node["file_path"]:
        return False
    line = frame["line"]
    candidates = [
        function for function in file_functions if function["start_line"] <= line <= function["end_line"]
    ]
    candidates.sort(key=lambda function: function["end_line"] - function["start_line"])
    if not candidates or candidates[0]["id"] != node["id"]:
        return False
    target = candidates[0]
    if any(
        other["start_line"] > target["start_line"] or other["end_line"] < target["end_line"]
        or (other["start_line"], other["end_line"]) == (target["start_line"], target["end_line"])
        for other in candidates[1:]
    ):
        return False
    return frame["function"] == node["qualified_name"].rsplit(".", 1)[-1]


def advisory_classification(calls: dict, node: dict, file_functions) -> tuple[str, bool]:
    implicated = False
    repository_frame = False
    signature_mismatch = False
    name = node["qualified_name"].split(".")[-1]
    for call in calls.values():
        if call["outcome"] != "failed":
            continue
        frames = call.get("frames", [])
        target_frame = any(target_frame_matches(frame, node, file_functions) for frame in frames)
        implicated |= target_frame
        repository_frame |= any(frame["path"].startswith("/workspace/repo/") for frame in frames)
        message = call.get("message", "")
        signature_mismatch |= (
            not target_frame and call.get("exception") == "TypeError"
            and bool(re.search(rf"\b{re.escape(name)}\(\) (?:missing|takes|got|received)\b", message))
        )
    if signature_mismatch:
        return "SIGNATURE_MISMATCH", False
    return ("LOW_CONFIDENCE_DEFECT" if repository_frame else "BEHAVIORAL_ANOMALY"), implicated


def execute(repo, node, code, evidence, settings, on_log, *, file_functions=()):
    """Return status, classification and whether the target was implicated."""
    try:
        options = ChaosRequest(mode=evidence["mode"], import_root=evidence["import_root"])
        with stage(repo, settings, code, evidence) as (source, assets, _):
            if not (source / options.import_root).is_dir() or not (source / "tests").is_dir():
                evidence["setup_error"] = "The selected import root or tests/ baseline is missing."
                return "failed", "SETUP_FAILURE", False
            docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
            evidence["image_id"] = image
            evidence["preparation"] = "prepared_image"
            reviewed = options.mode == "reviewed"

            def run(paths):
                result = run_sandbox(
                    docker, image, source, assets, paths, settings.SANDBOX_TIMEOUT_SECONDS,
                    import_root=options.import_root, on_log=on_log, load_conftest=options.mode == "generated",
                )
                if result.get("pytest") and (
                    result["pytest"].get("dependency_manifest_sha256") != evidence["dependency_manifest_sha256"]
                    or not result["pytest"].get("python_version", "").startswith("3.11.")
                ):
                    raise SandboxSetupError("The image does not match the reviewed Python 3.11 dependency setup.")
                return result

            if options.mode == "reviewed_baseline":
                test_name = reviewed_baseline(node, repo.source_sha256)
                if test_name is None:
                    raise SandboxSetupError("The selected symbol has no reviewed regression test.")
                test_id = f"repo/tests/test_payflow.py::{test_name}"
                evidence["baseline_test_ids"] = [test_id]
                evidence["baseline"] = run([f"/workspace/{test_id}"])
                outcome, _ = validate_suite(evidence["baseline"], {test_id})
                if outcome == "setup":
                    return "failed", "SETUP_FAILURE", False
                return "completed", "PASSED" if outcome == "passed" else "BEHAVIORAL_ANOMALY", False

            evidence["baseline"] = run([BASELINE_PATH])
            outcome, calls = validate_suite(evidence["baseline"], BASELINE_IDS if reviewed else None)
            if outcome != "passed":
                evidence["setup_error"] = "The unmodified baseline did not pass."
                return "failed", "SETUP_FAILURE", False
            evidence["baseline_test_ids"] = sorted(calls)
            evidence["baseline_test_count"] = len(calls)
            evidence["python_version"] = evidence["baseline"]["pytest"].get("python_version")
            evidence["reproductions"] = []
            matches, outcomes, failed_calls = [], [], {}
            for _ in range(2 if reviewed else 1):
                result = run([CHAOS_PATH])
                evidence["reproductions"].append(result)
                outcome, calls = validate_suite(result, ORACLE_IDS if reviewed else None)
                if outcome == "setup":
                    return "failed", "SETUP_FAILURE", False
                evidence["chaos_test_ids"] = sorted(calls)
                evidence["chaos_test_count"] = len(calls)
                outcomes.append(outcome)
                if outcome == "failed":
                    failed_calls = calls
                matches.append(outcome == "failed" and reviewed and reviewed_failure(calls))
            if reviewed and all(matches):
                evidence["confirmation"] = {
                    "reviewed_assertions_and_invocation": True, "in_contract_inputs": True,
                    "passing_baseline_and_controls": True, "matching_fresh_runs": 2,
                }
                return "completed", "CONFIRMED_DEFECT", True
            if all(outcome == "passed" for outcome in outcomes):
                return "completed", "PASSED", False
            classification, implicated = advisory_classification(failed_calls, node, file_functions)
            return "completed", classification, implicated or any(matches)
    except SandboxTimeout as error:
        evidence["timeout"] = str(error)
        evidence["watchdog"] = error.evidence
        return "failed", "TIMEOUT", False
    except (SandboxSetupError, RepositoryInputError) as error:
        evidence["infrastructure_error"] = str(error)
    except (OSError, subprocess.SubprocessError):
        evidence["infrastructure_error"] = "Unable to prepare or inspect the sandbox."
    return "failed", None, False


async def run_with_logs(broker, run_id, work):
    loop = asyncio.get_running_loop()
    messages = asyncio.Queue(maxsize=128)

    def enqueue(line):
        if not messages.full():
            messages.put_nowait(line)

    async def publish_logs():
        while (line := await messages.get()) is not None:
            try:
                await broker.publish(run_id, "container_log", {"line": redact_code_excerpt(line)})
            except Exception:
                logger.exception("Unable to publish log for run %s", run_id)

    publisher = asyncio.create_task(publish_logs())
    try:
        return await asyncio.to_thread(work, lambda line: loop.call_soon_threadsafe(enqueue, line))
    finally:
        await messages.put(None)
        await publisher


async def process_run(run_id, options, settings, database, broker):
    async with database.sessions.begin() as db:
        run = await db.get(ChaosRun, run_id, with_for_update=True)
        if run is None or run.status != "queued":
            return
        node = await get_node(run.node_id, db, include_source=True)
        repo = await db.scalar(select(Repo).where(Repo.id == run.repo_id))
        calls = await get_call_context(run.node_id, run.repo_id, db) if options.mode == "generated" else {}
        file_functions = ()
        if options.mode == "generated":
            file_functions = (await db.execute(
                select(Node.id, Node.start_line, Node.end_line).where(
                    Node.repo_id == run.repo_id, Node.file_path == node["file_path"], Node.kind == "function",
                )
            )).mappings().all()
        run.status = "running"
        run.started_at = datetime.now(UTC)
    evidence = run_evidence(repo, options)
    code = None
    implicated = False
    status, classification = "failed", None
    try:
        await broker.publish(run_id, "chaos_test_started", {"node_id": node["id"], "mode": options.mode})
        if options.mode == "reviewed":
            code = (CONTRACT_DIR / CONTRACT["oracle_file"]).read_bytes().decode("utf-8")
        elif options.mode == "generated":
            provider = GeminiProvider(settings)
            try:
                fields = ("qualified_name", "file_path", "signature", "docstring", "body_text")
                target = {name: node[name] for name in fields}
                code = await provider.generate_chaos_test(target, calls["callees"][:20])
            finally:
                await provider.close()
        test_bytes = code.encode("utf-8") if code is not None else None
        if test_bytes is not None:
            validate_test(test_bytes)
        status, classification, implicated = await run_with_logs(
            broker, run_id, lambda log: execute(
                repo, node, test_bytes, evidence, settings, log, file_functions=file_functions,
            ),
        )
    except SyntaxError as error:
        evidence["validation_error"] = {"message": error.msg, "line": error.lineno}
        classification = "INVALID_GENERATION"
    except (APIError, httpx.HTTPError, TimeoutError, ValidationError, ValueError):
        evidence["infrastructure_error"] = "The configured provider could not produce a valid test response."
    except Exception:
        logger.exception("Phase 4 run %s could not complete", run_id)
        evidence["infrastructure_error"] = "Unable to complete the sandbox run."
    async with database.sessions.begin() as db:
        run = await db.get(ChaosRun, run_id, with_for_update=True)
        if run is None:
            return
        run.status, run.classification, run.report, run.test_code = status, classification, evidence, code
        run.finished_at = datetime.now(UTC)
        run.blamed_node_id = node["id"] if implicated else None
    await broker.publish(
        run_id, "chaos_test_completed", {"status": status, "classification": classification, "node_id": node["id"]},
    )
