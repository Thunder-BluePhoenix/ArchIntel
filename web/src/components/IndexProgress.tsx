"use client";

import type { RepoStatus } from "@/lib/types";

const STAGES = [
  "queued",
  "cloning",
  "parsing",
  "chunking",
  "graphing",
  "embedding",
  "detecting_gaps",
  "ready",
] as const;

// Heuristic: a re-index starts at or after "embedding" (cloning/parsing are very fast for cached repos).
// The step_detail "embedding N/M changed (K unchanged…)" is the reliable signal.
function isReindex(status: RepoStatus): boolean {
  const detail = status.step_detail ?? "";
  return detail.includes("unchanged") || detail.includes("changed");
}

export function IndexProgress({ status }: { status: RepoStatus }) {
  const pct = Math.round((status.progress ?? 0) * 100);
  const currentIdx = STAGES.indexOf(status.state as (typeof STAGES)[number]);
  const reindex = isReindex(status);

  return (
    <div className="mx-auto mt-24 max-w-md text-center">
      <h2 className="text-lg font-medium">
        {reindex ? "Updating index…" : "Indexing repository…"}
      </h2>
      {reindex && (
        <p className="mt-1 text-xs text-neutral-500">
          Only changed files are re-embedded — unchanged chunks are reused.
        </p>
      )}
      <div className="mt-4 h-2 w-full overflow-hidden rounded-full bg-neutral-800">
        <div
          className="h-full bg-neutral-100 transition-all"
          style={{ width: reindex ? `${pct}%` : `${pct}%` }}
        />
      </div>
      <p className="mt-2 text-sm text-neutral-400">
        {status.step_detail ?? status.state} · {pct}%
        {status.chunk_count > 0 && ` · ${status.chunk_count} chunks`}
      </p>
      {!reindex && (
        <ol className="mt-6 space-y-1 text-left text-xs text-neutral-500">
          {STAGES.map((stage, i) => (
            <li
              key={stage}
              className={
                i < currentIdx
                  ? "text-neutral-400"
                  : i === currentIdx
                    ? "text-neutral-100"
                    : "text-neutral-700"
              }
            >
              {i < currentIdx ? "✓" : i === currentIdx ? "▸" : "○"} {stage}
            </li>
          ))}
        </ol>
      )}
    </div>
  );
}
