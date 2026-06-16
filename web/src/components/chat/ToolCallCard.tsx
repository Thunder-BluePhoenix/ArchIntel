"use client";

import { useState } from "react";

import type { AgentToolCall } from "@/lib/hooks";

export function ToolCallCard({ tc }: { tc: AgentToolCall }) {
  const [open, setOpen] = useState(false);

  const hasResult = tc.result !== undefined;

  return (
    <div className="my-1 rounded-md border border-neutral-800 bg-neutral-900/60 text-xs">
      <button
        onClick={() => setOpen((s) => !s)}
        className="flex w-full items-center gap-2 px-3 py-1.5 text-left"
      >
        <span className="text-indigo-400">⚙</span>
        <span className="font-mono text-neutral-300">{tc.tool}</span>
        {hasResult ? (
          <span className="ml-auto text-green-500">done</span>
        ) : (
          <span className="ml-auto animate-pulse text-yellow-400">running…</span>
        )}
        <span className="text-neutral-600">{open ? "▲" : "▼"}</span>
      </button>

      {open && (
        <div className="border-t border-neutral-800 px-3 pb-2 pt-1.5">
          <p className="mb-1 text-neutral-500">Args</p>
          <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded bg-neutral-950 p-2 text-neutral-300">
            {JSON.stringify(tc.args, null, 2)}
          </pre>
          {hasResult && (
            <>
              <p className="mb-1 mt-2 text-neutral-500">Result (preview)</p>
              <pre className="overflow-x-auto whitespace-pre-wrap break-all rounded bg-neutral-950 p-2 text-neutral-400">
                {tc.result}
              </pre>
            </>
          )}
        </div>
      )}
    </div>
  );
}
