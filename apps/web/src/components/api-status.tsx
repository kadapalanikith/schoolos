"use client";

import { ApiError, createApiClient } from "@schoolos/api-client";
import { Badge } from "@schoolos/ui";
import { useEffect, useState } from "react";

const client = createApiClient({ baseUrl: process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000", timeoutMs: 5000 });

/** Live check against the API's liveness endpoint — proves the typed client end to end. */
export function ApiStatus() {
  const [state, setState] = useState<{ ok: boolean; text: string } | null>(null);
  useEffect(() => {
    client
      .health()
      .then((h) => setState({ ok: true, text: `API ${h.version} · ${h.environment}` }))
      .catch((e: unknown) => setState({ ok: false, text: e instanceof ApiError ? `API unreachable (${e.code})` : "API unreachable" }));
  }, []);
  if (!state) return <Badge tone="neutral">Checking API…</Badge>;
  return <Badge tone={state.ok ? "success" : "warning"}>{state.text}</Badge>;
}
