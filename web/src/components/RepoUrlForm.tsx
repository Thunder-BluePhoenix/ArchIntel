"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";

import { ApiClientError } from "@/lib/api";
import { useIndexRepo } from "@/lib/hooks";

export function RepoUrlForm() {
  const router = useRouter();
  const indexRepo = useIndexRepo();
  const [url, setUrl] = useState("");
  const [error, setError] = useState<string | null>(null);

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    try {
      const res = await indexRepo.mutateAsync({ repo_url: url.trim() });
      router.push(`/repo/${res.repo_id}`);
    } catch (err) {
      setError(err instanceof ApiClientError ? err.message : "Failed to start indexing.");
    }
  }

  return (
    <form onSubmit={onSubmit} className="w-full">
      <div className="flex gap-2">
        <input
          type="text"
          value={url}
          onChange={(e) => setUrl(e.target.value)}
          placeholder="https://github.com/owner/repo"
          className="flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-4 py-3 text-sm outline-none focus:border-neutral-500"
          autoFocus
        />
        <button
          type="submit"
          disabled={!url.trim() || indexRepo.isPending}
          className="rounded-md bg-neutral-100 px-5 py-3 text-sm font-medium text-neutral-900 disabled:opacity-40"
        >
          {indexRepo.isPending ? "Starting…" : "Index"}
        </button>
      </div>
      {error && <p className="mt-2 text-sm text-red-400">{error}</p>}
    </form>
  );
}
