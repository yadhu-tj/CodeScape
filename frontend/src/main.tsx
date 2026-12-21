import { lazy, StrictMode, Suspense, useEffect, useRef, useState } from "react";
import { createRoot } from "react-dom/client";
import { CloudOff, FolderOpen, GitBranch, Menu, Network, PanelRight, RefreshCw } from "lucide-react";

import { api, useResource } from "./api";
import { forgetSnapshot, useGraphSnapshot, useLastGraphSnapshot } from "./cache/graphCache";
import { LeftFileRail } from "./components/HUD/LeftFileRail";
import { Inspector } from "./Inspector";
import { SymbolSearch } from "./SymbolSearch";
import { createHudStore, useHudStore } from "./store/useHudStore";
import type { BlastRadiusResponse, NodeDetail, Repository, RepositoryGraph } from "./types/codescape";
import "./style.css";

const ForceGraphScene = lazy(() => import("./components/Canvas/ForceGraphScene"));

function Workspace({ graph, demo }: { demo: boolean; graph: RepositoryGraph; }) {
  const [terminal, setTerminal] = useState<HTMLDivElement | null>(null);
  const [store] = useState(() => createHudStore(graph.repo, graph.summary));
  const selectedId = useHudStore(store, (state) => state.selectedId);
  const showImpact = useHudStore(store, (state) => state.showImpact);
  const search = useHudStore(store, (state) => state.search);
  const repoId = useHudStore(store, (state) => state.repository.id);
  const node = useResource<NodeDetail>(selectedId === null ? null : `/nodes/${selectedId}`);
  const impact = useResource<BlastRadiusResponse>(
    selectedId !== null && showImpact ? `/nodes/${selectedId}/blast-radius` : null,
  );

  useEffect(() => store.dispose, [store]);
  useEffect(() => {
    store.setState({ repository: graph.repo, summary: graph.summary });
  }, [graph, store]);
  useEffect(() => {
    store.setState({ blastRadius: impact.data, impactLoading: impact.loading });
  }, [impact.data, impact.loading, store]);

  return <main className="workspace">
    <LeftFileRail nodes={graph.nodes} store={store}>
      <SymbolSearch demo={demo} repoId={repoId} selectedId={selectedId} onSelect={store.selectNode} onResult={store.setSearch} />
    </LeftFileRail>
    <Suspense fallback={<div className="scene scene-loading" role="status">Loading 3D graph…</div>}>
      <ForceGraphScene graph={graph} store={store} />
    </Suspense>
    <Inspector
      graph={graph} store={store} terminal={terminal}
      node={node.data} nodeLoading={node.loading} nodeError={node.error}
      impact={impact.data} impactLoading={impact.loading} impactError={impact.error}
      showImpact={showImpact} onToggleImpact={() => store.setState({ showImpact: !showImpact })}
      onSelect={store.selectNode}
      searchSummary={search?.anchor_node?.id === selectedId ? search?.ai_summary ?? null : null}
    />
    <div className="terminal-host" ref={setTerminal} />
  </main>;
}

