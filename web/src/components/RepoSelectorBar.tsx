"use client";

import { useState } from "react";

import { AddRepoDialog } from "@/components/chat/AddRepoDialog";
import { ConnectionsPanel } from "@/components/chat/ConnectionsPanel";
import type { WorkspaceState } from "@/lib/workspace";

// The repo scope control, shared by every workspace tab: toggle which repos are in view,
// add another, and (in group mode) inspect cross-repo connections.
export function RepoSelectorBar({ ws }: { ws: WorkspaceState }) {
  const [showAdd, setShowAdd] = useState(false);
  const [showConn, setShowConn] = useState(false);

  return (
    <div className="flex flex-wrap items-center gap-2 border-b border-neutral-800 px-6 py-2">
      <span className="text-xs text-neutral-500">Repos:</span>
      {ws.repos.map((r) => {
        const on = ws.selected.includes(r.repo_id);
        return (
          <button
            key={r.repo_id}
            onClick={() => ws.toggle(r.repo_id)}
            title={on ? "in scope — click to remove" : "click to add to scope"}
            className={
              "rounded-full border px-2.5 py-0.5 text-xs " +
              (on
                ? "border-indigo-500 bg-indigo-500/15 text-indigo-200"
                : "border-neutral-700 text-neutral-400")
            }
          >
            {on ? "✓ " : ""}
            {ws.nameOf(r.repo_id)}
          </button>
        );
      })}
      <button
        onClick={() => setShowAdd(true)}
        className="rounded-full border border-dashed border-neutral-600 px-2.5 py-0.5 text-xs text-neutral-300"
      >
        + Add repo
      </button>
      {ws.multi && (
        <button
          onClick={() => setShowConn(true)}
          className="ml-auto rounded-md border border-neutral-700 px-2.5 py-1 text-xs text-neutral-300"
        >
          🔗 Connections
        </button>
      )}

      {showAdd && (
        <AddRepoDialog
          onClose={() => setShowAdd(false)}
          onIndexed={(r) => {
            ws.addRepo(r);
            ws.toggle(r.repo_id); // include the freshly-indexed repo
          }}
        />
      )}
      {showConn && ws.groupId && (
        <ConnectionsPanel groupId={ws.groupId} onClose={() => setShowConn(false)} />
      )}
    </div>
  );
}
