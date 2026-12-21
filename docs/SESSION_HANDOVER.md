# CodeScape handover · 21 December 2026

## Current state

Version 1.0.0 was published at 079d43d after merged-main smoke checks. See the [candidate report](validation/RC1.md) for the earlier validation. Phase 8 remains deferred.

Snapshot management is on patchup-snapshots based on 079d43d.
[Revision 0004 and usage](guide.md#manage-snapshots) cover matching imports,
forced refresh and confirmed deletion with durable cleanup.

On disposable WSL PostgreSQL, upgrade and Alembic check passed. Backend discovery
passed 63 of 67 with three Docker skips and one Windows symlink skip. All ten
frontend tests and the production build passed. Chrome checked live Payflow
reuse, refresh, cancel, delete and empty reload. Recorded Payflow passed 205 events,
203 log lines, verification and export. The live check used local imports without
Docker execution. Existing user databases still need migration.

## Next reproducible step

Upgrade the intended live database to Alembic head before starting the API.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](guide.md#start-the-backend-api), then [offline demo](guide.md#offline-demo) and [browser checks](validation/PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.
