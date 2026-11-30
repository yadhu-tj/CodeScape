import { lazy, StrictMode, Suspense, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";

import { api, useResource } from "./api";
import type { BlastRadius, GraphSearch, NodeDetail, Repository, RepositoryGraph, SymbolNode } from "./api";
import { Inspector } from "./Inspector";
import { SymbolSearch } from "./SymbolSearch";
import "./style.css";

const GraphScene = lazy(() => import("./GraphScene"));

function FileRail({ nodes, selectedId, onSelect, children }: {
  nodes: SymbolNode[];
  selectedId: number | null;
  onSelect: (id: number) => void;
  children: React.ReactNode;
}) {
  const [filter, setFilter] = useState("");
  const files = useMemo(() => {
    const groups = new Map<string, SymbolNode[]>();
    const query = filter.trim().toLowerCase();
    for (const node of nodes) {
      if (!node.file_path.toLowerCase().includes(query) && !node.qualified_name.toLowerCase().includes(query)) {
        continue;
      }
      const group = groups.get(node.file_path);
      if (group) group.push(node);
      else groups.set(node.file_path, [node]);
    }
    return [...groups].sort(([a], [b]) => a.localeCompare(b));
  }, [nodes, filter]);

  return <aside className="file-rail" aria-label="Files and symbols">
    {children}
    <div className="rail-header">
      <h2>Files</h2>
      <label htmlFor="symbol-filter" className="sr-only">Filter files and symbols</label>
      <input id="symbol-filter" type="search" placeholder="Filter files and symbols" value={filter}
        onChange={(event) => setFilter(event.target.value)} />
    </div>
    <div className="file-list">
      {files.length === 0 && <p className="muted">No matching symbols</p>}
      {files.map(([file, symbols]) => <details key={file} open={Boolean(filter.trim()) || undefined}>
        <summary title={file}>{file}</summary>
        <ul className="symbol-list">
          {symbols.map((node) => <li key={node.id}>
            <button title={node.qualified_name} aria-current={selectedId === node.id || undefined}
              onClick={() => onSelect(node.id)}>
              <span>{node.kind === "file" ? "View file" : node.qualified_name.split(".").at(-1)}</span>
              <small>{node.kind === "file" ? "file" : `L${node.start_line}`}</small>
            </button>
          </li>)}
        </ul>
      </details>)}
    </div>
  </aside>;
}

function Workspace({ graph, repoId }: { graph: RepositoryGraph; repoId: number }) {
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [showImpact, setShowImpact] = useState(false);
  const [search, setSearch] = useState<GraphSearch | null>(null);
  const node = useResource<NodeDetail>(selectedId === null ? null : `/nodes/${selectedId}`);
  const impact = useResource<BlastRadius>(
    selectedId !== null && showImpact ? `/nodes/${selectedId}/blast-radius` : null,
  );

  function selectNode(id: number) {
    if (id === selectedId) return;
    setSelectedId(id);
    setShowImpact(false);
  }

  return <main className="workspace">
    <FileRail nodes={graph.nodes} selectedId={selectedId} onSelect={selectNode}>
      <SymbolSearch repoId={repoId} onSelect={selectNode} onResult={(result) => {
        setSearch(result);
        if (result?.anchor_node) {
          setSelectedId(result.anchor_node.id);
          setShowImpact(false);
        }
      }} />
    </FileRail>
    <Suspense fallback={<div className="scene scene-loading" role="status">Loading 3D graph…</div>}>
      <GraphScene graph={graph} selectedId={selectedId} impact={impact.data}
        search={search?.anchor_node?.id === selectedId ? search : null} onSelect={selectNode} />
    </Suspense>
    <Inspector
      node={node.data} nodeLoading={node.loading} nodeError={node.error}
      impact={impact.data} impactLoading={impact.loading} impactError={impact.error}
      showImpact={showImpact} onToggleImpact={() => setShowImpact((showing) => !showing)}
      onSelect={selectNode}
      searchSummary={search?.anchor_node?.id === selectedId ? search?.ai_summary ?? null : null}
    />
  </main>;
}

function App() {
  const [revision, setRevision] = useState(0);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [ingesting, setIngesting] = useState(false);
  const [ingestionError, setIngestionError] = useState<string | null>(null);
  const repositories = useResource<Repository[]>("/repos", revision);
  const repoId = selectedId ?? repositories.data?.at(-1)?.id ?? null;
  const graph = useResource<RepositoryGraph>(repoId === null ? null : `/repos/${repoId}/graph`);

  async function loadShowcase() {
    setIngesting(true);
    setIngestionError(null);
    try {
      const repo = await api<Repository>("/repos", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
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
      <h1>CodeScape</h1>
      <div className="repo-controls">
        <label htmlFor="repository">Repository</label>
        <select id="repository" value={repositories.data ? repoId ?? "" : ""}
          onChange={(event) => setSelectedId(Number(event.target.value))}
          disabled={!repositories.data?.length}>
          {!repositories.data?.length && <option value="">No repository</option>}
          {repositories.data?.map((repo) => <option key={repo.id} value={repo.id}>{repo.name} #{repo.id}</option>)}
        </select>
        <button onClick={loadShowcase} disabled={ingesting || repositories.loading || Boolean(repositories.error)}>
          {ingesting ? "Loading showcase…" : "Load payflow-core"}
        </button>
      </div>
    </header>
    {ingestionError && <p className="error-banner" role="alert">{ingestionError}</p>}
    {graph.data && repoId !== null ? <Workspace key={repoId} graph={graph.data} repoId={repoId} /> : <main className="empty-view">
      {repositories.error || graph.error ? <>
        <h2>Could not load the workspace</h2>
        <p role="alert">{repositories.error ?? graph.error}</p>
      </> : repositories.loading || graph.loading || ingesting ? <p role="status">Loading workspace…</p> : <>
        <h2>Open a repository</h2>
        <p>Load payflow-core to start exploring its dependency graph.</p>
      </>}
    </main>}
  </div>;
}

createRoot(document.getElementById("root")!).render(<StrictMode><App /></StrictMode>);
