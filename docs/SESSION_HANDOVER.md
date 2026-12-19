# CodeScape handover · 19 December 2026

[Release validation report](validation/RC1.md) · Manual replay and live GitHub import passed. The automated invalid URL check needed one retry.

## Current state

Local and remote main matched at e4e65ea after PR #18. The [Phase 7.5 results](validation/PHASE7_5.md) are on main. Reimport older snapshots to refresh their graphs.

Local branch release/v1.0-prep prepares 1.0.0. The [documentation index](README.md) separates current guides, validation and historical material. Preserve local presentation exports and locks. The [MIT License](../LICENSE) and version metadata are pending integration. The full workflow ran on RC1. The final metadata passed static checks.

## Next reproducible step

Repeat the browser checks on merged main before tagging. The [release checklist](RELEASE.md) records the clean frontend build, ten passing frontend tests, 65 passing backend tests including Docker. The owner handles PRs and merges. Phase 8 remains deferred.

## Checks and setup

From the repository root, with the backend virtual environment active and frontend dependencies installed, run these quick checks.

```powershell
python -m unittest backend.tests.test_redaction backend.tests.test_phase4_triage
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
```

For a clean environment follow [backend setup](guide.md#start-the-backend-api), then [offline demo](guide.md#offline-demo) and [browser checks](validation/PHASE7.md). Use a disposable migrated PostgreSQL 16 database with pgvector and separate repository storage. Run `npm ci` inside frontend on a fresh checkout. In PowerShell set `$env:CORS_ORIGINS = "http://127.0.0.1:5173"` before running `python backend/main.py --demo`. Use the preview on 5173 and API on 8000. From the root run `node frontend/tests/phase7.browser.mjs --demo`. For live checks use the prepared Docker image, restart the API without demo mode and omit the browser flag. Keep payflow-core as the latest snapshot.
