// Streaming chat for the side panel; persists answers to IndexedDB and seeds from cache
// when the backend is offline (docs/15 §15.3).

import { useEffect, useRef, useState } from "react";

import { getAnswers, putAnswer } from "@/lib/db";
import { streamChat } from "@/lib/sse";
import type { Citation } from "@/lib/types";

export interface Turn {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  streaming?: boolean;
  error?: string;
  cached?: boolean;
}

export function useChat(repoId: string | null, repoKey: string | null, reachable: boolean) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);

  // when offline, surface the cached answers (read-only)
  useEffect(() => {
    setTurns([]);
    if (!reachable && repoKey) {
      getAnswers(repoKey).then((cached) => {
        const seeded: Turn[] = [];
        for (const a of cached) {
          seeded.push({ role: "user", content: a.question });
          seeded.push({ role: "assistant", content: a.answer, citations: a.citations, cached: true });
        }
        setTurns(seeded);
      });
    }
  }, [reachable, repoKey]);

  async function send(message: string): Promise<void> {
    if (!message.trim() || busy || !repoId) return;
    setTurns((p) => [...p, { role: "user", content: message },
                          { role: "assistant", content: "", streaming: true }]);
    setBusy(true);
    const controller = new AbortController();
    abort.current = controller;

    const patchLast = (patch: Partial<Turn>) =>
      setTurns((p) => {
        const n = [...p];
        n[n.length - 1] = { ...n[n.length - 1], ...patch };
        return n;
      });

    try {
      await streamChat(repoId, message, {
        onToken: (d) =>
          setTurns((p) => {
            const n = [...p];
            const i = n.length - 1;
            n[i] = { ...n[i], content: n[i].content + d };
            return n;
          }),
        onCitations: (c) => patchLast({ citations: c }),
        onError: (e) => patchLast({ streaming: false, error: e.message, content: e.partial ?? "" }),
        onDone: (r) => {
          patchLast({ streaming: false, content: r.answer, citations: r.citations });
          if (repoKey) {
            void putAnswer({ repoId: repoKey, question: message, answer: r.answer,
                             citations: r.citations });
          }
        },
      }, controller.signal);
    } catch (e) {
      patchLast({ streaming: false, error: (e as Error).message });
    } finally {
      setBusy(false);
      abort.current = null;
    }
  }

  return { turns, busy, send, stop: () => abort.current?.abort() };
}
