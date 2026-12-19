# Phase 7.1 stabilization · 13 December 2026

The [Phase 7 audit](PHASE7_AUDIT.md) provides the baseline. The functional checks passed. S3 passed for the hardware-accelerated demo workload. Software rendering remains below 60 FPS.

## Upgrading a local demo

Run `python -m backend.utils.seed_demo` from the repository root with the existing database and repository storage configured. Reload the workspace after seeding. No migration is required.

The seeder compares all parsed symbol fields and the full set of edges, including duplicate counts and endpoints. A stale graph gets a new snapshot and new node IDs. The recorded run and patch move to the replacement. Existing snapshots and live history remain in storage. If the stored files themselves changed, re-ingest the bundled fixture first.

Replay checks all 205 events against the fixture, including sequence, timestamp, event name and payload. Missing or altered evidence returns HTTP 409. An invalid stream closes with code 1008. Reseed to restore it. A transient disconnect resumes from the last sequence with up to four retries without progress. The UI waits for completion before showing the recorded verdict.

## Verification

- Fresh isolated PostgreSQL with pgvector passed Alembic upgrade and schema checks. The WSL suite ran 50 tests in 24.67 seconds with Docker and Redis. All passed, including missing edges, altered edges, altered node bodies, changed logs, missing completion, cursor resume and conservative method resolution.
- All seven frontend tests passed. TypeScript and the Vite production build passed with existing directive and bundle size warnings.
- Chrome 158 ran both recorded and live Docker workflows against the production build with model access disabled. Each received 203 log lines, showed 11 passing verification tests and exported the displayed diff byte for byte. The browser checked repeated selection, Stripe impact, orbit during streaming, function start at line 20, recorded traceback at line 32 and inline Monaco diff at 798 px.
- Reproduce with the [Phase 7 commands](PHASE7.md). Use `python -m backend.utils.evaluate_metrics --repeats 3` after seeding. A failed required boolean check now produces a nonzero exit.

| Reviewed fixture metric | Phase 7 | Phase 7.1 |
|---|---:|---:|
| Internal call precision | 37/37 | 40/40 |
| Internal call recall | 37/40 | 40/40 |
| Confirmed / probable / unresolved calls | 36 / 1 / 73 | 36 / 4 / 70 |
| Lexical top 1 | 4/10 | 8/10 |
| Lexical top 3 | 8/10 | 10/10 |
| Recorded anchor matches | 10/10 | 10/10 |

All three added lexical probes passed. Both impact fixtures and all eight triage controls matched. The reviewed inventory covers this repository only. Probable methods on immediately constructed classes remain estimates. Replay measures stored answer consistency.

## Rendering during telemetry

Chrome used SwiftShader at 1440 × 900 with 74 nodes and 150 edges. The graph disables multisample antialiasing and sets a 0.75 pixel ratio on detected SwiftShader and llvmpipe renderers. This reduces sharpness. The viewport and interaction coordinates remain unchanged.

| Mode | Previous mean | New mean | Median | p95 | Frames |
|---|---:|---:|---:|---:|---:|
| Live | 58.18 ms | 40.22 ms | 41.60 ms | 48.70 ms | 139 |
| Recorded | 58.91 ms | 48.61 ms | 41.80 ms | 111.10 ms | 35 |

These are single walkthrough samples. The short replay is especially sensitive to stalls. Neither met 16.67 ms per frame. The hardware results follow below.

## S3 hardware benchmark and decision

**Rendering passed on this machine.** Across 3,493 sampled animation-frame intervals, the aggregate rate was 143.96 FPS. All five runs had a 7.0 ms p95 and no sampled interval exceeded 16.67 ms. The slowest interval was 13.9 ms.

| Workflow | Renderer | Samples | FPS | Mean interval |
|---|---|---:|---:|---:|
| Recorded | SwiftShader | 3 prior | 17.4 | 57.37 ms |
| Recorded | AMD Radeon | 3 prior | 143.1 | 6.99 ms |
| Live Docker | SwiftShader | 1 prior | 24.9 | 40.22 ms |
| Live Docker | AMD Radeon | 5 new | 143.96 | 6.95 ms |

The live hardware rate was approximately 5.8 times the earlier live software result. Earlier measurements are historical comparisons, with a short replay and only one live software sample. The application reduces software rendering resolution.

### Individual results

| Trial | DB run | Intervals | FPS | p95 ms | Max ms | Backend regression s | UI regression s | UI verification s |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2 | 779 | 143.81 | 7.0 | 13.9 | 5.887 | 6.186 | 1.872 |
| 2 | 3 | 679 | 143.99 | 7.0 | 7.2 | 5.246 | 5.715 | 1.771 |
| 3 | 4 | 672 | 144.00 | 7.0 | 7.1 | 5.172 | 5.657 | 1.854 |
| 4 | 5 | 684 | 144.00 | 7.0 | 7.2 | 5.35 | 5.709 | 1.830 |
| 5 | 6 | 679 | 144.00 | 7.0 | 7.1 | 5.19 | 5.719 | 1.936 |

Mean server regression duration was 5.37 s. UI averages were 5.80 s for regression and 1.85 s for verification. Ten reviewed search interactions averaged 98.8 ms to a visible result, including browser automation polling. These timings include overhead and are not isolated container or search engine latencies.

### Evidence and scope

- Existing production build on feat/phase-7.1-stabilization, 74 nodes and 150 edges. Five sequential fresh headless Chrome 158.0.8127.90 profiles at 1440 × 900. Each reported AMD Radeon Graphics through ANGLE Direct3D 11 on Ryzen 5 5600H. No NVIDIA or forced software rendering in these five runs.
- The Phase 7 browser test ran with temporary in-memory timing and sequence instrumentation. It used the reviewed search anchor, navigated twice, checked Stripe impact and dragged the graph during live logs. It checked Monaco at full and narrow widths, verification and byte-identical patch downloads. No browser crashes or uncaught runtime exceptions were observed.
- Fresh PostgreSQL and isolated Redis in WSL. Docker sandbox image sha256:100fb74231d50e7858b705878207a02c0fac8c4024e21ac16ae8549fbff00468. The seeded recording was excluded. All five live runs reproduced the defect twice and verified 11 passing tests each. Database integrity flags were true. No external model calls.
- The browser received sequences 1–205 in order in each run, including 203 log messages. PostgreSQL confirmed regression completion at 205. The UI closes that socket at completion. Verification later wrote three logs and one completion event per run (206–209). The browser verified the final result through the UI but did not receive these later WebSocket events.
- Frame intervals measure requestAnimationFrame cadence from first regression log through regression completion. They do not measure physical display presentation, startup, or verification-stage FPS. The benchmark supports a pass for hardware-accelerated regression rendering. Verification streaming is tracked separately as PV1 in [the task tracker](../task_tracker.md).
