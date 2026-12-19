# Phase 7.4 rendering validation · 19 December 2026

## Final GTX 1650 validation

After 40 initial layout ticks, graphs with at least 1,000 nodes now keep their layout when a node is released. A drag moves that node and its incident lines. Neighbors no longer rearrange themselves after a drag, so overlaps may remain. The change retains all nodes and edges. Smaller graphs keep their prior rules.

### Isolating the stall

The original center drag could rotate the camera or move a node. The new BENCH_PHASES mode checks the canvas drag state on each press. It measures one 1.5-second orbit and three 1.5-second node drags, each followed by a separate 2.5-second window. It uses elapsed time between animation callbacks. The regular seven-project series below retains its original animation timestamp method and viewport.

Before the fix, the first isolated Trio release had 20 intervals above 50 ms, p95 of 94.7 ms and a maximum of 104.6 ms. That session stopped when the narrow search grid could not locate the next node. With a wider grid, three more releases each had exactly 20 long frames, while orbit and active drags had none. Their release p95 values were 110.4, 128.6 and 113.5 ms. Part of this second baseline overlapped a build, so use it for the repeated count only. The library renewed all 20 live physics ticks after release.

| Final build | Orbit p95 ms | Node drag p95 ms | Release p95 ms | Release max ms | Release intervals >50 ms |
| --- | ---: | --- | --- | --- | --- |
| Trio session 1 | 82.6 | 81.9 / 81.0 / 11.5 | 68.4 / 72.5 / 11.4 | 108.8 / 94.6 / 20.1 | 41 / 42 / 0 |
| Werkzeug | 10.3 | 10.0 / 10.5 / 10.6 | 10.1 / 10.1 / 10.1 | 13.3 / 14.5 / 12.9 | 0 / 0 / 0 |
| Trio session 2 | 11.2 | 10.6 / 10.7 / 10.8 | 10.6 / 10.2 / 10.4 | 11.8 / 11.5 / 11.8 | 0 / 0 / 0 |
| Trio session 3 | 10.6 | 10.7 / 10.8 / 10.8 | 10.2 / 10.9 / 10.5 | 12.9 / 21.5 / 12.8 | 0 / 0 / 0 |

Trio session 1 also had 9 long frames during orbit, 23 immediately after orbit and 28 during each of the first two drags. It recovered before the third drag without changing the build or page. This broader slowdown has no confirmed cause. The final measurements do not guarantee smooth rendering under all conditions.

### Matched navigation rerun

All 21 four-second samples used the same pinned revisions as the initial table, with a verified GTX 1650. Each had a p95 frame interval of 7.1 ms. The searches, file selection, caller-distance comparisons and browser exception checks passed on all seven workloads.

| Project | FPS by drag | Median FPS |
| --- | --- | ---: |
| ItsDangerous | 144.00 / 144.00 / 144.00 | 144.00 |
| Flask-SQLAlchemy | 142.27 / 144.00 / 143.99 | 143.99 |
| HTTPX | 143.50 / 144.00 / 144.00 | 144.00 |
| Flask | 143.99 / 144.00 / 144.00 | 144.00 |
| Jinja | 143.75 / 144.00 / 143.25 | 143.75 |
| Werkzeug | 143.75 / 143.99 / 143.75 | 143.75 |
| Trio | 143.25 / 142.52 / 143.01 | 143.01 |

The final production build and all ten frontend tests passed. The Payflow hover and click test again selected services.users.UserDirectory.lookup. Earlier Radeon, Docker and profiling results below predate the release fix. To repeat the isolated checks with the setup at the end of this report, run these commands separately from the regular benchmark.

~~~powershell
$env:BENCH_RENDERERS = "gtx"
$env:BENCH_PHASES = "1"
node frontend/tests/realworld.browser.mjs python-trio/trio@057924ce pallets/werkzeug@0f43c6eb
node frontend/tests/realworld.browser.mjs python-trio/trio@057924ce python-trio/trio@057924ce
Remove-Item Env:BENCH_PHASES
~~~

## Initial matched GTX 1650 results

Median navigation FPS rose above 60 on all seven stored snapshots. The 3,201-node Trio sample improved about 10.8×. Frame pacing still varies. Werkzeug and Trio each had a run with p95 above 16.67 ms.

| Project | Nodes | 7.3 median FPS | 7.4 median FPS | FPS by drag | p95 ms by drag |
| --- | ---: | ---: | ---: | --- | --- |
| ItsDangerous | 159 | 142.78 | 144.00 | 143.75 / 144.00 / 144.00 | 7.1 / 7.1 / 7.1 |
| Flask-SQLAlchemy | 444 | 64.19 | 143.75 | 143.50 / 143.75 / 144.00 | 7.1 / 7.1 / 7.1 |
| HTTPX | 1,301 | 16.30 | 143.00 | 143.00 / 134.13 / 144.00 | 7.1 / 7.1 / 7.1 |
| Flask | 1,705 | 15.44 | 144.00 | 144.00 / 123.28 / 144.00 | 7.1 / 7.1 / 7.1 |
| Jinja | 1,882 | 14.52 | 129.52 | 143.50 / 129.52 / 113.97 | 7.1 / 13.9 / 7.1 |
| Werkzeug | 2,633 | 10.51 | 130.79 | 135.32 / 91.22 / 130.79 | 13.8 / 20.8 / 13.9 |
| Trio | 3,201 | 8.19 | 88.63 | 71.63 / 94.78 / 88.63 | 21.0 / 14.0 / 14.1 |

