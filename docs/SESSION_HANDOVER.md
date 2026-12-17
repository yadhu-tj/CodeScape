# CodeScape handover · 17 December 2026

## Current state

Phase 7.2 merged in 26c8768. Local work on feat/phase-7.3-import adds live GitHub import, selected revision display and a browser regression. See [Phase 7.3 checks](../PHASE7_3.md). Verify publication with Git. Keep review documents and editor locks local.

[Phase 7.2 evidence](../PHASE7_2.md) covers the clean dependency installs, 50 backend and eight frontend tests, live Docker, recorded replay, reconnect, HTTP fallback, external source imports and provider checks. The earlier GPU benchmark predates the redesign. See [decisions](DECISION_LOG.md) and [tracker](../task_tracker.md).

## Next reproducible step

Repeat the live walkthrough with the matching preview origin and the --github browser flag. Next evaluate unfamiliar projects separately from the controlled fixture. P4 is complete for the selected reasoning model, Gemini 3.5 Flash-Lite. The focused configuration check exercises the default, the setup template, and model overrides. The earlier live checks established synthetic generation and drafting. Developers review and verify generated patches before applying them.

For UI work, finish the disposable database tests before the browser suite. Follow the Phase 7.2 reproduction steps. Consider a failed verification retry after missed telemetry as an additional integration case. Plans for Phase 8 remain optional.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](../README.md#start-the-backend-api), then [offline demo](../README.md#offline-demo) and [browser checks](../PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.
