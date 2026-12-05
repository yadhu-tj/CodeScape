import { useEffect, useState } from "react";

const base = import.meta.env.VITE_API_BASE_URL ?? "";

export interface Repository {
  id: number;
  name: string;
}

export interface SymbolNode {
  id: number;
  qualified_name: string;
  kind: "file" | "class" | "function";
  file_path: string;
  route_path: string | null;
  signature: string | null;
  start_line: number;
  end_line: number;
  complexity: number;
}

export interface GraphEdge {
  id: number;
  src_node_id: number;
  dst_node_id: number | null;
  kind: "calls" | "imports" | "inherits";
  confidence: "confirmed" | "probable" | "unresolved";
  call_site_line: number | null;
  raw_callee_expr: string | null;
}

export interface Call extends GraphEdge {
  node_id: number;
  qualified_name: string;
}

export type SearchMode = "live_semantic" | "lexical_fallback" | "replay";

export interface GraphSearch {
  search_mode: SearchMode;
  explanation: string;
  anchor_node: SymbolNode | null;
  secondary_matches: SymbolNode[];
  callers: Call[];
  callees: Call[];
  unresolved_touch_count: number;
  ai_summary: string | null;
}

export interface NodeDetail extends SymbolNode {
  body_text: string;
  docstring: string | null;
  callers: Call[];
  callees: Call[];
  unresolved_calls: GraphEdge[];
  checkout_case: boolean;
  signature_case: boolean;
}

export interface RepositoryGraph {
  nodes: SymbolNode[];
  edges: GraphEdge[];
}

export interface BlastRadius {
  target_node: SymbolNode;
  impacted_nodes_by_depth: Record<string, SymbolNode[]>;
  impacted_test_callers_by_depth: Record<string, SymbolNode[]>;
  affected_edges: GraphEdge[];
  affected_test_edges: GraphEdge[];
  impacted_entrypoints: (SymbolNode & { entrypoint_kind: "http" | "cli" | "main"; depth: number })[];
  unresolved_touch_count: number;
  completeness_note: string;
}

export interface SandboxEvidence {
  infrastructure_error?: string;
  container_exit_code?: number;
  output?: string;
  stderr?: string;
  pytest?: {
    phases: { node_id: string; phase: string; outcome: string }[];
  };
}

export interface CheckoutPatch {
  id: number;
  status: "proposed" | "verified" | "failed";
  unified_diff: string;
  rationale: string;
  verification_report: {
    infrastructure_error?: string;
    verification?: SandboxEvidence;
    execution?: SandboxEvidence;
    verification_error?: string;
    timeout?: string;
  } | null;
}

export interface CheckoutRun {
  id: number;
  status: string;
  classification: string | null;
  test_code: string | null;
  report: {
    baseline?: SandboxEvidence;
    reproductions?: SandboxEvidence[];
    infrastructure_error?: string;
    setup_error?: string;
    validation_error?: string | { message: string; line: number | null };
    timeout?: string;
  } | null;
  patch: CheckoutPatch | null;
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(apiUrl(path), init);
  if (!response.headers.get("content-type")?.includes("application/json")) {
    throw new Error("CodeScape API is unavailable.");
  }
  const body = await response.json() as { success: boolean; data: T; message: string };
  if (!response.ok || !body.success) throw new Error(body.message || "The request failed.");
  return body.data;
}

export function apiUrl(path: string) {
  return base + "/api/v1" + path;
}

type Resource<T> = { data: T | null; error: string | null; loading: boolean };

export function useResource<T>(path: string | null, revision = 0): Resource<T> {
  const [result, setResult] = useState<(Resource<T> & { path: string; revision: number }) | null>(null);
  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    api<T>(path, { signal: controller.signal }).then(
      (data) => {
        if (!controller.signal.aborted) {
          setResult({ path, revision, data, error: null, loading: false });
        }
      },
      (error: Error) => {
        if (!controller.signal.aborted) {
          setResult({ path, revision, data: null, error: error.message, loading: false });
        }
      },
    );
    return () => controller.abort();
  }, [path, revision]);
  if (result && result.path === path && result.revision === revision) return result;
  return { data: null, error: null, loading: path !== null };
}
