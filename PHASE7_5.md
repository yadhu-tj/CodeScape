# Phase 7.5 · Instance method resolution · 19 December 2026

## Final validation · Iteration 5 · Complete

Scope is closed. Three adversarial examples originally produced false positives. The final parser now leaves a nested method overwritten by a separate method, a class receiver reading an instance-only field, and an annotated factory returning an incompatible local value unresolved. Explicit regression tests cover all three. No further feature expansion is planned in Phase 7.5.

### Unseen projects

The next three repositories from the shuffled search were held out from iteration 4. The isolated snapshot importer and static parser ran without installing, importing or executing their Python code. Each full source fingerprint was checked again on the final run. The following results describe the checked revisions only.

| Repository | Calls | Resolved | Independent AST matches |
| --- | ---: | ---: | ---: |
| [notifications-python-client](https://github.com/alphagov/notifications-python-client/tree/67b7a5d7365c6ea7e4b340b1afa61fc3fd1e9d2b) | 538 | 156 | 122/122 |
| [total-connect-client](https://github.com/craigjmidwinter/total-connect-client/tree/916381b4fed1adba721a02a256ad31ecc6f353b6) | 1263 | 335 | 193/193 |
| [python-api-client](https://github.com/recombee/python-api-client/tree/70a068d52cd329bdbb478ffa5020bdfd2f0a3a83) | 1546 | 513 | 504/504 |
| **Held-out total** | **3347** | **1004** | **819/819** |

The independent checker covers selected direct calls, methods on self, straightforward typed arguments and direct constructors. It does not establish whole-project accuracy. For example, 144 unresolved self.client.send calls in the Recombee snapshot illustrate the gap between this subset and real test code that inherits client setup. Fixture-provided dependencies and dynamic factories also remain open limitations. Any future work on those patterns belongs in a separate backlog.

### Regression and live evidence

- The original seven snapshots repeated the iteration 4 totals and per-project results below. All 6,852 call positions and expressions matched the pre-iteration-4 baseline. All 1,117 earlier targets and confidence labels were retained, with 354 additional probable links. The independent checker matched 878/878. Across all ten projects, 2,475 of 10,199 calls resolved and 1,697 of 1,697 independently checked sites matched.
- A live Chrome GitHub import of CosmosID at a0caba9c returned 347 nodes and 1,780 edges. Three search and independent graph traversal checks returned 41 potential callers for log_traceback, 12 for key_len and 10 for progress. GTX 1650 navigation samples at 1440 × 900 were 139.33, 143.26 and 131.29 FPS. Median 139.33 FPS. A fresh Harlequin API import matched its stored fingerprint and persisted 28 resolved calls. Its connection execute method reached five direct test callers.
- The reviewed Payflow GitHub import, WSL Docker verification and exact patch export passed. SwiftShader browser validation saw 209 sequenced events, three verification log lines, one completion and 11 passing Payflow tests. A separate hardware canvas check matched the hovered and clicked symbol to the inspector.
- All 65 backend tests passed with Docker and separate migrated databases. The first two runs logged a cancelled connection during WebSocket test teardown. The test now sends a disconnect and verifies subscriber cleanup before leaving the client context. The final run passed without that cancellation. The embedding failure message is expected from the negative test. All 10 frontend tests and the production build passed with existing Vite warnings. The Chrome harness now tolerates a missing document body during navigation. The browser checks passed after this fix.
- The seven-snapshot regression and three unseen imports used static analysis. Live end-to-end testing used the controlled Payflow workflow. There is no claim of automated defect repair on the external projects. External AI was disabled on the live API.

## Fourth iteration · Seven matched snapshots

The baseline is the uncommitted iteration 3 resolver. Before editing, the audit reparsed the four stored snapshots below and acquired the first three projects from a shuffled GitHub search page of 40 public MIT Python CLI results (3–35 stars, size 150–1,300 KB, pushed between 2 January and 1 December 2026). The new projects were selected before changes, then inspected during development. Reserve unseen cases for final validation. The benchmark ran the static parser in isolation, with no project execution, model calls, browser run or database graph replacement.

| Repository | Calls | Before | After | Added under tests/ | Added elsewhere | Independent subset before → after |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| CosmosID CLI | 1434 | 330 | 359 | 0 | 29 | 188 → 188 of 188 |
| Harlequin ClickHouse | 109 | 6 | 28 | 22 | 0 | 5 → 21 of 21 |
| t-export | 549 | 128 | 145 | 0 | 17 | 50 → 50 of 50 |
| kodi-cli | 678 | 158 | 158 | 0 | 0 | 109 → 109 of 109 |
| [aidocs-cli](https://github.com/BinarCode/aidocs-cli/tree/e46c28defba8e451761edd71351fd9034c34f1f9) | 1761 | 201 | 231 | 30 | 0 | 120 → 150 of 150 |
| [modelinfo-cli](https://github.com/pipe1os/modelinfo-cli/tree/7da3123041b1fa310f7f467d3278630e34c57def) | 1622 | 133 | 389 | 221 | 35 | 104 → 236 of 236 |
| [ena-upload-cli](https://github.com/usegalaxy-eu/ena-upload-cli/tree/046eb4b35c5f62762143183cca4c94d2b2c682dc) | 699 | 161 | 161 | 0 | 0 | 124 → 124 of 124 |
| **Total** | **6852** | **1117** | **1471** | **273** | **81** | **700 → 878 of 878** |

Full source fingerprints were checked before both passes. Compared call order, caller index, line, expression hash, confidence and qualified target. All 354 changes were unresolved → probable. Previously resolved targets and confidence labels stayed stable. Python AST inspection verified the destination definition name and start line and the matching call name for each addition. This does not prove receiver identity or runtime behavior. The independent reference subset emphasizes common syntactic cases and covers only 878 of 6,852 calls. No whole-project recall or precision claim follows. Modelinfo alone supplied 256 additions.

The four original projects gained 68 links (622 → 690). The 16 Harlequin src misses and six cursor calls now resolve, including the two calls around a same-object reassignment. t-export gained the 15 previously flagged sites and two saver calls. CosmosID gained four closure calls and 25 framework-specific paths through the command app. Treat these 25 as conditional on Cliff injection and lazy field initialization. The framework-specific inference is a separate contribution from the general nested-field logic. Remaining limitations include arbitrary injection, ambiguous factories, multiple dynamic bases, untyped collections and runtime rebinding.

Run the third iteration audit command below on each pinned snapshot with the default static root. The iteration 3 and 4 comparison used a local pre-edit baseline, not a separate Git release. Focused parser, ingestion and audit tests passed 40 cases and skipped two Docker-dependent cases.

## Third iteration · Internal call audit

Reparsed the four second-pass stored snapshots at the revisions below after checking their complete SHA-256 fingerprints against the database. Import root remained the repository root. This read-only audit makes no changes to the 622 resolved edges or traversal. It neither loads project modules nor calls a provider.

| Snapshot | Built-in | Standard library | External import | Internal miss | Local import candidate | Local name match | Indirect | Unknown | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| CosmosID CLI | 228 | 238 | 30 | 0 | 8 | 90 | 104 | 406 | 1104 |
| Harlequin ClickHouse | 15 | 0 | 30 | 16 | 0 | 15 | 3 | 24 | 103 |
| t-export | 115 | 87 | 49 | 0 | 1 | 39 | 31 | 99 | 421 |
| kodi-cli | 148 | 55 | 128 | 0 | 5 | 2 | 35 | 147 | 520 |
| Total | 506 | 380 | 237 | 16 | 14 | 146 | 173 | 676 | 2148 |

Each unresolved site receives one diagnostic category. An independent AST miss takes precedence. Other labels use the unshadowed callable name, the bound import root or the call shape. External import means an apparent nonstandard dependency. A local import can expose a string or dict, and a method name such as info can coincide with a project definition. Neither clue establishes an internal dependency. Indirect includes chains, callbacks and computed callees. Unknown sites remain unassigned. No categories grant traversal rights.

### What we measured

Python's ast parser independently identifies calls to visible top-level definitions, same-class self methods, simple typed receivers and direct constructor methods. It also checks unique absolute imports under src. Match the complete call span, then compare destination file and definition start line, including decorators. This is a limited static reference set with its own scope and import assumptions. It does not establish runtime behavior.

| Snapshot | Expected sites | Matched targets | Missed | Different target | Additional likely misses from review |
| --- | ---: | ---: | ---: | ---: | ---: |
| CosmosID CLI | 188 | 188 | 0 | 0 | 29 |
| Harlequin ClickHouse | 21 | 5 | 16 | 0 | 6 |
| t-export | 50 | 50 | 0 | 0 | 15 |
| kodi-cli | 109 | 109 | 0 | 0 | 0 |
| Total | 368 | 352 | 16 | 0 | 50 |

The automated subset scored 95.65%. It favors straightforward calls. All 16 misses came from tests/test_adapter.py in Harlequin, with five constructors, four chained connect calls and seven fixture methods. The project package lives under src. The production resolver kept the original root.

Source review of harder unresolved patterns found 50 additional likely internal sites already counted in the unresolved categories above.

- CosmosID has 25 calls through self.app.cosmosid to methods on CosmosidApi and four calls on captured self in nested functions in api/comparative_analyses.py and commands/upload.py.
- Harlequin has six cursor calls in tests/test_adapter.py at lines 97, 98, 113, 114, 125 and 127. The connection returns a local cursor at adapter.py line 81.
- t-export has six inherited _partial_write calls, four inherited HTML helpers, four calls on MessageToSave loop variables and one excluded_media call on a configuration selected with a fallback.
- kodi-cli has no additional single-target misses counted here. Its output builder can return different implementations. A same-name method in another class was insufficient evidence.

The additional examples were selected from failures, so pooling them with the automated sample would bias a recall estimate. If all 50 are internal and every resolved site is correct, even an optimistic 622 / (622 + 16 + 50) gives 90.41% coverage. This conditional ceiling is not a measured project-wide score. Unknowns and unverified destinations preclude exact precision or recall.

### Reproduction

From the project root with backend dependencies active, use a managed snapshot and its stored source_sha256. Omit --sites for summary only. The optional site list includes relative paths, one-based lines and zero-based byte columns without raw expressions.

~~~sh
python -m backend.utils.audit_calls "$SNAPSHOT" --sha256 "$SOURCE_SHA256" --sites
python -m unittest backend.tests.test_call_audit backend.tests.test_phase2_ingestion
~~~

The disposable database run passed 35 tests and skipped two Docker-dependent cases. Regression tests cover shadowing, alias origins, ambiguous names, nested calls sharing a start position, src layout, incorrect targets and unchanged graph references.

## Second iteration · Fields, typed parameters and factory returns

All four reimports matched the original revisions and full source hashes below. The same 2,770 call sites were matched by sequence, source path, caller, line and expression. All 375 confirmed calls stayed confirmed. No previously resolved call changed target or confidence. The 29 additions were all probable.

| Repository | Before 7.5 resolved | First pass | Second pass | Added this pass | Still unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| CosmosID CLI | 310 | 326 | 330 | 4 | 1104 |
| Harlequin ClickHouse | 6 | 6 | 6 | 0 | 103 |
| t-export | 106 | 108 | 128 | 20 | 421 |
| kodi-cli | 141 | 153 | 158 | 5 | 520 |
| Total | 563 | 593 | 622 | 29 | 2148 |

Resolution coverage rose from 21.41% to 22.45%. This is a 4.89% relative increase in resolved calls this pass and 10.48% across both passes. A separate Python AST check matched every new call line to its receiver, initializer assignment or parameter type, class name and method definition. The 24 field calls include fields initialized from annotated parameters. Five calls directly used annotated parameters. No new site in this sample was attributable to factory returns. Dynamic dispatch and runtime correctness remain untested.

Examples include self.runs.get_single_run in CosmosID, self._progress.changed in t-export and kodi.help in kodi-cli. Harlequin kept the original repository-root configuration. Its tests import a package under src and several methods use external connection factories. No extra paths were assumed for this comparison.

The CosmosID browser rerun found 27 potential callers for log_traceback (previously 20), 12 for key_len and six for progress. Selection, search and independent traversal checks passed. The three GTX navigation samples measured 143.01, 141.75 and 132.82 FPS. The focused ingestion suite ran 34 tests, 32 passed and two Docker-dependent tests were skipped. Controlled examples cover direct, assigned and method factories as well as conflicting returns, partial paths, mutation and shadowing. No imported source was executed.

## First iteration · Local assignments

Compared merged main 08c6b9d with the local resolver using the live API and an isolated database. Reimported all four projects without embeddings. Both the full Git SHA and the stored source SHA-256 matched within each pair. No imported project was executed.

CosmosID was the original problem case. The other three came from the next entries in the previously shuffled GitHub search for small public MIT Python CLI projects (2–20 stars at selection, size 100–1,000 KB). The importer rejected MammothGrowth/dbt-cli-mcp for links or submodules, so the next draw replaced it. This small convenience sample does not estimate accuracy across GitHub.

| Project and revision | Calls | Confirmed | Probable before → after | Unresolved before → after | Added |
| --- | ---: | ---: | ---: | ---: | ---: |
| [CosmosID/cosmosid-cli](https://github.com/CosmosID/cosmosid-cli/tree/a0caba9c85db8b271775dff1b74872382e0e1a6f) | 1434 | 241 | 69 → 85 | 1124 → 1108 | 16 |
| [ThomAub/harlequin-clickhouse](https://github.com/ThomAub/harlequin-clickhouse/tree/ae3de844c613c2463a9e1298f2e1e020551a1ad4) | 109 | 2 | 4 → 4 | 103 → 103 | 0 |
| [RuslanUC/t-export](https://github.com/RuslanUC/t-export/tree/935c02cb7037180ef4cee12f1fd368949e2628ee) | 549 | 56 | 50 → 52 | 443 → 441 | 2 |
| [JavaWiz1/kodi-cli](https://github.com/JavaWiz1/kodi-cli/tree/71ca9e10add28cefae919a3f3fc2adf47f7fa445) | 678 | 76 | 65 → 77 | 537 → 525 | 12 |
| Total | 2770 | 375 | 188 → 218 | 2207 → 2177 | 30 |

Resolved calls rose from 563 to 593 (20.32% to 21.41%, a 5.33% relative increase in count). This includes external calls in the denominator. Harlequin uses patterns such as connection factories and chained returns outside this rule. No prior resolved edge changed target or confidence.

## Verification

Compare persisted call edges in insertion order within each snapshot pair. Check source path, caller qualified name, line and expression before comparing confidence and destination qualified name. All changes were unresolved to probable. A separate Python ast.parse pass checked all 30 source lines for the receiver and method, a single preceding assignment to the matching constructor name in the enclosing scope and the named method definition in the destination class file. This checks structural evidence only. Runtime dispatch, monkey patches, factory returns and full-project precision and recall remain unverified.

On CosmosID the live reverse traversal for cosmosid.utils.progress grew from four to six functions. The two new paths reach CosmosidApi.artifacts_list at depth 2 through Artifacts.save_artifacts and CosmosidApi.report at depth 4 through Reports.save_report. See [client.py](https://github.com/CosmosID/cosmosid-cli/blob/a0caba9c85db8b271775dff1b74872382e0e1a6f/cosmosid/client.py#L192-L240). The browser also verified log_traceback (18 → 20) and key_len (12 → 12).

Run python -m unittest backend.tests.test_phase2_ingestion with the disposable migrated database configured as in CONTRIBUTING.md. 29 passed and two Docker tests were skipped. For the live production preview use BENCH_RENDERERS=gtx and run node frontend/tests/realworld.browser.mjs CosmosID/cosmosid-cli@a0caba9c after a fresh import. The harness chooses the latest matching revision. All three searches and traversal comparisons passed. Old snapshots retain the original graph until a new import is selected.
