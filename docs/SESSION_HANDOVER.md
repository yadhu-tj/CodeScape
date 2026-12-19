# CodeScape handover · 18 December 2026

## Current state

Phase 7.3 import merged in f6f5059. Branch feat/phase-7.3-validation contains local, uncommitted validation work. See [results and reproduction](../PHASE7_3_VALIDATION.md) for hardware rendering, public imports, synthetic model checks and the retry fix. Cache restoration now checks the snapshot identity when the repository list is available. The verification endpoint now returns the completion sequence for each fresh Phase 4 attempt. Keep review documents and editor locks local.

[Phase 7.2 evidence](../PHASE7_2.md) covers the clean dependency installs, 50 backend and eight frontend tests, live Docker, recorded replay, reconnect, HTTP fallback, external source imports and provider checks. The earlier GPU benchmark predates the redesign. See [decisions](DECISION_LOG.md) and [tracker](../task_tracker.md).

## Next reproducible step

Reproduce the large-graph slowdown with `node frontend/tests/realworld.browser.mjs encode/httpx python-trio/trio` on the matching preview. Profile rendering and layout before changing limits or hiding unresolved calls. Rerun with the same revisions and viewport. Phase 8 remains optional. Developer review is required for generated patches.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](../README.md#start-the-backend-api), then [offline demo](../README.md#offline-demo) and [browser checks](../PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.

The [matched GPU comparison](../PHASE7_3_VALIDATION.md#dedicated-gpu-comparison--18-december-2026) confirmed the GTX 1650 in temporary Chrome profiles. Switching GPUs alone did not resolve large-graph performance. The harness accepts stored Git revisions and BENCH_RENDERERS. Test services were stopped.
