"use client";

// Session repos + group cache, persisted in localStorage so a multi-repo chat survives
// reloads. A "group" is created lazily the first time ≥2 repos are queried together.

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

const REPOS_KEY = "archintel.session.repos";
const GROUPS_KEY = "archintel.session.groups"; // memberKey → group_id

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
