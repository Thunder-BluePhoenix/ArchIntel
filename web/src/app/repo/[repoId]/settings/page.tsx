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
          <RepoCostPanel repoId={repoId} />
          <ProvidersPanel />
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

function RepoCostPanel({ repoId }: { repoId: string }) {
  const { data, isLoading } = useQuery({
    queryKey: ["repo-cost", repoId],
    queryFn: () => api.repoCost(repoId),
  });
  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-3">
      <div>
        <h2 className="font-medium text-neutral-200">Cost</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Estimated LLM + embedding spend for this repo (docs/20).
        </p>
      </div>
      {isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && (
        <div className="space-y-2 text-sm">
          <div className="flex gap-6">
            <Stat label="Total" value={`$${data.total_usd.toFixed(4)}`} />
            <Stat label="Indexing" value={`$${data.index_cost_usd.toFixed(4)}`} />
            <Stat label="LLM tokens" value={(data.llm_prompt_tokens + data.llm_completion_tokens).toLocaleString()} />
            <Stat label="Embed tokens" value={data.embed_tokens.toLocaleString()} />
          </div>
          {data.by_operation.length > 0 && (
            <div className="flex flex-wrap gap-2 pt-1">
              {data.by_operation.map((b) => (
                <span key={b.key} className="rounded bg-neutral-900 border border-neutral-800 px-2 py-0.5 text-xs text-neutral-400">
                  {b.key}: ${b.usd.toFixed(4)}
                </span>
              ))}
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function ProvidersPanel() {
  const { data, isLoading } = useQuery({
    queryKey: ["providers"],
    queryFn: () => api.providers(),
  });
  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-3">
      <div>
        <h2 className="font-medium text-neutral-200">Providers</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Configured LLM/embedding providers and the active chain (Phase 7).
        </p>
      </div>
      {isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && (
        <div className="space-y-2 text-sm">
          <p className="text-neutral-400">
            Active: <span className="text-neutral-200">{data.active.join(" → ") || "none"}</span>
            <span className="ml-3">Embedder: <span className="text-neutral-200">{data.embedder}</span></span>
          </p>
          <ul className="space-y-1">
            {data.providers.map((p) => (
              <li key={p.name} className="flex items-center gap-2 text-xs">
                <span
                  className={`inline-block h-1.5 w-1.5 rounded-full ${p.configured ? "bg-green-500" : "bg-neutral-600"}`}
                />
                <span className="text-neutral-300">{p.name}</span>
                <span className="text-neutral-600">{p.model}</span>
                <span className="text-neutral-600">
                  · {p.capabilities.context_window.toLocaleString()} ctx
                  {p.capabilities.streaming ? " · stream" : ""}
                  {p.capabilities.tools ? " · tools" : ""}
                </span>
                {!p.configured && <span className="text-neutral-600">(not configured)</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <div className="text-xs text-neutral-500">{label}</div>
      <div className="text-neutral-200">{value}</div>
    </div>
  );
}
