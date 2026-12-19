# CodeScape — Spatial Codebase Intelligence & Resilience Platform

CodeScape is a local-first project for exploring Python repositories, understanding dependencies, and investigating potential defects. Its 3D workspace brings static code analysis, search, impact tracing, isolated testing, and human-reviewed patch proposals together.

As codebases grow, routes, services, and callbacks make it difficult to understand who depends on a function. CodeScape aims to help developers explore those relationships, trace potential impact, and examine test evidence before reviewing a fix. Static analysis supplies the structural graph, while AI assists with explanations and draft patches.

## Development status

For a new session, start with [AGENTS.md](AGENTS.md) and the [current handover](docs/SESSION_HANDOVER.md). See the [decision log](docs/DECISION_LOG.md) for architectural tradeoffs and the [recovery check](docs/RECOVERY.md) when changing accounts.

| Capability | Status |
|---|---|
| Showcase repository, reviewed contract, and sandbox image | Implemented and verified |
| Async PostgreSQL schema, FastAPI health endpoint, and persistent event broker | Implemented |
| Gemini provider and 768-dimensional embeddings | Gemini 3.5 Flash-Lite is the default for reasoning and summaries. Synthetic generation and drafting passed. Generated tests are advisory. Developers review and verify each generated patch. |
| Python repository ingestion, graph API, and local symbol search | Implemented |
| Hybrid graph search and blast-radius analysis | Implemented |
| Sandbox triage and patch verification | Reviewed showcase workflow and advisory generated tests |
| 3D explorer and source inspection | Implemented with a cached graph, confidence styling, and symbol camera navigation |
| HUD telemetry, offline replay and evaluation | [Verified on Ubuntu WSL](PHASE7.md) |

The [task tracker](task_tracker.md) records acceptance evidence and outstanding work.

## Capabilities

The five engines describe the intended v1 design. The development status table tracks implementation.


### 1. Engine 1: Two-Pass Ingestion & Static Modeling
- Filters out virtual environments, caches, and secret files before parsing `.py` files with `tree-sitter-python`.
- **Pass 1 (Definitions):** Extracts files, classes, functions and HTTP route decorators (`@app.post`, `@router.get`). It computes a deterministic CodeScape McCabe-style score: start at `M = 1`; add one for each `if`, `elif`, `for`, `async for`, `while`, `except` handler, each additional Boolean operand (`and`/`or`), each conditional expression and each comprehension filter. Count `elif` once; explicitly test the parser rules. `match`/`case` remains excluded until separately specified and tested.
- **Pass 2 (References):** Re-walks syntax trees against Pass 1's symbol table to bulk-insert `confirmed`, `probable`, and `unresolved` call edges.
- Scales 3D node sphere radius with the cube root of complexity ($R \propto \sqrt[3]{M}$) using shared geometry (`SphereGeometry(1, 16, 16)`) to save geometry allocation and buffer memory. Separate meshes still generally incur separate draw calls; instancing/batching is a measured optimization if needed. Actual frame rate depends on graph size and hardware and must be benchmarked; 60 FPS is a target, not a guarantee.

### 2. Engine 2: Hybrid Graph-RAG & 3D Camera Flight
- **Stage 1 (Semantic Anchor):** In live mode, embeds a natural-language query using the configured embedding provider and searches repository vectors with `pgvector` HNSW cosine similarity. The configured vector dimension and provider output dimension must be verified during setup and validated at runtime.
- **Stage 2 (1-Hop Expansion):** Deterministically joins direct incoming callers and outgoing callees from the `edges` table.
- **Stage 3 (Synthesis):** Generates a grounded architectural explanation using the configured summary model when available; otherwise returns the deterministic graph context without an AI summary.
- **Stage 4 (Camera Flight):** Glides the 3D camera to a standoff position $P_{\text{camera}} = N + \vec{u} \times D$ with a degenerate-case guard ($\|C - N\| < 10^{-4} \implies \vec{u} = (0, 0, 1)$) so repeated searches never inject `NaN` coordinates into Three.js.

