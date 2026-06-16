// API contract types for the web client.
//
// SOURCE OF TRUTH: shared/ts/models.ts, generated from the FastAPI app by
// `scripts/gen_types.py` (docs/24 §5). These are kept in sync with the backend; the CI
// drift check (`python scripts/gen_types.py --check`) fails if the backend contract
// changes. This file mirrors the subset the web app consumes.

export type RepoState =
  | "queued"
  | "cloning"
  | "parsing"
  | "chunking"
  | "graphing"
  | "embedding"
  | "detecting_gaps"
  | "ready"
  | "failed";

export interface IndexRequest {
  repo_url: string;
  ref?: string | null;
  force_reindex?: boolean;
}

export interface IndexResponse {
  repo_id: string;
  state: RepoState;
  job_id: string;
  poll_url: string;
}

export interface RepoStatus {
  repo_id: string;
  state: RepoState;
  progress: number;
  step_detail?: string | null;
  chunk_count: number;
  error?: string | null;
}

export interface Citation {
  chunk_id: string;
  file: string;
  start_line: number;
  end_line: number;
  symbol_path: string;
  score: number;
  via?: "vector" | "graph" | "gap";
  repo_id?: string | null;
  repo_name?: string | null;
}

// ── Multi-repo groups (docs/13) ──
export interface RepoGroup {
  group_id: string;
  name: string;
  embedding_model: string;
  member_repo_ids: string[];
  created_at: number;
}

export interface CrossRepoEdge {
  source_repo_id: string;
  target_repo_id: string;
  kind: string;
  confidence: number;
  evidence: string;
}

