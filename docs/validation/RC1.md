# Release validation · 1.0.0-rc.1

19 December 2026 · Local release/v1.0-prep candidate based on e4e65ea. The reviewed Payflow path passed. Repeat on merged main before tagging.

## Fresh installation

Copied the candidate backend and frontend from the working tree without ignored files. Installed requirements in a new WSL Python 3.12 environment. pip check passed. Created a PostgreSQL 16 cluster and migrated separate demo, live and two integration databases. The first backend run had 13 setup errors because the integration databases were empty. After applying Alembic head to each, all 65 passed with Docker enabled and zero skips.

Windows Node 24, npm ci, ten frontend tests and the production build passed. npm blocked the esbuild postinstall script. Vite warned about library directives and large bundles. The sandbox used the existing prepared Docker image.

## Browser results

- Recorded demo passed manually and in Chrome with 205 replay events. Selecting services/auth.py opened the file and selecting verify_signature showed lines 20–33. The recorded traceback pointed to line 32. Recorded verification displayed 11 passes.
- Live mode started empty. Imported yadhu-tj/payflow-core at a9991cadb7d70e87123570a351c37a4db5ffcef1 through the UI. The graph had 74 symbols, 150 edges and 11 routes. The Stripe webhook was two hops from verify_signature.
- Three malformed signature cases failed as expected at line 32. After review, execution in a fresh container passed 11 tests. The browser emitted a download event. The export endpoint returned a diff that passed git apply --check. Both imported trees matched a separate Git archive of the same commit byte for byte after verification.
- The Chrome --github check timed out once waiting for invalid URL feedback. An unchanged retry passed with 209 events, three verification logs and one completion. Investigate readiness timing if it recurs. Chrome used SwiftShader, with a live median frame time of 48.5 ms. This was not a GPU benchmark.

## Repeat

Follow the [guide](../guide.md) and [browser procedure](PHASE7.md). Migrate every disposable database before running the suite. Run node frontend/tests/phase7.browser.mjs --demo, then restart the API against a separate empty migrated database without demo mode and run with --github instead.

Scope excludes hosted AI, native Windows Docker, a fresh sandbox image build and arbitrary repository correctness. No patch was applied. Temporary services were stopped.
