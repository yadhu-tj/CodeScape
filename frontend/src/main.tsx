import { lazy, StrictMode, Suspense, useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { createRoot } from "react-dom/client";
import { FolderOpen } from "lucide-react";

import { api, useResource } from "./api";
import { useGraphSnapshot, useLastGraphSnapshot } from "./cache/graphCache";
import { LeftFileRail } from "./components/HUD/LeftFileRail";
import { Inspector } from "./Inspector";
import { SymbolSearch } from "./SymbolSearch";
import { createHudStore, useHudStore } from "./store/useHudStore";
import type { BlastRadiusResponse, NodeDetail, Repository, RepositoryGraph } from "./types/codescape";
import "./style.css";

const ForceGraphScene = lazy(() => import("./components/Canvas/ForceGraphScene"));

function Workspace({ graph, searchHost, demo }: { demo: boolean; graph: RepositoryGraph; searchHost: HTMLElement | null }) {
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
    <LeftFileRail nodes={graph.nodes} store={store} />
    {searchHost && createPortal(
      <SymbolSearch demo={demo} repoId={repoId} onSelect={store.selectNode} onResult={store.setSearch} />, searchHost,
    )}
    <Suspense fallback={<div className="scene scene-loading" role="status">Loading 3D graph…</div>}>
      <ForceGraphScene graph={graph} store={store} />
    </Suspense>
    <Inspector
      store={store} terminal={terminal}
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
  const [searchHost, setSearchHost] = useState<HTMLDivElement | null>(null);
  const health = useResource<{ demo_mode: boolean }>("/health");
  const [revision, setRevision] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [ingestionError, setIngestionError] = useState<string | null>(null);
  const repositories = useResource<Repository[]>("/repos", revision);
  const { snapshot, setSnapshot, restoring } = useLastGraphSnapshot();
  const cachedRepo = snapshot && (!repositories.data || repositories.data.some(({ id }) => id === snapshot.repo_id))
    ? snapshot.graph.repo : null;
  const repoId = selectedId ?? cachedRepo?.id ?? (restoring ? null : repositories.data?.at(-1)?.id ?? null);
  const graph = useGraphSnapshot(repoId, snapshot, setSnapshot);
  const options = repositories.data ?? (cachedRepo ? [cachedRepo] : []);
  const optionValue = options.find(({ id }) => id === repoId)?.id ?? "";

  async function loadShowcase() {
    setIngesting(true);
    setIngestionError(null);
    try {
      const repo = await api<Repository>("/repos", {
        method: "POST",
        data: {},
      });
      setSelectedId(repo.id);
      setRevision((current) => current + 1);
    } catch (error) {
      setIngestionError(error instanceof Error ? error.message : "Repository import failed.");
    } finally {
      setIngesting(false);
    }
  }

  return <div className="app">
    <header className="topbar">
      <div className="brand"><h1>CodeScape</h1>
        {health.data?.demo_mode && <span className="demo-badge">Demo · Recorded replay</span>}
      </div>
      <div className="topbar-search" ref={setSearchHost} />
      <div className="repo-controls">
        <label htmlFor="repository">Repository</label>
        <select id="repository" value={optionValue}
          onChange={(event) => setSelectedId(Number(event.target.value))}
          disabled={!repositories.data?.length}>
          {optionValue === "" && <option value="" disabled>No repository</option>}
          {options.map((repo) => <option key={repo.id} value={repo.id}>{repo.name} #{repo.id}</option>)}
        </select>
        <button className="inline-flex items-center gap-2" onClick={loadShowcase}
          disabled={ingesting || repositories.loading || Boolean(repositories.error)}>
          <FolderOpen aria-hidden="true" size={15} />
          {ingesting ? "Loading showcase…" : "Load payflow-core"}
        </button>
      </div>
      <div className="confidence-legend" aria-label="Edge confidence">
        <span><i />Confirmed</span><span><i />Probable</span><span><i />Unresolved</span>
      </div>
    </header>
    {ingestionError && <p className="error-banner" role="alert">{ingestionError}</p>}
    {graph.cached && <p className="snapshot-status" role="status">
      {graph.loading ? "Showing cached graph while checking for updates…" : "Showing cached graph. The graph API could not refresh it."}
    </p>}
    {graph.graph && repoId !== null ? <Workspace demo={Boolean(health.data?.demo_mode)} key={`${repoId}:${graph.graph.repo.source_sha256}`} graph={graph.graph} searchHost={searchHost} /> : <main className="empty-view">
      {repositories.error || graph.error ? <>
        <h2>Could not load the workspace</h2>
        <p role="alert">{repositories.error ?? graph.error}</p>
      </> : restoring || repositories.loading || graph.loading || ingesting ? <p role="status">Loading workspace…</p> : <>
        <h2>Open a repository</h2>
        <p>Load payflow-core to start exploring its dependency graph.</p>
      </>}
    </main>}
  </div>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
