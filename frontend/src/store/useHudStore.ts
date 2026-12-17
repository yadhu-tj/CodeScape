import { useStore } from "zustand";
import { createStore } from "zustand/vanilla";

import type {
  BlastRadiusResponse, ChaosRunReport, GraphSearch, GraphSummary, PatchProposal,
  Repository, VisualNodeState,
} from "../types/codescape";

export interface CanvasController {
  flyToNode(id: number): void;
  setNodeState(id: number, state: VisualNodeState): void;
}

export type InspectorTab = "source" | "calls" | "regression";

interface HudState {
  repository: Repository;
  summary: GraphSummary;
  selectedId: number | null;
  sourceLine: number | null;
  inspectorTab: InspectorTab;
  showImpact: boolean;
  impactLoading: boolean;
  blastRadius: BlastRadiusResponse | null;
  search: GraphSearch | null;
  run: ChaosRunReport | null;
  patch: PatchProposal | null;
  testing: boolean;
  showUnresolved: boolean;
  logLines: string[];
}

const logLimit = 1000;

export function createHudStore(repository: Repository, summary: GraphSummary) {
  const store = createStore<HudState>(() => ({
    repository, summary, selectedId: null, sourceLine: null, inspectorTab: "source",
    showImpact: false, impactLoading: false, blastRadius: null, search: null, run: null, patch: null,
    testing: false, showUnresolved: true, logLines: [],
  }));
  const canvasControllerRef: { current: CanvasController | null } = { current: null };
  let timer: ReturnType<typeof setTimeout> | undefined;
  let pending: string[] = [];

  function clearLogs() {
    clearTimeout(timer);
    timer = undefined;
    pending = [];
  }

  function selectNode(id: number, sourceLine?: number | null) {
    const source = { sourceLine: sourceLine ?? null };
    const state = store.getState();
    if (state.selectedId !== id) {
      clearLogs();
      store.setState({
        ...source, selectedId: id, inspectorTab: "source", showImpact: false,
        impactLoading: false, blastRadius: null, run: null, patch: null, testing: false, logLines: [],
      });
    } else if (sourceLine !== undefined) {
      store.setState({ ...source, inspectorTab: "source" });
    } else if (state.sourceLine !== null) {
      store.setState(source);
    }
    canvasControllerRef.current?.flyToNode(id);
  }

  return Object.assign(store, {
    canvasControllerRef,
    selectNode,
    setSearch(search: GraphSearch | null) {
      if (search?.anchor_node) {
        store.setState({ search, showImpact: false, impactLoading: false, blastRadius: null });
        selectNode(search.anchor_node.id);
      } else store.setState({ search });
    },
    appendLogLines(lines: readonly string[]) {
      if (!lines.length) return;
      pending = pending.concat(lines).slice(-logLimit);
      timer ??= setTimeout(() => {
        const batch = pending;
        clearLogs();
        store.setState(({ logLines }) => ({ logLines: logLines.concat(batch).slice(-logLimit) }));
      }, 100);
    },
    clearRun() {
      clearLogs();
      store.setState({ run: null, patch: null, testing: true, logLines: [] });
    },
    dispose: clearLogs,
  });
}

export type HudStore = ReturnType<typeof createHudStore>;

export function useHudStore<T>(store: HudStore, select: (state: HudState) => T): T {
  return useStore(store, select);
}
