// API contract types (mirror of shared/ts; the backend is the source of truth, docs/04).

export type RepoState =
  | "queued" | "cloning" | "parsing" | "chunking" | "graphing"
  | "embedding" | "detecting_gaps" | "ready" | "failed";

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
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface ChatResponse {
  repo_id: string;
  answer: string;
  citations: Citation[];
  provider_used: string;
  model_used: string;
  estimated_cost_usd: number;
}

export type ChatStreamEvent =
  | { event: "citations"; data: Citation[] }
  | { event: "token"; data: { delta: string } }
  | { event: "error"; data: { message: string; partial?: string } }
  | { event: "done"; data: ChatResponse };

export interface RepoRef {
  owner: string;
  name: string;
  ref?: string | null;
  isPr: boolean;
  prUrl?: string | null;
  url: string;
}

// ── Diff-aware chat (docs/16) ──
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

export interface Gap {
  gap_id: string;
  type: string;
  family: string;
  severity: string;
  title: string;
}

export interface GapDelta {
  introduced: Gap[];
  resolved: Gap[];
}

export interface DiffCitation extends Citation {
  change_status: ChangeStatus;
}

export interface DiffChatResponse {
  repo_id: string;
  answer: string;
  citations: DiffCitation[];
  diff_stats: DiffStats;
  blast_radius: BlastRadius;
  gap_delta: GapDelta;
  estimated_cost_usd: number;
}
