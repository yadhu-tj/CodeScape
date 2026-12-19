# CodeScape handover · 19 December 2026

## Current state

GitHub main at 08c6b9d includes both Phase 7.3 and 7.4 merges. Phase 7.5 is complete on feat/phase-7.5-resolution, based on 08c6b9d. Preserve unrelated presentation files and locks.

[Phase 7.5 validation](../PHASE7_5.md). The final run passed 65 backend tests with Docker, ten frontend tests and the production build. Seven original snapshots retained their gains. Three unseen projects passed the bounded AST checks. The report distinguishes these from live CosmosID and Harlequin checks and the controlled Payflow workflow. Test data remains local. Old stored graphs need fresh imports to reflect the new analysis.

## Next reproducible step

The owner handles the PR and merge. After integration, verify a fresh checkout of main using the checks below. Phase 8 is deferred in full, including local AI and architectural drift comparison. Retain human review for generated patches.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](../README.md#start-the-backend-api), then [offline demo](../README.md#offline-demo) and [browser checks](../PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.
