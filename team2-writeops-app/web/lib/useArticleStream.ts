"use client";

// Live generation (handbook §16.1 + Step 10): listen to the SSE stream of one article.
//   node   {"node": "research", "status": "started" | "done"}  -> which step is running
//   token  {"t": " The"}                                        -> one more piece of the draft
//   done   {"status": "DRAFT_READY"}                            -> finished, stream closes
//   error  {"status": "FAILED", "message": "..."}               -> failed, stream closes
// The browser's EventSource sends our login cookies (same address, thanks to the proxy).

import { useEffect, useState } from "react";

export type NodeState = "started" | "done";
export type StreamEnd = { status: string; message?: string } | null;

export function useArticleStream(articleId: string, enabled: boolean) {
  const [draft, setDraft] = useState("");
  const [nodes, setNodes] = useState<Record<string, NodeState>>({});
  const [end, setEnd] = useState<StreamEnd>(null);

  // A new run starts (first generation, or a rewrite): start from an empty screen.
  // React's way to reset state when a prop changes: compare with the previous value during render.
  const [wasEnabled, setWasEnabled] = useState(enabled);
  if (enabled !== wasEnabled) {
    setWasEnabled(enabled);
    if (enabled) {
      setDraft("");
      setNodes({});
      setEnd(null);
    }
  }

  useEffect(() => {
    if (!enabled) return;
    const es = new EventSource(`/api/v1/articles/${encodeURIComponent(articleId)}/stream`);
    es.addEventListener("node", (e) => {
      const { node, status } = JSON.parse((e as MessageEvent).data);
      setNodes((n) => ({ ...n, [node]: status }));
    });
    es.addEventListener("token", (e) => setDraft((d) => d + JSON.parse((e as MessageEvent).data).t));
    for (const type of ["done", "error"]) {
      es.addEventListener(type, (e) => {
        const data = (e as MessageEvent).data;
        if (data) setEnd(JSON.parse(data));   // the browser's own "connection lost" error has no data
        if (data) es.close();                 // otherwise EventSource reconnects by itself
      });
    }
    return () => es.close();
  }, [articleId, enabled]);

  return { draft, nodes, end };
}
