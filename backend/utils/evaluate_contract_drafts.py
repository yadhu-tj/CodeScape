"""Evaluate synthetic replacements against existing Payflow oracles without sending the fixture."""

import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.config import BACKEND_DIR, Settings
from backend.services import checkout_demo_service as checkout, triage_service as signature
from backend.services.ai_provider import GeminiProvider
from backend.services.patch_service import prepare_candidate
from backend.services.repository_snapshot import SHOWCASE, acquire_snapshot, snapshot_content_hash
from backend.services.sandbox_service import run_sandbox, sandbox_image, validate_suite

# Independent miniature implementations. The provider never gets the held-out test files.
PROBES = [
    ("services/auth.py", 20, 33,
     '''def verify_signature(payload: str, sig: str) -> bool:
    """Require v1= and 64 hex digits. Reject bad strings. signature_digest(payload) returns bytes."""
    raw = bytes.fromhex(sig[3:])
    return hmac.compare_digest(raw, signature_digest(payload))
''', 'assert verify_signature("data", "v1=xyz") is False',
     "contracts/test_verify_signature_contract.py", signature.CHAOS_FILE,
     signature.ORACLE_IDS, set(signature.EXPECTED_FAILURES)),
    ("services/checkout.py", 6, 16,
     '''def checkout_total(items: list[dict]) -> int:
    """Sum nonnegative integer price_cents times positive integer quantity (default one).
    Reject bool and invalid values with ValueError. Use 'Price is required' for absent prices."""
    return sum(row["price_cents"] * row.get("quantity", 1) for row in items)
''', 'with pytest.raises(ValueError, match="^Price is required$"): checkout_total([{}])',
     "ig1/" + checkout.TEST_FILE, checkout.TEST_FILE, checkout.ORACLE_IDS, {checkout.MISSING_PRICE_ID}),
]


async def evaluate(provider, settings, probe):
    path, start, end, body, assertion, oracle, filename, expected, failures = probe
    name = body.split("(")[0].split()[1]
    node = dict(file_path=path, qualified_name="services." + Path(path).stem + "." + name,
                start_line=start, end_line=end, body_text=body)
    docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        snapshot = acquire_snapshot(None, root / "storage", root, "")
        assert snapshot.source_sha256 == signature.REVIEWED_SNAPSHOT
        snapshot.path.chmod(0o755)
        assets = root / "tests"
        assets.mkdir()
        (assets / filename).write_bytes((BACKEND_DIR / "test_harness" / oracle).read_bytes())
        reporter = checkout.REPORTER_FILE
        (assets / reporter).write_bytes((checkout.ASSETS / reporter).read_bytes())

        def run(paths, ids, overlay=None):
            result = run_sandbox(docker, image, snapshot.path, assets, paths,
                                 settings.SANDBOX_TIMEOUT_SECONDS, overlay=overlay)
            status, calls = validate_suite(result, ids)
            return status, {key for key, value in calls.items() if value["outcome"] == "failed"}

        tests = [checkout.BASELINE_PATH, "/workspace/authored/" + filename]
        assert run(tests[:1], checkout.BASELINE_IDS) == ("passed", set())
        for _ in range(2):
            assert run(tests[1:], expected) == ("failed", failures)
        print(name, "reviewed controls and failure IDs matched twice", flush=True)
        draft = await provider.draft_function_patch(node, assertion, {"outcome": "unexpected exception"})
        _, _, code = prepare_candidate(snapshot.path, node, ".", draft["replacement_code"])
        candidate = root / "overlay.py"
        candidate.write_bytes(code)
        result, failed = run(tests, expected | checkout.BASELINE_IDS, (candidate, path))
        assert snapshot_content_hash(snapshot.path, root / "storage") == signature.REVIEWED_SNAPSHOT
        assert candidate.read_bytes() == code
        print(name, result, len(expected | checkout.BASELINE_IDS), "tests", len(failed), "failures", flush=True)
        return result == "passed"


async def main():
    if not __debug__:
        raise RuntimeError("Enable assertions to check the reviewed controls.")
    settings = Settings(GEMINI_REASONING_MODEL="gemini-3.5-flash-lite", GEMINI_REASONING_FALLBACK_MODEL=None)
    provider = GeminiProvider(settings)
    passed = 0
    try:
        for probe in PROBES:
            try:
                passed += await evaluate(provider, settings, probe)
            except Exception as exc:
                print(probe[0], type(exc).__name__, flush=True)
    finally:
        await provider.close()
    if passed != len(PROBES):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
