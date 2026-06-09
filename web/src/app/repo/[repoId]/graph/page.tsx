"use client";

import { useState } from "react";

import { GraphCanvas } from "@/components/graph/GraphCanvas";
import { MultiGraphCanvas } from "@/components/graph/MultiGraphCanvas";
import { NodeInspector } from "@/components/graph/NodeInspector";
import { RepoSelectorBar } from "@/components/RepoSelectorBar";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api } from "@/lib/api";
import { useGraph } from "@/lib/hooks";
import type { GraphNode, GraphQueryResult } from "@/lib/types";
import { useWorkspaceState } from "@/lib/workspace";

export default function GraphPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;
  const ws = useWorkspaceState(repoId);
  const [level, setLevel] = useState("module");
  const [focus, setFocus] = useState("");
  const [appliedFocus, setAppliedFocus] = useState("");
  const [selected, setSelected] = useState<{ repoId: string; node: GraphNode } | null>(null);
  const [explain, setExplain] = useState<{ loading: boolean; text: string } | null>(null);
  const [nl, setNl] = useState<GraphQueryResult | null>(null);

  const { data: baseData, isLoading, error } = useGraph(repoId, {
    level,
    focus: appliedFocus || undefined,
    depth: 2,
  });
  // a natural-language query result overrides the manual view until cleared
  const data = nl?.slice ?? baseData;

  const [nlText, setNlText] = useState("");
  const [nlBusy, setNlBusy] = useState(false);

  async function runNlQuery(question: string, confirm = false) {
    if (!question.trim()) return;
    setNlBusy(true);
    try {
      setNl(await api.graphQuery(repoId, question.trim(), confirm));
    } catch {
      setNl(null);
    } finally {
      setNlBusy(false);
    }
  }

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
      <RepoSelectorBar ws={ws} />

      {/* Natural-language graph query (docs/19) — single-repo only */}
      {!ws.multi && (
      <>
      <div className="border-b border-neutral-800 px-6 py-2">
        <form
          onSubmit={(e) => { e.preventDefault(); runNlQuery(nlText); }}
          className="flex items-center gap-2"
        >
          <span className="text-xs text-neutral-500">Ask the graph</span>
          <input
            value={nlText}
            onChange={(e) => setNlText(e.target.value)}
            placeholder='e.g. "what depends on dispatch_request?" · "most central modules"'
            className="flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-sm outline-none"
          />
          <button
            disabled={nlBusy || !nlText.trim()}
            className="rounded-md bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40"
          >
            {nlBusy ? "Asking…" : "Ask"}
          </button>
          {nl && (
            <button
              type="button"
              onClick={() => { setNl(null); setNlText(""); }}
              className="rounded-md border border-neutral-700 px-2 py-1.5 text-xs text-neutral-400"
            >
              Clear
            </button>
          )}
        </form>
        {nl && <Interpretation result={nl} onRunAnyway={() => runNlQuery(nlText, true)}
                              onPickAlt={(alt) => runNlQuery(`subgraph around ${alt}`, true)} />}
      </div>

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
      </>
      )}

      <div className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1 p-3">
          {ws.multi ? (
            <MultiGraphCanvas
              repoIds={ws.selected}
              nameOf={ws.nameOf}
              onNodeClick={(rid, node) => setSelected({ repoId: rid, node })}
            />
          ) : (
            <>
              {isLoading && <p className="p-6 text-sm text-neutral-500">Building graph…</p>}
              {error && <p className="p-6 text-sm text-red-400">Couldn&apos;t load the graph.</p>}
              {data && data.nodes.length > 0 ? (
                <GraphCanvas slice={data} onNodeClick={(node) => setSelected({ repoId, node })} />
              ) : (
                data && <p className="p-6 text-sm text-neutral-600">No graph nodes to show.</p>
              )}
            </>
          )}
        </div>
        {selected && (
          <NodeInspector repoId={selected.repoId} node={selected.node} onClose={() => setSelected(null)} />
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

function Interpretation({
  result, onRunAnyway, onPickAlt,
}: {
  result: GraphQueryResult;
  onRunAnyway: () => void;
  onPickAlt: (alt: string) => void;
}) {
  const i = result.interpretation;
  return (
    <div className="mt-2 flex flex-wrap items-center gap-2 text-xs">
      <span className="rounded bg-indigo-500/15 px-2 py-0.5 font-medium text-indigo-300">
        {i.intent}
      </span>
      {i.focus && <span className="font-mono text-neutral-300">focus: {i.focus}</span>}
      <span className="text-neutral-500">
        {i.direction} · depth {i.depth} · {i.level} · {(i.confidence * 100).toFixed(0)}% confident
      </span>
      {i.needs_confirmation && !result.slice && (
        <span className="flex items-center gap-2 text-amber-300">
          · couldn&apos;t pin a focus —
          <button onClick={onRunAnyway} className="rounded border border-amber-500/40 px-2 py-0.5">
            run anyway
          </button>
        </span>
      )}
      {i.alternatives.length > 0 && (
        <span className="flex items-center gap-1 text-neutral-500">
          · did you mean:
          {i.alternatives.map((a) => (
            <button key={a} onClick={() => onPickAlt(a)}
                    className="rounded border border-neutral-700 px-1.5 py-0.5 font-mono text-neutral-300">
              {a.split(".").pop()}
            </button>
          ))}
        </span>
      )}
    </div>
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
