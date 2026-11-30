import { useState } from "react";

import { api } from "./api";
import type { CheckoutPatch, CheckoutRun, SandboxEvidence } from "./api";

function Evidence({ title, evidence }: { title: string; evidence: SandboxEvidence }) {
  const calls = evidence.pytest?.phases.filter(({ phase }) => phase === "call") ?? [];
  const passed = calls.filter(({ outcome }) => outcome === "passed").length;
  const log = [evidence.output, evidence.stderr].filter(Boolean).join("\n");
  return <details className="evidence">
    <summary>
      {title}{calls.length > 0 ? ` · ${passed}/${calls.length} passed` : ""}
    </summary>
    {evidence.infrastructure_error && <p role="alert">{evidence.infrastructure_error}</p>}
    {log && <pre>{log}</pre>}
  </details>;
}

export function CheckoutReview({ nodeId }: { nodeId: number }) {
  const [run, setRun] = useState<CheckoutRun | null>(null);
  const [operation, setOperation] = useState<"running" | "verifying" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const patch = run?.patch;
  const detail = run?.report.infrastructure_error ?? run?.report.validation_error ?? run?.report.timeout;

  async function runCheckout() {
    setError(null);
    setRun(null);
    setOperation("running");
    try {
      setRun(await api<CheckoutRun>(`/nodes/${nodeId}/chaos-runs`, { method: "POST" }));
    } catch (error) {
      setError(error instanceof Error ? error.message : "Checkout test failed to start.");
    } finally {
      setOperation(null);
    }
  }

  async function verifyPatch(candidate: CheckoutPatch) {
    setError(null);
    setOperation("verifying");
    try {
      const verified = await api<CheckoutPatch>(`/patches/${candidate.id}/verify`, { method: "POST" });
      setRun((current) => current ? { ...current, patch: verified } : current);
    } catch (error) {
      setError(error instanceof Error ? error.message : "Verification failed to start.");
    } finally {
      setOperation(null);
    }
  }

  return <section className="inspector-section checkout-review">
    <h3>Checkout regression</h3>
    <p className="muted">The reviewed test checks that an item with a missing price gets a validation error.</p>
    <button className="primary-button" disabled={operation !== null} onClick={runCheckout}>
      {operation === "running" ? "Running checkout test…" : "Run reviewed test"}
    </button>
    {error && <p className="run-status" role="alert">{error}</p>}
    {run && <div className="run-result" aria-live="polite">
      <p className="run-status">Run #{run.id} · {run.classification?.replaceAll("_", " ") ?? "Run failed"}</p>
      {detail && <p role="alert">{detail}</p>}
      <details className="evidence"><summary>Authored test</summary><pre>{run.test_code}</pre></details>
      {run.report.baseline && <Evidence title="Baseline" evidence={run.report.baseline} />}
      {run.report.reproductions.map((result, index) =>
        <Evidence key={index} title={`Reproduction ${index + 1}`} evidence={result} />
      )}
      {patch && <div className="patch-review">
        <h3>Review authored patch</h3>
        <p>{patch.rationale}</p>
        <pre className="patch-diff" aria-label="Proposed patch">
          {patch.unified_diff.split("\n").map((line, index) =>
            <span className={line.startsWith("+") ? "added" : line.startsWith("-") ? "removed" : undefined}
              key={index}>{line + "\n"}</span>
          )}
        </pre>
        {patch.status !== "verified" && <button className="primary-button" disabled={operation !== null}
          onClick={() => verifyPatch(patch)}>
          {operation === "verifying" ? "Verifying in a fresh container…" : "Verify this patch"}
        </button>}
        {patch.status === "verified" && <p className="verified">Verified in a fresh container</p>}
        {patch.status === "failed" &&
          <p role="alert">{patch.verification_report?.infrastructure_error ?? "The patch failed verification."}</p>}
        {patch.verification_report?.verification &&
          <Evidence title="Verification" evidence={patch.verification_report.verification} />}
      </div>}
    </div>}
  </section>;
}
