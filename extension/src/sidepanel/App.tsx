import { useState } from "react";

import type { Citation } from "@/lib/types";
import { PrReview } from "./PrReview";
import { useChat } from "./useChat";
import { repoKey, useSession } from "./useSession";

export function App() {
  const session = useSession();
  const key = session.repo ? repoKey(session.repo) : null;
  const chat = useChat(session.repoId, key, session.reachable);
  const canChat = session.state === "ready" && session.reachable;
  const onPr = !!session.repo?.isPr && !!session.repo?.prUrl;
  const [tab, setTab] = useState<"chat" | "pr">("chat");
  const active = onPr ? tab : "chat";  // PR Review only offered on a PR page

  return (
    <div className="flex h-screen flex-col text-sm">
      <Header session={session} />
      {onPr && (
        <div className="flex border-b border-neutral-800 text-xs">
          {(["chat", "pr"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={
                "flex-1 py-2 " +
                (active === t ? "bg-neutral-800 text-neutral-100" : "text-neutral-400")
              }
            >
              {t === "chat" ? "Chat" : "PR Review"}
            </button>
          ))}
        </div>
      )}
      {active === "pr" && session.repoId && session.repo?.prUrl ? (
        <PrReview repoId={session.repoId} prUrl={session.repo.prUrl} />
      ) : (
        <>
          <Banner session={session} />
          <div className="flex-1 overflow-y-auto p-3">
            <Messages turns={chat.turns} empty={session} />
          </div>
          <Composer
            disabled={!canChat || chat.busy}
            busy={chat.busy}
            onSend={chat.send}
            onStop={chat.stop}
          />
        </>
      )}
    </div>
  );
}

function Header({ session }: { session: ReturnType<typeof useSession> }) {
  return (
    <header className="flex items-center justify-between border-b border-neutral-800 px-3 py-2">
      <span className="font-semibold">ArchIntel</span>
      <span className="truncate font-mono text-xs text-neutral-400">
        {session.repo ? `${session.repo.owner}/${session.repo.name}` : "no repo"}
        {session.repo?.ref ? `@${session.repo.ref}` : ""}
      </span>
    </header>
  );
}

function Banner({ session }: { session: ReturnType<typeof useSession> }) {
  if (session.state === "no-repo") {
    return <Note>Open a GitHub repository to chat about it.</Note>;
  }
  if (session.cachedStale) {
    return <Note tone="warn">Backend offline — showing cached answers. Reconnect to ask new questions.</Note>;
  }
  if (session.state === "indexing") {
    return <Note>Indexing… {session.detail}</Note>;
  }
  if (session.state === "failed") {
    return <Note tone="err">Failed: {session.detail}</Note>;
  }
  return null;
}

function Messages({ turns, empty }: { turns: ReturnType<typeof useChat>["turns"]; empty: ReturnType<typeof useSession> }) {
  if (turns.length === 0) {
    const msg =
      empty.state === "ready"
        ? "Ask a question about this repository."
        : empty.state === "no-repo"
          ? "Navigate to a repo on github.com."
          : "Preparing…";
    return <div className="mt-8 text-center text-neutral-600">{msg}</div>;
  }
  return (
    <div className="space-y-4">
      {turns.map((t, i) => (
        <div key={i} className={t.role === "user" ? "text-right" : "text-left"}>
          <div
            className={
              t.role === "user"
                ? "inline-block rounded-lg bg-neutral-800 px-3 py-1.5"
                : "inline-block max-w-full"
            }
          >
            <p className="whitespace-pre-wrap">
              {t.content}
              {t.streaming && <span className="ml-0.5 animate-pulse">▍</span>}
            </p>
            {t.error && <p className="mt-1 text-xs text-red-400">⚠ {t.error}</p>}
            {t.cached && <p className="mt-0.5 text-[10px] text-neutral-600">from cache</p>}
            {t.role === "assistant" && t.citations && t.citations.length > 0 && (
              <div className="mt-2 space-y-1">
                {t.citations.map((c, idx) => (
                  <CitationRow key={c.chunk_id} c={c} i={idx} />
                ))}
              </div>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

function CitationRow({ c, i }: { c: Citation; i: number }) {
  return (
    <div className="rounded border border-neutral-800 bg-neutral-900/60 px-2 py-1 text-xs">
      <div className="flex justify-between gap-2">
        <span className="truncate font-mono text-neutral-300">
          [{i + 1}] {c.symbol_path}
        </span>
        <span className="shrink-0 text-[10px] uppercase text-neutral-500">
          {c.via ?? "vector"} · {c.score.toFixed(2)}
        </span>
      </div>
      <div className="font-mono text-neutral-600">
        {c.file}:{c.start_line}-{c.end_line}
      </div>
    </div>
  );
}

function Composer({
  disabled, busy, onSend, onStop,
}: {
  disabled: boolean;
  busy: boolean;
  onSend: (m: string) => void;
  onStop: () => void;
}) {
  const [v, setV] = useState("");
  return (
    <form
      onSubmit={(e) => {
        e.preventDefault();
        if (!v.trim() || disabled) return;
        onSend(v.trim());
        setV("");
      }}
      className="flex gap-2 border-t border-neutral-800 p-2"
    >
      <input
        value={v}
        onChange={(e) => setV(e.target.value)}
        placeholder={disabled ? "Preparing…" : "Ask about this repo…"}
        disabled={disabled && !busy}
        className="flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-2 py-1.5 outline-none disabled:opacity-50"
      />
      {busy ? (
        <button type="button" onClick={onStop} className="rounded-md border border-neutral-700 px-3 text-xs">
          Stop
        </button>
      ) : (
        <button
          type="submit"
          disabled={disabled || !v.trim()}
          className="rounded-md bg-neutral-100 px-3 text-xs font-medium text-neutral-900 disabled:opacity-40"
        >
          Send
        </button>
      )}
    </form>
  );
}

function Note({ children, tone = "info" }: { children: React.ReactNode; tone?: "info" | "warn" | "err" }) {
  const cls =
    tone === "warn"
      ? "border-amber-500/30 bg-amber-500/10 text-amber-300"
      : tone === "err"
        ? "border-red-500/30 bg-red-500/10 text-red-300"
        : "border-neutral-800 bg-neutral-900/60 text-neutral-400";
  return <div className={`border-b px-3 py-2 text-xs ${cls}`}>{children}</div>;
}
