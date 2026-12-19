"""Opt-in live Flash-Lite evaluation. Only synthetic targets and public cases leave the machine."""

import argparse
import asyncio
from pathlib import Path
from tempfile import TemporaryDirectory

from backend.config import BACKEND_DIR, Settings
from backend.services.ai_provider import GeminiProvider
from backend.services.patch_service import prepare_candidate
from backend.services.sandbox_service import run_sandbox, sandbox_image, validate_suite
from backend.services.triage_service import REPORTER_FILE

# Source, passing control, visible regression and two withheld checks.
CASES = [
    ('def pages(n, size):\n    """Number of pages for n >= 0 items, size > 0."""\n    return n // size\n',
     "pages(6, 3) == 2", "pages(7, 3) == 3", "pages(0, 5) == 0", "pages(1, 10) == 1"),
    ('def leap(year):\n    """Return whether a positive Gregorian year is a leap year."""\n    return year % 4 == 0\n',
     "leap(2024) is True", "leap(1900) is False", "leap(2000) is True", "leap(2023) is False"),
    ('def first_index(values, item):\n    """First matching index or -1 if missing."""\n    return values.index(item) or -1\n',
     "first_index([1, 2], 2) == 1", "first_index([1], 1) == 0", "first_index([], 0) == -1",
     "first_index([4, 4], 4) == 0"),
]


async def evaluate(provider, settings, case):
    original, *checks = case
    name = original.split("(")[0].split()[1]
    node = dict(file_path="sample.py", qualified_name="sample." + name, body_text=original,
                start_line=1, end_line=len(original.splitlines()))
    docker, image = sandbox_image(settings.SANDBOX_IMAGE_TAG)
    with TemporaryDirectory() as temp:
        root = Path(temp)
        repo, assets = root / "source", root / "tests"
        repo.mkdir()
        assets.mkdir()
        (repo / "sample.py").write_text(original)
        (assets / REPORTER_FILE).write_bytes((BACKEND_DIR / "test_harness" / "ig1" / REPORTER_FILE).read_bytes())
        tests = [f"from sample import {name}\n\ndef test_case_{i}():\n    assert {expr}\n"
                 for i, expr in enumerate(checks)]
        for i, test in enumerate(tests):
            (assets / f"test_{i}.py").write_text(test)

        def run(indices, overlay=None):
            paths = [f"/workspace/authored/test_{i}.py" for i in indices]
            ids = {f"authored/test_{i}.py::test_case_{i}" for i in indices}
            outcome, _ = validate_suite(run_sandbox(docker, image, repo, assets, paths,
                                        settings.SANDBOX_TIMEOUT_SECONDS, overlay=overlay), ids)
            return outcome

        assert run([0]) == "passed"
        for _ in range(2):
            assert run([1]) == "failed"
        print(name, "control passed and regression reproduced twice", flush=True)
        draft = await provider.draft_function_patch(node, tests[1], {"outcome": "assertion failed"})
        _, _, code = prepare_candidate(repo, node, ".", draft["replacement_code"])
        candidate = root / "candidate.py"
        candidate.write_bytes(code)
        print(name, "candidate accepted", flush=True)
        verdict = run(range(len(checks)), (candidate, "sample.py"))
        assert (repo / "sample.py").read_text() == original and candidate.read_bytes() == code
        print(name, verdict, flush=True)
        return verdict == "passed"


async def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled to validate the sandbox controls.")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=["pages", "leap", "first_index"])
    selected = parser.parse_args().case
    cases = [case for case in CASES if not selected or case[0].startswith(f"def {selected}(")]
    settings = Settings(GEMINI_REASONING_MODEL="gemini-3.5-flash-lite", GEMINI_REASONING_FALLBACK_MODEL=None)
    provider = GeminiProvider(settings)
    passed = 0
    try:
        for case in cases:
            try:
                passed += await evaluate(provider, settings, case)
            except Exception as exc:
                print(case[0].split("(")[0], type(exc).__name__, flush=True)
    finally:
        await provider.close()
    print(f"{passed}/{len(cases)} passed")
    if passed != len(cases):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
