import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from backend.config import Settings
from backend.services import checkout_demo_service as checkout
from backend.services.sandbox_service import SandboxSetupError


class CheckoutEvidenceTests(unittest.TestCase):
    def test_authored_test_bytes_match_reviewed_contract(self):
        source = (checkout.ASSETS / checkout.TEST_FILE).read_bytes()
        self.assertEqual(hashlib.sha256(source).hexdigest(), checkout.CONTRACT["oracle_sha256"])

    def test_invalid_test_stops_before_docker(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            for name in (checkout.TEST_FILE, checkout.REPORTER_FILE):
                (root / name).write_text("def (", encoding="utf-8")
            settings = Settings(_env_file=None, EPHEMERAL_RUNS_PATH=root / "runs")
            with patch.object(checkout, "ASSETS", root), patch.object(checkout, "sandbox_image") as engine:
                status, classification, _, candidate = checkout._run_checkout(root, 1, 2, settings)
        self.assertEqual((status, classification, candidate), ("failed", "INVALID_GENERATION", None))
        engine.assert_not_called()

    def test_partial_or_duplicate_pytest_reports_cannot_verify(self):
        paths = {checkout.MISSING_PRICE_ID}
        node_id, = paths
        setup = {"node_id": node_id, "phase": "setup", "outcome": "passed"}
        call = {**setup, "phase": "call"}
        teardown = {**setup, "phase": "teardown"}
        report = {"collected": [node_id], "collection_errors": [], "exit_code": 0}
        for phases in ([setup, call], [setup, call, call, teardown], [setup, teardown, call]):
            with self.subTest(phases=phases), self.assertRaises(SandboxSetupError):
                checkout._suite({"pytest": {**report, "phases": phases}}, paths)
        self.assertEqual(
            checkout._suite({"pytest": {**report, "phases": [setup, call, teardown]}}, paths)[0],
            "passed",
        )
        failed_teardown = {**teardown, "outcome": "failed"}
        self.assertEqual(checkout._suite(
            {"pytest": {**report, "exit_code": 1, "phases": [setup, call, failed_teardown]}}, paths
        )[0], "setup")
