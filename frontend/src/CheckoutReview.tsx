import { useEffect, useRef, useState } from "react";

import { createPortal } from "react-dom";
import { api, ApiError, apiUrl } from "./api";
import { DiffReviewModal } from "./components/HUD/DiffReviewModal";
import { waitForRunResult } from "./services/runResult";
import { streamRun, type StreamStatus } from "./services/ws";
import { useHudStore, type HudStore } from "./store/useHudStore";
import type { PatchProposal, ChaosRunReport, NodeDetail, RunClassification, SandboxEvidence } from "./types/codescape";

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

const rationale: Record<RunClassification, string> = {
  INVALID_GENERATION: "The test failed validation before execution.",
  SETUP_FAILURE: "The sandbox could not establish a valid test baseline or collect the case.",
  SIGNATURE_MISMATCH: "The test invocation did not match the target signature.",
  CONFIRMED_DEFECT: "The reviewed assertions failed across fresh runs with a passing baseline.",
  LOW_CONFIDENCE_DEFECT: "Execution found a failure in repository code that needs further evidence.",
  BEHAVIORAL_ANOMALY: "Execution observed unexpected behavior without confirmed attribution.",
  TIMEOUT: "Sandbox execution exceeded its time limit.",
  PASSED: "The selected test completed successfully.",
};

