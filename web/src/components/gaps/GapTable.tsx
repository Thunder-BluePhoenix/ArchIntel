"use client";

import { useState } from "react";

import type { Gap } from "@/lib/types";
import { FamilyBadge, SeverityBadge } from "@/components/gaps/SeverityBadge";

export function GapTable({ gaps }: { gaps: Gap[] }) {
  if (gaps.length === 0) {
    return (
      <p className="py-10 text-center text-sm text-neutral-600">
        No gaps match these filters. 🎉
      </p>
    );
  }
  return (
    <div className="divide-y divide-neutral-800 rounded-md border border-neutral-800">
      {gaps.map((g) => (
        <GapRow key={g.gap_id} gap={g} />
      ))}
    </div>
  );
}

function GapRow({ gap }: { gap: Gap }) {
  const [open, setOpen] = useState(false);
  const ev = gap.evidence[0];
  return (
    <div className="px-4 py-3">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-start justify-between gap-3 text-left"
      >
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <SeverityBadge severity={gap.severity} />
            <FamilyBadge family={gap.family} />
            <span className="text-[10px] uppercase text-neutral-500">{gap.type}</span>
          </div>
          <p className="mt-1 truncate text-sm text-neutral-100">{gap.title}</p>
          {ev && (
            <p className="mt-0.5 font-mono text-xs text-neutral-500">
              {ev.file}:{ev.start_line}-{ev.end_line}
            </p>
          )}
        </div>
        <span className="shrink-0 font-mono text-xs text-neutral-500">
          {gap.score.toFixed(2)} {open ? "▾" : "▸"}
        </span>
      </button>
      {open && (
        <div className="mt-2 space-y-1 border-t border-neutral-800 pt-2 text-sm text-neutral-300">
          <p>{gap.detail}</p>
          {gap.suggestion && (
            <p className="text-neutral-400">
              <span className="text-neutral-500">Suggested fix: </span>
              {gap.suggestion}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