function App() {
  const [filesOpen, setFilesOpen] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const health = useResource<{ demo_mode: boolean }>("/health");
  const [revision, setRevision] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [ingestionError, setIngestionError] = useState<string | null>(null);
  const repositories = useResource<Repository[]>("/repos", revision);
  const { snapshot, setSnapshot, restoring } = useLastGraphSnapshot();
  // A fresh database can reuse a numeric ID for unrelated source. Wait for
  // the list before restoring, but retain the local snapshot when offline.
  const saved = snapshot?.graph.repo;
  const cachedRepo = saved && !repositories.loading && (repositories.error ||
    repositories.data?.some(repo => repo.id === saved.id && repo.name === saved.name &&
      repo.source_sha256 === saved.source_sha256 && repo.source_url === saved.source_url &&
      repo.commit_sha === saved.commit_sha && repo.import_root === saved.import_root &&
      repo.analysis_version === saved.analysis_version)) ? saved : null;
  const repoId = selectedId ?? cachedRepo?.id ?? (restoring ? null : repositories.data?.at(-1)?.id ?? null);
  const graph = useGraphSnapshot(repoId, cachedRepo ? snapshot : null, setSnapshot);
  const options = repositories.data ?? (cachedRepo ? [cachedRepo] : []);
  const optionValue = options.find(({ id }) => id === repoId)?.id ?? "";

  const dialog = useRef<HTMLDialogElement>(null);
  const [importError, setImportError] = useState<string | null>(null);
  const loadShowcase = () => loadRepository();

  async function loadRepository(source?: string) {
    setImportError(null);
    setIngesting(true);
    setIngestionError(null);
    try {
      const repo = await api<Repository>("/repos", {
        method: "POST",
        data: source ? { source, embed: false } : {},
      });
      if (source) dialog.current?.close();
      setSelectedId(repo.id);
      setRevision((current) => current + 1);
    } catch (error) {
      const report = source ? setImportError : setIngestionError;
      report(error instanceof Error ? error.message : "Repository import failed.");
    } finally {
      setIngesting(false);
    }
  }

  async function manageSnapshot(action: "refresh" | "delete") {
    if (!repoId) return;
    const path = `/repos/${repoId}`;
    setIngesting(true);
    setIngestionError(null);
    try {
      if (action === "refresh") {
        const fresh = await api<Repository>(path + "/refresh", { method: "POST" });
        setSelectedId(fresh.id);
      } else {
        const details = await api<{ name: string; runs: number; patches: number; confirmation: string }>(
          path + "/deletion",
        );
        if (!window.confirm(
          `Permanently delete ${details.name} #${repoId}, its stored graph and files, ` +
          `${details.runs} runs and ${details.patches} patches? Your original source stays in place.`,
        )) return;
        const result = await api<{ cleanup_pending: boolean }>(path, {
          method: "DELETE", data: { confirmation: details.confirmation },
        });
        setSnapshot(null);
        setSelectedId(options.filter(repo => repo.id !== repoId).at(-1)?.id ?? null);
        if (result.cleanup_pending) setIngestionError("Snapshot removed. Restart the API to retry disk cleanup.");
        await forgetSnapshot(repoId).catch(() => setIngestionError("Could not clear the offline copy."));
      }
      setRevision(current => current + 1);
    } catch (error) {
      setIngestionError(error instanceof Error ? error.message : "Snapshot operation failed.");
    } finally {
      setIngesting(false);
    }
  }

  const disconnected = Boolean(repositories.error || graph.error);
  const status = disconnected ? "Disconnected · API unreachable"
    : graph.graph ? `${graph.graph.summary.node_count} symbols · Graph ready`
    : repositories.loading || graph.loading ? "Connecting…" : "No repository loaded";

  return <div className="app" data-files={filesOpen} data-inspector={inspectorOpen}>
    <header className="topbar">
      <div className="brand">
        {graph.graph && <button className="icon" aria-label="Toggle files" aria-expanded={filesOpen}
          onClick={() => setFilesOpen(!filesOpen)}><Menu size={18} /></button>}
        <Network size={22} className="logo" /><h1>CodeScape</h1>
        <span className="connection" data-offline={disconnected}>{status}</span>
        {health.data?.demo_mode && <span className="demo-badge">Demo · Recorded replay</span>}
      </div>
      <div className="repo-controls">
        <label htmlFor="repository">Repository</label>
        <select id="repository" value={optionValue}
          onChange={(event) => setSelectedId(Number(event.target.value))}
          disabled={ingesting || !repositories.data?.length}>
          {optionValue === "" && <option value="" disabled>No repository</option>}
          {options.map((repo) => <option key={repo.id} value={repo.id}>{repo.name}{repo.source_url && repo.commit_sha && " @" + repo.commit_sha.slice(0, 8)} #{repo.id}</option>)}
        </select>
        {health.data?.demo_mode === false && <button disabled={ingesting || repositories.loading || disconnected}
          onClick={() => { setImportError(null); dialog.current?.showModal(); }}>
          <GitBranch size={15} aria-hidden="true" /> Import GitHub
        </button>}
        <button className="inline-flex items-center gap-2" onClick={loadShowcase}
          disabled={ingesting || repositories.loading || Boolean(repositories.error)}>
          <FolderOpen aria-hidden="true" size={15} />
          {ingesting ? "Loading…" : "Load payflow-core"}
        </button>
        {health.data?.demo_mode === false && optionValue !== "" && <>
          <button disabled={ingesting || !options.find(repo => repo.id === repoId)?.import_root}
            title="Create a new snapshot from the original source. Re-import legacy snapshots first."
            onClick={() => manageSnapshot("refresh")}>Refresh snapshot</button>
          <button disabled={ingesting || Boolean(repositories.error) || graph.loading}
            onClick={() => manageSnapshot("delete")}>Delete snapshot</button>
        </>}
        <button className="icon" aria-label="Retry repository sync" title="Retry repository sync"
          disabled={ingesting || repositories.loading}
          onClick={() => disconnected ? window.location.reload() : setRevision(current => current + 1)}>
          <RefreshCw size={16} />
        </button>
        {graph.graph && <button className="icon" aria-label="Toggle inspector" aria-expanded={inspectorOpen}
          onClick={() => setInspectorOpen(!inspectorOpen)}><PanelRight size={17} /></button>}
      </div>
    </header>
    <dialog className="git-import" ref={dialog} aria-labelledby="import-title"
      onCancel={event => { if (ingesting) event.preventDefault(); }}>
      <form onSubmit={event => {
        event.preventDefault();
        const source = String(new FormData(event.currentTarget).get("source")).trim().replace(/\/$/, "");
        if (!/^https:\/\/github\.com\/[a-zA-Z0-9-]+\/[a-zA-Z0-9_.-]+$/.test(source)) {
          setImportError("Enter a public GitHub repository URL without credentials, extra paths or query parameters.");
          return;
        }
        void loadRepository(source);
      }}>
        <h2 id="import-title">Import from GitHub</h2>
        <p>Explore the latest commit on the default branch. Import reads Python source without running it or sending it to an AI provider.</p>
        <label htmlFor="git-source">Public repository URL</label>
        <input id="git-source" name="source" type="url" required autoComplete="off" maxLength={500}
          placeholder="https://github.com/owner/repository" disabled={ingesting} onChange={() => setImportError(null)} />
        {importError && <span role="alert">{importError}</span>}
        <footer>
          <button type="button" disabled={ingesting} onClick={() => dialog.current?.close()}>Cancel</button>
          <button className="primary-button" disabled={ingesting}>{ingesting ? "Importing…" : "Import repository"}</button>
        </footer>
      </form>
    </dialog>
    {ingestionError && <p className="error-banner" role="alert">{ingestionError}</p>}
    {graph.cached && <p className="snapshot-status" role="status">
      {graph.loading ? "Showing cached graph while checking for updates…" : "Showing cached graph. The graph API could not refresh it."}
    </p>}
    {graph.graph && repoId !== null ? <Workspace demo={Boolean(health.data?.demo_mode)} key={`${repoId}:${graph.graph.repo.source_sha256}`} graph={graph.graph} /> : <main className="empty-view">
      {repositories.error || graph.error ? <>
        <div className="recovery">
          <CloudOff size={36} />
          <p role="alert">{repositories.error ?? graph.error}</p>
          <h2>Could not load the workspace</h2>
          <p>Check the backend connection and retry to reload the workspace.</p>
          <button className="primary-button" onClick={() => window.location.reload()}>
            <RefreshCw size={15} /> Retry connection
          </button>
          {cachedRepo && cachedRepo.id !== repoId && <button onClick={() => setSelectedId(cachedRepo.id)}>
            Open offline snapshot · {cachedRepo.name} #{cachedRepo.id}
          </button>}
        </div>
      </> : restoring || repositories.loading || graph.loading || ingesting ? <p role="status">Loading workspace…</p> : <>
        <h2>Open a repository</h2>
        <p>Load payflow-core to start exploring its dependency graph.</p>
        <button className="primary-button" onClick={loadShowcase}><FolderOpen size={16} /> Load payflow-core</button>
      </>}
    </main>}
  </div>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
