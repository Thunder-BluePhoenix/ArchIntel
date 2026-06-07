"use client";

import type { ChatTurn } from "@/lib/hooks";
import { CitationCard } from "@/components/chat/CitationCard";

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
            {turn.role === "assistant" && turn.citations && turn.citations.length > 0 && (
              <div className="mt-3 grid gap-1.5">
                {turn.citations.map((c, idx) => (
                  <CitationCard key={c.chunk_id} citation={c} index={idx} repoId={repoId} />
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}
