"use client";

import { use, useState } from "react";

import { GraphCanvas } from "@/components/graph/GraphCanvas";
import { NodeInspector } from "@/components/graph/NodeInspector";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api } from "@/lib/api";
import { useGraph } from "@/lib/hooks";
import type { GraphNode } from "@/lib/types";

export default function GraphPage({ params }: { params: Promise<{ repoId: string }> }) {
  const { repoId } = use(params);
  const [level, setLevel] = useState("module");
  const [focus, setFocus] = useState("");
  const [appliedFocus, setAppliedFocus] = useState("");
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const [explain, setExplain] = useState<{ loading: boolean; text: string } | null>(null);

  const { data, isLoading, error } = useGraph(repoId, {
    level,
    focus: appliedFocus || undefined,
    depth: 2,
  });

  async function explainSubgraph() {
    if (!data) return;
    const symbols = data.nodes.slice(0, 25).map((n) => n.symbol_path).join(", ");
    setExplain({ loading: true, text: "" });
    try {
      const resp = await api.chat({
        repo_id: repoId,
        message:
          `Describe the architecture of this part of the codebase. ` +
          `Focus on what these symbols do and how they connect: ${symbols}`,
        stream: false,
        top_k: 12,
      });
      setExplain({ loading: false, text: resp.answer });
    } catch {
      setExplain({ loading: false, text: "Could not generate an explanation." });
    }
  }

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <div className="flex items-center gap-3 border-b border-neutral-800 px-6 py-2 text-sm">
        <Toggle value={level} onChange={(v) => { setLevel(v); setAppliedFocus(""); }} />
        <form
          onSubmit={(e) => { e.preventDefault(); setLevel("symbol"); setAppliedFocus(focus.trim()); }}
          className="flex items-center gap-2"
        >
          <input
            value={focus}
            onChange={(e) => setFocus(e.target.value)}
            placeholder="focus a symbol (e.g. dispatch_request)"
            className="w-64 rounded-md border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs"
          />
          <button className="rounded-md border border-neutral-700 px-2 py-1 text-xs">Focus</button>
        </form>
        <div className="ml-auto flex items-center gap-3">
          {data && (
            <span className="text-xs text-neutral-500">
              {data.stats.node_count} nodes · {data.stats.edge_count} edges
              {data.truncated && " · truncated"}
            </span>
          )}
          <button
            onClick={explainSubgraph}
            disabled={!data}
            className="rounded-md bg-neutral-100 px-3 py-1 text-xs font-medium text-neutral-900 disabled:opacity-40"
          >
            Explain this graph
          </button>
        </div>
      </div>

      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1 p-3">
          {isLoading && <p className="p-6 text-sm text-neutral-500">Building graph…</p>}
          {error && <p className="p-6 text-sm text-red-400">Couldn&apos;t load the graph.</p>}
          {data && data.nodes.length > 0 ? (
            <GraphCanvas slice={data} onNodeClick={setSelected} />
          ) : (
            data && <p className="p-6 text-sm text-neutral-600">No graph nodes to show.</p>
          )}
        </div>
        {selected && (
          <NodeInspector repoId={repoId} node={selected} onClose={() => setSelected(null)} />
        )}
      </div>

      {explain && (
        <div className="max-h-56 overflow-auto border-t border-neutral-800 bg-neutral-900/60 px-6 py-3 text-sm">
          <div className="mb-1 flex items-center justify-between">
            <span className="font-medium text-neutral-300">Architecture explanation</span>
            <button onClick={() => setExplain(null)} className="text-xs text-neutral-500">close</button>
          </div>
          {explain.loading ? (
            <p className="text-neutral-500">Generating…</p>
          ) : (
            <p className="whitespace-pre-wrap text-neutral-200">{explain.text}</p>
          )}
        </div>
      )}
    </main>
  );
}

function Toggle({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  return (
    <div className="flex rounded-md border border-neutral-700 text-xs">
      {["module", "symbol"].map((lv) => (
        <button
          key={lv}
          onClick={() => onChange(lv)}
          className={value === lv ? "bg-neutral-800 px-3 py-1 text-neutral-100" : "px-3 py-1 text-neutral-400"}
        >
          {lv}
        </button>
      ))}
    </div>
  );
}
