"use client";

import { useState } from "react";

import { api } from "@/lib/api";
import type { SessionRepo } from "@/lib/session";

// Index another repo from inside the chat (same flow as the home page), then hand the
// ready repo back so it joins the session.
export function AddRepoDialog({
  onClose,
  onIndexed,
}: {
  onClose: () => void;
  onIndexed: (repo: SessionRepo) => void;
}) {
  const [url, setUrl] = useState("");
  const [state, setState] = useState<string>("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function start(e: React.FormEvent) {
    e.preventDefault();
    if (!url.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const res = await api.indexRepo({ repo_url: url.trim() });
      // poll to ready
      for (;;) {
        const st = await api.repoStatus(res.repo_id);
        setState(`${st.state} ${Math.round((st.progress ?? 0) * 100)}%`);
        if (st.state === "failed") {
          setError(st.error ?? "indexing failed");
          break;
        }
        if (st.state === "ready") {
          const name = url.trim().replace(/\.git$/, "").split("/").slice(-2).join("/");
          onIndexed({ repo_id: res.repo_id, name });
          onClose();
          break;
        }
        await new Promise((r) => setTimeout(r, 1200));
      }
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
         onClick={onClose}>
      <div className="w-full max-w-lg rounded-lg border border-neutral-800 bg-neutral-950 p-5"
           onClick={(e) => e.stopPropagation()}>
        <div className="mb-3 flex items-center justify-between">
          <h2 className="text-sm font-medium text-neutral-200">Add a repository</h2>
          <button onClick={onClose} className="text-xs text-neutral-500">close</button>
        </div>
        <form onSubmit={start} className="space-y-3">
          <input
            autoFocus
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            placeholder="https://github.com/owner/repo  or  /local/path"
            className="w-full rounded-md border border-neutral-700 bg-neutral-900 px-3 py-2 text-sm outline-none"
          />
          <p className="text-xs text-neutral-500">
            Indexes a second repo into this session. Once ready, select it alongside others to
            chat across them — ArchIntel links frontend↔backend by matching API endpoints.
          </p>
          {state && <p className="text-xs text-neutral-400">{state}</p>}
          {error && <p className="text-xs text-red-400">⚠ {error}</p>}
          <div className="flex justify-end gap-2">
            <button type="button" onClick={onClose}
                    className="rounded-md border border-neutral-700 px-3 py-1.5 text-xs text-neutral-300">
              Cancel
            </button>
            <button type="submit" disabled={busy || !url.trim()}
                    className="rounded-md bg-indigo-500 px-3 py-1.5 text-xs font-medium text-white disabled:opacity-40">
              {busy ? "Indexing…" : "Index repo"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
