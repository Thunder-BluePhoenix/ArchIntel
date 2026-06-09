"use client";

import { useQueries } from "@tanstack/react-query";

import { GraphCanvas } from "@/components/graph/GraphCanvas";
import { api } from "@/lib/api";
import type { GraphNode, GraphSlice } from "@/lib/types";

// Renders several repos' graphs in one canvas (docs/13). Each repo's nodes are tagged with a
// `group` so GraphCanvas wraps them in a labeled compound box — disconnected repos no longer
// overlap. Node ids are namespaced by repo to avoid collisions. Clicking reports (repoId,
// node) so the inspector fetches from the right repo. Module level keeps the overview legible.
export function MultiGraphCanvas({
  repoIds,
  nameOf,
  onNodeClick,
}: {
  repoIds: string[];
  nameOf: (id: string) => string;
  onNodeClick: (repoId: string, node: GraphNode) => void;
}) {
  const results = useQueries({
    queries: repoIds.map((id) => ({
      queryKey: ["repo-graph", id, "module", "multi"],
      queryFn: () => api.repoGraph(id, { level: "module" }),
      enabled: !!id,
    })),
  });

  const loading = results.some((r) => r.isLoading);
  const merged: GraphSlice = {
    repo_id: "group",
    level: "module",
    nodes: [],
    edges: [],
    truncated: false,
    stats: {},
  };

  results.forEach((r, i) => {
    const rid = repoIds[i];
    const sl = r.data;
    if (!sl) return;
    for (const n of sl.nodes) {
      merged.nodes.push({ ...n, id: `${rid}::${n.id}`, group: rid, groupLabel: nameOf(rid) });
    }
    for (const e of sl.edges) {
      merged.edges.push({ ...e, source: `${rid}::${e.source}`, target: `${rid}::${e.target}` });
    }
  });
  merged.stats = { node_count: merged.nodes.length, edge_count: merged.edges.length };

  const handle = (node: GraphNode) => {
    const sep = node.id.indexOf("::");
    if (sep < 0) return;
    onNodeClick(node.id.slice(0, sep), { ...node, id: node.id.slice(sep + 2) });
  };

  if (loading) return <p className="p-6 text-sm text-neutral-500">Building graphs…</p>;
  if (merged.nodes.length === 0) return <p className="p-6 text-sm text-neutral-600">No graph nodes.</p>;

  return (
    <div className="relative h-full">
      <div className="absolute right-3 top-3 z-10 rounded-md border border-neutral-800 bg-neutral-950/80 px-2 py-1 text-xs text-neutral-500">
        cross-repo links in “Connections”
      </div>
      <GraphCanvas slice={merged} onNodeClick={handle} />
    </div>
  );
}
