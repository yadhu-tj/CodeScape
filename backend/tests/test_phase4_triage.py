from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.services import triage_service as triage
from backend.services.sandbox_service import SandboxTimeout


TARGET = {"id": 1, "file_path": "sample.py", "qualified_name": "sample.selected", "start_line": 3, "end_line": 12}
NESTED = {"id": 2, "start_line": 6, "end_line": 8}
SIBLING = {"id": 3, "start_line": 20, "end_line": 24}


def failure(path, line, function, exception="ValueError", message="Unexpected value"):
    return {"test_id": {
        "outcome": "failed", "exception": exception, "message": message,
        "frames": [{"path": path, "line": line, "function": function}],
    }}


class Phase4TriageTests(unittest.TestCase):
    def test_attribution_requires_an_unambiguous_frame_in_the_selected_function(self):
        for line, name, implicated in [(4, "selected", True), (6, "selected", False), (20, "other", False)]:
            with self.subTest(line=line, name=name):
                self.assertEqual(
                    triage.advisory_classification(
                        failure("/workspace/repo/sample.py", line, name), TARGET, [TARGET, NESTED, SIBLING],
                    ),
                    ("LOW_CONFIDENCE_DEFECT", implicated),
                )
        ambiguous = {**TARGET, "id": 4}
        self.assertFalse(triage.target_frame_matches(
            {"path": "/workspace/repo/sample.py", "line": 4, "function": "selected"},
            TARGET, [TARGET, ambiguous],
        ))
        nested_target = {**TARGET, **NESTED, "qualified_name": "sample.selected.nested"}
        self.assertTrue(triage.target_frame_matches(
            {"path": "/workspace/repo/sample.py", "line": 7, "function": "nested"},
            nested_target, [TARGET, NESTED],
        ))

    def test_advisory_assertion_and_signature_mismatch_stay_separate(self):
        self.assertEqual(triage.advisory_classification(
            failure("/workspace/authored/test_chaos.py", 4, "test_selected", "AssertionError"),
            TARGET, [TARGET],
        ), ("BEHAVIORAL_ANOMALY", False))
        self.assertEqual(triage.advisory_classification(
            failure("/workspace/authored/test_chaos.py", 4, "test_selected", "TypeError",
                    "selected() missing 1 required positional argument: 'value'"),
            TARGET, [TARGET],
        ), ("SIGNATURE_MISMATCH", False))

    def test_runtime_distinguishes_pass_timeout_and_missing_report(self):
        node_id = "sample.py::test_selected"
        report = {"pytest": {
            "collected": [node_id], "exit_code": 0, "collection_errors": [],
            "phases": [{"node_id": node_id, "phase": phase, "outcome": "passed"}
                       for phase in ("setup", "call", "teardown")],
            "python_version": "3.11.18", "dependency_manifest_sha256": "fixture",
        }}
        for chaos, expected in [
            (report, ("completed", "PASSED", False)),
            (SandboxTimeout(8, "fixture", ""), ("failed", "TIMEOUT", False)),
            ({"infrastructure_error": "Report missing"}, ("failed", None, False)),
        ]:
            with self.subTest(expected=expected), TemporaryDirectory() as directory:
                source = Path(directory)
                (source / "tests").mkdir()
                evidence = {"mode": "generated", "import_root": ".", "dependency_manifest_sha256": "fixture"}
                with patch.object(triage, "stage", return_value=nullcontext((source, None, None))), \
                        patch.object(triage, "sandbox_image", return_value=("docker", "fixture")), \
                        patch.object(triage, "run_sandbox", side_effect=[report, chaos]):
                    self.assertEqual(triage.execute(
                        None, TARGET, b"", evidence,
                        SimpleNamespace(SANDBOX_IMAGE_TAG="fixture", SANDBOX_TIMEOUT_SECONDS=8), None,
                        file_functions=[TARGET],
                    ), expected)
