export interface Repository {
  id: number;
  name: string;
  source_url: string | null;
  commit_sha: string | null;
  source_sha256: string | null;
  import_root?: string | null;
  analysis_version?: string | null;
}

export interface GraphNode {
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
  anchor_node: GraphNode | null;
  secondary_matches: GraphNode[];
  callers: Call[];
  callees: Call[];
  unresolved_touch_count: number;
  ai_summary: string | null;
}

export interface NodeDetail extends GraphNode {
  body_text: string;
  docstring: string | null;
  callers: Call[];
  callees: Call[];
  unresolved_calls: GraphEdge[];
  checkout_case: boolean;
  signature_case: boolean;
  replay?: boolean;
  reviewed_baseline?: string | null;
}

export interface RepositoryGraph {
  repo: Repository;
  nodes: GraphNode[];
  edges: GraphEdge[];
  summary: GraphSummary;
}

export interface GraphSummary {
  node_count: number;
  edge_count: number;
  nodes_by_kind: Partial<Record<GraphNode["kind"], number>>;
  edges_by_kind: Partial<Record<GraphEdge["kind"], number>>;
  calls_by_confidence: Partial<Record<GraphEdge["confidence"], number>>;
  route_count: number;
}

export type VisualNodeState =
  | "IDLE" | "FOCUSED" | "ANALYZING" | "TESTING" | "CONFIRMED_DEFECT" | "VERIFIED_FIX";

export interface BlastRadiusResponse {
  target_node: GraphNode;
  impacted_nodes_by_depth: Record<string, GraphNode[]>;
  impacted_test_callers_by_depth: Record<string, GraphNode[]>;
  affected_edges: GraphEdge[];
  affected_test_edges: GraphEdge[];
  impacted_entrypoints: (GraphNode & { entrypoint_kind: "http" | "cli" | "main"; depth: number })[];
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

export interface PatchProposal {
  verification_seq?: number;
  replay?: boolean;
  id: number;
  status: "proposed" | "verified" | "failed";
  unified_diff: string;
  replacement_code: string;
  rationale: string;
  verification_report: {
    infrastructure_error?: string;
    verification?: SandboxEvidence;
    execution?: SandboxEvidence;
    verification_error?: string;
    timeout?: string;
  } | null;
}

export interface ChaosRunReport {
  id: number;
  status: "queued" | "running" | "completed" | "failed";
  classification: RunClassification | null;
  test_code: string | null;
  blamed_node_id?: number | null;
  report: {
    baseline?: SandboxEvidence;
    reproductions?: SandboxEvidence[];
    infrastructure_error?: string;
    setup_error?: string;
    validation_error?: string | { message: string; line: number | null };
    timeout?: string;
  } | null;
  patch: PatchProposal | null;
}

export type RunClassification =
  | "INVALID_GENERATION" | "SETUP_FAILURE" | "SIGNATURE_MISMATCH" | "CONFIRMED_DEFECT"
  | "LOW_CONFIDENCE_DEFECT" | "BEHAVIORAL_ANOMALY" | "TIMEOUT" | "PASSED";
