"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";

interface RepoRow {
  repo_id: string;
  owner: string;
  name: string;
  state: string;
  chunk_count?: number;
}

// Lists every repo already indexed on this backend, so a user can jump back into a repo they
// indexed earlier (even from a different session) without re-indexing.
export function IndexedRepoList() {
  const [repos, setRepos] = useState<RepoRow[] | null>(null);

  useEffect(() => {
    api.listRepos().then((r) => setRepos(r as RepoRow[])).catch(() => setRepos([]));
  }, []);

  if (!repos || repos.length === 0) return null;

  return (
    <div className="w-full">
      <p className="mb-2 text-xs uppercase tracking-wide text-neutral-500">
        Previously indexed
      </p>
      <ul className="divide-y divide-neutral-800 rounded-lg border border-neutral-800">
        {repos.map((r) => (
          <li key={r.repo_id}>
            <Link
              href={`/repo/${r.repo_id}`}
              className="flex items-center justify-between px-4 py-2.5 text-sm hover:bg-neutral-900"
            >
              <span className="font-mono text-neutral-200">
                {r.owner}/{r.name}
              </span>
              <span className="flex items-center gap-3 text-xs text-neutral-500">
                {r.chunk_count ? <span>{r.chunk_count} chunks</span> : null}
                <span
                  className={
                    r.state === "ready"
                      ? "rounded bg-green-500/15 px-1.5 py-0.5 text-green-300"
                      : r.state === "failed"
                        ? "rounded bg-red-500/15 px-1.5 py-0.5 text-red-300"
                        : "rounded bg-yellow-500/15 px-1.5 py-0.5 text-yellow-300"
                  }
                >
                  {r.state}
                </span>
                <span className="text-neutral-600">→</span>
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}
