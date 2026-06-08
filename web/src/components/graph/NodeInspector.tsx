"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { highlightCode } from "@/lib/highlight";
import type { Gap, GraphNode } from "@/lib/types";

// Side panel shown when a graph node is clicked: node stats + its source (for symbol nodes)
// + a link into the gaps view (docs/05 §5.6).
export function NodeInspector({
  repoId,
  node,
  onClose,
}: {
  repoId: string;
  node: GraphNode;
  onClose: () => void;
}) {
  const [html, setHtml] = useState<string | null>(null);
  const [gaps, setGaps] = useState<Gap[]>([]);

  useEffect(() => {
    let on = true;
    setHtml(null);
    setGaps([]);
    if (node.type !== "module") {
      api
        .getChunk(repoId, node.id)
        .then((c) => highlightCode(c.code, c.language))
        .then((h) => on && setHtml(h))
        .catch(() => on && setHtml(null));
      // gaps on this specific node (docs/05 §5.5 chunk_id filter)
      api
        .repoGaps(repoId, { chunkId: node.id, limit: 20 })
        .then((r) => on && setGaps(r.gaps))
        .catch(() => on && setGaps([]));
    }
    return () => {
      on = false;
    };
  }, [repoId, node]);

  return (
    <aside className="flex w-96 shrink-0 flex-col border-l border-neutral-800 bg-neutral-950">
      <div className="flex items-start justify-between border-b border-neutral-800 p-3">
        <div className="min-w-0">
          <p className="truncate font-mono text-sm text-neutral-100">{node.symbol_path}</p>
          <p className="text-xs text-neutral-500">{node.file}</p>
        </div>
        <button onClick={onClose} className="text-neutral-500 hover:text-neutral-300">
          ✕
        </button>
      </div>
      <div className="grid grid-cols-3 gap-2 border-b border-neutral-800 p-3 text-center text-xs">
        <Stat label="in" value={node.in_degree ?? 0} />
        <Stat label="out" value={node.out_degree ?? 0} />
        <Stat label="centrality" value={(node.centrality ?? 0).toFixed(2)} />
      </div>
      <div className="flex flex-wrap gap-1.5 border-b border-neutral-800 p-3 text-[10px]">
        {node.is_exported && <Tag>exported</Tag>}
        {node.is_entrypoint && <Tag>entrypoint</Tag>}
        {node.type !== "module" &&
          (node.has_test ? <Tag tone="ok">tested</Tag> : <Tag tone="warn">untested</Tag>)}
        <Tag>{node.type}</Tag>
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-3">
        {gaps.length > 0 && (
          <div className="mb-3 rounded-md border border-yellow-500/30 bg-yellow-500/5 p-2">
            <p className="mb-1 text-xs font-medium text-yellow-300">
              {gaps.length} gap{gaps.length > 1 ? "s" : ""} on this node
            </p>
            <ul className="space-y-0.5 text-xs text-neutral-300">
              {gaps.map((g) => (
                <li key={g.gap_id} className="truncate">
                  <span className="uppercase text-neutral-500">{g.severity}</span> · {g.title}
                </li>
              ))}
            </ul>
          </div>
        )}
        {node.type === "module" ? (
          <p className="text-sm text-neutral-500">
            Module node — switch to symbol level or drill in to inspect functions.
          </p>
        ) : html ? (
          <div
            className="overflow-x-auto text-[11px] [&_pre]:!bg-transparent [&_pre]:p-0"
            dangerouslySetInnerHTML={{ __html: html }}
          />
        ) : (
          <p className="text-sm text-neutral-600">Loading source…</p>
        )}
      </div>
      <div className="border-t border-neutral-800 p-3">
        <Link href={`/repo/${repoId}/gaps`} className="text-xs text-neutral-400 underline">
          View gaps for this repo →
        </Link>
      </div>
    </aside>
  );
}

function Stat({ label, value }: { label: string; value: string | number }) {
  return (
    <div>
      <div className="text-neutral-100">{value}</div>
      <div className="text-neutral-600">{label}</div>
    </div>
  );
}

function Tag({ children, tone = "neutral" }: { children: React.ReactNode; tone?: "ok" | "warn" | "neutral" }) {
  const cls =
    tone === "ok"
      ? "bg-green-500/15 text-green-300"
      : tone === "warn"
        ? "bg-yellow-500/15 text-yellow-300"
        : "bg-neutral-800 text-neutral-400";
  return <span className={`rounded px-1.5 py-0.5 uppercase ${cls}`}>{children}</span>;
}
