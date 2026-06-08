// Side-panel session state machine (docs/15 §15.3–15.4): detect the current repo from
// chrome.storage, probe backend reachability, auto-index (reusing a READY repo), and poll
// to ready. Falls back to the IndexedDB cache when the backend is unreachable.

import { useEffect, useRef, useState } from "react";

import { api } from "@/lib/api";
import { getStatus, putStatus } from "@/lib/db";
import type { RepoRef, RepoState } from "@/lib/types";

export type SessionState =
  | "loading" | "no-repo" | "offline" | "indexing" | "ready" | "failed";

export interface Session {
  repo: RepoRef | null;
  repoId: string | null;
  state: SessionState;
  detail: string;
  reachable: boolean;
  cachedStale: boolean; // showing cached data because the backend is unreachable
  refresh: () => void;
}

const TERMINAL: RepoState[] = ["ready", "failed"];

export function useSession(): Session {
  const [repo, setRepo] = useState<RepoRef | null>(null);
  const [repoId, setRepoId] = useState<string | null>(null);
  const [state, setState] = useState<SessionState>("loading");
  const [detail, setDetail] = useState("");
  const [reachable, setReachable] = useState(true);
  const [cachedStale, setCachedStale] = useState(false);
  const [nonce, setNonce] = useState(0);
  const runId = useRef(0);

  // track the current repo from the content script (via chrome.storage)
  useEffect(() => {
    chrome.storage.local.get("currentRepo").then((r) => setRepo((r.currentRepo as RepoRef) ?? null));
    const onChange = (changes: Record<string, chrome.storage.StorageChange>, area: string) => {
      if (area === "local" && changes.currentRepo) {
        setRepo((changes.currentRepo.newValue as RepoRef) ?? null);
      }
    };
    chrome.storage.onChanged.addListener(onChange);
    return () => chrome.storage.onChanged.removeListener(onChange);
  }, []);

  // run the session whenever the repo (or a manual refresh) changes
  useEffect(() => {
    const id = ++runId.current;
    const alive = () => id === runId.current;

    (async () => {
      if (!repo) {
        setState("no-repo");
        return;
      }
      setState("loading");
      setCachedStale(false);
      const up = await api.healthz();
      if (!alive()) return;
      setReachable(up);

      if (!up) {
        // degraded: show last known status from cache
        const cached = await getStatus(repoKey(repo));
        if (!alive()) return;
        setCachedStale(true);
        setRepoId(cached?.status.repo_id ?? null);
        setState(cached?.status.state === "ready" ? "ready" : "offline");
        setDetail(cached ? "Backend offline — showing cached data." : "Backend offline.");
        return;
      }

      try {
        setState("indexing");
        setDetail("starting…");
        const res = await api.indexRepo(repo.url, repo.ref ?? null);
        if (!alive()) return;
        setRepoId(res.repo_id);
        // poll status to ready
        for (;;) {
          if (!alive()) return;
          const st = await api.repoStatus(res.repo_id);
          if (!alive()) return;
          await putStatus(repoKey(repo), st);
          if (st.state === "failed") {
            setState("failed");
            setDetail(st.error ?? "indexing failed");
            return;
          }
          if (st.state === "ready") {
            setState("ready");
            setDetail("");
            return;
          }
          setDetail(st.step_detail ?? st.state);
          if (TERMINAL.includes(st.state)) return;
          await sleep(1200);
        }
      } catch (e) {
        if (alive()) {
          setState("failed");
          setDetail((e as Error).message);
        }
      }
    })();

    return () => {
      runId.current++; // invalidate in-flight loop on repo change/unmount
    };
  }, [repo, nonce]);

  return {
    repo, repoId, state, detail, reachable, cachedStale,
    refresh: () => setNonce((n) => n + 1),
  };
}

export function repoKey(repo: RepoRef): string {
  return `${repo.owner}/${repo.name}`;
}

function sleep(ms: number): Promise<void> {
  return new Promise((r) => setTimeout(r, ms));
}
