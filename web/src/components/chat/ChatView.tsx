"use client";

import { useChat } from "@/lib/hooks";
import { Composer } from "@/components/chat/Composer";
import { MessageList } from "@/components/chat/MessageList";

export function ChatView({ repoId, repoLabel }: { repoId: string; repoLabel: string }) {
  const { turns, busy, send, stop } = useChat(repoId);

  return (
    <div className="flex h-screen flex-col">
      <header className="border-b border-neutral-800 px-6 py-3">
        <span className="text-sm text-neutral-400">Chatting with</span>{" "}
        <span className="font-mono text-sm text-neutral-100">{repoLabel}</span>
      </header>
      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto h-full max-w-3xl">
          <MessageList turns={turns} repoId={repoId} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl">
        <Composer busy={busy} onSend={send} onStop={stop} />
      </div>
    </div>
  );
}
