// Typed client over the FastAPI backend (called directly; extensions can't proxy).

import { apiBase } from "@/lib/config";
import type { ChatResponse, DiffChatResponse, IndexResponse, RepoStatus } from "@/lib/types";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const base = await apiBase();
  const res = await fetch(`${base}${path}`, {
    ...init,
    headers: { "content-type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = body?.error?.message ?? msg;
    } catch {
      /* non-JSON */
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

export const api = {
  indexRepo(repoUrl: string, ref?: string | null): Promise<IndexResponse> {
    return req<IndexResponse>("/index-repo", {
      method: "POST",
      body: JSON.stringify({ repo_url: repoUrl, ref: ref ?? null }),
    });
  },
  repoStatus(repoId: string): Promise<RepoStatus> {
    return req<RepoStatus>(`/repo-status/${encodeURIComponent(repoId)}`);
  },
  chat(repoId: string, message: string): Promise<ChatResponse> {
    return req<ChatResponse>("/chat", {
      method: "POST",
      body: JSON.stringify({ repo_id: repoId, message, stream: false }),
    });
  },
  diffChat(repoId: string, message: string, prUrl: string): Promise<DiffChatResponse> {
    return req<DiffChatResponse>("/diff-chat", {
      method: "POST",
      body: JSON.stringify({ repo_id: repoId, message, pr_url: prUrl }),
    });
  },
  async healthz(): Promise<boolean> {
    try {
      const base = await apiBase();
      const res = await fetch(`${base}/healthz`, { signal: AbortSignal.timeout(2500) });
      return res.ok;
    } catch {
      return false;
    }
  },
};
