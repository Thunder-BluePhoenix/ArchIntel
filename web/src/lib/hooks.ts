"use client";

// Data hooks (docs/03 web): useRepoStatus polls /repo-status while indexing; useIndexRepo
// kicks off indexing; useChat drives the streaming conversation.

import { useMutation, useQuery } from "@tanstack/react-query";
import { useCallback, useRef, useState } from "react";

import { api } from "@/lib/api";
import { streamChat } from "@/lib/sse";
import type { ChatMessage, Citation, RepoState, RepoStatus } from "@/lib/types";

const TERMINAL: RepoState[] = ["ready", "failed"];

/** Poll /repo-status; backs off once the repo reaches a terminal state. */
export function useRepoStatus(repoId: string | null) {
  return useQuery<RepoStatus>({
    queryKey: ["repo-status", repoId],
    queryFn: () => api.repoStatus(repoId as string),
    enabled: !!repoId,
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state && TERMINAL.includes(state) ? false : 1200;
    },
  });
}

export function useIndexRepo() {
  return useMutation({
    mutationFn: (vars: { repo_url: string; ref?: string }) =>
      api.indexRepo({ repo_url: vars.repo_url, ref: vars.ref ?? null }),
  });
}

/** Fetch a graph slice for visualization (docs/05 §5.6). */
export function useGraph(
  repoId: string,
  params: { level: string; focus?: string; depth?: number; direction?: string },
) {
  return useQuery({
    queryKey: ["repo-graph", repoId, params.level, params.focus ?? "", params.depth ?? 2, params.direction ?? "both"],
    queryFn: () =>
      api.repoGraph(repoId, {
        level: params.level,
        focus: params.focus || undefined,
        depth: params.depth,
        direction: params.direction,
      }),
    enabled: !!repoId,
  });
}

/** Fetch the repo health report (docs/17). */
export function useHealth(repoId: string) {
  return useQuery({
    queryKey: ["repo-health", repoId],
    queryFn: () => api.repoHealth(repoId),
    enabled: !!repoId,
  });
}

/** Fetch the per-repo cost report (docs/20). */
export function useRepoCost(repoId: string) {
  return useQuery({
    queryKey: ["repo-cost", repoId],
    queryFn: () => api.repoCost(repoId),
    enabled: !!repoId,
  });
}

/** Fetch ranked gaps for a repo, filtered by family/severity (docs/05 §5.5). */
export function useGaps(
  repoId: string,
  filters: { family?: string; severity?: string } = {},
) {
  return useQuery({
    queryKey: ["repo-gaps", repoId, filters.family ?? "", filters.severity ?? ""],
    queryFn: () =>
      api.repoGaps(repoId, { family: filters.family, severity: filters.severity, limit: 200 }),
    enabled: !!repoId,
  });
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  streaming?: boolean;
  error?: string;
  hole_signal?: import("@/lib/types").HoleSignal | null;
  gaps_referenced?: string[];
  commit_snippets?: string[];
  cost?: number;
  // agent-mode extras
  agentMode?: boolean;
  toolCalls?: AgentToolCall[];
  rounds?: number;
}

export interface AgentToolCall {
  tool: string;
  args: Record<string, unknown>;
  result?: string;
}

/** Chat against a single repo, or across a group when `repoGroupId` is set (docs/13).
 *  `initialTurns` seeds the conversation (used to restore from history). */
