# CodeScape functional audit · 13 December 2026

**Verdict — Ready for a rehearsed local demonstration with a healthy seeded database.** Both the recorded verifier workflow and live Docker repair loop worked. The audit found a recovery gap that can leave impact analysis incomplete without warning. The measured software renderer also fell short of 60 FPS.

The audit covered the uncommitted Phase 7 changes on top of `e92af30`. No application code was changed during the audit. The test environment used a fresh PostgreSQL database, pgvector, a separate Redis socket, Ubuntu WSL, Python 3.12.3, the existing prepared Linux sandbox image and a Windows production frontend build.

## Findings in priority order

### 1. High for impact analysis — reseeding accepts an incomplete graph

**Reproduced under simulated data loss.** The fixture source hash remained intact. In a disposable database I removed the graph edges and the final event of the recorded run. The demo still accepted the recorded regression with HTTP 202. Running the seeder restored the final event and reported 205 events, but the graph endpoint returned **zero edges**. Re-ingesting the bundled fixture in live mode and reseeding restored all **150 edges**.

[The seeder](../../backend/utils/seed_demo.py#L72) checks the source files before reusing an existing graph. That check cannot detect missing database edges. A user could mistake incomplete impact results for evidence that a function has no callers.

- **Workaround before presenting** — Run the evaluation and verify 74 nodes, 150 edges, 110 calls, both exact impact checks and a two-hop Stripe route. If these differ for the current fixture, re-ingest and then reseed.
- **Recommended fix** — Compare stored graph facts with a versioned inventory or a fresh parse, including endpoints, confidence and call locations. Fail clearly or create a replacement snapshot transactionally. Add a missing-edge regression test and make the evaluation command fail when mandatory checks fail. [The current command](../../backend/utils/evaluate_metrics.py) prints failed comparisons without setting an unsuccessful exit status.

### 2. Medium — incomplete replay history can leave the terminal reconnecting

The missing completion event did not prevent the run from being offered. [Recording selection](../../backend/services/demo.py#L20) checks the linked records and source hash. [The WebSocket](../../backend/routes/runs.py#L70) sends available rows and closes. [The client](../../frontend/src/services/ws.ts#L62) reconnects on close until the completion event stops it. The reconnect risk follows from the code. I did not time an indefinite retry loop in the browser.

Validate a contiguous event sequence with a terminal event before offering replay. Show a repair message on incomplete history. Reseeding repaired the missing event in this test.

### 3. Medium — software rendering misses the frame budget

Chrome 158.0.8127.90, Windows, AMD Ryzen 5 5600H, ANGLE SwiftShader, 1440 × 900, 74 nodes, 150 edges and unresolved stubs enabled. Each measurement covers one orbit and streaming interval. Both runs received 203 log lines.

| Path | Frames | Mean | Median | p95 |
|---|---:|---:|---:|---:|
| Live Docker | 164 | 58.18 ms | 55.60 ms | 76.40 ms |
| Recorded replay | 29 | 58.91 ms | 48.60 ms | 138.90 ms |

The live mean corresponds to roughly 17 FPS. The target is 16.67 ms per frame. The replay sample is small. Repeat on the presentation GPU before making performance claims. Profile unresolved geometry and rendering during HUD updates.

### 4. Medium — call coverage and search have measurable limits

- Internal call precision was 37/37 and recall was 37/40 against the [reviewed inventory](../../backend/test_harness/internal_calls.json). Three constructed-receiver calls were missed at `routes/checkout.py:11`, `services/users.py:21` and `tests/test_payflow.py:18`. Review these before relying on an empty impact result for the affected methods.
- The 110 calls comprised 36 confirmed, one probable and 73 unresolved. Unresolved includes external and built-in calls.
- Local text found the correct anchor first for 4/10 questions and in the top three for 8/10. Curated replay returned 10/10. The evaluator reads the replay table for both questions and expected answers. This measures lookup consistency. Use an independent held-out set for semantic retrieval quality.
- The evaluator measured three repeated failures among seven reviewed cases and eight correct synthetic triage controls. This does not establish general generated-test yield or accuracy across other projects.

### 5. Low — the terminal line number can be mistaken for the fault location

The in-app browser showed candidate source `services/auth.py:20`. Monaco and the actual traceback place the failing expression at line 32. [The current label](../../frontend/src/CheckoutReview.tsx#L167) uses the start of the function. Label it “Function starts at” and show the matched traceback line separately when available. In a narrow 798-pixel browser pane, the fixed side-by-side diff also required horizontal scrolling to read long lines.

## Automated evidence

| Check | Result |
|---|---|
| Static harness and source integrity | Passed for 18 Python files and 54 functions. The fixture hash remained unchanged. |
| Alembic upgrade on fresh database and schema check | Passed with no pending operations |
| Backend discovery with PostgreSQL, Docker and Redis | **49 passed, 0 skipped, 0 failed** in 21.623 seconds |
| Frontend Node tests | **6 passed**, including coincident-camera guard, rendering, buffering, reconnect and polling |
| Production build and dependencies | TypeScript and Vite passed. npm dependency listing and pip checks passed. Vite warned about large Three.js and Monaco chunks. |
| Prepared sandbox image | Four baseline tests passed. Both oracle runs reproduced the three expected malformed-signature failures with four controls passing. Runtime smoke checks passed. |
| Isolation and triage | Passed network, filesystem, cgroup and resource checks, malformed generation, incompatible invocation, setup failure, advisory outcomes, confirmed defect and patch eligibility checks |
| Seeding | Stable IDs on repeated runs, rebind after re-ingestion, cascade recovery, tampered patch rejection and cursor resume passed |
| Redis-backed delivery | Observed successful publish and subscribe commands during the live suite and browser workflow |
| Chrome end to end | Both modes passed repeated search, graph navigation, impact, terminal, source, Monaco diff, 11-test verification and exact patch export comparison |
| Live Gemini | Reasoning, summary and embedding smoke tests passed. A separate synthetic two-function repository embedded successfully and returned `sample.mean_score` with a summary for an average-score question. A generated test parsed and a draft preserved the function name and argument. No generated provider output was executed on the host. |

**Timing rerun.** Ten warm ingestion trials had a median of 203.86 ms and p95 of 218.30 ms. Across 100 warm service queries per mode, local text measured 12.81/25.43 ms and replay 5.11/14.78 ms median/p95. Ingestion includes graph insertion before rollback. These are local service measurements.

## Manual in-app browser walkthrough

- **Offline demo** — Opened the built app, toggled unresolved calls, filtered the file tree, selected the retry function, examined Calls and confirmed the audit helper appeared once at one hop. A nonsense query gave an empty local result. The reviewed webhook question recovered the verifier. The inspector showed the handler at one hop, Stripe at two and test callers separately.
- **Recorded verification** — Inspected source, ran replay, saw the 4/4 baseline and two 4/7 reproductions, checked the explicit historical-result label, opened the side-by-side diff and confirmed 11 recorded passes and an export link. Reload restored the graph. The demo registration was checked again after stopping Docker.
- **Live checkout** — Loaded a new snapshot, filtered to checkout_total, ran the regression and saw a 4/4 baseline and two 2/3 reproductions. Expanded the unified diff, checked the missing-price guard and clicked sandbox verification. Seven tests passed and export became available. Selecting live semantic search without compatible embeddings visibly fell back to local text and found the verifier.
- No warnings or errors appeared in the sampled in-app browser console logs. The Chrome scripts separately compared exported patch contents with the displayed diff.

## Scope and follow-up

The audit used an existing prepared image. It did not rebuild that image, test native Windows Docker mounts, measure a hardware GPU, execute a live model-authored patch, run a cross-browser or long-duration load campaign, or certify production security. The synthetic model check used new test data. Live repair verification used the reviewed cases. The disposable audit database, Redis process, live API and Docker daemon were retired after testing. The original demo remains available for the current session.

For repeat commands and prerequisites, see [Phase 7 verification](PHASE7.md). Prioritize graph integrity and event completeness before relying on unattended demo recovery.
