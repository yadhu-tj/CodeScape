# CodeScape architecture and decisions

CodeScape helps a developer answer three questions about a Python symbol. Where is it used? What might break if it changes? What evidence supports a proposed repair? Keep the graph, source and evidence connected to the same snapshot.

For detailed engine contracts, technology stack and database design use [PROJECT_CONTEXT.md](PROJECT_CONTEXT.md). For the original sequencing use the [implementation plan](archive/implementation-plan.md). This guide connects those plans to the implementation.

## Follow one symbol

1. Start at [repos.py](../backend/routes/repos.py). [Snapshot acquisition](../backend/services/repository_snapshot.py) separates input from analysis. [Ingestion](../backend/services/ingestion_service.py) uses the [Python graph builder](../backend/services/python_graph.py) to collect definitions before resolving references. Definitions across files need to be known before attributing a call.
2. Inspect [SQLAlchemy models](../backend/models) alongside [Alembic revisions](../backend/alembic/versions). A repository snapshot owns nodes and edges. An unresolved call can have a raw expression and no destination. A chaos run identifies the tested target. Run events belong to a run and are ordered by sequence. Patches reference a run and a node. After reseeding a stale graph, reload IDs from the replacement snapshot.
3. [Graph search](../backend/services/graph_rag_service.py) locates candidates. [Impact analysis](../backend/services/blast_radius_service.py) traces callers upstream. In the showcase, search for `verify_signature` and trace two calls back to the Stripe route. The [3D canvas](../frontend/src/components/Canvas/ForceGraphScene.tsx) and [inspector](../frontend/src/Inspector.tsx) present graph and source together.
4. Follow [node actions](../backend/routes/nodes.py) into [sandbox execution](../backend/services/sandbox_service.py) and [triage](../backend/services/triage_service.py). The [event broker](../backend/services/queue_service.py) persists events for [run routes](../backend/routes/runs.py). The [review component](../frontend/src/CheckoutReview.tsx) combines stream updates with API results.
5. Follow [patch routes](../backend/routes/patches.py) and [patch service](../backend/services/patch_service.py) through candidate review, verification and diff export. A live verification exercises the regression and baseline on an overlay. [Demo mode](../backend/services/demo.py) presents stored evidence.

## Decisions to preserve

