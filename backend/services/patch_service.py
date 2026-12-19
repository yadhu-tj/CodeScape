"""Draft, validate, and verify function replacements against recorded evidence."""

import ast
import asyncio
from datetime import UTC, datetime
from difflib import unified_diff
from pathlib import Path, PurePosixPath
import subprocess
from textwrap import dedent, indent
from typing import Literal

from google.genai.errors import APIError
import httpx
from pydantic import BaseModel, ValidationError
from sqlalchemy import select

if __package__ == "backend.services":
    from ..models import ChaosRun, Patch, Repo
else:
    from models import ChaosRun, Patch, Repo

from .ai_provider import GeminiProvider
from .checkout_demo_service import _patch_data
from .graph_context import get_node
from .repository_snapshot import RepositoryInputError, snapshot_content_hash
from .sandbox_service import SandboxSetupError, SandboxTimeout, run_sandbox, sandbox_image, validate_suite
from .triage_service import (
    BASELINE_PATH, CHAOS_PATH, ChaosRequest, run_evidence, run_with_logs, sha, stage, supports_signature_case,
)


FUNCTION = (ast.FunctionDef, ast.AsyncFunctionDef)


class PatchUnavailable(ValueError):
    pass


class DraftRequest(BaseModel):
    mode: Literal["provider", "reviewed"] = "provider"


def _function_start(function):
    return min([function.lineno, *(decorator.lineno for decorator in function.decorator_list)])


def _find_function(scope, parts, start, end):
    for statement in scope.body:
        if not isinstance(statement, (*FUNCTION, ast.ClassDef)) or statement.name != parts[0]:
            continue
        if len(parts) > 1:
            result = _find_function(statement, parts[1:], start, end)
            if result is not None:
                return result
        elif isinstance(statement, FUNCTION) and (_function_start(statement), statement.end_lineno) == (start, end):
            return statement
    return None


def prepare_candidate(source, node, import_root, replacement):
    relative = PurePosixPath(node["file_path"])
    if relative.is_absolute() or ".." in relative.parts or relative.suffix != ".py":
        raise PatchUnavailable("The recorded Python source path is invalid.")
    file_path = (source / relative).resolve(strict=True)
    if not file_path.is_relative_to(source.resolve()):
        raise PatchUnavailable("The recorded Python source path falls outside the snapshot.")
    original = file_path.read_bytes().decode("utf-8")
    original_module = ast.parse(original, feature_version=(3, 11))
    module_parts = list(relative.with_suffix("").parts)
    if import_root == "src":
        module_parts = module_parts[1:]
    if module_parts[-1:] == ["__init__"]:
        module_parts.pop()
    parts = node["qualified_name"].split(".")
    start, end = node["start_line"], node["end_line"]
    if parts[:len(module_parts)] != module_parts or len(parts) <= len(module_parts):
        raise PatchUnavailable("The recorded symbol does not match the source module.")
    function = _find_function(original_module, parts[len(module_parts):], start, end)
    if function is None:
        raise PatchUnavailable("The recorded symbol or its source span changed.")
    replacement = dedent(replacement.replace("\r\n", "\n")).strip("\n")
    if len(replacement) > 32_000:
        raise PatchUnavailable("The replacement function is too large.")
    candidate = ast.parse(replacement, feature_version=(3, 11)).body
    if len(candidate) != 1 or type(candidate[0]) is not type(function) or candidate[0].name != function.name:
        raise PatchUnavailable("The candidate must be a single replacement for the same function.")
    other = candidate[0]
    if ast.dump(function.args) != ast.dump(other.args):
        raise PatchUnavailable("The candidate changed the function signature.")
    if (ast.dump(ast.Module(body=function.decorator_list, type_ignores=[]))
            != ast.dump(ast.Module(body=other.decorator_list, type_ignores=[]))
            or ast.dump(ast.Expression(body=function.returns)) != ast.dump(ast.Expression(body=other.returns))):
        raise PatchUnavailable("The candidate changed the decorators or return annotation.")
    lines = original.splitlines(keepends=True)
    line = lines[start - 1]
    indentation = line[:len(line) - len(line.lstrip(" \t"))]
    newline = "\r\n" if line.endswith("\r\n") else "\n"
    amended = indent(replacement, indentation).replace("\n", newline)
    if lines[end - 1].endswith(("\n", "\r")):
        amended += newline
    updated = "".join([*lines[:start - 1], amended, *lines[end:]])
    compile(ast.parse(updated, feature_version=(3, 11)), str(relative), "exec")
    diff_lines = unified_diff(
        lines, updated.splitlines(keepends=True), fromfile=f"a/{relative}", tofile=f"b/{relative}",
    )
    diff = "".join(line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in diff_lines)
    if not diff:
        raise PatchUnavailable("The candidate leaves the source unchanged.")
    return replacement, diff, updated.encode("utf-8")


