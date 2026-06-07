"use client";

import { useChat } from "@/lib/hooks";
import { Composer } from "@/components/chat/Composer";
import { MessageList } from "@/components/chat/MessageList";
import { WorkspaceNav } from "@/components/WorkspaceNav";

export function ChatView({ repoId }: { repoId: string }) {
  const { turns, busy, send, stop } = useChat(repoId);

  return (
    <div className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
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
