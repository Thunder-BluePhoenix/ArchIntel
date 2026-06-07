"use client";

import { use } from "react";

import { HealthCard } from "@/components/health/HealthCard";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { useHealth } from "@/lib/hooks";

export default function HealthPage({ params }: { params: Promise<{ repoId: string }> }) {
  const { repoId } = use(params);
  const { data, isLoading, error } = useHealth(repoId);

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
      </div>
    </main>
  );
}
