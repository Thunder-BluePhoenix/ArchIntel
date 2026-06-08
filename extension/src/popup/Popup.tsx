import { useEffect, useState } from "react";

import { DEFAULT_BACKEND_URL, getBackendUrl, setBackendUrl } from "@/lib/config";
import type { RepoRef } from "@/lib/types";

export function Popup() {
  const [repo, setRepo] = useState<RepoRef | null>(null);
  const [backend, setBackend] = useState(DEFAULT_BACKEND_URL);

  useEffect(() => {
    chrome.storage.local.get("currentRepo").then((r) => setRepo((r.currentRepo as RepoRef) ?? null));
    getBackendUrl().then(setBackend);
  }, []);

  async function openChat() {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (tab?.id != null) {
      await chrome.sidePanel.open({ tabId: tab.id });
      window.close();
    }
  }

  return (
    <div className="space-y-3 p-3 text-sm">
      <div className="font-semibold">ArchIntel</div>
      {repo ? (
        <div className="rounded-md border border-neutral-800 p-2">
          <div className="font-mono text-xs text-neutral-300">
            {repo.owner}/{repo.name}
            {repo.ref ? `@${repo.ref}` : ""}
          </div>
          <div className="text-[10px] text-neutral-500">{repo.isPr ? "pull request" : "repository"}</div>
        </div>
      ) : (
        <p className="text-xs text-neutral-500">Open a GitHub repository, then reopen this popup.</p>
      )}

      <button
        onClick={openChat}
        disabled={!repo}
        className="w-full rounded-md bg-neutral-100 px-3 py-2 text-xs font-medium text-neutral-900 disabled:opacity-40"
      >
        {repo ? "Index & open chat →" : "No repo detected"}
      </button>

      <label className="block text-[10px] text-neutral-500">
        Backend URL
        <input
          value={backend}
          onChange={(e) => setBackend(e.target.value)}
          onBlur={() => setBackendUrl(backend)}
          className="mt-1 w-full rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-xs text-neutral-200"
        />
      </label>
    </div>
  );
}
