import { useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";

import { api } from "./api";
import type { GraphSearch, SearchMode } from "./types/codescape";

const modes: Record<SearchMode, string> = {
  lexical_fallback: "Local text",
  replay: "Reviewed replay",
  live_semantic: "Live semantic",
};

export function SymbolSearch({ repoId, onResult, onSelect, demo }: {
  demo: boolean;
  repoId: number;
  onResult: (result: GraphSearch | null) => void;
  onSelect: (id: number) => void;
}) {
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

  return <section className="symbol-search" aria-label="Repository search">
    <form onSubmit={submit}>
      <label htmlFor="search-query">Search repository</label>
      <input id="search-query" type="search" value={query} maxLength={250} required
        placeholder="Ask about the code" onChange={(event) => setQuery(event.target.value)} />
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
          <button onClick={() => setResult(null)}>Dismiss results</button>
        </div>
        <p className="muted">{result.explanation}</p>
        {result.anchor_node ? <ul className="symbol-list">
          {[result.anchor_node, ...result.secondary_matches].map((node, index) => <li key={node.id}>
            <button title={node.qualified_name} onClick={() => onSelect(node.id)}>
              <span>{node.qualified_name}</span>{index === 0 && <small>Anchor</small>}
            </button>
          </li>)}
        </ul> : <p>No matching symbols</p>}
      </>}
    </div>
  </section>;
}
