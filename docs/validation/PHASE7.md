# Phase 7 verification · 13 December 2026

For the updated seeding behavior and measurements, see [Phase 7.1 stabilization](PHASE7_1.md).

The Ubuntu WSL walkthrough used the bundled payflow-core fixture and disposable PostgreSQL 16 with pgvector. The live run used the prepared Docker image. The final CLI walkthrough used local PostgreSQL with Docker stopped and no provider key in the application. Browser tests ran against built frontend assets.

## Reproduce the walkthrough

From the project root with dependencies installed and a local migrated database selected via DATABASE_URL, run the following commands in the backend environment.

```bash
python -m backend.utils.seed_demo
python -m backend.utils.evaluate_metrics --repeats 10
CORS_ORIGINS=http://127.0.0.1:5173 python backend/main.py --demo
```

In a second terminal, run the frontend after installing the lockfile dependencies.

```bash
cd frontend
npm run build
node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5173 --strictPort
```

1. Open http://127.0.0.1:5173 and confirm the recorded replay badge. The repository button reopens the seeded graph. Demo mode blocks importing other sources.
2. Ask “Where is webhook signature verification implemented?” and select the verifier twice. Search for `verify_signature` to see the local text fallback. Inspect the source and simulate the blast radius. The Stripe route is two calls upstream.
3. Choose **Replay recorded regression**. The logs show failures from malformed signature inputs at `services/auth.py` line 32. Review the baseline, reproductions and classification.
4. Choose **Open recorded patch**, compare the Monaco panes and select **Show recorded verification**. All seven reviewed cases and four regression tests passed in the recorded verification. Export the diff for manual review. This action runs no new tests and leaves the repository untouched.

Run the seeder again after re-ingestion. It binds the newest matching managed snapshot to one run and one patch using unique seed keys and replaces their ordered event history in one transaction. The source hash, candidate hash, test hash and diff must match. Keep the same storage root across ingestion and seeding. A fresh seed creates 56 local 768-dimensional token-count vectors using stable SHA-256 feature hashing. They carry a separate model name. Existing provider vectors are preserved. Demo retrieval uses ten reviewed answers or deterministic local text matching. No hosted semantic quality is inferred from replay.

## Measured results

The fixture contains 18 Python files, 54 functions including four tests, 74 graph nodes and 150 edges. The measurements below used Python 3.12.3 on Ubuntu WSL and an AMD Ryzen 5 5600H.

| Measure | Observed result |
|---|---:|
| Internal call precision | 37/37 (100%) |
| Internal call recall | 37/40 (92.5%) |
| Confirmed, probable, unresolved calls | 36, 1, 73 of 110 |
| Unresolved fraction | 66.4% |
| Exact application impact and cycle checks | 2/2 |
| Local text top 1 / top 3 | 4/10 and 8/10 |
| Curated replay top 1 / top 3 | 10/10 and 10/10 |
| Reviewed cases failing on both original runs | 3/7 |
| Synthetic triage controls | 8/8 |
| Fresh-container candidate verification | 11/11 |

- The manually enumerated [internal call inventory](../../backend/test_harness/internal_calls.json) counts distinct source file, line and qualified destination tuples, including constructors, methods and tests. Precision divides matched tuples by resolved predictions. Recall divides them by the inventory size. The three missed method calls use newly constructed receivers. The unresolved fraction includes external and builtin calls. It uses all call edges, excluding imports.
- Blast radius checks compare exact minimum application depths and route sets at depth six against [the fixtures](../../backend/test_harness/ground_truth.json). The retry cycle returns the audit helper at depth one and excludes its origin.
- Retrieval checks compare the exact qualified answer against the first one or three results for each [reviewed question](../../backend/test_harness/search_replay.json). Replay measures lookup coverage. Local matching is evaluated separately. The repeated failure fraction describes the reviewed suite only. The classifier controls simulate sandbox outcomes and check all eight labels, including negative cases. Live Docker coverage is separate.
- [The recording](../../backend/test_harness/signature_replay.json) retains the reviewed oracle, call outcomes, timestamps, 203 streamed log lines, candidate and verification evidence from the WSL integration run. Framework stack internals and transient container identifiers are omitted. The raw logs are capped by the sandbox.

| Local operation | First sample | Warm samples | Median | p95 |
|---|---:|---:|---:|---:|
| Ingestion through database insert | 186.65 ms | 10 | 167.50 ms | 170.70 ms |
| Local text search | 15.07 ms | 100 | 6.95 ms | 8.25 ms |
| Replay search | 3.65 ms | 100 | 2.68 ms | 4.07 ms |

Ingestion includes snapshot copying, parsing, resolution and database inserts. Each trial rolls back before cleanup and excludes embedding, commit and image preparation. Use a disposable database because PostgreSQL sequences advance. Search timings include graph expansion inside the service. The first round warms all ten questions. First samples do not imply flushed OS or PostgreSQL caches. Percentiles use nearest rank.

## Browser and isolation checks

Chrome 158.0.8127.90 on Windows used ANGLE SwiftShader at 1440 × 900 with 74 nodes, 150 edges and unresolved stubs enabled. The browser test samples animation-frame intervals from the first container log until the completion event, including a mouse drag to orbit the graph.

| Workflow | Log lines | Frames | Mean | Median | p95 |
|---|---:|---:|---:|---:|---:|
| Live Docker | 203 | 126 | 45.03 ms | 41.70 ms | 55.60 ms |
| Recorded CLI demo | 203 | 27 | 49.12 ms | 48.60 ms | 62.40 ms |

The software renderer missed the 16.67 ms frame budget for 60 FPS. A hardware-accelerated GPU was not measured. The browser test checks the actual dispatcher edge and its dashed Three.js geometry, repeated navigation, source editor, Stripe route, terminal, diff, verified test count and exported bytes. The separate camera unit test exercises coincident positions.

The WSL isolation probe ran inside the actual sandbox. It checked loopback-only networking, a rejected connection to a documentation address, a read-only repository, 256 MiB memory, one CPU, 64 processes, file limits and 64/16 MiB temporary filesystems. Snapshot hashes survived execution. The Docker host reported no swap-limit support. Native Windows Docker mount behavior remains unverified.

## Repeat automated checks

- Set CODESCAPE_PHASE2_TEST_DATABASE_URL to a migrated disposable PostgreSQL database. Use a separate empty migrated database for CODESCAPE_PHASE7_TEST_DATABASE_URL. Set CODESCAPE_PHASE4_DOCKER_TESTS=1 only on a host prepared for the sandbox. Run `python -m unittest discover -s backend/tests -v`.
- Run `node --test frontend/tests/phase5.test.mjs frontend/tests/phase6.test.mjs` from the root.
- With the preview running, use `node frontend/tests/phase7.browser.mjs --demo`. For live checks, restart the API without demo mode using the prepared image and the same allowed origin. Run the browser script without the flag. Live checks create a real reviewed run and patch. Use a disposable database with payflow-core as the latest snapshot. Set CHROME_PATH outside the default Windows Chrome installation.
