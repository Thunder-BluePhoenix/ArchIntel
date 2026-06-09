"use client";

import { useState } from "react";

import { GapFilters } from "@/components/gaps/GapFilters";
import { GapTable } from "@/components/gaps/GapTable";
import { RepoSelectorBar } from "@/components/RepoSelectorBar";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { useGaps } from "@/lib/hooks";
import { useWorkspaceState } from "@/lib/workspace";

export default function GapsPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;
  const ws = useWorkspaceState(repoId);
  const [family, setFamily] = useState("");
  const [severity, setSeverity] = useState("");

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <RepoSelectorBar ws={ws} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-4xl px-6 py-6">
          <div className="mb-4 flex items-center justify-between">
            <h1 className="text-lg font-medium">
              Gaps {ws.multi && <span className="text-sm text-neutral-500">· {ws.selected.length} repos</span>}
            </h1>
          </div>
          <GapFilters family={family} severity={severity} onFamily={setFamily} onSeverity={setSeverity} />
          <div className="mt-4 space-y-6">
            {ws.selected.map((id) => (
              <RepoGaps
                key={id}
                repoId={id}
                name={ws.nameOf(id)}
                family={family}
                severity={severity}
                showHeader={ws.multi}
              />
            ))}
          </div>
        </div>
      </div>
    </main>
  );
}

function RepoGaps({
  repoId,
  name,
  family,
  severity,
  showHeader,
}: {
  repoId: string;
  name: string;
  family: string;
  severity: string;
  showHeader: boolean;
}) {
  const { data, isLoading, error } = useGaps(repoId, { family, severity });
  return (
    <section>
      {showHeader && (
        <div className="mb-2 flex items-center justify-between border-b border-neutral-800 pb-1">
          <h2 className="font-mono text-sm text-indigo-300">{name}</h2>
          {data && <span className="text-xs text-neutral-500">{data.total} gaps</span>}
        </div>
      )}
      {isLoading && <p className="text-sm text-neutral-500">Loading gaps…</p>}
      {error && (
        <p className="text-sm text-red-400">Couldn&apos;t load gaps — the repo may still be indexing.</p>
      )}
      {data?.stale && data.freshness_note && (
        <p className="mb-2 rounded-md border border-amber-500/30 bg-amber-500/10 px-3 py-2 text-xs text-amber-300">
          ⚠ {data.freshness_note}
        </p>
      )}
      {data && (data.gaps.length > 0 ? <GapTable gaps={data.gaps} /> : (
        <p className="text-sm text-neutral-600">No gaps match the filters.</p>
      ))}
    </section>
  );
}
