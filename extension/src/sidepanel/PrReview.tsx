import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import type { DiffChatResponse } from "@/lib/types";

// PR Review tab (docs/16): on a PR page, overlay the diff on the indexed base repo and
// report blast radius + gap delta. Auto-reviews on open; supports follow-up questions.
export function PrReview({ repoId, prUrl }: { repoId: string; prUrl: string }) {
  const [resp, setResp] = useState<DiffChatResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [q, setQ] = useState("");

  async function review(message: string) {
    setBusy(true);
    setErr(null);
    try {
      setResp(await api.diffChat(repoId, message, prUrl));
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  useEffect(() => {
    void review("Review this PR: what does it change, and what's the risk?");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [repoId, prUrl]);

  return (
    <div className="flex h-full flex-col text-sm">
      <div className="flex-1 overflow-y-auto p-3">
        {busy && !resp && <p className="text-neutral-500">Reviewing the diff…</p>}
        {err && <p className="text-xs text-red-400">⚠ {err}</p>}
        {resp && (
          <div className="space-y-3">
            <Stats resp={resp} />
            <GapDeltaView resp={resp} />
            <div className="rounded-md border border-neutral-800 p-2">
              <p className="mb-1 text-xs font-medium text-neutral-400">Blast radius</p>
              <p className="text-xs text-neutral-300">{resp.blast_radius.summary}</p>
            </div>
            <p className="whitespace-pre-wrap text-neutral-100">{resp.answer}</p>
            {resp.citations.length > 0 && (
              <div className="space-y-1">
                {resp.citations.slice(0, 12).map((c) => (
                  <div key={c.chunk_id} className="rounded border border-neutral-800 px-2 py-1 text-xs">
                    <span className={badgeClass(c.change_status)}>{c.change_status}</span>{" "}
                    <span className="font-mono text-neutral-300">{c.symbol_path}</span>
                    <div className="font-mono text-neutral-600">
                      {c.file}:{c.start_line}-{c.end_line}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
      <form
        onSubmit={(e) => { e.preventDefault(); if (q.trim()) { review(q.trim()); setQ(""); } }}
        className="flex gap-2 border-t border-neutral-800 p-2"
      >
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Ask about this PR…"
          disabled={busy}
          className="flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-2 py-1.5 outline-none disabled:opacity-50"
        />
        <button
          disabled={busy || !q.trim()}
          className="rounded-md bg-neutral-100 px-3 text-xs font-medium text-neutral-900 disabled:opacity-40"
        >
          Ask
        </button>
      </form>
    </div>
  );
}

function Stats({ resp }: { resp: DiffChatResponse }) {
  const s = resp.diff_stats;
  return (
    <div className="flex gap-3 text-xs text-neutral-400">
      <span>{s.files_changed} file(s)</span>
      <span className="text-green-400">+{s.additions}</span>
      <span className="text-red-400">−{s.deletions}</span>
    </div>
  );
}

function GapDeltaView({ resp }: { resp: DiffChatResponse }) {
  const { introduced, resolved } = resp.gap_delta;
  if (introduced.length === 0 && resolved.length === 0) {
    return <p className="text-xs text-neutral-600">No gap changes detected.</p>;
  }
  return (
    <div className="flex flex-wrap gap-2 text-xs">
      {introduced.length > 0 && (
        <span className="rounded bg-red-500/15 px-2 py-0.5 text-red-300">
          +{introduced.length} gap{introduced.length > 1 ? "s" : ""} introduced
        </span>
      )}
      {resolved.length > 0 && (
        <span className="rounded bg-green-500/15 px-2 py-0.5 text-green-300">
          −{resolved.length} gap{resolved.length > 1 ? "s" : ""} resolved
        </span>
      )}
    </div>
  );
}

function badgeClass(status: string): string {
  const base = "rounded px-1 py-0.5 text-[10px] font-medium uppercase ";
  if (status === "added") return base + "bg-green-500/15 text-green-300";
  if (status === "changed") return base + "bg-yellow-500/15 text-yellow-300";
  if (status === "deleted") return base + "bg-red-500/15 text-red-300";
  return base + "bg-neutral-700/40 text-neutral-400";
}
