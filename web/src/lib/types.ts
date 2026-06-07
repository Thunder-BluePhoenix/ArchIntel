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
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface ChatRequest {
  repo_id: string;
  message: string;
  history?: ChatMessage[];
  provider?: string | null;
  top_k?: number;
  stream?: boolean;
}

export interface ChatResponse {
  repo_id: string;
  answer: string;
  citations: Citation[];
  provider_used: string;
  model_used: string;
  usage: Record<string, number>;
  latency_ms: number;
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
}

export interface ApiError {
  error: { code: string; message: string; details?: Record<string, unknown> };
}
