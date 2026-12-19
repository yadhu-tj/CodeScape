# Phase 7.3 validation · 18 December 2026

Baseline [f6f5059](https://github.com/yadhu-tj/CodeScape/commit/f6f5059) plus the local retry correction and test harnesses. The [first Payflow walkthrough](PHASE7_3.md) remains the controlled baseline.

**Decision.** The controlled demonstration and functional checks passed. Navigation on the five graphs with more than 1,000 nodes fell below 60 FPS. Profile large-graph rendering before introducing a second snapshot in the same view. The draft checks support developer-reviewed experimentation only.

## Public projects and hardware performance

The live UI imported default branches over HTTPS with embeddings disabled. The tests read static graphs only. No third-party project ran on the host or in Docker, and no public project source went to the model. For each project the browser first blocked the import request, checked the error and retained URL, then retried. It checked a filtered file selection, reset the camera, searched for three unique fully qualified functions and enabled impact highlighting. Functions were ranked by confirmed incoming calls, excluding paths containing "test".

The test independently computed shortest upstream distances through resolved calls up to six hops and compared both application and test callers with the API. A match demonstrates consistency with the stored graph. It cannot detect an omitted call or prove semantic accuracy for free-form questions.

Chrome on Windows used a fresh profile per project at 1440 × 900. The benchmark required a hardware WebGL renderer. After a 2.5 second delay with impact active, it dragged horizontally for three four-second windows with unresolved stubs visible. FPS is the count of animation intervals divided by elapsed frame time. The p95 figures are frame intervals within each run. These include browser and layout work and do not measure physical display presentation or isolated GPU time. The earlier Payflow telemetry benchmark used a different workload. Preliminary runs were excluded after finding that a frame callback could survive into another sample. Each sample now cancels its callback and checks elapsed time.

Chrome 159 reported ANGLE on AMD Radeon(TM) Graphics, device 0x1638 via Direct3D 11. The measurements describe this machine under ordinary load. They are not estimates for other hardware.

| GitHub revision | Nodes | Edges | FPS by run | Median FPS | p95 ms by run |
|---|---:|---:|---|---:|---|
| [ItsDangerous](https://github.com/pallets/itsdangerous/tree/672971d66a2ef9f85151e53283113f33d642dabd) | 159 | 533 | 141.54 / 141.52 / 143.00 | 141.54 | 7.1 / 7.1 / 7.1 |
| [Flask-SQLAlchemy](https://github.com/pallets-eco/flask-sqlalchemy/tree/80ac6ef26bd12a6b5472a494d541a7d2442a38a4) | 444 | 1,652 | 75.45 / 66.04 / 67.81 | 67.81 | 20.8 / 20.9 / 20.8 |
| [HTTPX](https://github.com/encode/httpx/tree/e347fb5e93b91f7cf63a575f595f33db8d90fe20) | 1,301 | 4,782 | 32.38 / 21.13 / 22.25 | 22.25 | 41.5 / 62.4 / 55.5 |
| [Flask](https://github.com/pallets/flask/tree/49943b5a94413a530761350f04e896f76e8d620e) | 1,705 | 4,762 | 21.37 / 16.60 / 15.49 | 16.60 | 62.5 / 69.4 / 76.4 |
| [Jinja](https://github.com/pallets/jinja/tree/5ef70112a1ff19c05324ff889dd30405b1002044) | 1,882 | 6,890 | 21.61 / 13.61 / 14.01 | 14.01 | 55.6 / 90.0 / 83.3 |
| [Werkzeug](https://github.com/pallets/werkzeug/tree/0f43c6ebd426039e4b99ec22535c2c8a2ec2f69f) | 2,633 | 10,323 | 15.25 / 10.35 / 11.31 | 11.31 | 76.4 / 111.1 / 97.4 |
| [Trio](https://github.com/python-trio/trio/tree/057924cee1e93bab18d2a1fb0ccb635d77611633) | 3,201 | 15,421 | 10.67 / 7.59 / 7.76 | 7.76 | 111.2 / 145.8 / 145.9 |

All seven fresh imports recovered after the blocked request. Seven file selections, 21 exact-name searches and 21 caller-distance comparisons passed. Trio's `open_nursery` had 197 upstream symbols within six hops. The API is consistent with the exported graph for these probes. The first measurements of Werkzeug and Trio overlapped the backend suite (median 10.12 and 6.69 FPS). The table uses their repeat measurements after the suite finished.

Only two of seven median rates exceeded 60 FPS. Only ItsDangerous met a 16.67 ms frame budget at p95 throughout. For the next iteration, profile force simulation and draw calls separately. Compare batched rendering of unresolved stubs and resolved links with the current scene while checking that filtering, picking, camera focus and confidence labels still work. No rendering optimization is claimed here.

Static source spot checks also located same-file calls and their definitions. Examples include HTTPX `httpx/_api.py` line 195 calling `request` defined at 39, ItsDangerous `src/itsdangerous/encoding.py` line 24 calling `want_bytes` at 11 and Flask `examples/celery/src/task_app/__init__.py` line 17 calling `celery_init_app` at 29.

## Regression checks

All 51 backend tests passed on WSL with isolated PostgreSQL 16, pgvector, Redis and the prepared Docker image. This includes cleanup after a simulated interrupted clone. Eight frontend tests passed, including camera fallback, tracking and interruption. The production build passed with existing large chunk and ignored directive warnings. Native Windows Docker mounts and fresh hardware outside this workstation remain unverified.

## Manual in-app browser checks

An invalid tree URL produced inline feedback. The full Requests import exceeded the file count or size guard. The previous Flask graph remained selected. Retrying the dialog with ItsDangerous loaded commit 672971d6. Under the want_bytes filter, selecting the function opened lines 11-17, and selecting the file opened lines 1-54. Hiding unresolved calls preserved 24 upstream callers. The inspector correctly withheld the reviewed test. Switching to HTTPX and searching for httpx._api.request selected lines 39-120 and showed seven callers, including get and post. Switching to the GitHub Payflow snapshot, the four baseline cases passed, each reproduction failed three of seven cases, and verification showed 11 passes, logs and an export link. Docker reported that the WSL kernel did not support swap limiting.

The first load briefly paired a cached Payflow graph with Flask after the disposable database reused the same numeric ID. Restoration now waits for the repository list and checks the name, source fingerprint, URL and commit. If the list fails, the offline snapshot remains available.

## Recovery and verification

The old UI stopped on any completion for the patch ID. A missed failure could therefore close the retry stream prematurely. The live verification POST now returns the published completion sequence. The UI matches it against the stream in either delivery order, separates earlier logs and warns about gaps. The HTTP verdict remains authoritative. Recorded replay is unchanged.

A disposable API substituted an absent Docker image for the first verification lookup only. The browser suppressed that verification socket, checked the failure and incomplete-log warning and confirmed no export link appeared. Retrying the same patch with the original image restored produced 210 ordered events, including the missed failure, three displayed verification logs and the successful completion. All 11 tests passed and the exported diff matched the review. This simulates image unavailability, not an engine crash. The backend also rejects a tampered diff and blocks export until verification succeeds.

A separate interrupted WebSocket test recovered all 209 events, three verification log lines and one completion. With the verification socket disabled, the browser received only the 205 earlier events and displayed the HTTP verdict with an incomplete-log warning. The database retained 209 events. The cache browser test also passed with a changed server fingerprint and blocked graph fetch, then with the entire API unavailable.

## Model evaluation

The [draft evaluator](../../backend/utils/evaluate_drafts.py) sends Flash-Lite only a synthetic function, a failing assertion and a failure label. A separately authored control had to pass and each regression had to fail twice in fresh containers. Every returned draft went through the production signature and diff checks and an isolated overlay with the control, regression and two withheld assertions. Source and overlay contents were checked afterward.

| Defect | Initial evaluation | Separate retry | Executed candidate |
|---|---|---|---|
| Partial last page | Draft returned | — | 4/4 passed |
| Gregorian century rule | Draft returned | — | 4/4 passed |
| First match at index zero | Provider server error | Draft returned | 4/4 passed |

Two of three initial evaluations succeeded. All three returned candidates passed, including the later retry. These tiny synthetic cases have authored expectations, no independent human sign-off and no production code. They cannot establish general repair accuracy. Developers must inspect every proposed patch. No patch was applied.

### Existing reviewed contracts

A separate [contract evaluation](../../backend/utils/evaluate_contract_drafts.py) used two synthetic implementations with compatible signatures. Only the synthetic prompts and example assertions went to Flash-Lite. For each case, the actual unmodified Payflow snapshot passed its baseline and reproduced the expected failure IDs twice. Each generated replacement was signature-checked and mounted over the corresponding function file in an isolated copy. The existing test suites were withheld from the provider. Signature verification passed 11/11 and checkout validation passed 7/7 including their four baseline tests. This checks compatibility with pre-existing controlled contracts. It does not establish repair effectiveness on the seven unrelated projects.

## Reproduction

Use [the live setup](PHASE7_3.md) on disposable infrastructure with no provider key on the import server. Finish the database tests before opening the browser or use a separate database. Run the browser tests one at a time. The hardware suite creates a new snapshot for each public repository and requires Chrome on Windows with hardware acceleration. It prints each Git revision, graph size, renderer, target caller counts, frame count, FPS and p95 interval.

```powershell
node frontend/tests/realworld.browser.mjs pallets/itsdangerous pallets-eco/flask-sqlalchemy encode/httpx pallets/flask pallets/jinja pallets/werkzeug python-trio/trio
node frontend/tests/phase7.browser.mjs --github --disconnect
node frontend/tests/phase7.browser.mjs --github --offline-verification
node frontend/tests/cache.browser.mjs
```

For the missed-completion test only, start the isolated API with this Python snippet instead of the normal server command. The substitution affects the first Phase 4 patch verification in this process. It does not change any Docker images. Use only the test database and a single test client.

```python
import uvicorn
from backend.main import app
from backend.services import patch_service

app.state.settings.GEMINI_API_KEY = None
original = patch_service.sandbox_image

def missing_once(tag):
    patch_service.sandbox_image = original
    return original("codescape-sandbox:nonexistent-test-image")

patch_service.sandbox_image = missing_once
uvicorn.run(app, host="127.0.0.1", port=8000)
```

Run `node frontend/tests/phase7.browser.mjs --github --retry-verification` once. Restart the ordinary API afterward.

The opt-in `python -m backend.utils.evaluate_drafts` uses configured Gemini credentials and Docker. It sends only the synthetic prompt material described above, consumes provider quota and runs generated replacements exclusively in disposable containers. Use `--case first_index` for the individual retry.

Use `python -m backend.utils.evaluate_contract_drafts` for the two additional opt-in synthetic prompts with local Payflow oracles. This also uses provider quota and Docker.
## Dedicated GPU comparison · 18 December 2026

The GTX 1650 did not consistently improve navigation. The largest graph reached 8.19 FPS on NVIDIA and 7.94 on Radeon. Only the two smallest graphs exceeded a median of 60 FPS on either GPU. Profile CPU layout, scene traversal, draw submission and GPU frame time before selecting an optimization. The measurements do not isolate the bottleneck.

### Median FPS across three runs

| Repository | SwiftShader | Radeon | GTX 1650 | GTX vs Radeon |
|---|---:|---:|---:|---:|
| pallets/itsdangerous | 9.99 | 144 | 142.78 | -0.8% |
| pallets-eco/flask-sqlalchemy | 8.59 | 67.92 | 64.19 | -5.5% |
| encode/httpx | 7.07 | 16.91 | 16.3 | -3.6% |
| pallets/flask | 5.68 | 16.08 | 15.44 | -4.0% |
| pallets/jinja | 3.19 | 13.79 | 14.52 | 5.3% |
| pallets/werkzeug | 8.24 | 10.59 | 10.51 | -0.8% |
| python-trio/trio | 6.88 | 7.94 | 8.19 | 3.1% |

This is a separate matched comparison using the exact stored Git revisions listed above, without recloning. Chrome ran headless at 1440 × 900 with a fresh profile per project and renderer. Renderer order rotated by project. Each of the 63 four-second interaction samples used the same search, impact and camera workload. The harness checked the WebGL renderer before sampling and after every drag. NVIDIA and AMD both reported ANGLE Direct3D 11. Software used SwiftShader with the application's existing reduced pixel ratio. Compare medians within this table, since system load can differ between sessions. The three sequential drags share one page and may include ongoing layout changes. Small differences are inconclusive.

Only the test launcher used `--force-high-performance-gpu`. Normal browser preferences and production rendering are unchanged. The input revisions must already be present on the local test server. Run from PowerShell in the repository root with the live API and preview active.

```powershell
$env:BENCH_RENDERERS='gtx,radeon,software'; node frontend/tests/realworld.browser.mjs pallets/itsdangerous@672971d6 pallets-eco/flask-sqlalchemy@80ac6ef2 encode/httpx@e347fb5e pallets/flask@49943b5a pallets/jinja@5ef70112 pallets/werkzeug@0f43c6eb python-trio/trio@057924ce
Remove-Item Env:BENCH_RENDERERS
```

### Individual measurements

| Repository | Renderer | FPS | p95 frame interval (ms) | Intervals sampled |
|---|---|---|---|---|
| pallets/itsdangerous | software | 9.95 / 9.99 / 10.09 | 138.9 / 139.2 / 145.8 | 40 / 39 / 40 |
| pallets/itsdangerous | radeon | 143.01 / 144 / 144 | 7 / 7 / 7 | 581 / 579 / 580 |
| pallets/itsdangerous | gtx | 142.78 / 144 / 142.51 | 7 / 7 / 7.1 | 586 / 579 / 573 |
| pallets-eco/flask-sqlalchemy | software | 8.31 / 8.59 / 8.79 | 166.7 / 159.7 / 159.7 | 33 / 34 / 34 |
| pallets-eco/flask-sqlalchemy | radeon | 75.84 / 67.81 / 67.92 | 20.8 / 20.8 / 20.8 | 306 / 275 / 275 |
| pallets-eco/flask-sqlalchemy | gtx | 70.75 / 64.19 / 64.08 | 20.9 / 20.9 / 20.9 | 285 / 259 / 259 |
| encode/httpx | software | 7.07 / 6.99 / 7.09 | 194.4 / 201.3 / 215.1 | 28 / 28 / 28 |
| encode/httpx | radeon | 22.58 / 16.91 / 16.57 | 55.6 / 62.7 / 69.5 | 93 / 70 / 68 |
| encode/httpx | gtx | 20.36 / 16.3 / 15.95 | 55.7 / 69.4 / 69.6 | 84 / 67 / 66 |
| pallets/flask | software | 5.19 / 5.75 / 5.68 | 250 / 236.1 / 236.1 | 21 / 23 / 23 |
| pallets/flask | radeon | 24 / 15.65 / 16.08 | 48.7 / 76.4 / 69.5 | 98 / 65 / 67 |
| pallets/flask | gtx | 21.06 / 15.44 / 14.95 | 55.7 / 69.7 / 76.4 | 86 / 64 / 62 |
| pallets/jinja | software | 3.19 / 3.08 / 3.22 | 395.8 / 451.5 / 381.8 | 13 / 13 / 13 |
| pallets/jinja | radeon | 19.53 / 13.77 / 13.79 | 62.5 / 76.5 / 83.3 | 80 / 57 / 57 |
| pallets/jinja | gtx | 20.68 / 14.06 / 14.52 | 55.6 / 83.4 / 83.3 | 85 / 58 / 60 |
| pallets/werkzeug | software | 9.91 / 7.74 / 8.24 | 125 / 180.5 / 166.6 | 42 / 33 / 35 |
| pallets/werkzeug | radeon | 15.08 / 10.59 / 10.37 | 76.2 / 104.3 / 125 | 62 / 45 / 44 |
| pallets/werkzeug | gtx | 15.22 / 10.37 / 10.51 | 76.4 / 111.1 / 104.1 | 63 / 44 / 44 |
| python-trio/trio | software | 8.74 / 6.71 / 6.88 | 180.5 / 187.5 / 187.5 | 38 / 38 / 30 |
| python-trio/trio | radeon | 11 / 7.63 / 7.94 | 104.2 / 145.9 / 159.7 | 46 / 33 / 35 |
| python-trio/trio | gtx | 11.21 / 7.92 / 8.19 | 104.2 / 138.8 / 138.8 | 47 / 34 / 35 |
