"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import { highlightCode } from "@/lib/highlight";
import type { Citation, ChunkView } from "@/lib/types";

export function CitationCard({
  citation,
  index,
  repoId,
}: {
  citation: Citation;
  index: number;
  repoId: string;
}) {
  const [open, setOpen] = useState(false);
  const [html, setHtml] = useState<string | null>(null);
  const [chunk, setChunk] = useState<ChunkView | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const lineRef = `${citation.file}:${citation.start_line}-${citation.end_line}`;

  async function toggle() {
    const next = !open;
    setOpen(next);
    if (next && html === null && !loading) {
      setLoading(true);
      setError(null);
      try {
        const c = await api.getChunk(citation.repo_id ?? repoId, citation.chunk_id);
        setChunk(c);
        setHtml(await highlightCode(c.code, c.language));
      } catch {
        setError("Could not load source.");
      } finally {
        setLoading(false);
      }
    }
  }

  const highChurn = chunk?.churn_count != null && chunk.churn_count > 10;

  return (
    <div className="rounded-md border border-neutral-800 bg-neutral-900/60 text-xs">
      <button
        type="button"
        onClick={toggle}
        className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left"
      >
        <span className="font-mono text-neutral-300">
          [{index + 1}] {citation.symbol_path}
        </span>
        <span className="flex items-center gap-2">
          {citation.repo_name && (
            <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-[10px] text-indigo-300">
              {citation.repo_name}
            </span>
          )}
          <span className="rounded bg-neutral-800 px-1.5 py-0.5 text-[10px] uppercase text-neutral-400">
            {citation.via ?? "vector"} · {citation.score.toFixed(2)}
          </span>
          <span className="text-neutral-500">{open ? "▾" : "▸"}</span>
        </span>
      </button>
      <div className="px-3 pb-2 font-mono text-neutral-500">{lineRef}</div>
      {open && (
        <div className="border-t border-neutral-800 px-3 py-2">
          {loading && <p className="text-neutral-500">Loading source…</p>}
          {error && <p className="text-red-400">{error}</p>}
          {html && (
            <>
              <div className="mb-2 flex flex-wrap items-center gap-2">
                {highChurn && (
                  <span className="rounded border border-orange-800/30 bg-orange-950/60 px-1.5 py-0.5 text-[10px] text-orange-400">
                    🔥 {chunk!.churn_count} commits — high churn
                  </span>
                )}
                {chunk?.last_author && (
                  <span className="text-[10px] text-neutral-600">
                    last author: {chunk.last_author}
                  </span>
                )}
              </div>
              <div
                className="overflow-x-auto rounded [&_pre]:!bg-transparent [&_pre]:p-0 [&_pre]:text-[11px]"
                dangerouslySetInnerHTML={{ __html: html }}
              />
            </>
          )}
        </div>
      )}
    </div>
  );
}
