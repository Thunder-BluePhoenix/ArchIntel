"use client";

// Session repos + group cache, persisted in localStorage so a multi-repo chat survives
// reloads. A "group" is created lazily the first time ≥2 repos are queried together.

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

const REPOS_KEY = "archintel.session.repos";
const GROUPS_KEY = "archintel.session.groups"; // memberKey → group_id
const SELECTED_KEY = "archintel.session.selected"; // repo_ids included in the current view

export interface SessionRepo {
  repo_id: string;
  name: string; // "owner/name"
}

function read<T>(key: string, fallback: T): T {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

function write(key: string, value: unknown) {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    /* quota / disabled */
  }
}

const memberKey = (ids: string[]) => [...ids].sort().join("|");

/** Tracks the repos available in this browser session + lazily creates groups. */
export function useSessionRepos(seed?: SessionRepo) {
  const [repos, setRepos] = useState<SessionRepo[]>([]);

  useEffect(() => {
    let initial = read<SessionRepo[]>(REPOS_KEY, []);
    if (seed && !initial.some((r) => r.repo_id === seed.repo_id)) {
      initial = [seed, ...initial];
      write(REPOS_KEY, initial);
    }
    setRepos(initial);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seed?.repo_id]);

  const addRepo = useCallback((repo: SessionRepo) => {
    setRepos((prev) => {
      if (prev.some((r) => r.repo_id === repo.repo_id)) return prev;
      const next = [...prev, repo];
      write(REPOS_KEY, next);
      return next;
    });
  }, []);

  const removeRepo = useCallback((repoId: string) => {
    setRepos((prev) => {
      const next = prev.filter((r) => r.repo_id !== repoId);
      write(REPOS_KEY, next);
      return next;
    });
  }, []);

  /** Resolve (or create + cache) a group id for a set of repo ids. */
  const groupFor = useCallback(
    async (ids: string[], label: string): Promise<string> => {
      const groups = read<Record<string, string>>(GROUPS_KEY, {});
      const key = memberKey(ids);
      if (groups[key]) return groups[key];
      const group = await api.createGroup(label, ids);
      groups[key] = group.group_id;
      write(GROUPS_KEY, groups);
      return group.group_id;
    },
    [],
  );

  return { repos, addRepo, removeRepo, groupFor };
}

// ── chat history (per workspace repo) ──
const CONV_KEY = (repoId: string) => `archintel.conversations.${repoId}`;
const MAX_CONVERSATIONS = 30;

export interface Conversation {
  id: string;
  title: string;
  turns: unknown[]; // ChatTurn[] — kept opaque here to avoid a hooks import cycle
  updated_at: number;
}

export function newConversationId(): string {
  return `c_${Date.now()}_${Math.random().toString(36).slice(2, 7)}`;
}

/** Persisted chat history for a workspace: list past conversations, restore, and save. */
export function useConversations(repoId: string) {
  const [conversations, setConversations] = useState<Conversation[]>([]);

  useEffect(() => {
    setConversations(read<Conversation[]>(CONV_KEY(repoId), []));
  }, [repoId]);

  const save = useCallback(
    (id: string, turns: unknown[]) => {
      if (turns.length === 0) return;
      setConversations((prev) => {
        const title = deriveTitle(turns);
        const rest = prev.filter((c) => c.id !== id);
        const next = [
          { id, title, turns, updated_at: Date.now() },
          ...rest,
        ].slice(0, MAX_CONVERSATIONS);
        write(CONV_KEY(repoId), next);
        return next;
      });
    },
    [repoId],
  );

  const get = useCallback(
    (id: string) => conversations.find((c) => c.id === id),
    [conversations],
  );

  return { conversations, save, get };
}

function deriveTitle(turns: unknown[]): string {
  const first = (turns as { role: string; content: string }[]).find((t) => t.role === "user");
  const text = first?.content ?? "New chat";
  return text.length > 48 ? text.slice(0, 46) + "…" : text;
}

const memberKeyOf = (ids: string[]) => [...ids].sort().join("|");

/** Shared, persisted set of repos the workspace is focused on (chat + Gaps/Graph/Health all
 *  follow it). Seeded with the repo in the URL; opening a different repo focuses it fresh. */
export function useSelection(seedId: string) {
  const [selected, setSelectedState] = useState<string[]>([seedId]);

  useEffect(() => {
    const stored = read<string[]>(SELECTED_KEY, []);
    const init = stored.length > 0 && stored.includes(seedId) ? stored : [seedId];
    setSelectedState(init);
    write(SELECTED_KEY, init);
  }, [seedId]);

  const persist = (ids: string[]) => {
    const next = ids.length ? ids : [seedId];
    setSelectedState(next);
    write(SELECTED_KEY, next);
  };

  const toggle = (id: string) =>
    setSelectedState((prev) => {
      const next = prev.includes(id)
        ? prev.length > 1
          ? prev.filter((x) => x !== id)
          : prev // keep at least one selected
        : [...prev, id];
      write(SELECTED_KEY, next);
      return next;
    });

  return { selected, toggle, setSelected: persist, memberKeyOf };
}