export interface GroupGraph {
  group_id: string;
  repos: { repo_id: string; name: string; node_count: number }[];
  cross_repo_edges: CrossRepoEdge[];
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface ChatRequest {
  repo_id?: string;
  repo_group_id?: string | null;
  message: string;
  history?: ChatMessage[];
  provider?: string | null;
  top_k?: number;
  stream?: boolean;
}

// Retrieval-confidence hole signal (docs/09 §9.3)
export interface HoleSignal {
  kind: "likely_absent" | "underdeveloped";
  best_sim: number;
  mean_sim: number;
  confidence: "high" | "medium";
}

export interface ChatResponse {
  repo_id: string;
  answer: string;
  citations: Citation[];
  provider_used: string;
  model_used: string;
  usage: Record<string, number>;
  latency_ms: number;
  hole_signal?: HoleSignal | null;
  gaps_referenced?: string[];
  estimated_cost_usd?: number;
  commit_snippets?: string[];
}

// ── Commit history (Layer 3 — Historical) ──
export interface CommitOut {
  sha: string;
  author: string | null;
  ts: number | null;
  message: string;
  files: string[];
}

export interface HistoryResponse {
  repo_id: string;
  total: number;
  commits: CommitOut[];
}

// SSE event payloads emitted by POST /chat?stream=true (docs/05 §5.3).
export type ChatStreamEvent =
  | { event: "citations"; data: Citation[] }
  | { event: "token"; data: { delta: string } }
  | { event: "error"; data: { message: string; partial?: string; type?: string } }
  | { event: "done"; data: ChatResponse };

export interface ChunkView {
  chunk_id: string;
  repo_id: string;
  file: string;
  symbol_path: string;
  type: string;
  language: string;
  start_line: number;
  end_line: number;
  code: string;
  churn_count?: number | null;
  last_author?: string | null;
}

// ── Gaps (negative retrieval, docs/04 §4.3) ──
export type GapFamily = "coverage" | "consistency" | "staleness" | "optimization" | "infrastructure";
export type Severity = "info" | "low" | "medium" | "high" | "critical";

export interface GapEvidence {
  chunk_id: string;
  file: string;
  start_line: number;
  end_line: number;
  snippet?: string | null;
  related_chunk_id?: string | null;
}

export interface Gap {
  gap_id: string;
  repo_id: string;
  type: string;
  family: GapFamily;
  severity: Severity;
  score: number;
  title: string;
  detail: string;
  suggestion?: string | null;
  primary_chunk_id: string;
  evidence: GapEvidence[];
  first_seen_at?: number | null;   // unix timestamp when this gap was first detected
}

export interface GapsResponse {
  repo_id: string;
  total: number;
  counts_by_family: Record<string, number>;
  counts_by_severity: Record<string, number>;
  gaps: Gap[];
  gaps_computed_at?: number | null;
  gaps_commit_sha?: string | null;
  index_age_days?: number | null;
  stale: boolean;
  freshness_note?: string | null;
}

// ── Health score (docs/17) ──
export interface SubScores {
  test_coverage?: number | null;
  doc_coverage?: number | null;
  staleness?: number | null;
  dead_code?: number | null;
}

export interface HealthTrendPoint {
  computed_at: number;
  commit_sha?: string | null;
  overall?: number | null;
}

export interface HealthDragger {
  gap_id: string;
  type: string;
  severity: Severity;
  score: number;
  title: string;
  file?: string | null;
  start_line?: number | null;
  end_line?: number | null;
}

export interface HealthReport {
  repo_id: string;
  overall?: number | null;
  sub_scores: SubScores;
  computed_at?: number | null;
  commit_sha?: string | null;
  staleness_confidence: string;
  trend: HealthTrendPoint[];
  draggers: Record<string, HealthDragger[]>;
}

// ── Graph (architecture visualization, docs/04 §4.4) ──
export interface GraphNode {
  id: string;
  name: string;
  symbol_path: string;
  file: string;
  type: string;
  language?: string;
  is_exported?: boolean;
  is_entrypoint?: boolean;
  has_test?: boolean;
  in_degree?: number;
  out_degree?: number;
  centrality?: number;
  module?: string | null;
  // client-only: groups nodes into a per-repo compound box in the multi-repo canvas
  group?: string;
  groupLabel?: string;
}

export interface GraphEdge {
  source: string;
  target: string;
  kind?: string;
  confidence?: number;
  external?: boolean;
  weight?: number;
}

export interface GraphSlice {
  repo_id: string;
  level: "symbol" | "module";
  focus?: string | null;
  depth?: number | null;
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
  stats: Record<string, number>;
}

// ── NL graph queries (docs/19) ──
export interface GraphQueryInterpretation {
  intent: "DEPENDENCY" | "CALLEES" | "CENTRALITY" | "SUBGRAPH" | "FULL";
  focus: string | null;
  direction: "in" | "out" | "both";
  depth: number;
  level: "symbol" | "module";
  confidence: number;
  alternatives: string[];
  needs_confirmation: boolean;
}

export interface GraphQueryResult {
  interpretation: GraphQueryInterpretation;
  slice: GraphSlice | null;
}

// ── Cost (docs/20) ──
export interface CostBucket {
  key: string;
  usd: number;
  local: boolean;
}

export interface RepoCostReport {
  repo_id: string;
  total_usd: number;
  index_cost_usd: number;
  by_operation: CostBucket[];
  embed_tokens: number;
  llm_prompt_tokens: number;
  llm_completion_tokens: number;
}

// ── External integrations (GitHub, Linear, etc.) ──
export interface IntegrationsStatus {
  configured: string[];
  supported: string[];
}

export interface IntegrationStatus {
  name: string;
  configured: boolean;
}

// ── Providers (GET /providers, Phase 7) ──
export interface ProviderCapabilities {
  streaming: boolean;
  tools: boolean;
  vision: boolean;
  context_window: number;
  max_output_tokens: number;
}
export interface ProviderInfo {
  name: string;
  model: string;
  configured: boolean;
  capabilities: ProviderCapabilities;
}
export interface ProvidersInfo {
  active: string[];
  embedder: string;
  providers: ProviderInfo[];
}

// ── Cost summary (GET /cost/summary, docs/20) ──
export interface CostSummary {
  total_usd: number;
  period: string;
  by_repo: CostBucket[];
  by_provider: CostBucket[];
  by_operation: CostBucket[];
}

// ── Group gaps (GET /repo-groups/{id}/gaps, docs/13 §13.5) ──
export interface GroupGaps {
  group_id: string;
  per_repo: { repo_id: string; name: string; total: number; by_severity: Record<string, number> }[];
  cross_service: string[];
}

// ── Diff-aware / PR-review chat (POST /diff-chat, docs/16) ──
export type ChangeStatus = "added" | "changed" | "deleted" | "unchanged";
export interface DiffStats {
  files_changed: number;
  additions: number;
  deletions: number;
}
export interface BlastRadius {
  direct_callers: string[];
  indirect_callers: string[];
  untested_callers: string[];
  summary: string;
}
export interface GapDelta {
  introduced: Gap[];
  resolved: Gap[];
}
export interface DiffCitation extends Citation {
  change_status: ChangeStatus;
}
export interface DiffChatRequest {
  repo_id: string;
  message: string;
  diff?: string | null;
  base?: string | null;
  head?: string | null;
  pr_url?: string | null;
  top_k?: number;
  stream?: boolean;
}
export interface DiffChatResponse {
  repo_id: string;
  answer: string;
  citations: DiffCitation[];
  diff_stats: DiffStats;
  blast_radius: BlastRadius;
  gap_delta: GapDelta;
  provider_used: string;
  model_used: string;
  estimated_cost_usd: number;
}

export interface ApiError {
  error: { code: string; message: string; details?: Record<string, unknown> };
}

export interface AgentProviderInfo {
  name: string;
  model: string;
  configured: boolean;
}

export interface AgentProvidersResponse {
  default_provider: string;
  providers: AgentProviderInfo[];
}
