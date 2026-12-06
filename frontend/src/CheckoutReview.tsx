import { useEffect, useRef, useState } from "react";

import { api, apiUrl } from "./api";
import { useHudStore, type HudStore } from "./store/useHudStore";
import type { PatchProposal, ChaosRunReport, SandboxEvidence } from "./types/codescape";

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

export function CheckoutReview({ store, nodeId, signatureCase }: {
  store: HudStore; nodeId: number; signatureCase: boolean;
}) {
  const run = useHudStore(store, (state) => state.run);
  const patch = useHudStore(store, (state) => state.patch);
  const [operation, setOperation] = useState<"running" | "drafting" | "verifying" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const activeRun = useRef<AbortController | null>(null);
  useEffect(() => () => activeRun.current?.abort(), []);
  const validation = run?.report?.validation_error;
  const detail = run?.report?.infrastructure_error ?? run?.report?.setup_error ?? run?.report?.timeout ??
    (typeof validation === "string" ? validation : validation?.message);
  const verification = patch?.verification_report?.execution ?? patch?.verification_report?.verification;
  const isCurrent = (signal: AbortSignal) => !signal.aborted && store.getState().selectedId === nodeId;

  async function runCheckout() {
    setError(null);
    store.clearRun();
    setOperation("running");
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    try {
      let result: ChaosRunReport | Pick<ChaosRunReport, "id" | "status"> =
        await api(`/nodes/${nodeId}/chaos-runs`, { method: "POST", signal });
      const deadline = Date.now() + 60_000;
      while (isCurrent(signal) && ["queued", "running"].includes(result.status)) {
        if (Date.now() >= deadline) throw new Error(`Run #${result.id} is still pending.`);
        await new Promise((resolve) => setTimeout(resolve, 500));
        result = await api<ChaosRunReport>(`/runs/${result.id}`, { signal });
      }
      if (isCurrent(signal) && "report" in result) store.setState({ run: result, patch: result.patch });
    } catch (error) {
      if (isCurrent(signal)) setError(error instanceof Error ? error.message : "The reviewed test failed to start.");
    } finally {
      if (isCurrent(signal)) {
        store.setState({ testing: false });
        setOperation(null);
      }
    }
  }

  async function draftReviewedPatch(runId: number) {
    setError(null);
    setOperation("drafting");
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    try {
      const candidate = await api<PatchProposal>(`/runs/${runId}/patch`, {
        method: "POST", data: { mode: "reviewed" }, signal,
      });
      if (isCurrent(signal)) store.setState({ patch: candidate });
    } catch (error) {
      if (isCurrent(signal)) setError(error instanceof Error ? error.message : "The patch draft is unavailable.");
    } finally {
      if (isCurrent(signal)) setOperation(null);
    }
  }

  async function verifyPatch(candidate: PatchProposal) {
    setError(null);
    setOperation("verifying");
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    try {
      const verified = await api<PatchProposal>(`/patches/${candidate.id}/verify`, { method: "POST", signal });
      if (isCurrent(signal)) store.setState({ patch: verified });
    } catch (error) {
      if (isCurrent(signal)) setError(error instanceof Error ? error.message : "Verification failed to start.");
    } finally {
      if (isCurrent(signal)) setOperation(null);
    }
  }

  return <section className="inspector-section checkout-review">
    <h3>{signatureCase ? "Signature validation regression" : "Checkout regression"}</h3>
    <p className="muted">{signatureCase
      ? "The reviewed test checks that malformed signatures are rejected cleanly."
      : "The reviewed test checks that an item with a missing price gets a validation error."}</p>
    <button className="primary-button" disabled={operation !== null} onClick={runCheckout}>
      {operation === "running" ? "Running reviewed test…" : "Run reviewed test"}
    </button>
    {error && <p className="run-status" role="alert">{error}</p>}
    {run && <div className="run-result" aria-live="polite">
      <p className="run-status">Run #{run.id} · {run.classification?.replaceAll("_", " ") ?? "Run failed"}</p>
      {detail && <p role="alert">{detail}</p>}
      {run.test_code && <details className="evidence"><summary>Authored test</summary><pre>{run.test_code}</pre></details>}
      {run.report?.baseline && <Evidence title="Baseline" evidence={run.report.baseline} />}
      {run.report?.reproductions?.map((result, index) =>
        <Evidence key={index} title={`Reproduction ${index + 1}`} evidence={result} />
      )}
      {signatureCase && run.classification === "CONFIRMED_DEFECT" && !patch &&
        <button className="primary-button" disabled={operation !== null} onClick={() => draftReviewedPatch(run.id)}>
          {operation === "drafting" ? "Preparing patch…" : "Prepare reviewed patch"}
        </button>}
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
          <p role="alert">{patch.verification_report?.infrastructure_error ?? patch.verification_report?.timeout ??
            patch.verification_report?.verification_error ?? "The patch failed verification."}</p>}
        {verification && <Evidence title="Verification" evidence={verification} />}
        {signatureCase && patch.status === "verified" &&
          <a href={apiUrl(`/patches/${patch.id}/export`)}>Download patch</a>}
      </div>}
    </div>}
  </section>;
}