| Decision | Why it matters | Evidence |
|---|---|---|
| Use payflow-core as a controlled example and test generalization separately. | A known defect, passing baseline and reviewed oracle make results repeatable. Fixture-specific shortcuts can conceal failures on other repositories. | [Harness](../backend/test_harness/README.md), [Phase 2 generalization checks](task_tracker.md#phase-2-generalization-checks) |
| Keep confirmed, probable and unresolved calls distinct. | Dynamic dispatch can be ambiguous. A dangling call is useful evidence but cannot justify an invented dependency or force link. Immediate constructor calls remain estimates. | Commit f8026d9 and [Phase 7.1](validation/PHASE7_1.md) |
| Keep lexical search and provider-independent replay available. | A missing key or slow model should leave exploration and the reviewed demonstration usable. Recorded answers measure consistency. | [Walkthrough](validation/PHASE7.md) |
| Keep model choices configurable. | Phase 1 preferred Flash-Lite locally after latency problems. Groq comparison was deferred. Phase 7.2 adopted Gemini 3.5 Flash-Lite as the reasoning default after successful synthetic generation and drafting. Direct 3.8 Flash and Hydrogen drafts exceeded the 30-second deadline. Existing model overrides remain supported. Developers review and verify each generated patch. | [Progress history](archive/progress.txt), tracker 1.11 |
| Treat generated tests as advisory. | A generated expectation can itself be wrong. A baseline, reproducible failure, reviewed expectation and isolated verification support a stronger conclusion. Keep human review before export. | [Phase 4 workflow](guide.md#run-the-phase-4-workflow) |
| Use PostgreSQL for ordered events and Redis as optional notification. | Reconciliation can recover missed notifications. Resume using the run cursor and reject duplicates. A persisted history cannot restart an interrupted local job. | [Broker](../backend/services/queue_service.py), [stream client](../frontend/src/services/ws.ts) |
| Validate recordings in full and bound retries. | Missing evidence can produce misleading verdicts or endless reconnects. Reseed damaged demo data and preserve live history. | Commits d89ec8b and 4d58872 |
| Keep the graph central to the redesigned workspace. | Collapsible panels, local Inter and JetBrains Mono fonts, and Source, Calls and Regression tabs support inspection without losing selection. Camera tracking must follow settling nodes and yield to manual control. | UI and Phase 7 chat handoffs, [camera tests](../frontend/tests/phase5.test.mjs) |
| Reduce pixel cost on detected software renderers. | Lower sharpness was accepted for responsiveness. Hardware results cover the reviewed regression interval only. | Commit 658e4db and [measurements](validation/PHASE7_1.md) |

## 17 December 2026 — Verification delivery

Resume from the last accepted per-run sequence during live verification. The verification POST supplies the verdict. The socket carries progress and can arrive later, so the UI allows four seconds after the response to drain pending events before warning of incomplete logs. This keeps a failed socket from hiding a valid server result. Replay stays finite. See [Phase 7.2](validation/PHASE7_2.md).

## 18 December 2026 - Verification retries

A patch ID can be reused after failure. Replaying a missed completion for that ID used to stop the new subscription early. A fresh live Phase 4 verification now returns `verification_seq` from its published completion. The UI waits for that specific sequence, clears previous-attempt logs at the boundary and warns on gaps. The POST still decides the verdict. Recorded verification and previously verified responses do not issue new completions. See the [retry exercise](validation/PHASE7_3_VALIDATION.md).

The in-app walkthrough exposed an ID collision after a database reset. Bind graph restoration to repository identity and source metadata when the list is available. If the API is unavailable, continue to show the explicitly labelled offline snapshot. The browser test simulates both states.

## Large graph rendering

19 December 2026. The [matched profiles](validation/PHASE7_4.md) showed costly D3 repulsion and hundreds of draws in the original Trio view. Keep the entire resolved topology in D3 and keep unresolved calls separately pickable. Batch node and link rendering while retaining per-node transforms for camera, drag and hit testing. Preserve each confidence class.

The first implementation restored all forces on release. DragControls resets the cooldown even on pointer release. Three Trio releases each produced 20 intervals over 50 ms, matching the 20 live ticks. The final policy keeps 40 warmup ticks on the full resolved graph. Below 300 nodes keep the default live limit, from 300 through 999 allow 45 live ticks, and from 1,000 use zero live ticks. The graph library still publishes transforms at engine stop. Dragging updates the moved node and its edges without shifting the surrounding layout. This gives up further global settling on large graphs and can leave overlaps. Positions remain local to the view. Recheck the layout boundary tests and the separate drag and release traces after graph library changes.

## 19 December 2026 - Assigned instance methods

CosmosID exposed missed calls on named local instances. Reuse import lookup and method resolution order only for a single direct constructor assignment in the same scope whose enclosing block contains the later call. Keep the constructor edge separate. Reject rebinding, hidden receivers and explicit writes to the member. Tag inferred methods probable because Python dispatch is dynamic. Avoid matching by method name alone. See [paired evidence](validation/PHASE7_5.md) and the Phase 2 parser tests.

## 19 December 2026 - Receiver evidence beyond assignments

The second pass supersedes the earlier blanket rejection of factory calls. Infer a probable target from simple local class annotations, a single unconditional initializer field assignment or a synchronous factory with consistent class evidence and a final return. Follow one local constructor inside a factory. Keep arbitrary decorators, async and generator results, unions, dynamic registry lookups and conflicting returns unresolved. A write to a sibling property preserves the field type, while overwriting the invoked method blocks the inference. See [the paired comparison](validation/PHASE7_5.md) and the Phase 2 regression tests.

## 19 December 2026 - Internal call audit

Keep origin estimates separate from graph confidence. Run the read-only audit on fingerprint-verified snapshots. Compare independent AST call spans and definition locations, and report manual failure review separately. A local name match alone cannot justify traversal. See [the audit](validation/PHASE7_5.md).

## 19 December 2026 - Bounded structural inference

Default static lookup may fall back to a unique src package when no competing repository root or standard-library name exists. Preserve qualified names, explicit roots and execution settings. Inferred links remain probable. Follow bounded receiver and factory chains, simple typed loop variables within the loop body, unshadowed enclosing method receivers and the known single-parent prefix before unknown ancestors. For nullable returns, infer the successful path only with concrete class evidence. A single reassignment is supported when its method returns the receiver consistently.

The Cliff-specific rule requires one recognizable App, command subclasses, a None initializer and one constructor in the preparation hook. This is conditional framework evidence. Keep its gains distinct in [the iteration 4 report](validation/PHASE7_5.md). Validate negative cases before adding any other adapter.

## 19 December 2026 - Final receiver checks

Contradictory bindings take precedence over return annotations. Do not infer instance fields for a class receiver, and track nested member writes across methods. The [final audit](validation/PHASE7_5.md) includes three adversarial regression cases. Leave inherited test fixtures and runtime injection outside the closed Phase 7.5 scope.

## 21 December 2026 — Snapshot lifecycle

Ordinary imports serialize by digest in PostgreSQL and verify the managed copy
before reuse. Increment `ANALYSIS_VERSION` when graph semantics change. Keep
embeddings independent so enrichment can reuse the same graph. Legacy imports
have unknown analysis settings, so retain them until explicit deletion.
Refresh always creates a new ID to preserve historical evidence.

Deletion locks the repository and checks run and patch rows against the preview.
The database cascade and cleanup record commit together before removing files.
A crash can leave pending files that the next live startup retries. This order
keeps a database rollback from leaving a graph with missing files.

## Evidence boundaries

The initial handover used recent exchanges in the Phase 0–7, discussion and UI conversations, repository history and local files. It is a synthesis, not a transcript. Earlier suggestions may have been superseded. When changing a decision, record the date, previous constraint, new evidence, chosen alternative and affected tests here.
