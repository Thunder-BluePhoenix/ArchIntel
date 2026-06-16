"use client";

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";

import { Composer } from "@/components/chat/Composer";
import { MessageList } from "@/components/chat/MessageList";
import { RepoSelectorBar } from "@/components/RepoSelectorBar";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api } from "@/lib/api";
import { useAgentChat, useChat, type ChatTurn } from "@/lib/hooks";
import { newConversationId, useConversations } from "@/lib/session";
import { useWorkspaceState, type WorkspaceState } from "@/lib/workspace";

type ChatMode = "rag" | "agent";

export function ChatView({ repoId }: { repoId: string }) {
  const ws = useWorkspaceState(repoId);
  const { conversations, save, get } = useConversations(repoId);
  const [convId, setConvId] = useState<string>(() => newConversationId());
  const [showHistory, setShowHistory] = useState(false);
  const [mode, setMode] = useState<ChatMode>("rag");

  const initialTurns = (get(convId)?.turns as ChatTurn[]) ?? [];

  return (
    <div className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <RepoSelectorBar ws={ws} />

      <div className="flex items-center gap-2 border-b border-neutral-800 px-6 py-1.5 text-xs">
        {/* Mode toggle */}
        <div className="flex rounded-md border border-neutral-700 overflow-hidden">
          {(["rag", "agent"] as ChatMode[]).map((m) => (
            <button
              key={m}
              onClick={() => setMode(m)}
              className={
                "px-3 py-1 capitalize transition-colors " +
                (mode === m
                  ? "bg-indigo-600 text-white"
                  : "text-neutral-400 hover:text-neutral-200")
              }
            >
              {m === "rag" ? "RAG" : "Agent"}
            </button>
          ))}
        </div>

        <button
          onClick={() => setConvId(newConversationId())}
          className="rounded-md border border-neutral-700 px-2 py-1 text-neutral-300"
        >
          + New chat
        </button>
        <div className="relative">
          <button
            onClick={() => setShowHistory((s) => !s)}
            className="rounded-md border border-neutral-700 px-2 py-1 text-neutral-300"
          >
            History ({conversations.length}) ▾
          </button>
          {showHistory && (
            <div className="absolute z-20 mt-1 max-h-72 w-80 overflow-auto rounded-md border border-neutral-800 bg-neutral-950 shadow-xl">
              {conversations.length === 0 ? (
                <p className="px-3 py-2 text-neutral-600">No past conversations.</p>
              ) : (
                conversations.map((c) => (
                  <button
                    key={c.id}
                    onClick={() => { setConvId(c.id); setShowHistory(false); }}
                    className={
                      "block w-full truncate px-3 py-2 text-left hover:bg-neutral-900 " +
                      (c.id === convId ? "text-indigo-300" : "text-neutral-300")
                    }
                    title={c.title}
                  >
                    {c.title}
                    <span className="ml-1 text-neutral-600">
                      · {new Date(c.updated_at).toLocaleString()}
                    </span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>
        {ws.multi && (
          <span className="ml-auto text-indigo-300/80">
            Group mode — answers fan out across {ws.selected.length} repos.
          </span>
        )}
        {mode === "agent" && (
          <span className="ml-auto text-indigo-400/80 font-medium">
            Agent mode — uses tools to answer
          </span>
        )}
      </div>

      {/* key={convId+mode} remounts on switch to avoid cross-contamination */}
      {mode === "rag" ? (
        <RAGChatSession
          key={convId}
          ws={ws}
          convId={convId}
          initialTurns={initialTurns}
          onSave={save}
        />
      ) : (
        <AgentChatSession
          key={convId + "-agent"}
          repoId={repoId}
          convId={convId}
          initialTurns={initialTurns}
          onSave={save}
        />
      )}

    </div>
  );
}

function RAGChatSession({
  ws,
  convId,
  initialTurns,
  onSave,
}: {
  ws: WorkspaceState;
  convId: string;
  initialTurns: ChatTurn[];
  onSave: (id: string, turns: ChatTurn[]) => void;
}) {
  const primaryRepo = ws.selected.length === 1 ? ws.selected[0] : ws.repoId;
  const { turns, busy, send, stop } = useChat(primaryRepo, ws.groupId, initialTurns);
  const savedRef = useRef(0);

  useEffect(() => {
    if (!busy && turns.length > savedRef.current) {
      savedRef.current = turns.length;
      onSave(convId, turns);
    }
  }, [busy, turns, convId, onSave]);

  return (
    <>
      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto h-full max-w-3xl">
          <MessageList turns={turns} repoId={primaryRepo} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl">
        <Composer busy={busy} onSend={send} onStop={stop} />
      </div>
    </>
  );
}

function AgentChatSession({
  repoId,
  convId,
  initialTurns,
  onSave,
}: {
  repoId: string;
  convId: string;
  initialTurns: ChatTurn[];
  onSave: (id: string, turns: ChatTurn[]) => void;
}) {
  const { data: providerData } = useQuery({
    queryKey: ["agent-providers"],
    queryFn: () => api.agentProviders(),
  });

  const [selectedProvider, setSelectedProvider] = useState("");
  const { turns, busy, send, stop } = useAgentChat(repoId, initialTurns);
  const savedRef = useRef(0);

  useEffect(() => {
    if (!busy && turns.length > savedRef.current) {
      savedRef.current = turns.length;
      onSave(convId, turns);
    }
  }, [busy, turns, convId, onSave]);

  const configuredProviders = providerData?.providers.filter((p) => p.configured) ?? [];

  return (
    <>
      {/* Provider picker bar */}
      {configuredProviders.length > 0 && (
        <div className="border-b border-neutral-800/60 bg-neutral-950 px-6 py-1.5">
          <div className="mx-auto flex max-w-3xl items-center gap-3 text-xs">
            <span className="text-neutral-600">Provider</span>
            <div className="flex gap-1">
              {configuredProviders.map((p) => (
                <button
                  key={p.name}
                  onClick={() => setSelectedProvider(p.name === selectedProvider ? "" : p.name)}
                  className={
                    "rounded px-2 py-0.5 font-mono transition-colors " +
                    (selectedProvider === p.name || (!selectedProvider && p.name === providerData?.default_provider)
                      ? "bg-indigo-600/30 text-indigo-300 ring-1 ring-indigo-500/40"
                      : "text-neutral-500 hover:text-neutral-300")
                  }
                >
                  {p.name}
                </button>
              ))}
            </div>
            <span className="text-neutral-700">
              {configuredProviders.find(
                (p) => p.name === (selectedProvider || providerData?.default_provider)
              )?.model ?? ""}
            </span>
          </div>
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto h-full max-w-3xl">
          <MessageList turns={turns} repoId={repoId} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl">
        <Composer busy={busy} onSend={(msg) => send(msg, selectedProvider)} onStop={stop} />
      </div>
    </>
  );
}
