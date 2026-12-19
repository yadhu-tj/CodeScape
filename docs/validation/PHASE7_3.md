# Phase 7.3 GitHub walkthrough · 17 December 2026

Use the [live backend](../guide.md#start-the-backend-api) with disposable
PostgreSQL, separate snapshot and run directories, the prepared Docker image,
Git and network access to GitHub. Set `CORS_ORIGINS=http://127.0.0.1:5173`
before launching the API. Leave demo mode off. No seed or provider key is needed.
Build and preview the frontend as in [Phase 7](PHASE7.md).

1. Open http://127.0.0.1:5173 and choose **Import GitHub**. Enter
   https://github.com/yadhu-tj/payflow-core and select **Import repository**.
   Check the selected revision against GitHub. Each import creates a new ID.
2. Search for `verify_signature`, select `services.auth.verify_signature`,
   then choose **Simulate blast radius** and **Calls**. The webhook listener
   is one call upstream and the Stripe route is two.
3. In **Regression**, run the reviewed regression. Inspect its evidence,
   prepare the reviewed patch and read the diff. Choose **Verify patch in
   sandbox** and export the patch for human review. Nothing is applied.

## Observations

The in-app browser started with an empty database. The form rejected a
non-GitHub host. GitHub supplied [a9991cad](https://github.com/yadhu-tj/payflow-core/commit/a9991cadb7d70e87123570a351c37a4db5ffcef1).
The graph contained 74 symbols. Four baseline tests passed. Three of seven
reviewed cases failed in each of two fresh reproductions. The isolated
candidate passed all 11 tests. The downloaded patch matched the API export
by SHA-256. The managed source retained its reviewed fingerprint.

The first run had a WebSocket 403 from a mismatched origin. The HTTP verdict
and incomplete-log warning worked. Repeating the import after setting the
matching origin showed live regression and verification logs. The WSL kernel
reported that swap limiting was unavailable. The container memory limit remained.

This public repository is a controlled fixture with an intentional defect.
The reviewed tests and patch depend on the exact snapshot. A changed upstream
revision may no longer qualify. This exercise does not measure AI patch quality.

Run `node frontend/tests/phase7.browser.mjs --github` against the live preview
to repeat the import and browser assertions. The test contacts GitHub and
runs Docker. It checks the reviewed fingerprint before starting the regression.

The production build and eight frontend tests passed. Chrome 159 with
SwiftShader passed the GitHub walkthrough with 74 nodes, 150 edges, 209
ordered events, three displayed verification logs and one completion.
The exported diff matched the displayed text. One regression took 18.2
seconds across three containers, exceeding the previous 15-second browser
wait. The live assertion now allows 45 seconds. Sandbox deadlines are unchanged.
