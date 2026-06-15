"use client";

import type { ChatTurn } from "@/lib/hooks";
import type { HoleSignal } from "@/lib/types";
import { CitationCard } from "@/components/chat/CitationCard";

function HoleBanner({ signal }: { signal: HoleSignal }) {
  const absent = signal.kind === "likely_absent";
  return (
    <div
      className={`mt-2 rounded border px-3 py-2 text-xs ${
        absent
          ? "border-amber-600/40 bg-amber-950/30 text-amber-300"
          : "border-yellow-700/30 bg-yellow-950/20 text-yellow-400"
      }`}
    >
      <span className="mr-1 font-semibold">
        {absent ? "⚠ Low retrieval confidence" : "⚠ Weak retrieval coverage"}
      </span>
      {absent
        ? `Best match similarity: ${signal.best_sim.toFixed(2)} — this concept may not be implemented in this repo, or is named differently.`
        : `Best match: ${signal.best_sim.toFixed(2)}, mean: ${signal.mean_sim.toFixed(2)} — this area may be underdocumented or thinly covered.`}
    </div>
  );
}

export function MessageList({ turns, repoId }: { turns: ChatTurn[]; repoId: string }) {
  if (turns.length === 0) {
    return (
      <div className="flex h-full items-center justify-center text-sm text-neutral-600">
        Ask a question about this repository.
      </div>
    );
  }
  return (
    <div className="space-y-6">
      {turns.map((turn, i) => (
        <div key={i} className={turn.role === "user" ? "text-right" : "text-left"}>
          <div
            className={
              turn.role === "user"
                ? "inline-block max-w-[85%] rounded-lg bg-neutral-800 px-4 py-2 text-sm"
                : "inline-block max-w-[95%] text-sm leading-relaxed"
            }
          >
            <p className="whitespace-pre-wrap">
              {turn.content}
              {turn.streaming && <span className="ml-0.5 animate-pulse">▍</span>}
            </p>
            {turn.error && (
              <p className="mt-1 text-xs text-red-400">⚠ {turn.error} (response interrupted)</p>
            )}
            {turn.role === "assistant" && turn.hole_signal && (
              <HoleBanner signal={turn.hole_signal} />
            )}
            {turn.role === "assistant" && turn.citations && turn.citations.length > 0 && (
              <div className="mt-3 grid gap-1.5">
                {turn.citations.map((c, idx) => (
                  <CitationCard key={c.chunk_id} citation={c} index={idx} repoId={repoId} />
                ))}
              </div>
            )}
            {turn.role === "assistant" && !turn.streaming && (
              (turn.gaps_referenced?.length || turn.cost) ? (
                <div className="mt-2 flex gap-3 text-[11px] text-neutral-500">
                  {turn.gaps_referenced && turn.gaps_referenced.length > 0 && (
                    <span title="Gaps surfaced in this answer">
                      ⚑ {turn.gaps_referenced.length} gap
                      {turn.gaps_referenced.length === 1 ? "" : "s"} referenced
                    </span>
                  )}
                  {turn.cost ? <span title="Estimated LLM cost">${turn.cost.toFixed(4)}</span> : null}
                </div>
              ) : null
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
