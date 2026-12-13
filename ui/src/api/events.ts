/**
 * Authenticated fetch()-based SSE subscriber sending Bearer token in headers (never URL query).
 */

import { getEndpoint } from "./client";

export interface StreamEvent {
  seq: number;
  type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export function subscribeEvents(
  sinceSeq: number,
  onEvent: (evt: StreamEvent) => void,
  onStatus?: (connected: boolean) => void
): () => void {
  const controller = new AbortController();
  let active = true;
  let lastSeq = sinceSeq;

  async function pump(): Promise<void> {
    while (active) {
      const ep = getEndpoint();
      if (!ep.baseUrl || ep.baseUrl.endsWith(":0") || !ep.token) {
        onStatus?.(false);
        await new Promise((r) => setTimeout(r, 1000));
        continue;
      }

      try {
        const res = await fetch(`${ep.baseUrl}/api/v1/events?since=${lastSeq}`, {
          headers: { Authorization: `Bearer ${ep.token}` },
          signal: controller.signal,
        });
        if (!res.ok || !res.body) {
          onStatus?.(false);
          await new Promise((r) => setTimeout(r, 2000));
          continue;
        }
        onStatus?.(true);
        const reader = res.body.getReader();
        const decoder = new TextDecoder("utf-8");
        let buffer = "";

        while (active) {
          const { done, value } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const frames = buffer.split("\n\n");
          buffer = frames.pop() ?? "";
          for (const frame of frames) {
            if (!frame.trim() || frame.startsWith(":")) continue;
            const lines = frame.split("\n");
            let dataLine = "";
            for (const line of lines) {
              if (line.startsWith("data:")) {
                dataLine += line.slice(5).trim();
              }
            }
            if (dataLine) {
              try {
                const evt = JSON.parse(dataLine) as StreamEvent;
                if (typeof evt.seq === "number" && evt.seq > lastSeq) {
                  lastSeq = evt.seq;
                }
                onEvent(evt);
              } catch {
                // Ignore malformed frame
              }
            }
          }
        }
      } catch {
        onStatus?.(false);
      }

      if (active) {
        await new Promise((r) => setTimeout(r, 1500));
      }
    }
  }

  void pump();

  return () => {
    active = false;
    controller.abort();
  };
}
