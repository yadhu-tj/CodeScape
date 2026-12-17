import { Search, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { api } from "./api";
import type { GraphSearch, SearchMode } from "./types/codescape";

const modes: Record<SearchMode, string> = {
  lexical_fallback: "Local text",
  replay: "Reviewed replay",
  live_semantic: "Live semantic",
};

export function SymbolSearch({ repoId, onResult, onSelect, demo, selectedId }: {
  selectedId: number | null;
  demo: boolean;
  repoId: number;
  onResult: (result: GraphSearch | null) => void;
  onSelect: (id: number) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [query, setQuery] = useState("");
  const [mode, setMode] = useState<SearchMode | "">("");
  const [result, setResult] = useState<GraphSearch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!query.trim() || pending) return;
    const controller = new AbortController();
    request.current = controller;
    setError(null);
    setExpanded(false);
    setResult(null);
    setPending(true);
    onResult(null);
    try {
      const data = await api<GraphSearch>(`/repos/${repoId}/search`, {
        method: "POST",
        data: { query, mode: mode || undefined },
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setResult(data);
        onResult(data);
      }
    } catch (error) {
      if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "Search failed.");
    } finally {
      if (!controller.signal.aborted) setPending(false);
    }
  }

  const matches = result?.anchor_node ? [result.anchor_node, ...result.secondary_matches] : [];
  const visible = expanded ? matches : matches.slice(0, 6);
  return <section className="symbol-search" aria-label="Repository search">
    <form onSubmit={submit}>
      <label htmlFor="search-query">Search repository{demo && <small>Replay</small>}</label>
      <div className="search-field"><Search size={15} />
      <input id="search-query" type="search" value={query} maxLength={250} required
        placeholder="Search repository symbols" onChange={(event) => setQuery(event.target.value)} />
      </div>
      <div className="search-controls">
        <select value={mode} aria-label="Search mode"
          onChange={(event) => setMode(event.target.value as SearchMode | "")}>
          <option value="">Default</option>
          {Object.entries(modes).filter(([key]) => !demo || key !== "live_semantic").map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select>
        <button disabled={!query.trim() || pending}>Search</button>
      </div>
      {mode === "live_semantic" && <p className="muted">Uses the configured provider with a redacted query and source excerpts.</p>}
    </form>
    <div aria-live="polite">
      {pending && <p className="muted">Searching…</p>}
      {error && <p role="alert">{error}</p>}
      {result && <>
        <div className="search-results-heading">
          <h3>{modes[result.search_mode]}</h3>
          <button className="icon" aria-label="Dismiss results" onClick={() => { setResult(null); onResult(null); }}><X size={14} /></button>
        </div>
        <p className="muted">{result.explanation}</p>
        {matches.length > 0 && <p className="muted">Showing {visible.length} of {matches.length}</p>}
        {result.anchor_node ? <ul className="symbol-list">
          {visible.map((node, index) => <li key={node.id}>
            <button aria-current={selectedId === node.id || undefined} title={node.qualified_name} onClick={() => onSelect(node.id)}>
              <span>{node.qualified_name}</span>{index === 0 && <small>Anchor</small>}
            </button>
          </li>)}
        </ul> : <p>No matching symbols</p>}
        {matches.length > 6 && <button className="text-button" onClick={() => setExpanded(!expanded)}>
          {expanded ? "Show fewer" : `Show all ${matches.length} matches`}
        </button>}
      </>}
    </div>
  </section>;
}
