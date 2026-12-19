# CodeScape handover · 19 December 2026

## Current state

GitHub main was at f6f5059. Phase 7.3 validation is published on feat/phase-7.3-validation at aab0cea. The owner handles the PR and merge. Phase 7.4 is complete on feat/phase-7.4-rendering, based on aab0cea. The validation commits were still pending integration into main at closeout. Keep review documents and editor locks local.

See [rendering results](../PHASE7_4.md), [validation](../PHASE7_3_VALIDATION.md), [decisions](DECISION_LOG.md) and [tracker](../task_tracker.md). The renderer batches spheres and line segments, keeps hit targets and limits D3 work. The build, ten frontend tests, canvas click check and live Payflow Docker workflow passed. The backend suite was last run during 7.3. Software rendering remains limited.

## Next reproducible step

Phase 7.4 rendering acceptance passed locally. The final build keeps dense layouts stable after warmup. On the GTX 1650 the seven workloads reached 143.01–144 median FPS. Two repeat Trio sessions had no release intervals over 50 ms. One earlier session slowed across orbit and drag too. If this recurs, run BENCH_PHASES as described in [the report](../PHASE7_4.md) and capture a system trace alongside the browser trace. Docker and Radeon results predate the final layout adjustment. Review the rendering changes against feat/phase-7.3-validation until that branch lands. Then check the diff against main before merging Phase 7.4. Phase 8 remains optional. Developer review is required for generated patches.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](../README.md#start-the-backend-api), then [offline demo](../README.md#offline-demo) and [browser checks](../PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.