def _reviewed_candidate(body):
    old = '    supplied = bytes.fromhex(sig.split("v1=")[1])'
    if body.count(old) != 1:
        raise PatchUnavailable("The source no longer matches the reviewed showcase candidate.")
    return body.replace(
        old,
        '    prefix, value = sig[:3], sig[3:]\n'
        '    if prefix != "v1=" or len(value) != 64:\n'
        '        return False\n'
        '    if any(character not in "0123456789abcdefABCDEF" for character in value):\n'
        '        return False\n'
        '    supplied = bytes.fromhex(value)',
        1,
    )


def _check_evidence(run, node, repo, settings):
    report = run.report or {}
    if (settings.DEMO_MODE or run.classification != "CONFIRMED_DEFECT"
            or run.blamed_node_id != node["id"] or report.get("engine") != "phase4"
            or report.get("mode") != "reviewed" or not report.get("integrity_ok")
            or not report.get("confirmation") or report.get("source_sha256") != repo.source_sha256
            or not supports_signature_case(node, repo.source_sha256) or run.test_code is None):
        raise PatchUnavailable("A confirmed reviewed run with intact source and test evidence is required.")
    return report


def _candidate_from_snapshot(repo, settings, node, mode, replacement):
    source = Path(repo.local_path)
    if snapshot_content_hash(source, settings.REPOS_STORAGE_PATH) != repo.source_sha256:
        raise PatchUnavailable("The stored repository differs from the ingested snapshot.")
    result = prepare_candidate(source, node, mode, replacement)
    if snapshot_content_hash(source, settings.REPOS_STORAGE_PATH) != repo.source_sha256:
        raise PatchUnavailable("The stored repository changed while preparing the patch.")
    return result


async def draft_patch(run_id, request, settings, db):
    async with db.begin():
        run = await db.get(ChaosRun, run_id, with_for_update=True)
        if run is None:
            return None
        node = await get_node(run.node_id, db, include_source=True)
        repo = await db.get(Repo, run.repo_id)
        report = _check_evidence(run, node, repo, settings)
        prior = await db.scalar(select(Patch).where(Patch.run_id == run_id).order_by(Patch.id))
        if prior is not None:
            return _patch_data(prior)
        try:
            if request.mode == "reviewed":
                replacement = _reviewed_candidate(node["body_text"])
                rationale = "Validate the signature prefix and hex digest before comparing the HMAC."
            else:
                if not settings.GEMINI_API_KEY or settings.AI_PROVIDER != "gemini":
                    raise PatchUnavailable("Configure Gemini or request the reviewed showcase candidate.")
                provider = GeminiProvider(settings)
                try:
                    failure = [
                        phase for phase in report["reproductions"][0]["pytest"]["phases"]
                        if phase["phase"] == "call" and phase["outcome"] == "failed"
                    ]
                    draft = await provider.draft_function_patch(node, run.test_code, {"failures": failure})
                    replacement, rationale = draft["replacement_code"], draft["rationale"]
                finally:
                    await provider.close()
            replacement, diff, updated = await asyncio.to_thread(
                _candidate_from_snapshot, repo, settings, node, report["import_root"], replacement,
            )
        except (APIError, httpx.HTTPError, TimeoutError, ValidationError) as error:
            raise PatchUnavailable("The configured provider did not return a usable patch draft.") from error
        except (OSError, SyntaxError, RepositoryInputError) as error:
            raise PatchUnavailable("The candidate or stored source could not be validated.") from error
        patch = Patch(
            run_id=run.id, node_id=node["id"], status="proposed", replacement_code=replacement,
            unified_diff=diff, rationale=rationale, verification_report={"candidate_sha256": sha(updated)},
        )
        db.add(patch)
        await db.flush()
        return _patch_data(patch)


