"use client";

import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { GroupGraph } from "@/lib/types";

const KIND_LABEL: Record<string, string> = {
  api_endpoint: "API endpoint",
  shared_symbol: "shared symbol",
  http_call: "HTTP call",
};

// Shows the inferred cross-repo links for a group (docs/13 §13.4) — e.g. a frontend that
// fetches a path the backend serves, discovered without any configured HTTP link.
export function ConnectionsPanel({ groupId, onClose }: { groupId: string; onClose: () => void }) {
  const [graph, setGraph] = useState<GroupGraph | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.repoGroupGraph(groupId).then(setGraph).catch((e) => setErr((e as Error).message));
  }, [groupId]);

  const nameOf = (rid: string) =>
    graph?.repos.find((r) => r.repo_id === rid)?.name ?? rid.slice(0, 8);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={onClose}>
      <div className="max-h-[80vh] w-full max-w-2xl overflow-auto rounded-lg border border-neutral-800 bg-neutral-950 p-5"
           onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-medium text-neutral-200">Cross-repo connections</h2>
          <button onClick={onClose} className="text-xs text-neutral-500">close</button>
        </div>
        {err && <p className="text-xs text-red-400">⚠ {err}</p>}
        {!graph && !err && <p className="text-sm text-neutral-500">Analyzing connections…</p>}
        {graph && (
          <>
            <div className="mb-3 flex flex-wrap gap-2 text-xs">
              {graph.repos.map((r) => (
                <span key={r.repo_id} className="rounded bg-neutral-800 px-2 py-0.5 text-neutral-300">
                  {r.name} · {r.node_count} nodes
                </span>
              ))}
            </div>
            {graph.cross_repo_edges.length === 0 ? (
              <p className="text-sm text-neutral-600">
                No cross-repo connections detected yet. They appear when one repo calls an API
                path another serves, or two repos share a distinctive symbol.
              </p>
            ) : (
              <ul className="space-y-2">
                {graph.cross_repo_edges.map((e, i) => (
                  <li key={i} className="rounded border border-neutral-800 px-3 py-2 text-xs">
                    <div className="mb-0.5 flex items-center gap-2">
                      <span className="font-mono text-neutral-300">{nameOf(e.source_repo_id)}</span>
                      <span className="text-indigo-400">→</span>
                      <span className="font-mono text-neutral-300">{nameOf(e.target_repo_id)}</span>
                      <span className="rounded bg-indigo-500/15 px-1.5 py-0.5 text-indigo-300">
                        {KIND_LABEL[e.kind] ?? e.kind}
                      </span>
                    </div>
                    <div className="text-neutral-500">{e.evidence}</div>
                  </li>
                ))}
              </ul>
            )}
          </>
        )}
      </div>
    </div>
  );
}
