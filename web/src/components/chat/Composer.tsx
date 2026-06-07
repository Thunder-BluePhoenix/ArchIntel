"use client";

import { useState } from "react";

export function Composer({
  busy,
  onSend,
  onStop,
}: {
  busy: boolean;
  onSend: (message: string) => void;
  onStop: () => void;
}) {
  const [value, setValue] = useState("");

  function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!value.trim() || busy) return;
    onSend(value.trim());
    setValue("");
  }

  return (
    <form onSubmit={submit} className="flex gap-2 border-t border-neutral-800 bg-neutral-950 p-4">
      <input
        type="text"
        value={value}
        onChange={(e) => setValue(e.target.value)}
        placeholder="Ask about this repository…"
        className="flex-1 rounded-md border border-neutral-700 bg-neutral-900 px-4 py-2.5 text-sm outline-none focus:border-neutral-500"
      />
      {busy ? (
        <button
          type="button"
          onClick={onStop}
          className="rounded-md border border-neutral-700 px-4 py-2.5 text-sm text-neutral-300"
        >
          Stop
        </button>
      ) : (
        <button
          type="submit"
          disabled={!value.trim()}
          className="rounded-md bg-neutral-100 px-5 py-2.5 text-sm font-medium text-neutral-900 disabled:opacity-40"
        >
          Send
        </button>
      )}
    </form>
  );
}
