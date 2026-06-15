"use client";

import Link from "next/link";
import { useState } from "react";

import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api } from "@/lib/api";
import type { CommitOut } from "@/lib/types";
import { useQuery } from "@tanstack/react-query";

export default function HistoryPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;
  const [keyword, setKeyword] = useState("");
  const [inputValue, setInputValue] = useState("");

  const { data: integrations } = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api.listIntegrations(),
  });
  const githubConnected = integrations?.configured.includes("github") ?? false;

  const { data, isLoading, error } = useQuery({
    queryKey: ["history", repoId, keyword],
    queryFn: () => api.repoHistory(repoId, { keyword: keyword || undefined, limit: 50 }),
  });

  function handleSearch(e: React.FormEvent) {
    e.preventDefault();
    setKeyword(inputValue.trim());
  }

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <div className="flex-1 overflow-y-auto px-6 py-4">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-lg font-semibold text-neutral-100">Commit History</h2>
          <form onSubmit={handleSearch} className="flex items-center gap-2">
            <input
              type="text"
              value={inputValue}
              onChange={(e) => setInputValue(e.target.value)}
              placeholder="Search commit messages…"
              className="w-64 rounded-md border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-sm text-neutral-100 placeholder-neutral-500 focus:border-neutral-500 focus:outline-none"
            />
            <button
              type="submit"
              className="rounded-md bg-neutral-800 px-3 py-1.5 text-sm text-neutral-200 hover:bg-neutral-700"
            >
              Search
            </button>
            {keyword && (
              <button
                type="button"
                onClick={() => { setKeyword(""); setInputValue(""); }}
                className="text-sm text-neutral-500 hover:text-neutral-300"
              >
                Clear
              </button>
            )}
          </form>
        </div>

        {isLoading && <p className="text-neutral-500">Loading commit history…</p>}
        {error && <p className="text-red-400">Failed to load history.</p>}
        {!githubConnected && (
          <div className="mb-4 rounded-md border border-neutral-800 bg-neutral-900/40 px-4 py-3 text-sm text-neutral-500">
            <span className="font-medium text-neutral-400">GitHub not connected.</span>{" "}
            Connect a GitHub token in{" "}
            <Link
              href={`/repo/${repoId}/settings`}
              className="text-neutral-300 underline hover:text-white"
            >
              Settings → Integrations
            </Link>{" "}
            to enable PR/issue links, regression detection, and contributor stats on each commit.
          </div>
        )}

        {data && data.commits.length === 0 && (
          <p className="text-neutral-500">
            {keyword ? `No commits matching "${keyword}".` : "No commit history indexed yet. Re-index the repo to populate it."}
          </p>
        )}
        {data && data.commits.length > 0 && (
          <div className="space-y-2">
            <p className="mb-3 text-xs text-neutral-500">
              {data.total} commit{data.total !== 1 ? "s" : ""}
              {keyword ? ` matching "${keyword}"` : ""}
            </p>
            {data.commits.map((commit) => (
              <CommitRow key={commit.sha} commit={commit} />
            ))}
          </div>
        )}
      </div>
    </main>
  );
}

function CommitRow({ commit }: { commit: CommitOut }) {
  const [open, setOpen] = useState(false);
  const date = commit.ts ? new Date(commit.ts * 1000).toLocaleDateString() : null;

  return (
    <div className="rounded-md border border-neutral-800 bg-neutral-900/60 text-sm">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-start justify-between gap-3 px-4 py-3 text-left"
      >
        <div className="flex items-start gap-3 min-w-0">
          <span className="mt-0.5 font-mono text-[11px] text-neutral-500 shrink-0">
            {commit.sha.slice(0, 7)}
          </span>
          <span className="text-neutral-200 leading-snug">{commit.message}</span>
        </div>
        <div className="flex items-center gap-3 shrink-0 text-xs text-neutral-500">
          {commit.author && (
            <span className="hidden sm:block truncate max-w-[140px]">{commit.author}</span>
          )}
          {date && <span>{date}</span>}
          <span>{open ? "▾" : "▸"}</span>
        </div>
      </button>
      {open && commit.files.length > 0 && (
        <div className="border-t border-neutral-800 px-4 py-2">
          <p className="mb-1 text-xs text-neutral-500">
            Files changed ({commit.files.length})
          </p>
          <ul className="space-y-0.5">
            {commit.files.map((f) => (
              <li key={f} className="font-mono text-[11px] text-neutral-400">
                {f}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
