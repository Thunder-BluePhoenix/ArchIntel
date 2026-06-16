"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { WorkspaceNav } from "@/components/WorkspaceNav";
import { api, ApiClientError } from "@/lib/api";
import type { AgentProviderInfo } from "@/lib/types";

export default function SettingsPage({ params }: { params: { repoId: string } }) {
  const { repoId } = params;

  return (
    <main className="flex h-screen flex-col">
      <WorkspaceNav repoId={repoId} />
      <div className="min-h-0 flex-1 overflow-y-auto">
        <div className="mx-auto max-w-2xl space-y-8 px-6 py-6">
          <h1 className="text-lg font-medium">Repository settings</h1>
          <IntegrationsPanel />
          <WebhookSecretPanel repoId={repoId} />
          <RepoCostPanel repoId={repoId} />
          <ProvidersPanel />
          <AgentProvidersPanel />
          <MCPServerPanel />
        </div>
      </div>
    </main>
  );
}

interface IntegrationMeta {
  label: string;
  description: string;
  tokenLabel: string;
  features: string[];
  howToGet: {
    url: string;
    urlLabel: string;
    steps: string[];
    scopeNote?: string;
  };
}

const INTEGRATION_META: Record<string, IntegrationMeta> = {
  github: {
    label: "GitHub",
    tokenLabel: "Personal Access Token",
    description: "Unlocks PR / issue context in commit history, regression detection signals, and contributor statistics.",
    features: [
      "PR & issue links on commit history page",
      "Revert → issue root-cause links",
      "Contributor activity stats",
    ],
    howToGet: {
      url: "https://github.com/settings/tokens/new",
      urlLabel: "github.com → Settings → Tokens",
      steps: [
        "Go to GitHub → Profile photo → Settings",
        "Scroll to Developer settings → Personal access tokens → Tokens (classic)",
        'Click "Generate new token (classic)"',
        'Give it a name like "ArchIntel" and set an expiry',
        "Under Scopes, check: repo (full) + read:user + read:org",
        "Click Generate token and paste it here",
      ],
      scopeNote: "Minimum scopes needed: repo, read:user",
    },
  },
  linear: {
    label: "Linear",
    tokenLabel: "API Key",
    description: "Links gap findings to Linear issues, surfaces in-progress tickets alongside code gaps.",
    features: [
      "Gap → Linear issue linking",
      "In-progress ticket sidebar",
      "Cycle velocity correlation",
    ],
    howToGet: {
      url: "https://linear.app/settings/api",
      urlLabel: "linear.app → Settings → API",
      steps: [
        "Open Linear and click your workspace name (top-left)",
        "Go to Settings → Security & access → API keys",
        'Click "Create key", give it a label like "ArchIntel"',
        "Copy the key immediately — it won't be shown again",
        "Paste it here",
      ],
      scopeNote: "The key inherits your Linear account read permissions.",
    },
  },
};

function IntegrationsPanel() {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({
    queryKey: ["integrations"],
    queryFn: () => api.listIntegrations(),
  });

  const configured = new Set(data?.configured ?? []);
  const supported = data?.supported ?? ["github", "linear"];

  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-4">
      <div>
        <h2 className="font-medium text-neutral-200">External integrations</h2>
        <p className="mt-1 text-sm text-neutral-500">
          Connect external services to enrich commit history, gap findings, and analytics.
          Tokens are stored encrypted at rest (AES-CTR, same as webhook secrets).
        </p>
      </div>
      {isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      <div className="space-y-4">
        {supported.map((name) => (
          <IntegrationRow
            key={name}
            name={name}
            meta={INTEGRATION_META[name]}
            isConfigured={configured.has(name)}
            onChanged={() => qc.invalidateQueries({ queryKey: ["integrations"] })}
          />
        ))}
      </div>
    </section>
  );
}

