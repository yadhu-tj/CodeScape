"""Deterministic classifier controls. Only the Docker and staging boundaries are simulated."""
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import patch

from ..config import BACKEND_DIR
from ..services import triage_service as triage
from ..services.demo import RECORD
from ..services.sandbox_service import SandboxTimeout


def suite(calls):
    phases = []
    for call in calls:
        passed = dict(node_id=call["node_id"], outcome="passed")
        phases.extend([dict(passed, phase="setup"), call, dict(passed, phase="teardown")])
    return {"pytest": {
        "phases": phases, "collected": [c["node_id"] for c in calls], "collection_errors": [],
        "exit_code": int(any(c["outcome"] == "failed" for c in calls)),
        "python_version": "3.11.0", "dependency_manifest_sha256": "control",
    }}


def controls():
    report = RECORD["report"]
    baseline = suite(report["baseline"]["pytest"]["phases"])
    source = BACKEND_DIR / "test_harness/payflow-core"
    node = dict(id=1, file_path="services/auth.py", qualified_name="services.auth.verify_signature",
                start_line=20, end_line=33)
    target = dict(path="/workspace/repo/services/auth.py", line=32, function="verify_signature")
    authored = dict(path="/workspace/authored/test_chaos.py", line=4, function="test_selected")
    bad = dict(node_id="control", phase="call", outcome="failed", frames=[authored])
    reproductions = []
    for run in report["reproductions"]:
        calls = []
        for call in run["pytest"]["phases"]:
            if call["outcome"] == "failed":
                call = dict(call, exception=triage.EXPECTED_FAILURES[call["node_id"]], frames=[target])
            calls.append(call)
        reproductions.append(suite(calls))
    anomaly = suite([dict(bad, exception="AssertionError")])
    cases = {
        "SETUP_FAILURE": [anomaly],
        "SIGNATURE_MISMATCH": [baseline, suite([dict(bad, exception="TypeError",
            message="verify_signature() missing 1 required positional argument: 'sig'")])],
        "LOW_CONFIDENCE_DEFECT": [baseline, suite([dict(bad, frames=[target], exception="ValueError")])],
        "BEHAVIORAL_ANOMALY": [baseline, anomaly],
        "TIMEOUT": [baseline, SandboxTimeout(8, "control", "")],
        "PASSED": [baseline, baseline],
        "CONFIRMED_DEFECT": [baseline, *reproductions],
    }
    results = {"INVALID_GENERATION": None}
    try:
        triage.validate_test(b"def test_invalid(:")
    except SyntaxError:
        results["INVALID_GENERATION"] = "INVALID_GENERATION"
    for expected, runs in cases.items():
        mode = "reviewed" if expected == "CONFIRMED_DEFECT" else "generated"
        evidence = dict(mode=mode, import_root=".", dependency_manifest_sha256="control")
        with (patch.object(triage, "stage", return_value=nullcontext((source, None, None))),
              patch.object(triage, "sandbox_image", return_value=("docker", "control")),
              patch.object(triage, "run_sandbox", side_effect=runs)):
            _, results[expected], _ = triage.execute(
                None, node, b"", evidence, SimpleNamespace(SANDBOX_IMAGE_TAG="control", SANDBOX_TIMEOUT_SECONDS=8),
                None, file_functions=[node])
    return results
