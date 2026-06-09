"use client";

import { useEffect, useMemo, useState } from "react";

import { AddRepoDialog } from "@/components/chat/AddRepoDialog";
import { Composer } from "@/components/chat/Composer";
import { ConnectionsPanel } from "@/components/chat/ConnectionsPanel";
import { MessageList } from "@/components/chat/MessageList";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api } from "@/lib/api";
import { useChat } from "@/lib/hooks";
import { useSessionRepos, type SessionRepo } from "@/lib/session";

export function ChatView({ repoId }: { repoId: string }) {
  const seed: SessionRepo = { repo_id: repoId, name: repoId.slice(0, 8) };
  const { repos, addRepo, groupFor } = useSessionRepos(seed);

  // resolve friendly owner/name labels from the backend
  const [names, setNames] = useState<Record<string, string>>({});
  useEffect(() => {
    api
      .listRepos()
      .then((rs) =>
        setNames(Object.fromEntries(rs.map((r) => [r.repo_id, `${r.owner}/${r.name}`]))),
      )
      .catch(() => {});
  }, [repos.length]);

  const [selected, setSelected] = useState<Set<string>>(new Set([repoId]));
  const [groupId, setGroupId] = useState<string | null>(null);
  const [showAdd, setShowAdd] = useState(false);
  const [showConn, setShowConn] = useState(false);

  const selectedIds = useMemo(() => [...selected], [selected]);

  // ≥2 repos selected → ensure a group; else single-repo chat
  useEffect(() => {
    if (selectedIds.length >= 2) {
      const label = selectedIds.map((id) => names[id] ?? id.slice(0, 6)).join(" + ");
      groupFor(selectedIds, label).then(setGroupId).catch(() => setGroupId(null));
    } else {
      setGroupId(null);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedIds.join("|")]);

  const primaryRepo = selectedIds.length === 1 ? selectedIds[0] : repoId;
  const { turns, busy, send, stop } = useChat(primaryRepo, groupId);
  const multi = selectedIds.length >= 2 && !!groupId;

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        if (next.size > 1) next.delete(id); // keep at least one selected
      } else next.add(id);
      return next;
    });

  const label = (id: string) =>
    names[id] ?? repos.find((r) => r.repo_id === id)?.name ?? id.slice(0, 8);

  return (
    <div className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />

      {/* multi-repo bar */}
      <div className="flex flex-wrap items-center gap-2 border-b border-neutral-800 px-6 py-2">
        <span className="text-xs text-neutral-500">Repos:</span>
        {repos.map((r) => {
          const on = selected.has(r.repo_id);
          return (
            <button
              key={r.repo_id}
              onClick={() => toggle(r.repo_id)}
              className={
                "rounded-full border px-2.5 py-0.5 text-xs " +
                (on
                  ? "border-indigo-500 bg-indigo-500/15 text-indigo-200"
                  : "border-neutral-700 text-neutral-400")
              }
              title={on ? "included in chat" : "click to include"}
            >
              {on ? "✓ " : ""}
              {label(r.repo_id)}
            </button>
          );
        })}
        <button
          onClick={() => setShowAdd(true)}
          className="rounded-full border border-dashed border-neutral-600 px-2.5 py-0.5 text-xs text-neutral-300"
        >
          + Add repo
        </button>
        {multi && (
          <button
            onClick={() => setShowConn(true)}
            className="ml-auto rounded-md border border-neutral-700 px-2.5 py-1 text-xs text-neutral-300"
          >
            🔗 Connections
          </button>
        )}
      </div>

      {multi && (
        <div className="bg-indigo-500/5 px-6 py-1 text-xs text-indigo-300/80">
          Group mode — answers fan out across {selectedIds.length} repos and cite which repo each
          snippet came from.
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-6 py-6">
        <div className="mx-auto h-full max-w-3xl">
          <MessageList turns={turns} repoId={primaryRepo} />
        </div>
      </div>
      <div className="mx-auto w-full max-w-3xl">
        <Composer busy={busy} onSend={send} onStop={stop} />
      </div>

      {showAdd && (
        <AddRepoDialog
          onClose={() => setShowAdd(false)}
          onIndexed={(r) => {
            addRepo(r);
            setSelected((p) => new Set(p).add(r.repo_id));
          }}
        />
      )}
      {showConn && groupId && (
        <ConnectionsPanel groupId={groupId} onClose={() => setShowConn(false)} />
      )}
    </div>
  );
}