def verify_candidate(repo, node, patch, code, prior, settings, log):
    options = ChaosRequest(mode=prior["mode"], import_root=prior["import_root"])
    report = run_evidence(repo, options)
    report["candidate_sha256"] = patch.verification_report["candidate_sha256"]
    try:
        with stage(repo, settings, code, report) as (source, assets, root):
            docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
            report["image_id"] = image
            if any(report[key] != prior[key] for key in ("artifact_sha256", "dependency_manifest_sha256", "image_id")):
                raise SandboxSetupError("The sandbox image or reviewed artifacts changed after reproduction.")
            _, diff, updated = prepare_candidate(source, node, options.import_root, patch.replacement_code)
            if diff != patch.unified_diff or sha(updated) != report["candidate_sha256"]:
                raise PatchUnavailable("The saved candidate differs from the reviewed diff.")
            candidate = root / "candidate.py"
            candidate.write_bytes(updated)
            candidate.chmod(0o644)
            report["execution"] = run_sandbox(
                docker, image, source, assets, [BASELINE_PATH, CHAOS_PATH], settings.SANDBOX_TIMEOUT_SECONDS,
                overlay=(candidate, node["file_path"]), import_root=options.import_root, on_log=log,
            )
            observed = report["execution"].get("pytest")
            if observed and (
                observed.get("dependency_manifest_sha256") != report["dependency_manifest_sha256"]
                or observed.get("python_version") != prior["python_version"]
            ):
                raise SandboxSetupError("The verification environment differs from the reproduction environment.")
            if sha(candidate.read_bytes()) != report["candidate_sha256"]:
                raise SandboxSetupError("The candidate changed during execution.")
            report["baseline_test_ids"] = prior["baseline_test_ids"]
            report["chaos_test_ids"] = prior["chaos_test_ids"]
            expected_ids = set(report["baseline_test_ids"] + report["chaos_test_ids"])
            outcome, _ = validate_suite(report["execution"], expected_ids)
            if outcome != "passed":
                report["verification_error"] = "The chaos and baseline suites did not both pass."
        return outcome == "passed", report
    except SandboxTimeout as error:
        report["timeout"] = str(error)
        report["watchdog"] = error.evidence
    except (PatchUnavailable, SandboxSetupError, RepositoryInputError) as error:
        report["infrastructure_error"] = str(error)
    except (OSError, SyntaxError, subprocess.SubprocessError):
        report["infrastructure_error"] = "Unable to validate or execute the candidate in the sandbox."
    return False, report


async def verify_phase4_patch(patch_id, settings, db, broker):
    async with db.begin():
        patch = await db.get(Patch, patch_id, with_for_update=True)
        if patch is None:
            return None
        run = await db.get(ChaosRun, patch.run_id)
        node = await get_node(patch.node_id, db, include_source=True)
        repo = await db.get(Repo, run.repo_id)
        prior = _check_evidence(run, node, repo, settings)
        if patch.status == "verified":
            return _patch_data(patch)
        verified, report = await run_with_logs(
            broker, run.id,
            lambda log: verify_candidate(repo, node, patch, run.test_code.encode("utf-8"), prior, settings, log),
        )
        patch.status = "verified" if verified else "failed"
        patch.verification_report = report
        patch.verified_at = datetime.now(UTC) if verified else None
        result = _patch_data(patch)
    completion = await broker.publish(
        run.id, "patch_verification_completed", {"patch_id": patch_id, "status": result["status"]},
    )
    return {**result, "verification_seq": completion["seq"]}


async def phase4_patch(patch_id, db):
    engine = (await db.execute(
        select(ChaosRun.report["engine"].as_string()).join(Patch, Patch.run_id == ChaosRun.id)
        .where(Patch.id == patch_id)
    )).scalar_one_or_none()
    await db.rollback()
    return engine == "phase4"


async def export_patch(patch_id, db):
    patch = (await db.execute(
        select(Patch.status, Patch.unified_diff).where(Patch.id == patch_id)
    )).one_or_none()
    if patch is None:
        return None
    if patch.status != "verified":
        raise PatchUnavailable("Verify the patch before exporting it.")
    return patch.unified_diff