export function CheckoutReview({ store, node, terminal }: {
  store: HudStore; node: NodeDetail; terminal: HTMLElement | null;
}) {
  const { id: nodeId, signature_case: signatureCase } = node;
  const logs = useHudStore(store, (state) => state.logLines);
  const run = useHudStore(store, (state) => state.run);
  const failure = run && logs.reduce<string | undefined>((found, line) => {
    if (found) return found;
    const frame = line.trim().match(/^(.+?):(\d+):\s*[\w.]+(?:Error|Exception)\b/);
    return frame && (frame[1] === node.file_path || frame[1].endsWith("/" + node.file_path))
      ? frame[2] : undefined;
  }, undefined);
  const [open, setOpen] = useState(false);
  const [started, setStarted] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [streamStatus, setStreamStatus] = useState<StreamStatus | null>(null);
  const [reconnectingResult, setReconnectingResult] = useState(false);
  const cursor = useRef(0);
  const regressionComplete = useRef(false);
  const [verificationLogs, setVerificationLogs] = useState<string[]>([]);
  const [streamWarning, setStreamWarning] = useState(false);
  const stopStream = useRef<(() => void) | null>(null);
  const patch = useHudStore(store, (state) => state.patch);
  const [operation, setOperation] = useState<"running" | "drafting" | "verifying" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const activeRun = useRef<AbortController | null>(null);
  useEffect(() => () => {
    activeRun.current?.abort();
    stopStream.current?.();
  }, []);
  const validation = run?.report?.validation_error;
  const detail = run?.report?.infrastructure_error ?? run?.report?.setup_error ?? run?.report?.timeout ??
    (typeof validation === "string" ? validation : validation?.message);
  const isCurrent = (signal: AbortSignal) => !signal.aborted && store.getState().selectedId === nodeId;

  async function runCheckout() {
    setError(null);
    stopStream.current?.();
    setStreamStatus(null);
    setReconnectingResult(false);
    store.setState({ inspectorTab: "regression" });
    setStarted(true);
    setOpen(true);
    cursor.current = 0;
    regressionComplete.current = false;
    setVerificationLogs([]);
    setStreamWarning(false);
    store.clearRun();
    setOperation("running");
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    try {
      let result: ChaosRunReport | Pick<ChaosRunReport, "id" | "status"> =
        await api(`/nodes/${nodeId}/chaos-runs`, { method: "POST", signal });
      if (!isCurrent(signal)) return;
      if (signatureCase || node.reviewed_baseline) {
        let finish: (ok: boolean) => void;
        const playback = new Promise<boolean>(resolve => { finish = resolve; });
        stopStream.current = streamRun(apiUrl(`/runs/${result.id}/stream`), result.id, ({ event, payload, seq }) => {
          if (store.getState().selectedId !== nodeId) return;
          cursor.current = seq;
          if (event === "container_log" && typeof payload.line === "string") {
            store.appendLogLines([payload.line]);
          }
          if (event === "chaos_test_completed") {
            stopStream.current?.();
            setStreamStatus(null);
            regressionComplete.current = true;
            finish(true);
          }
        }, status => {
          setStreamStatus(status);
          if (status === "disconnected") finish(false);
        });
        if (node.replay) {
          signal.addEventListener("abort", () => finish(false), { once: true });
          if (!await playback) throw new Error("Replay interrupted. Check the connection or reseed the demo.");
        }
      }
      if (result.status === "queued" || result.status === "running") {
        result = await waitForRunResult(
          result.id, signal,
          (id, signal) => api<ChaosRunReport>(`/runs/${id}`, { signal }),
          (error) => error instanceof ApiError &&
            (error.status === undefined || error.status >= 500 || error.status === 429),
          setReconnectingResult,
        );
      }
      if (isCurrent(signal) && "report" in result) {
        store.setState({ run: result, patch: result.patch });
      }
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
      if (isCurrent(signal)) {
        store.setState({ patch: candidate });
        setReviewing(true);
      }
    } catch (error) {
      if (isCurrent(signal)) setError(error instanceof Error ? error.message : "The patch draft is unavailable.");
    } finally {
      if (isCurrent(signal)) setOperation(null);
    }
  }

  async function verifyPatch(candidate: PatchProposal) {
    setError(null);
    if (!run) return;
    setOperation("verifying");
    const controller = new AbortController();
    activeRun.current = controller;
    const { signal } = controller;
    stopStream.current?.();
    setVerificationLogs([]);
    setStreamWarning(false);
    // The POST owns the verdict. Drain the event stream independently so
    // a slow or unavailable socket cannot hide a successful verification.
    let finish!: (complete: boolean) => void;
    const drained = new Promise<boolean>(resolve => { finish = resolve; });
    // A retry can replay a missed completion for the same patch ID.
    // Either the HTTP response or its matching event can arrive first.
    let expectedSeq: number | undefined;
    let completedSeq: number | undefined;
    let gap = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    if (!candidate.replay) {
      signal.addEventListener("abort", () => finish(false), { once: true });
      stopStream.current = streamRun(apiUrl(`/runs/${run.id}/stream`), run.id, ({ seq, event, payload }) => {
        if (!isCurrent(signal)) return;
        if (seq !== cursor.current + 1) gap = true;
        cursor.current = seq;
        if (completedSeq !== undefined) {
          setVerificationLogs([]);
          completedSeq = undefined;
        }
        if (event === "chaos_test_completed") regressionComplete.current = true;
        if (event === "container_log" && typeof payload.line === "string") {
          const line = payload.line;
          store.appendLogLines([line]);
          if (regressionComplete.current) setVerificationLogs(lines => [...lines, line].slice(-1000));
        }
        if (event === "patch_verification_completed" && payload.patch_id === candidate.id) {
          completedSeq = seq;
          if (seq === expectedSeq) finish(!gap);
        }
      }, status => {
        setStreamStatus(status);
        if (status === "disconnected") finish(false);
      }, cursor.current);
    }
    try {
      const verified = await api<PatchProposal>(`/patches/${candidate.id}/verify`, { method: "POST", signal });
      if (!isCurrent(signal)) return;
      store.setState({ patch: verified });
      if (!candidate.replay) {
        expectedSeq = verified.verification_seq;
        if (expectedSeq !== undefined && completedSeq === expectedSeq) finish(!gap);
        timer = setTimeout(() => finish(false), 4000);
        const complete = await drained;
        if (isCurrent(signal)) setStreamWarning(!complete);
      }
    } catch (error) {
      if (isCurrent(signal)) setError(error instanceof Error ? error.message : "Verification failed to start.");
    } finally {
      clearTimeout(timer);
      if (isCurrent(signal)) {
        stopStream.current?.();
        setStreamStatus(null);
        setOperation(null);
      }
    }
  }

  const tab = useHudStore(store, state => state.inspectorTab);
  const result = run && <div className="run-result">
    <p className="run-status" role="status" data-passed={run.classification === "PASSED"}>
      {run.classification ?? run.status}
    </p>
    <p>Run #{run.id} · {run.classification && rationale[run.classification]}</p>
    {run.blamed_node_id === nodeId && <p>Function starts at {node.file_path}:{node.start_line}
      {failure && <> · Traceback at {node.file_path}:{failure}</>}</p>}
    {detail && <p role="alert">{detail}</p>}
    {run.test_code && <details className="evidence"><summary>Authored test</summary><pre>{run.test_code}</pre></details>}
    {run.report?.baseline && <Evidence title="Baseline" evidence={run.report.baseline} />}
    {run.report?.reproductions?.map((result, index) =>
      <Evidence key={index} title={`Reproduction ${index + 1}`} evidence={result} />
    )}
    {signatureCase && run.classification === "CONFIRMED_DEFECT" && !patch &&
      <button className="primary-button" disabled={operation !== null} onClick={() => draftReviewedPatch(run.id)}>
        {node.replay ? "Open recorded patch" : operation === "drafting" ? "Preparing patch…" : "Prepare reviewed patch"}
      </button>}
    {patch && <button onClick={() => { setError(null); setReviewing(true); }}>Review patch</button>}
    {patch && <>
      <p className="patch-status" data-verified={patch.status === "verified"}>
        {patch.replay ? "Recorded patch" : "Patch"} · {patch.status}
      </p>
      <pre className="patch-preview">{patch.unified_diff.split(/(?<=\n)/).map((line, index) =>
        <span key={index} data-prefix={line[0]}>{line}</span>)}</pre>
      {patch.status === "verified" && <a className="download" href={apiUrl(`/patches/${patch.id}/export`)}>Download patch</a>}
    </>}
  </div>;

  return <div>
    <p className="muted">{node.reviewed_baseline ?? (signatureCase
      ? "Signature validation regression" : "Checkout validation regression")}</p>
    <button className="primary-button" disabled={operation !== null} onClick={runCheckout}>
      {node.replay ? "Replay recorded regression" : operation === "running" ? "Running regression…" : "Run reviewed regression"}
    </button>
    {tab === "regression" && result}
    {terminal && started && createPortal(<details className="run-terminal" open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary>
        {node.replay ? "Recorded sandbox logs" : "Run terminal"}
        {run ? ` · #${run.id}` : ""}
        {streamStatus ? ` · ${node.replay && streamStatus === "live" ? "replaying" : streamStatus}` : ""}
      </summary>
      <div className="terminal-body">
        {error && !reviewing && <p role="alert">{error}</p>}
        {operation === "running" && <p role="status">{reconnectingResult ? "Reconnecting to retrieve the run result…" : node.replay ? "Loading recorded test…" : "Running reviewed test…"}</p>}
        {logs.length > 0 && <pre aria-label="Sandbox logs" tabIndex={0}>{logs.join("\n")}</pre>}
        {tab !== "regression" && result}
      </div>
    </details>, terminal)}
    {patch && reviewing && <DiffReviewModal original={node.body_text} patch={patch}
      logs={verificationLogs} incomplete={streamWarning}
      verifying={operation === "verifying"} error={error}
      onVerify={() => verifyPatch(patch)} onClose={() => setReviewing(false)} />}
  </div>;
}
