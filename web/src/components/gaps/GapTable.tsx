"use client";

import { useState } from "react";

import type { Gap } from "@/lib/types";
import { FamilyBadge, SeverityBadge } from "@/components/gaps/SeverityBadge";

function gapAgeDays(gap: Gap): number | null {
  const ts = gap.first_seen_at;
  if (!ts) return null;
  return Math.floor((Date.now() / 1000 - ts) / 86400);
}

function AgeBadge({ gap }: { gap: Gap }) {
  const days = gapAgeDays(gap);
  if (days === null) return null;
  const urgent = days > 30;
  return (
    <span
      className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
        urgent
          ? "border border-red-800/30 bg-red-950/40 text-red-400"
          : "border border-neutral-700 bg-neutral-900 text-neutral-500"
      }`}
      title={`First detected ${days} days ago`}
    >
      {days === 0 ? "new" : `${days}d old`}
    </span>
  );
}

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
  const ageDays = gapAgeDays(gap);
  return (
    <div className="px-4 py-3">
      <button
        type="button"
        onClick={() => setOpen(!open)}
        className="flex w-full items-start justify-between gap-3 text-left"
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <SeverityBadge severity={gap.severity} />
            <FamilyBadge family={gap.family} />
            <span className="text-[10px] uppercase text-neutral-500">{gap.type}</span>
            <AgeBadge gap={gap} />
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
          {ageDays !== null && (
            <p className="text-xs text-neutral-600">
              First detected {ageDays === 0 ? "today" : `${ageDays} days ago`}
              {ageDays > 30 ? " — this gap has persisted for over a month." : "."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}
