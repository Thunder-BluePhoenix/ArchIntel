"use client";

import { use, useState } from "react";

import { GapFilters } from "@/components/gaps/GapFilters";
import { GapTable } from "@/components/gaps/GapTable";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { useGaps } from "@/lib/hooks";

export default function GapsPage({ params }: { params: Promise<{ repoId: string }> }) {
  const { repoId } = use(params);
  const [family, setFamily] = useState("");
  const [severity, setSeverity] = useState("");
  const { data, isLoading, error } = useGaps(repoId, { family, severity });

  return (
    <main className="min-h-screen">
      <WorkspaceNav repoId={repoId} />
      <div className="mx-auto max-w-4xl px-6 py-6">
        <div className="mb-4 flex items-center justify-between">
          <h1 className="text-lg font-medium">Gaps</h1>
          {data && (
            <span className="text-sm text-neutral-500">
              {data.total} total · {fmtCounts(data.counts_by_family)}
            </span>
          )}
        </div>

        <GapFilters
          family={family}
          severity={severity}
          onFamily={setFamily}
          onSeverity={setSeverity}
        />

        {data?.stale && data.freshness_note && (
          <p className="mt-3 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
            ⚠ {data.freshness_note}
          </p>
        )}

        <div className="mt-4">
          {isLoading && <p className="text-sm text-neutral-500">Loading gaps…</p>}
          {error && (
            <p className="text-sm text-red-400">
              Couldn&apos;t load gaps — the repo may still be indexing.
            </p>
          )}
          {data && <GapTable gaps={data.gaps} />}
        </div>
      </div>
    </main>
  );
}

function fmtCounts(counts: Record<string, number>): string {
  return Object.entries(counts)
    .map(([k, v]) => `${v} ${k}`)
    .join(" · ");
}