### 3. Engine 3: Deterministic Blast-Radius Traversal
- Executes a cycle-safe PostgreSQL `WITH RECURSIVE` CTE walking backward from callee to caller using a `visited_path INTEGER[]` guard to prevent infinite loops on circular imports or mutual recursion.
- Highlights impacted callers by hop depth, identifies explicitly detected route/framework entrypoints, and reports unresolved call sites touching the subgraph. Nodes with no known callers are labelled inferred roots, not automatically confirmed public entrypoints.

### 4. Engine 4: Isolated Containerized Chaos Sandbox
- Runs generated `pytest` suites inside an ephemeral Docker container (`codescape-sandbox:latest`) using a dual-volume mount:
  - Host repository mounted **Read-Only** at `/workspace/repo:ro` (`PYTHONDONTWRITEBYTECODE=1`).
  - Disposable run workspace mounted **Read-Write** at `/workspace/test_run:rw`.
- Uses defence-in-depth controls: `--network none`, resource limits, non-root user `1000:1000`, dropped capabilities, `no-new-privileges`, read-only repository mount and host watchdog. The implementation should additionally apply a read-only root filesystem, bounded writable tmpfs, file/disk limits and seccomp/AppArmor where supported. When using `user=1000:1000`, mount `/tmp` with `uid=1000,gid=1000,mode=1777` (for example `rw,noexec,nosuid,size=64m,uid=1000,gid=1000,mode=1777`) so Python temporary files and pytest cache are writable. Docker is not an absolute security boundary.
- Provides narrow fakes for required external interfaces and captures collection plus setup/call/teardown reports in structured JSON. The reporting module `codescape_pytest_reporter.py` is placed in `/workspace/test_run` and loaded globally with `-p codescape_pytest_reporter`; set `PYTHONPATH=/workspace/repo:/workspace/test_run` and run `python -m pytest -p codescape_pytest_reporter -o cache_dir=/tmp/.pytest_cache /workspace/test_run/test_chaos.py /workspace/repo/tests/`. This makes both test locations contribute to the same `/workspace/test_run/report.json` and keeps pytest cache writes off the read-only repository mount. It does not rely on blanket generic module mocks; network isolation remains the primary egress control.

### 5. Engine 5: 3-Tier Triage & Closed-Loop Patch Verification
- **Tier 1:** Pre-execution `ast.parse()` check discards syntactically broken tests as `INVALID_GENERATION` without starting Docker.
- **Tier 2:** Flags collection, import and fixture setup errors as `SETUP_FAILURE`.
- **Tier 3:** Uses normalized traceback frames to identify candidate source locations. A repository frame is not proof of a defect. `CONFIRMED_DEFECT` additionally requires a valid test, compatible invocation, in-contract input based on documented behaviour, reproducibility and exclusion of setup/mock/environment causes. Uncertain cases remain `LOW_CONFIDENCE_DEFECT` or `BEHAVIORAL_ANOMALY`.
- **Closed-Loop Verification:** Drafts a complete replacement function block, validates its target name/signature/decorators/sync-or-async form and the complete patched module, then computes a deterministic unified diff. A fresh container tests the candidate against the chaos test and selected regression suite without modifying host files. Passing those tests is not a universal correctness guarantee; human review remains required.

---

## Architecture

| Layer | Technology and role |
|---|---|
| Backend | Python, FastAPI, async SQLAlchemy, and Alembic |
| Storage | PostgreSQL 16 with pgvector, graph tables, and durable run events |
| AI provider | Configurable Google GenAI models for embeddings, summaries, and patch drafts |
| Event delivery | Redis pub/sub or single-process in-memory wakeups, backed by PostgreSQL replay |
| Static analysis | Tree-sitter Python for repository ingestion |
| Sandbox | Docker and pytest for the showcase, with the general testing engine planned |
| Frontend | React, TypeScript, Three.js, Monaco, Zustand for HUD state, and Dexie for IndexedDB graph snapshots |

