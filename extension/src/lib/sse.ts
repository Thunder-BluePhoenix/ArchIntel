// Streaming chat client (POST SSE via fetch reader; native EventSource is GET-only).

import { apiBase } from "@/lib/config";
import type { ChatResponse, Citation } from "@/lib/types";

export interface StreamHandlers {
  onCitations?: (c: Citation[]) => void;
  onToken?: (delta: string) => void;
  onError?: (e: { message: string; partial?: string }) => void;
  onDone?: (r: ChatResponse) => void;
}

export async function streamChat(
  repoId: string,
  message: string,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  const base = await apiBase();
  const res = await fetch(`${base}/chat`, {
    method: "POST",
    headers: { "content-type": "application/json", accept: "text/event-stream" },
    body: JSON.stringify({ repo_id: repoId, message, stream: true }),
    signal,
  });
  if (!res.ok || !res.body) {
    handlers.onError?.({ message: `chat failed (${res.status})` });
    return;
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";

  const dispatch = (frame: string) => {
    let event = "message";
    const data: string[] = [];
    for (const line of frame.split("\n")) {
      if (line.startsWith("event:")) event = line.slice(6).trim();
      else if (line.startsWith("data:")) data.push(line.slice(5).trim());
    }
    if (!data.length) return;
    let parsed: unknown;
    try {
      parsed = JSON.parse(data.join("\n"));
    } catch {
      return;
    }
    if (event === "citations") handlers.onCitations?.(parsed as Citation[]);
    else if (event === "token") handlers.onToken?.((parsed as { delta: string }).delta);
    else if (event === "error") handlers.onError?.(parsed as { message: string; partial?: string });
    else if (event === "done") handlers.onDone?.(parsed as ChatResponse);
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep: number;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const frame = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      if (frame.trim()) dispatch(frame);
    }
  }
  if (buffer.trim()) dispatch(buffer);
}
