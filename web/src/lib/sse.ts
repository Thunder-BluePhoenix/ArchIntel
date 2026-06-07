// Streaming chat client (docs/05 §5.3). Reads the text/event-stream from POST /chat and
// invokes typed callbacks per event. Uses fetch + a ReadableStream reader (POST SSE isn't
// supported by the native EventSource, which is GET-only).

import { API_BASE } from "@/lib/api";
import type { ChatRequest, ChatResponse, Citation } from "@/lib/types";

export interface StreamHandlers {
  onCitations?: (citations: Citation[]) => void;
  onToken?: (delta: string) => void;
  onError?: (err: { message: string; partial?: string; type?: string }) => void;
  onDone?: (response: ChatResponse) => void;
}

/** Stream a chat answer. Returns an abort function. */
export function streamChat(
  body: ChatRequest,
  handlers: StreamHandlers,
  signal?: AbortSignal,
): Promise<void> {
  return (async () => {
    const res = await fetch(`${API_BASE}/chat`, {
      method: "POST",
      headers: { "content-type": "application/json", accept: "text/event-stream" },
      body: JSON.stringify({ ...body, stream: true }),
      signal,
    });
    if (!res.ok || !res.body) {
      handlers.onError?.({ message: `chat request failed (${res.status})` });
      return;
    }

    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";

    // SSE frames are separated by a blank line; each frame has `event:` and `data:` lines.
    const dispatch = (frame: string) => {
      let eventName = "message";
      const dataLines: string[] = [];
      for (const line of frame.split("\n")) {
        if (line.startsWith("event:")) eventName = line.slice(6).trim();
        else if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
      }
      if (dataLines.length === 0) return;
      let parsed: unknown;
      try {
        parsed = JSON.parse(dataLines.join("\n"));
      } catch {
        return;
      }
      switch (eventName) {
        case "citations":
          handlers.onCitations?.(parsed as Citation[]);
          break;
        case "token":
          handlers.onToken?.((parsed as { delta: string }).delta);
          break;
        case "error":
          handlers.onError?.(parsed as { message: string; partial?: string });
          break;
        case "done":
          handlers.onDone?.(parsed as ChatResponse);
          break;
      }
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
  })();
}