export function useChat(
  repoId: string,
  repoGroupId?: string | null,
  initialTurns: ChatTurn[] = [],
) {
  const [turns, setTurns] = useState<ChatTurn[]>(initialTurns);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const send = useCallback(
    async (message: string) => {
      if (!message.trim() || busy) return;
      const history: ChatMessage[] = turns.map((t) => ({
        role: t.role,
        content: t.content,
      }));
      setTurns((prev) => [
        ...prev,
        { role: "user", content: message },
        { role: "assistant", content: "", streaming: true },
      ]);
      setBusy(true);

      const controller = new AbortController();
      abortRef.current = controller;

      const patchLast = (patch: Partial<ChatTurn>) =>
        setTurns((prev) => {
          const next = [...prev];
          const i = next.length - 1;
          next[i] = { ...next[i], ...patch };
          return next;
        });

      try {
        await streamChat(
          repoGroupId
            ? { repo_group_id: repoGroupId, message, history }
            : { repo_id: repoId, message, history },
          {
            onCitations: (citations) => patchLast({ citations }),
            onToken: (delta) =>
              setTurns((prev) => {
                const next = [...prev];
                const i = next.length - 1;
                next[i] = { ...next[i], content: next[i].content + delta };
                return next;
              }),
            onError: (err) =>
              patchLast({
                streaming: false,
                error: err.message,
                content: err.partial ?? "",
              }),
            onDone: (resp) =>
              patchLast({
                streaming: false,
                content: resp.answer,
                citations: resp.citations,
                hole_signal: resp.hole_signal ?? null,
                gaps_referenced: resp.gaps_referenced ?? [],
                commit_snippets: resp.commit_snippets ?? [],
                cost: resp.estimated_cost_usd ?? 0,
              }),
          },
          controller.signal,
        );
      } catch (e) {
        patchLast({ streaming: false, error: (e as Error).message });
      } finally {
        setBusy(false);
        abortRef.current = null;
      }
    },
    [busy, repoId, repoGroupId, turns],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  return { turns, busy, send, stop };
}

/** Agent-mode chat — streams tool-call events then a final answer. */
export function useAgentChat(
  repoId: string,
  initialTurns: ChatTurn[] = [],
) {
  const [turns, setTurns] = useState<ChatTurn[]>(initialTurns);
  const [busy, setBusy] = useState(false);
  const abortRef = useRef<AbortController | null>(null);

  const send = useCallback(
    async (message: string, provider = "", model = "") => {
      if (!message.trim() || busy) return;
      setTurns((prev) => [
        ...prev,
        { role: "user", content: message },
        { role: "assistant", content: "", streaming: true, agentMode: true, toolCalls: [] },
      ]);
      setBusy(true);

      const controller = new AbortController();
      abortRef.current = controller;

      const patchLast = (patch: Partial<ChatTurn>) =>
        setTurns((prev) => {
          const next = [...prev];
          const i = next.length - 1;
          next[i] = { ...next[i], ...patch };
          return next;
        });

      const appendToolCall = (tc: AgentToolCall) =>
        setTurns((prev) => {
          const next = [...prev];
          const i = next.length - 1;
          const existing = next[i].toolCalls ?? [];
          next[i] = { ...next[i], toolCalls: [...existing, tc] };
          return next;
        });

      const patchLastToolResult = (tool: string, result: string) =>
        setTurns((prev) => {
          const next = [...prev];
          const i = next.length - 1;
          const toolCalls = (next[i].toolCalls ?? []).map((tc) =>
            tc.tool === tool && tc.result === undefined ? { ...tc, result } : tc
          );
          next[i] = { ...next[i], toolCalls };
          return next;
        });

      try {
        const { API_BASE } = await import("@/lib/api");
        const res = await fetch(`${API_BASE}/agent-chat`, {
          method: "POST",
          headers: { "content-type": "application/json" },
          body: JSON.stringify({ repo_id: repoId, question: message, provider, model, stream: true }),
          signal: controller.signal,
        });
        if (!res.ok || !res.body) {
          patchLast({ streaming: false, error: `Agent request failed (${res.status})` });
          return;
        }

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let answerContent = "";

        const dispatch = (raw: string) => {
          const dataLine = raw.split("\n").find((l) => l.startsWith("data:"));
          if (!dataLine) return;
          let evt: Record<string, unknown>;
          try { evt = JSON.parse(dataLine.slice(5)); } catch { return; }

          switch (evt.kind) {
            case "tool_call":
              appendToolCall({ tool: evt.tool as string, args: evt.args as Record<string, unknown> });
              break;
            case "tool_result":
              patchLastToolResult(evt.tool as string, evt.result as string);
              break;
            case "token":
              answerContent += evt.delta as string;
              patchLast({ content: answerContent });
              break;
            case "done":
              patchLast({
                streaming: false,
                content: evt.answer as string,
                rounds: evt.rounds as number,
                cost: evt.cost_usd as number,
              });
              break;
            case "error":
              patchLast({ streaming: false, error: evt.message as string });
              break;
          }
        };

        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          let sep: number;
          while ((sep = buffer.indexOf("\n\n")) !== -1) {
            const frame = buffer.slice(0, sep);
            buffer = buffer.slice(sep + 2);
            if (frame.trim()) dispatch(frame);
          }
        }
      } catch (e) {
        if ((e as Error).name !== "AbortError")
          patchLast({ streaming: false, error: (e as Error).message });
        else
          patchLast({ streaming: false });
      } finally {
        setBusy(false);
        abortRef.current = null;
      }
    },
    [busy, repoId],
  );

  const stop = useCallback(() => abortRef.current?.abort(), []);

  return { turns, busy, send, stop };
}
