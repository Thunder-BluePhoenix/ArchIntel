"use client";

import { use } from "react";

import { HealthCard } from "@/components/health/HealthCard";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { useHealth, useRepoCost } from "@/lib/hooks";

export default function HealthPage({ params }: { params: Promise<{ repoId: string }> }) {
  const { repoId } = use(params);
  const { data, isLoading, error } = useHealth(repoId);
  const { data: cost } = useRepoCost(repoId);

  return (
    <main className="min-h-screen">
      <WorkspaceNav repoId={repoId} />
      <div className="mx-auto max-w-3xl px-6 py-6">
        <h1 className="mb-4 text-lg font-medium">Repo health</h1>
        {isLoading && <p className="text-sm text-neutral-500">Loading health…</p>}
        {error && (
          <p className="text-sm text-red-400">Couldn&apos;t load health — the repo may still be indexing.</p>
        )}
        {data && <HealthCard repoId={repoId} report={data} />}
        {cost && (
          <div className="mt-6 rounded-md border border-neutral-800 p-4 text-sm">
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
      </div>
    </main>
  );
}
