"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api, ApiClientError } from "@/lib/api";

export default function SettingsPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-8 px-6 py-6">
          <h1 className="text-lg font-medium">Repository settings</h1>
          <WebhookSecretPanel repoId={repoId} />
        </div>
      </div>
    </main>
  );
}

function WebhookSecretPanel({ repoId }: { repoId: string }) {
  const qc = useQueryClient();
  const [secretInput, setSecretInput] = useState("");
  const [showInput, setShowInput] = useState(false);
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  const { data, isLoading } = useQuery({
    queryKey: ["webhook-secret-status", repoId],
    queryFn: () => api.getWebhookSecretStatus(repoId),
  });

  const setMut = useMutation({
    mutationFn: (secret: string) => api.setWebhookSecret(repoId, secret),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["webhook-secret-status", repoId] });
      setSecretInput("");
      setShowInput(false);
      setFeedback({ ok: true, msg: "Secret saved." });
    },
    onError: (err) => {
      const msg = err instanceof ApiClientError ? err.message : "Failed to save secret.";
      setFeedback({ ok: false, msg });
    },
  });

  const delMut = useMutation({
    mutationFn: () => api.deleteWebhookSecret(repoId),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["webhook-secret-status", repoId] });
      setFeedback({ ok: true, msg: "Secret removed. Falling back to global GITHUB_WEBHOOK_SECRET." });
    },
    onError: (err) => {
      const msg = err instanceof ApiClientError ? err.message : "Failed to remove secret.";
      setFeedback({ ok: false, msg });
    },
  });

  const busy = setMut.isPending || delMut.isPending;

  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-4">
      <div>
        <h2 className="font-medium text-neutral-200">Webhook secret</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Per-repo HMAC secret for GitHub webhook signature verification. When set, this
          overrides the global <code className="text-neutral-400">GITHUB_WEBHOOK_SECRET</code>.
          Stored encrypted with AES-CTR (docs/18 §18.3).
        </p>
      </div>

      {isLoading && <p className="text-sm text-neutral-500">Loading…</p>}

      {data && (
        <div className="flex items-center gap-3 text-sm">
          <span
            className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium ${
              data.has_secret
                ? "bg-green-950 text-green-400 border border-green-800/40"
                : "bg-neutral-900 text-neutral-500 border border-neutral-700"
            }`}
          >
            {data.has_secret ? "● Secret set" : "○ No per-repo secret"}
          </span>
          {data.has_secret && (
            <button
              onClick={() => setShowInput((v) => !v)}
              className="text-neutral-400 hover:text-neutral-200 underline"
            >
              {showInput ? "Cancel rotate" : "Rotate"}
            </button>
          )}
          {!data.has_secret && !showInput && (
            <button
              onClick={() => setShowInput(true)}
              className="text-neutral-400 hover:text-neutral-200 underline"
            >
              Set secret
            </button>
          )}
          {data.has_secret && (
            <button
              onClick={() => {
                setFeedback(null);
                delMut.mutate();
              }}
              disabled={busy}
              className="text-red-500 hover:text-red-400 underline disabled:opacity-50"
            >
              Remove
            </button>
          )}
        </div>
      )}

      {showInput && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setFeedback(null);
            setMut.mutate(secretInput);
          }}
          className="flex gap-2"
        >
          <input
            type="password"
            value={secretInput}
            onChange={(e) => setSecretInput(e.target.value)}
            placeholder="Paste webhook secret…"
            className="min-w-0 flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-sm text-neutral-100 placeholder-neutral-600 focus:border-neutral-500 focus:outline-none"
            autoFocus
          />
          <button
            type="submit"
            disabled={busy || !secretInput.trim()}
            className="rounded-md bg-neutral-100 px-4 py-1.5 text-sm font-medium text-neutral-900 hover:bg-white disabled:opacity-40"
          >
            {busy ? "Saving…" : data?.has_secret ? "Rotate" : "Save"}
          </button>
          <button
            type="button"
            onClick={() => { setShowInput(false); setSecretInput(""); }}
            className="rounded-md px-3 py-1.5 text-sm text-neutral-500 hover:text-neutral-300"
          >
            Cancel
          </button>
        </form>
      )}

      {feedback && (
        <p className={`text-sm ${feedback.ok ? "text-green-400" : "text-red-400"}`}>
          {feedback.msg}
        </p>
      )}
    </section>
  );
}