The comparison uses the [7.3 matched baseline](PHASE7_3_VALIDATION.md#dedicated-gpu-comparison--18-december-2026) and the same revisions, production preview and 1440 × 900 headless Chrome viewport. Each page used file selection, three exact searches with independent caller-distance checks, blast radius and three sequential four-second drags. The harness checked WebGL before sampling and after each drag. FPS measures animation callbacks during interaction. Cold imports, layout settling, patch verification and sustained frame delivery are separate concerns. System load and the object under the pointer can vary between sessions.

## Repeatability and Radeon

A separate GTX Trio repeat measured 93.86 / 79.14 / 57.35 FPS with p95 intervals of 14.0 / 14.0 / 104.3 ms. The first series may have briefly shared GPU time with the Payflow picking check. The repeat ran separately. Both medians exceeded the 30 FPS target. These outliers prompted the separate release measurements above.

The same seven workloads on verified integrated AMD Radeon graphics also cleared the median targets. Set BENCH_RENDERERS to radeon in place of gtx for this series. These separate sessions do not establish which GPU is faster.

| Project | 7.3 median FPS | 7.4 median FPS | FPS by drag | p95 ms by drag |
| --- | ---: | ---: | --- | --- |
| ItsDangerous | 144.00 | 143.74 | 142.75 / 144.00 / 143.74 | 7.1 / 7.1 / 7.1 |
| Flask-SQLAlchemy | 67.92 | 121.57 | 121.57 / 138.02 / 119.38 | 14.0 / 7.2 / 14.0 |
| HTTPX | 16.91 | 142.52 | 142.52 / 132.91 / 144.00 | 7.1 / 7.1 / 7.1 |
| Flask | 16.08 | 142.26 | 142.52 / 127.02 / 142.26 | 7.1 / 7.1 / 7.1 |
| Jinja | 13.79 | 134.19 | 138.30 / 134.19 / 117.30 | 7.2 / 13.6 / 7.1 |
| Werkzeug | 10.59 | 108.74 | 108.74 / 96.89 / 121.65 | 14.0 / 14.0 / 14.0 |
| Trio | 7.94 | 101.50 | 114.55 / 101.50 / 97.13 | 13.9 / 13.9 / 14.0 |

## What changed

A separate Trio CPU profile showed D3 repulsion and tree traversal dominating samples. The initial view issued approximately 618 / 633 / 641 WebGL draws per frame. The final profile measured 6 / 6 / 6 with matrix operations now prominent. The median WebGL timer interval fell from 135.68 to 7.51 ms. The timer spans animation callbacks and includes scheduling gaps, so it cannot isolate GPU execution time. Profiling was disabled for the table. The initial profiling session logged its measurements before a temporary profile cleanup error. The harness now waits for Chrome to exit before cleanup.

Nodes share an instanced sphere mesh. Focus and active effects retain dedicated geometry. Solid, probable and dashed segments use separate buffers, and a segment hit retains its original unresolved call. Static positions skip uploads. See [the layout decision](docs/DECISION_LOG.md#large-graph-rendering) for the settling and dragging tradeoffs.

## Initial regression checks

- Production TypeScript and Vite build passed with the existing chunk size and directive warnings. All ten frontend tests passed.
- The GTX browser test found a lit area in the rendered Payflow canvas, hovered it, clicked and confirmed the inspector matched services.users.UserDirectory.lookup.
- The separate live Payflow test used WSL Docker, the stored 74-node, 150-edge snapshot and SwiftShader. It passed file and symbol selection, search, navigation, verification of 11 tests, log comparison and exact patch export. Observed 209 sequenced events, three verification log lines and one completion. During container logs, median / p95 frame intervals were 41.7 / 55.5 ms. Software rendering remains below 60 FPS.
- No new external model evaluation, full backend suite, native Windows Docker test or human review of generated patches was performed in this round.

## Reproduction

Use the [isolated setup](PHASE7_3_VALIDATION.md) with the exact revisions already stored and Payflow latest. Build the frontend, start its production preview on port 5173 and the live API on 8000, and run each command separately from the root in PowerShell. The last test requires the prepared Docker image.

~~~powershell
$env:BENCH_RENDERERS = "gtx"
node frontend/tests/realworld.browser.mjs pallets/itsdangerous@672971d6 pallets-eco/flask-sqlalchemy@80ac6ef2 encode/httpx@e347fb5e pallets/flask@49943b5a pallets/jinja@5ef70112 pallets/werkzeug@0f43c6eb python-trio/trio@057924ce
$env:BENCH_PROFILE = "1"
node frontend/tests/realworld.browser.mjs python-trio/trio@057924ce
Remove-Item Env:BENCH_PROFILE
node frontend/tests/picking.browser.mjs
node frontend/tests/phase7.browser.mjs
~~~
