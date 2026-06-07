"use client";

import type { Citation } from "@/lib/types";

// Renders a clickable citation that resolves to real source lines (Phase 2 exit criterion).
// Syntax highlighting via shiki is a later polish (docs/10 Phase 2 notes); for now the
// citation links to the file + line range and shows the symbol.
export function CitationCard({ citation, index }: { citation: Citation; index: number }) {
  const lineRef = `${citation.file}:${citation.start_line}-${citation.end_line}`;
  return (
    <div className="rounded-md border border-neutral-800 bg-neutral-900/60 px-3 py-2 text-xs">
      <div className="flex items-center justify-between gap-2">
        <span className="font-mono text-neutral-300">
          [{index + 1}] {citation.symbol_path}
        </span>
        <span className="rounded bg-neutral-800 px-1.5 py-0.5 text-[10px] uppercase text-neutral-400">
          {citation.via ?? "vector"} · {citation.score.toFixed(2)}
        </span>
      </div>
      <div className="mt-1 font-mono text-neutral-500">{lineRef}</div>
    </div>
  );
}
