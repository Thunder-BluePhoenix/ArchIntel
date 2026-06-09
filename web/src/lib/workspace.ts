"use client";

// Per-page workspace state shared by the chat + the Gaps/Graph/Health tabs: which repos are
// in scope (selection), their friendly names, and the lazily-created group for ≥2 repos.
// Called once per page; the selector bar and the tab content both read this one instance, so
// toggling a repo live-updates the view. Selection persists in localStorage (session.ts).

import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useSelection, useSessionRepos, type SessionRepo } from "@/lib/session";

export interface WorkspaceState {
  repoId: string;
  repos: SessionRepo[];
  selected: string[];
  multi: boolean;
  groupId: string | null;
  toggle: (id: string) => void;
  addRepo: (r: SessionRepo) => void;
  nameOf: (id: string) => string;
}

export function useWorkspaceState(repoId: string): WorkspaceState {
  const seed: SessionRepo = { repo_id: repoId, name: repoId.slice(0, 8) };
  const { repos, addRepo, groupFor } = useSessionRepos(seed);
  const { selected, toggle } = useSelection(repoId);
  const [names, setNames] = useState<Record<string, string>>({});
  const [groupId, setGroupId] = useState<string | null>(null);

  useEffect(() => {
    api
      .listRepos()
      .then((rs) =>
        setNames(Object.fromEntries(rs.map((r) => [r.repo_id, `${r.owner}/${r.name}`]))),
      )
      .catch(() => {});
  }, [repos.length]);

  useEffect(() => {
    if (selected.length >= 2) {
      const label = selected.map((id) => names[id] ?? id.slice(0, 6)).join(" + ");
      groupFor(selected, label).then(setGroupId).catch(() => setGroupId(null));
    } else {
      setGroupId(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selected.join("|")]);

  const nameOf = (id: string) =>
    names[id] ?? repos.find((r) => r.repo_id === id)?.name ?? id.slice(0, 8);

  return {
    repoId,
    repos,
    selected,
    multi: selected.length >= 2 && !!groupId,
    groupId,
    toggle,
    addRepo,
    nameOf,
  };
}