The database baseline defines `repos`, `nodes`, `edges`, `chaos_runs`, `patches`, and `run_events`. Node embeddings use `vector(768)` with an HNSW cosine index. Run events have per-run sequence numbers for ordered replay.

## Showcase and evaluation

The `payflow-core` showcase contains 18 Python files and 54 functions and methods, including four passing baseline tests. A dynamic dispatcher and bounded call cycle provide material for evaluating the planned graph engines. Its signature verifier deliberately mishandles malformed signatures, and a reviewed contract fixture provides the expected behavior. Keep the seeded defect in place for evaluation.

The initial target is single-user analysis of Python repositories. Hosted embedding and AI calls send redacted excerpts to the configured provider. Embedding all included symbols can cumulatively disclose substantial source content.

## Verify the foundation

These checks inspect source and orchestration without executing target code:

```bash
python backend/utils/validate_harness.py
python -m unittest discover -s backend/tests -v
```

With a running Linux-container Docker engine, build the reviewed image and execute
the target tests only inside hardened containers:

```bash
python backend/utils/build_sandbox.py
```

The helper requires four clean baseline passes, an integration smoke check, and
two fresh contract runs with three expected seeded failures and four passing
controls each. An expected contract failure is distinct from a failed baseline.
Machine-specific evidence is stored under ignored `data/evidence/`.

On the verified Windows/Ubuntu WSL setup, use the exact invocation in the
[Phase 0 verification report](backend/test_harness/PHASE0_VERIFICATION.md).

## Run the Phase 4 workflow

Use the prepared Linux Docker image and a migrated PostgreSQL database. Run
the API on the host that can access that local Docker engine. On the documented
WSL setup, run the API in Ubuntu. Ingest the bundled showcase, open
`verify_signature` in the inspector, run the reviewed test, then prepare and
review the candidate before requesting verification or downloading the diff.
The showcase path works without a Gemini key.

The API also accepts `{"mode":"generated","import_root":"src"}` on
`POST /api/v1/nodes/{id}/chaos-runs` for projects with an explicit `src/`
import root, a pytest baseline under `tests/`, and dependencies in the
prepared image. For root layouts use `"import_root":"."`. Generated tests
require configured Gemini access and send redacted, function-scoped context to
the provider. Their findings are advisory. The prepared image must provide
Python 3.11 and the reviewed dependency manifest. To prepare an image
for a reviewed manifest of exact package pins, run the following from the
Docker host and point `SANDBOX_IMAGE_TAG` and `SANDBOX_DEPENDENCY_MANIFEST`
at the resulting image tag and the same manifest.

```bash
python backend/utils/build_sandbox.py --prepare-only --manifest path/to/reviewed.txt --tag codescape-sandbox:reviewed
```

Queued runs are local background jobs. Poll `GET /api/v1/runs/{id}` or read run
events at `/api/v1/runs/{id}/stream?after_seq=0`. Events are stored in PostgreSQL
for replay. During live patch verification the review dialog resumes the run
stream after the last received sequence. If logs are incomplete the dialog warns
you and still displays the HTTP verification result. Recorded verification uses
historical evidence only. See [Phase 7.2 checks](PHASE7_2.md).

If the API stops during execution, start a new run. Verification
runs both the regression and baseline against a read-only overlay in a fresh
container. Docker isolation and structured reports provide bounded execution
evidence. Repository code and tests share the pytest process.

With the prepared image and a **disposable** migrated PostgreSQL database,
set `CODESCAPE_PHASE2_TEST_DATABASE_URL` and `CODESCAPE_PHASE4_DOCKER_TESTS=1`
before running `python -m unittest discover -s backend/tests -v` to include
the live Docker API tests.

## Start the backend API

Create a local PostgreSQL 16 database and configure `backend/.env` from
[`backend/.env.example`](backend/.env.example). Install the server-side pgvector
extension package. If the application role cannot install extensions, have the
database administrator run `CREATE EXTENSION IF NOT EXISTS vector;` in the
CodeScape database before migrating.

From the repository root, with the project's Python virtual environment active:

