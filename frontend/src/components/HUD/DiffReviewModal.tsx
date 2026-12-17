import { lazy, Suspense, useEffect, useRef } from "react";
import { apiUrl } from "../../api";
import type { PatchProposal } from "../../types/codescape";

const SourceDiff = lazy(() => import("../../SourceEditor").then(({ SourceDiff }) => ({ default: SourceDiff })));

export function DiffReviewModal({ original, patch, verifying, logs, incomplete, onVerify, onClose, error }: {
  original: string;
  patch: PatchProposal;
  verifying: boolean;
  logs: string[];
  incomplete: boolean;
  onVerify: () => void;
  onClose: () => void;
  error: string | null;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    return () => element?.close();
  }, []);
  const report = patch.verification_report;
  const phases = (report?.execution ?? report?.verification)?.pytest?.phases ?? [];
  const passed = phases.filter(({ phase, outcome }) => phase === "call" && outcome === "passed").length;

  return <dialog ref={dialog} className="diff-modal" aria-labelledby="diff-title"
    onCancel={(event) => { event.preventDefault(); onClose(); }}>
    <header>
      <h2 id="diff-title">Patch review</h2>
      <button onClick={onClose}>Close</button>
    </header>
    <p>{patch.replay && <strong>Recorded result · No new tests will run. </strong>}{patch.rationale}</p>
    <div className="diff-labels"><span>Original</span><span>Proposed</span></div>
    <Suspense fallback={<p role="status">Loading diff editor…</p>}>
      <SourceDiff original={original} modified={patch.replacement_code} />
    </Suspense>
    <details className="evidence">
      <summary>Unified diff</summary>
      <pre className="patch-diff">{patch.unified_diff}</pre>
    </details>
    {logs.length > 0 && <details open className="evidence">
      <summary>Verification logs</summary>
      <pre aria-label="Verification logs">{logs.join("\n")}</pre>
    </details>}
    {incomplete && <p role="status">Verification logs may be incomplete. Showing the server result.</p>}
    <footer aria-live="polite">
      {patch.status === "verified" ? <>
        <strong className="verified">{patch.replay ? "Recorded verification" : "Verified by execution"}{passed > 0 && ` · ${passed} tests passed`}</strong>
        <a href={apiUrl(`/patches/${patch.id}/export`)}>Export .patch</a>
      </> : <button className="primary-button" disabled={verifying} onClick={onVerify}>
        {patch.replay ? "Show recorded verification" : verifying ? "Verifying in a fresh container…" : "Verify patch in sandbox"}
      </button>}
      {error && <p role="alert">{error}</p>}
      {patch.status === "failed" && <p role="alert">
        {report?.infrastructure_error ?? report?.timeout ?? report?.verification_error ?? "The patch failed verification."}
      </p>}
    </footer>
  </dialog>;
}
