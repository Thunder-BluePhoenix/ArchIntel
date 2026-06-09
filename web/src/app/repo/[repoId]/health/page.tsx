"use client";

import { HealthCard } from "@/components/health/HealthCard";
import { RepoSelectorBar } from "@/components/RepoSelectorBar";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { useHealth, useRepoCost } from "@/lib/hooks";
import { useWorkspaceState } from "@/lib/workspace";

export default function HealthPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;
  const ws = useWorkspaceState(repoId);

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <RepoSelectorBar ws={ws} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-3xl space-y-8 px-6 py-6">
          <h1 className="text-lg font-medium">
            Repo health {ws.multi && <span className="text-sm text-neutral-500">· {ws.selected.length} repos</span>}
          </h1>
          {ws.selected.map((id) => (
            <RepoHealth key={id} repoId={id} name={ws.nameOf(id)} showHeader={ws.multi} />
          ))}
        </div>
      </div>
    </main>
  );
}

function RepoHealth({ repoId, name, showHeader }: { repoId: string; name: string; showHeader: boolean }) {
  const { data, isLoading, error } = useHealth(repoId);
  const { data: cost } = useRepoCost(repoId);
  return (
    <section className="space-y-3">
      {showHeader && (
        <h2 className="border-b border-neutral-800 pb-1 font-mono text-sm text-indigo-300">{name}</h2>
      )}
      {isLoading && <p className="text-sm text-neutral-500">Loading health…</p>}
      {error && (
        <p className="text-sm text-red-400">Couldn&apos;t load health — the repo may still be indexing.</p>
      )}
      {data && <HealthCard repoId={repoId} report={data} />}
      {cost && (
        <div className="rounded-md border border-neutral-800 p-4 text-sm">
          <div className="mb-1 font-medium text-neutral-300">Cost</div>
          <div className="flex flex-wrap gap-x-6 gap-y-1 text-neutral-400">
            <span>total ${cost.total_usd.toFixed(4)}</span>
            <span>index ${cost.index_cost_usd.toFixed(4)}</span>
            {cost.by_operation.map((b) => (
              <span key={b.key}>
                {b.key} ${b.usd.toFixed(4)}
              </span>
            ))}
            <span className="text-neutral-600">
              {cost.llm_prompt_tokens + cost.llm_completion_tokens} LLM tokens · {cost.embed_tokens} embed
            </span>
          </div>
        </div>
      )}
    </section>
  );
}