```bash
python -m pip install -r backend/requirements.txt
python -m alembic -c backend/alembic.ini upgrade head
python -m alembic -c backend/alembic.ini check
python -m uvicorn backend.main:app --port 8000
```

## Offline demo

With local PostgreSQL and pgvector migrated, run these commands from the root
in place of the live API command above.

```bash
python -m backend.utils.seed_demo
CORS_ORIGINS=http://127.0.0.1:5173 python backend/main.py --demo
```

In `frontend/`, run `npm ci` once, then `npm run build` and
`node node_modules/vite/bin/vite.js preview --host 127.0.0.1 --port 5173 --strictPort`.
Open http://127.0.0.1:5173, search for `verify_signature` and select **Replay recorded regression**.
Run the seeder again after re-ingestion. Docker, Redis and a hosted AI key are
unnecessary for replay. Verification displays a previous sandbox result.

See [the Phase 7 walkthrough and measurements](PHASE7.md) for the complete
demonstration and test setup. Ubuntu WSL was verified for live Docker runs.
Native Windows Docker Desktop bind mounts remain unverified.

An unset or unavailable Redis uses local wakeups for single-process development.
PostgreSQL holds the replay history. Run `python -m backend.utils.smoke_test_genai`
after configuring `GEMINI_API_KEY` and the model IDs in the ignored `.env`.

Gemini requests use one short, randomized retry for HTTP 503. If you choose a
different reasoning model, you can set
`GEMINI_REASONING_FALLBACK_MODEL=gemini-3.5-flash-lite` to allow one fallback for
patch drafting. All draft attempts share a 30-second deadline. The application
logs the model that produced a valid draft at INFO level. Embedding retries use
the configured embedding model.

## Ingest and inspect a repository

In live mode choose **Import GitHub**, paste a public repository URL such as
https://github.com/yadhu-tj/payflow-core and choose **Import repository**.
The selector shows the short commit and snapshot ID. This reads the default
branch with hosted embeddings disabled. **Load payflow-core** opens the
bundled example instead. Recorded demo mode has no GitHub import.

For live terminal logs, include the exact frontend origin in the backend's
`CORS_ORIGINS` before starting it. The browser test uses `http://127.0.0.1:5173`.
The default `http://localhost:5173` is a different origin. See the
[GitHub walkthrough](PHASE7_3.md) for the controlled regression. The [real-world validation report](PHASE7_3_VALIDATION.md) covers larger graphs, the hardware measurements and retry behavior.

Send an empty JSON object to ingest the bundled showcase. Use the returned
repository ID to retrieve its graph or search stored symbols.

```bash
curl -X POST http://127.0.0.1:8000/api/v1/repos -H "Content-Type: application/json" -d '{}'
curl http://127.0.0.1:8000/api/v1/repos
curl http://127.0.0.1:8000/api/v1/repos/1/graph
curl -X POST http://127.0.0.1:8000/api/v1/repos/1/search -H "Content-Type: application/json" -d '{"query":"verify_signature"}'
```

Set `source` to a directory inside `REPOS_IMPORT_ROOT` or a credential-free HTTPS
Git URL on a host listed in `REPOS_GIT_HOSTS`. The defaults are the CodeScape
checkout and `github.com`. Snapshots are stored under `REPOS_STORAGE_PATH`.
Ingestion skips common generated directories and secret file patterns, rejects
included links and submodules, and limits snapshots to 2,000 files and 32 MiB.
Syntax errors in included Python files produce a diagnostic for the affected file.

For a `src/` layout, send `{"source":"my-project","import_root":"src"}`. The
static import root defaults to `.` and is relative to the repository. It
controls how Python files are named for import resolution, so
`src/pkg/auth.py` is importable as `pkg.auth`. The graph still includes other
Python files and keeps repository-relative file paths. With the default root,
a nonconflicting package under src can also satisfy static imports. These
inferred links are probable. Live sandbox execution still requires an explicit
compatible import root.

