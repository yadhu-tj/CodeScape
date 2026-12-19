# Phase 7.2 integration checks · 17 December 2026

The redesign checkpoint is `92cdf00`, based on merged Phase 7.1 at `2f73679`. The Phase 7.2 follow-up commits are grouped for review on `feat/phase-7-demo`.

## Verification streaming

The regression and verification share a run ID. The UI retains its last accepted sequence, closes the regression socket at completion and resumes only for live verification. The modal shows verification logs. The terminal retains the combined stream. The HTTP response supplies the verdict even if the socket fails. After the response the client allows four seconds for remaining events, then indicates missing telemetry. A new run clears the cursor. Replay never starts a second stream.

| Chrome 159 scenario | Browser events | Verification logs | Completion events | Outcome |
|---|---:|---:|---:|---|
| Before PV1, redesigned live UI | 205 | 0 | 0 | Verified result, missing later events |
| Live Docker after PV1 | 209 | 3 | 1 | Ordered, displayed text matched received logs |
| First verification connection interrupted | 209 | 3 | 1 | Reconnected with no duplicates |
| Verification socket unavailable | 205 | 0 | 0 | HTTP verdict and incomplete-log warning |
| Recorded demo | 205 | 0 | 0 | Finite historical evidence |

The live database recorded 209 events and one verification completion per checked run. Counts are observations for the reviewed fixture. The tests check sequence continuity without hard-coded cursors. The reviewed flows showed 11 tests passing and matched the downloaded patch to the displayed diff. Unit coverage includes cursor reuse, repeat subscriptions, cancellation, wrong run IDs and retry limits. Retrying the same failed patch after losing its earlier completion was not exercised end to end.

## Other checks

- Fresh frontend copy with npm ci, TypeScript and Vite production build, eight frontend tests. npm reported a blocked esbuild install script. The build worked without enabling it. Existing bundle size warnings remain.
- Fresh Python 3.12 environment with pinned requirements and pip check. WSL PostgreSQL 16, pgvector, Redis and the prepared Docker image. Fresh database migrated without schema drift. All 50 backend tests passed. This checks dependency installation on the prepared machine, not bare-machine provisioning.
- Chrome checked retry after a blocked repository request, simulated empty repository list, filtered selection, reset, zoom, Calls and Source tabs, search dismissal, blast radius, narrow diff and export. Checks included horizontal page fit at 390, 798 and 1440 pixels and accessible labels on visible controls in the selected source view. Full assistive technology testing remains outside this sample. The browser suite forces SwiftShader. Earlier hardware results predate the redesign.
- Static ingestion only, no repository execution or external model transfer. Requests v2.32.3 (`0e322af`) correctly refused links in its tests. Importing only its src directory yielded 302 nodes and 1,300 edges and found `requests.api.get`. Click 8.1.8 (`934813e`) with src import root yielded 1,452 nodes and 4,902 edges. A partial match outranked `click.core.Command` before the fix. Exact qualified matches now rank first. These are two lookup probes, not a general accuracy estimate.
- Live Gemini smoke tests passed for reasoning, summary and embeddings. Flash-Lite returned a parseable synthetic test with an assertion and a structured draft preserving the function signature. Two simulated primary 503 responses followed by a real fallback draft succeeded. Two direct 3.8 Flash structured attempts exceeded the existing 30-second deadline. The live checks inspected model output without executing it. A separate Hydrogen patch draft exceeded the same deadline. P4 closed with Flash-Lite as the default reasoning model. Acceptance covers the synthetic checks for the selected model. Developers review and verify each generated patch before applying it.

The focused configuration check passed for the code default, setup template, and environment override. Mocked Gemini calls confirmed that both generated tests and patch drafts use the selected model. The effective local configuration resolves to Flash-Lite.

## Reproduction

Follow [setup](../../README.md) and the [walkthrough](PHASE7.md) with disposable services. Finish the backend suite before browser checks or use separate databases. A concurrent run briefly exposed a temporary test repository as the latest selection. Ensure the latest selected repository is the seeded showcase. Run the following commands in the repository root against the matching server mode.

```powershell
node --test frontend/tests/*.test.mjs
npm.cmd --prefix frontend run build
# Recorded server
node frontend/tests/phase7.browser.mjs --demo
# Live server with Docker
node frontend/tests/phase7.browser.mjs
node frontend/tests/phase7.browser.mjs --disconnect
node frontend/tests/phase7.browser.mjs --offline-verification
```

The last two tests interrupt only the verification WebSocket. Both still execute real Docker tests.
