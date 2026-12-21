import Dexie, { type Table } from "dexie";
import { useEffect, useState, type Dispatch, type SetStateAction } from "react";

import { api, ApiError, apiUrl } from "../api";
import type { RepositoryGraph } from "../types/codescape";

interface GraphSnapshot {
  backend: string;
  repo_id: number;
  timestamp: number;
  graph: RepositoryGraph;
}

const backend = new URL(apiUrl("/repos"), window.location.href).href;
const db = new Dexie("codescape-graphs");
db.version(1).stores({ snapshots: "backend" });
const snapshots: Table<GraphSnapshot, string> = db.table("snapshots");

export async function forgetSnapshot(repoId: number) {
  await db.transaction("rw", snapshots, async () => {
    if ((await snapshots.get(backend))?.repo_id === repoId) await snapshots.delete(backend);
  });
}

export function useLastGraphSnapshot() {
  const [snapshot, setSnapshot] = useState<GraphSnapshot | null>(null);
  const [restoring, setRestoring] = useState(true);
  useEffect(() => {
    let active = true;
    snapshots.get(backend).then((saved) => {
      if (active && saved) setSnapshot((current) => current ?? saved);
    }).catch(() => { /* The graph API remains available without browser storage. */ })
      .finally(() => { if (active) setRestoring(false); });
    return () => { active = false; };
  }, []);
  return { snapshot, setSnapshot, restoring };
}

export function useGraphSnapshot(
  repoId: number | null,
  snapshot: GraphSnapshot | null,
  setSnapshot: Dispatch<SetStateAction<GraphSnapshot | null>>,
) {
  const [response, setResponse] = useState<{ repoId: number; error?: ApiError } | null>(null);

  useEffect(() => {
    if (repoId === null) return;
    const controller = new AbortController();
    const timestamp = Date.now();
    api<RepositoryGraph>(`/repos/${repoId}/graph`, { signal: controller.signal }).then((graph) => {
      if (controller.signal.aborted) return;
      const saved = { backend, repo_id: repoId, timestamp, graph };
      setSnapshot((current) => current?.repo_id === repoId &&
        JSON.stringify(current.graph) === JSON.stringify(graph) ? { ...saved, graph: current.graph } : saved);
      setResponse({ repoId });
      void db.transaction("rw", snapshots, async () => {
        const current = await snapshots.get(backend);
        if (!current || current.timestamp <= timestamp) await snapshots.put(saved);
      }).catch(() => { /* A storage failure does not invalidate a live graph. */ });
    }, (error: ApiError) => {
      if (!controller.signal.aborted) setResponse({ repoId, error });
    });
    return () => controller.abort();
  }, [repoId, setSnapshot]);

  const result = response?.repoId === repoId ? response : null;
  const graph = snapshot?.repo_id === repoId && result?.error?.status !== 404 ? snapshot.graph : null;
  return {
    graph,
    error: result?.error?.message,
    cached: Boolean(graph && (!result || result.error)),
    loading: repoId !== null && !result,
  };
}
