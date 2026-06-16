// Typed client over the FastAPI surface (docs/05). Same-origin in dev via the Next
// rewrite proxy (next.config.mjs); set NEXT_PUBLIC_API_URL for production.

import type {
  AgentProvidersResponse,
  ChatRequest,
  ChatResponse,
  ChunkView,
  CostSummary,
  DiffChatRequest,
  DiffChatResponse,
  GapsResponse,
  GraphQueryResult,
  GraphSlice,
  GroupGaps,
  GroupGraph,
  HealthReport,
  HistoryResponse,
  IndexRequest,
  IndexResponse,
  IntegrationStatus,
  IntegrationsStatus,
  ProvidersInfo,
  RepoCostReport,
  RepoGroup,
  RepoStatus,
} from "@/lib/types";

const BASE = "/api/v1";

export class ApiClientError extends Error {
  code: string;
  status: number;
  constructor(status: number, code: string, message: string) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let code = "http_error";
    let message = res.statusText;
    try {
      const body = await res.json();
      if (body?.error) {
        code = body.error.code ?? code;
        message = body.error.message ?? message;
      }
    } catch {
      /* non-JSON error body */
    }
    throw new ApiClientError(res.status, code, message);
  }
  return (await res.json()) as T;
}

export const api = {
  indexRepo(body: IndexRequest): Promise<IndexResponse> {
    return request<IndexResponse>("/index-repo", {
      method: "POST",
      body: JSON.stringify(body),
    });
  },

  repoStatus(repoId: string): Promise<RepoStatus> {
    return request<RepoStatus>(`/repo-status/${encodeURIComponent(repoId)}`);
  },

  getChunk(repoId: string, chunkId: string): Promise<ChunkView> {
    return request<ChunkView>(
      `/chunks/${encodeURIComponent(repoId)}/${encodeURIComponent(chunkId)}`,
    );
  },

  repoHealth(repoId: string): Promise<HealthReport> {
    return request<HealthReport>(`/repo-health/${encodeURIComponent(repoId)}`);
  },

  repoCost(repoId: string): Promise<RepoCostReport> {
    return request<RepoCostReport>(`/cost/repo/${encodeURIComponent(repoId)}`);
  },

  // Global spend summary (docs/20 §20.4)
  costSummary(): Promise<CostSummary> {
    return request<CostSummary>("/cost/summary");
  },

  // Configured LLM/embedding providers + capabilities (Phase 7)
  providers(): Promise<ProvidersInfo> {
    return request<ProvidersInfo>("/providers");
  },

  // PR / diff-aware review (docs/16). Non-streaming.
  diffChat(body: DiffChatRequest): Promise<DiffChatResponse> {
    return request<DiffChatResponse>("/diff-chat", {
      method: "POST",
      body: JSON.stringify({ ...body, stream: false }),
    });
  },

  // SVG health badge URL for embedding in an <img> (docs/17 §17.4)
  repoHealthBadgeUrl(repoId: string): string {
    return `${BASE}/repo-health/${encodeURIComponent(repoId)}/badge`;
  },

  graphQuery(repoId: string, question: string, confirm = false): Promise<GraphQueryResult> {
    return request<GraphQueryResult>("/graph-query", {
      method: "POST",
      body: JSON.stringify({ repo_id: repoId, question, confirm }),
    });
  },

  listRepos(): Promise<{ repo_id: string; owner: string; name: string; state: string }[]> {
    return request("/repos");
  },

  createGroup(name: string, memberRepoIds: string[]): Promise<RepoGroup> {
    return request<RepoGroup>("/repo-groups", {
      method: "POST",
      body: JSON.stringify({ name, member_repo_ids: memberRepoIds }),
    });
  },

  listGroups(): Promise<RepoGroup[]> {
    return request<RepoGroup[]>("/repo-groups");
  },

  getGroup(groupId: string): Promise<RepoGroup> {
    return request<RepoGroup>(`/repo-groups/${encodeURIComponent(groupId)}`);
  },

  addGroupMember(groupId: string, repoId: string): Promise<RepoGroup> {
    return request<RepoGroup>(`/repo-groups/${encodeURIComponent(groupId)}/members`, {
      method: "POST",
      body: JSON.stringify({ repo_id: repoId }),
    });
  },

  removeGroupMember(groupId: string, repoId: string): Promise<RepoGroup> {
    return request<RepoGroup>(
      `/repo-groups/${encodeURIComponent(groupId)}/members/${encodeURIComponent(repoId)}`,
      { method: "DELETE" },
    );
  },

  repoGroupGraph(groupId: string): Promise<GroupGraph> {
    return request<GroupGraph>(`/repo-groups/${encodeURIComponent(groupId)}/graph`);
  },

  repoGroupGaps(groupId: string): Promise<GroupGaps> {
    return request<GroupGaps>(`/repo-groups/${encodeURIComponent(groupId)}/gaps`);
  },

  repoGraph(
    repoId: string,
    params: { level?: string; focus?: string; depth?: number; direction?: string; maxNodes?: number } = {},
  ): Promise<GraphSlice> {
    const qs = new URLSearchParams();
    qs.set("level", params.level ?? "module");
    if (params.focus) qs.set("focus", params.focus);
    if (params.depth) qs.set("depth", String(params.depth));
    if (params.direction) qs.set("direction", params.direction);
    qs.set("max_nodes", String(params.maxNodes ?? 400));
    return request<GraphSlice>(`/repo-graph/${encodeURIComponent(repoId)}?${qs.toString()}`);
  },

  repoGaps(
    repoId: string,
    params: { family?: string; severity?: string; sort?: string; limit?: number; chunkId?: string } = {},
  ): Promise<GapsResponse> {
    const qs = new URLSearchParams();
    if (params.family) qs.set("family", params.family);
    if (params.severity) qs.set("severity", params.severity);
    if (params.chunkId) qs.set("chunk_id", params.chunkId);
    if (params.sort) qs.set("sort", params.sort);
    qs.set("limit", String(params.limit ?? 100));
    return request<GapsResponse>(`/repo-gaps/${encodeURIComponent(repoId)}?${qs.toString()}`);
  },

  // Non-streaming chat (the streaming path lives in lib/sse.ts).
  chat(body: ChatRequest): Promise<ChatResponse> {
    return request<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({ ...body, stream: false }),
    });
  },

  // Per-repo webhook secret management (docs/18 §18.3)
  getWebhookSecretStatus(repoId: string): Promise<{ repo_id: string; has_secret: boolean }> {
    return request(`/repos/${encodeURIComponent(repoId)}/webhook-secret`);
  },

  setWebhookSecret(repoId: string, secret: string): Promise<{ repo_id: string; has_secret: boolean }> {
    return request(`/repos/${encodeURIComponent(repoId)}/webhook-secret`, {
      method: "PUT",
      body: JSON.stringify({ secret }),
    });
  },

  deleteWebhookSecret(repoId: string): Promise<{ ok: boolean }> {
    return request(`/repos/${encodeURIComponent(repoId)}/webhook-secret`, {
      method: "DELETE",
    });
  },

  // External integrations (GitHub, Linear, etc.)
  listIntegrations(): Promise<IntegrationsStatus> {
    return request<IntegrationsStatus>("/settings/integrations");
  },

  setIntegration(name: string, token: string): Promise<IntegrationStatus> {
    return request<IntegrationStatus>(`/settings/integrations/${encodeURIComponent(name)}`, {
      method: "PUT",
      body: JSON.stringify({ token }),
    });
  },

  deleteIntegration(name: string): Promise<IntegrationStatus> {
    return request<IntegrationStatus>(`/settings/integrations/${encodeURIComponent(name)}`, {
      method: "DELETE",
    });
  },

  // Agent providers (doc 31)
  agentProviders(): Promise<AgentProvidersResponse> {
    return request<AgentProvidersResponse>("/agent/providers");
  },

  // Commit history (Layer 3 — Historical)
  repoHistory(
    repoId: string,
    params: { keyword?: string; file?: string; limit?: number } = {},
  ): Promise<HistoryResponse> {
    const qs = new URLSearchParams();
    if (params.keyword) qs.set("keyword", params.keyword);
    if (params.file) qs.set("file", params.file);
    qs.set("limit", String(params.limit ?? 50));
    return request<HistoryResponse>(`/repos/${encodeURIComponent(repoId)}/history?${qs.toString()}`);
  },
};

export { BASE as API_BASE };