The graph includes symbol spans and confidence-tagged calls, imports, and
inheritance. Unresolved calls retain their source expression and line.
Search defaults to `lexical_fallback` in a normal session and searches stored
names, signatures, docstrings, route paths, and source text. Each result
includes its actual `search_mode`, the anchor, and the anchor's immediate
callers, callees and unresolved outgoing calls.

To enable hosted enrichment for an import, send `"embed": true`. This sends
redacted function and class excerpts to the configured Gemini service. The
structural graph remains available when enrichment is disabled, unavailable, or
fails. Demo mode keeps enrichment disabled.

To use semantic search, ingest with `"embed": true` and send
`{"query":"Where is the checkout total calculated?","mode":"live_semantic"}`.
The browser offers the same option in its search mode selector. Live search
uses the configured Gemini provider for the redacted query and a bounded
source summary. It uses vectors recorded for the configured embedding model.
Run Alembic revision 0003 and re-ingest older embedded snapshots to record their
model. Query embedding errors or weak matches use local search. A summary
failure preserves the semantic anchor and call context.

Select **Reviewed replay** and search for **Where is the checkout total
calculated?** to try the offline replay on the bundled showcase. Replay
falls back to local text search for queries outside the reviewed set. Demo mode
defaults to replay and uses no hosted provider.

To run the PostgreSQL API tests, set `CODESCAPE_PHASE2_TEST_DATABASE_URL` to a
disposable database migrated to `head` and run
`python -m unittest backend.tests.test_phase2_ingestion -v`.

## Explore the IG1 walkthrough

Start the backend with a migrated PostgreSQL database. From `frontend/`, run
`npm ci` and `npm run dev` with Node.js 20.19+ on the 20.x line, or 22.12 and later. Open the local URL
printed by Vite and choose **Load payflow-core**. The file rail and 3D graph
both open the same read-only source inspector.

The browser restores the last loaded graph from IndexedDB while the API checks
for updates. Use **Unresolved calls** in the graph legend to toggle dashed call
sites. Hover over a stub to see its expression and line, and select it to open
the corresponding source line. The **Calls** inspector view provides keyboard
access to the same unresolved source locations.

Run `npm run test:phase5` from `frontend/` with Node.js 22.18 or later for
the camera, geometry, confidence rendering, and log batching regressions.
Run `npm run build` to type-check and build the production application.

Choose `verify_signature` and select **Trace blast radius** to see the two-hop
path to `/api/v1/stripe`. Application impact and test callers appear in separate
groups. The API accepts `max_depth` from 1 through 12, with a default of 6.
Set `include_unresolved=true` to include the counted call sites in the response.

For the sandbox walkthrough, select `services.checkout.checkout_total` and
choose **Run reviewed test**. The authored contract expects a validation error
when an item omits its price. Review the proposed diff and choose **Verify this
patch** to run the contract and four baseline tests in a fresh container. The
backend needs access to the local Docker engine and prepared
`codescape-sandbox:latest` image. On Windows, run the sandbox-enabled backend
in the WSL environment that has Docker and access to the image.

## Documentation

| Document | Purpose |
|---|---|
| [Project context](PROJECT_CONTEXT.md) | Authoritative technical contracts |
| [Implementation plan](implementation_plan%20%281%29.md) | Phases, dependencies and integration gate |
| [Task tracker](task_tracker.md) | Task status and acceptance evidence |
| [Detailed design README](README%20%283%29.md) | Full planned architecture and setup |
| [Concept and architecture](CodeScape%20Spatial%20Codebase%20Intelligence%20%26%20Resilience%20Platform%20Final%281%29.md) | Project rationale and evaluation |
| [Harness guide](backend/test_harness/README.md) | Fixture layout and execution boundaries |

## Development workflow

Use short-lived feature/fix branches and pull requests into `main`. Keep related
changes in descriptive commits and preserve those commits when merging the PR.
CI checks host tools on Windows and Linux and runs the Docker baseline/contract.
See [CONTRIBUTING.md](CONTRIBUTING.md) for commit messages, useful code comments,
review requirements and revert-based rollback. Annotated milestone tags are made
after reviewed changes are merged and verified on `main`.