function InfoPopover({ meta, onClose }: { meta: IntegrationMeta; onClose: () => void }) {
  return (
    <div className="mt-3 rounded-lg border border-neutral-700 bg-neutral-900 p-4 text-xs space-y-3">
      <div className="flex items-start justify-between gap-2">
        <p className="font-medium text-neutral-200">
          How to get a {meta.label} {meta.tokenLabel}
        </p>
        <button
          type="button"
          onClick={onClose}
          className="text-neutral-500 hover:text-neutral-300 text-sm leading-none"
          aria-label="Close"
        >
          ✕
        </button>
      </div>

      <ol className="space-y-1.5 text-neutral-400 list-none">
        {meta.howToGet.steps.map((step, i) => (
          <li key={i} className="flex gap-2">
            <span className="shrink-0 font-mono text-neutral-600">{i + 1}.</span>
            <span>{step}</span>
          </li>
        ))}
      </ol>

      {meta.howToGet.scopeNote && (
        <p className="text-neutral-500 border-t border-neutral-800 pt-2">
          <span className="text-neutral-400 font-medium">Scope: </span>
          {meta.howToGet.scopeNote}
        </p>
      )}

      <a
        href={meta.howToGet.url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1 rounded-md border border-neutral-700 bg-neutral-800 px-3 py-1.5 text-neutral-300 hover:bg-neutral-700 hover:text-white transition-colors"
      >
        Open {meta.howToGet.urlLabel}
        <span className="text-neutral-500">↗</span>
      </a>
    </div>
  );
}

function IntegrationRow({
  name,
  meta,
  isConfigured,
  onChanged,
}: {
  name: string;
  meta: IntegrationMeta | undefined;
  isConfigured: boolean;
  onChanged: () => void;
}) {
  const [showInput, setShowInput] = useState(false);
  const [showInfo, setShowInfo] = useState(false);
  const [tokenInput, setTokenInput] = useState("");
  const [feedback, setFeedback] = useState<{ ok: boolean; msg: string } | null>(null);

  const setMut = useMutation({
    mutationFn: (token: string) => api.setIntegration(name, token),
    onSuccess: () => {
      setTokenInput("");
      setShowInput(false);
      setFeedback({ ok: true, msg: "Token saved." });
      onChanged();
    },
    onError: (err) => {
      const msg = err instanceof ApiClientError ? err.message : "Failed to save token.";
      setFeedback({ ok: false, msg });
    },
  });

  const delMut = useMutation({
    mutationFn: () => api.deleteIntegration(name),
    onSuccess: () => {
      setFeedback({ ok: true, msg: "Integration disconnected." });
      onChanged();
    },
    onError: (err) => {
      const msg = err instanceof ApiClientError ? err.message : "Failed to remove token.";
      setFeedback({ ok: false, msg });
    },
  });

  const busy = setMut.isPending || delMut.isPending;
  const label = meta?.label ?? name;

  return (
    <div className="rounded-md border border-neutral-800 bg-neutral-950/40 p-4 space-y-3">
      <div className="flex items-start justify-between gap-3">
        <div className="flex-1 min-w-0">
          <div className="flex items-center gap-2">
            <span className="font-medium text-neutral-200 text-sm">{label}</span>
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-medium ${
                isConfigured
                  ? "bg-green-950 text-green-400 border border-green-800/40"
                  : "bg-neutral-900 text-neutral-500 border border-neutral-700"
              }`}
            >
              {isConfigured ? "● Connected" : "○ Not connected"}
            </span>
          </div>
          {meta && (
            <p className="mt-1 text-xs text-neutral-500">{meta.description}</p>
          )}
          {meta && !isConfigured && (
            <ul className="mt-2 space-y-0.5">
              {meta.features.map((f) => (
                <li key={f} className="text-[11px] text-neutral-600 before:content-['·_']">
                  {f}
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex items-center gap-2 shrink-0 text-sm">
          {!showInput && (
            <button
              onClick={() => {
                setShowInput(true);
                // auto-open guide when first connecting (not when rotating — user already knows)
                if (!isConfigured) setShowInfo(true);
                setFeedback(null);
              }}
              className="text-neutral-400 hover:text-neutral-200 underline"
            >
              {isConfigured ? "Rotate" : "Connect"}
            </button>
          )}
          {/* Info button — shows step-by-step guide for getting the token */}
          {!showInput && meta && (
            <button
              type="button"
              onClick={() => setShowInfo((v) => !v)}
              title={`How to get a ${meta.label} ${meta.tokenLabel}`}
              className={`flex h-5 w-5 items-center justify-center rounded-full border text-[11px] font-bold transition-colors ${
                showInfo
                  ? "border-neutral-500 bg-neutral-700 text-neutral-200"
                  : "border-neutral-700 text-neutral-500 hover:border-neutral-500 hover:text-neutral-300"
              }`}
            >
              ?
            </button>
          )}
          {isConfigured && !showInput && (
            <button
              onClick={() => { setFeedback(null); delMut.mutate(); }}
              disabled={busy}
              className="text-red-500 hover:text-red-400 underline disabled:opacity-50"
            >
              Disconnect
            </button>
          )}
        </div>
      </div>

      {showInfo && meta && (
        <InfoPopover meta={meta} onClose={() => setShowInfo(false)} />
      )}

      {showInput && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            setFeedback(null);
            setMut.mutate(tokenInput);
          }}
          className="flex gap-2"
        >
          <input
            type="password"
            value={tokenInput}
            onChange={(e) => setTokenInput(e.target.value)}
            placeholder={`Paste ${meta?.tokenLabel ?? "token"}…`}
            className="min-w-0 flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-3 py-1.5 text-sm text-neutral-100 placeholder-neutral-600 focus:border-neutral-500 focus:outline-none"
            autoFocus
          />
          <button
            type="submit"
            disabled={busy || !tokenInput.trim()}
            className="rounded-md bg-neutral-100 px-4 py-1.5 text-sm font-medium text-neutral-900 hover:bg-white disabled:opacity-40"
          >
            {busy ? "Saving…" : isConfigured ? "Rotate" : "Save"}
          </button>
          <button
            type="button"
            onClick={() => { setShowInput(false); setTokenInput(""); }}
            className="rounded-md px-3 py-1.5 text-sm text-neutral-500 hover:text-neutral-300"
          >
            Cancel
          </button>
        </form>
      )}

      {feedback && (
        <p className={`text-xs ${feedback.ok ? "text-green-400" : "text-red-400"}`}>
          {feedback.msg}
        </p>
      )}
    </div>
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

function AgentProvidersPanel() {
  const { data, isLoading } = useQuery({
    queryKey: ["agent-providers"],
    queryFn: () => api.agentProviders(),
  });

  const cred_env: Record<string, string> = {
    groq: "GROQ_API_KEY",
    anthropic: "ANTHROPIC_API_KEY",
    openai: "AGENT_OPENAI_API_KEY",
    ollama: "(none — local daemon)",
  };

  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-3">
      <div>
        <h2 className="font-medium text-neutral-200">Agent providers</h2>
        <p className="mt-1 text-sm text-neutral-500">
          LLM providers available to the agentic chat mode (doc 31). Set credentials via env vars,
          then pick a provider with <code className="text-neutral-400">AGENT_LLM_PROVIDER</code>.
        </p>
      </div>
      {isLoading && <p className="text-sm text-neutral-500">Loading…</p>}
      {data && (
        <div className="space-y-2">
          <p className="text-xs text-neutral-500">
            Default: <span className="text-neutral-300 font-mono">{data.default_provider || "groq"}</span>
          </p>
          <ul className="space-y-1.5">
            {data.providers.map((p: AgentProviderInfo) => (
              <li key={p.name} className="flex items-center gap-3 text-xs">
                <span
                  className={`inline-block h-1.5 w-1.5 shrink-0 rounded-full ${
                    p.configured ? "bg-green-500" : "bg-neutral-600"
                  }`}
                />
                <span className="w-20 text-neutral-300 font-mono">{p.name}</span>
                <span className="text-neutral-500 truncate">{p.model}</span>
                {!p.configured && (
                  <span className="ml-auto shrink-0 text-neutral-600">
                    set <code>{cred_env[p.name]}</code>
                  </span>
                )}
                {p.configured && (
                  <span className="ml-auto text-green-500 shrink-0">✓ ready</span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

function MCPServerPanel() {
  const [copied, setCopied] = useState(false);

  const snippet = JSON.stringify(
    {
      mcpServers: {
        archintel: {
          command: "uvx",
          args: ["archintel-mcp"],
          env: { GROQ_API_KEY: "your-key-here" },
        },
      },
    },
    null,
    2,
  );

  function copy() {
    void navigator.clipboard.writeText(snippet);
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <section className="rounded-lg border border-neutral-800 p-5 space-y-3">
      <div>
        <h2 className="font-medium text-neutral-200">MCP server</h2>
        <p className="mt-1 text-sm text-neutral-500">
          ArchIntel exposes 12 tools as an MCP server installable in Claude Desktop, Cursor,
          or any MCP-compatible client (doc 30). Install with{" "}
          <code className="text-neutral-400">uvx archintel-mcp</code>.
        </p>
      </div>
      <div className="relative rounded-md border border-neutral-800 bg-neutral-950">
        <pre className="overflow-x-auto p-4 text-xs text-neutral-400">{snippet}</pre>
        <button
          onClick={copy}
          className="absolute right-2 top-2 rounded border border-neutral-700 bg-neutral-900 px-2 py-1 text-[11px] text-neutral-400 hover:text-neutral-200 transition-colors"
        >
          {copied ? "Copied!" : "Copy"}
        </button>
      </div>
      <p className="text-xs text-neutral-600">
        Paste this into{" "}
        <code className="text-neutral-500">~/Library/Application Support/Claude/claude_desktop_config.json</code>
        {" "}and restart Claude Desktop.
      </p>
    </section>
  );
}
