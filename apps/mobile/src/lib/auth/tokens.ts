import { ApiError, createApiClient } from "@schoolos/api-client";
import type { MobileTokens } from "@schoolos/types";
import { API_URL } from "../config";
import { clearDocuments } from "../document-cache";
import { type StoredSession, sessionStore } from "./session-store";

/** Unauthenticated client used only for refresh, so refreshing never recurses into itself. */
const refreshClient = createApiClient({ baseUrl: API_URL, timeoutMs: 30_000 });

let current: StoredSession | null = null;
let loaded = false;
let inflight: Promise<string | null> | null = null;
const listeners = new Set<() => void>();

/** Called when the server no longer accepts our tokens (expired, revoked, reused). */
export function onSignedOut(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export async function loadTokens(): Promise<boolean> {
  if (!loaded) {
    current = await sessionStore.read();
    loaded = true;
  }
  return current !== null;
}

export async function saveTokens(t: MobileTokens): Promise<void> {
  current = { accessToken: t.access_token, accessExpiresAt: t.access_expires_at, refreshToken: t.refresh_token };
  loaded = true;
  await sessionStore.write(current);
}

export async function clearTokens(): Promise<void> {
  current = null;
  loaded = true;
  clearDocuments();
  await sessionStore.clear();
}

async function refresh(): Promise<string | null> {
  const stored = current;
  if (!stored) return null;
  try {
    const result = await refreshClient.auth.refresh(stored.refreshToken);
    if (!result.tokens) throw new ApiError(401, "unauthenticated", "No tokens returned");
    await saveTokens(result.tokens);
    return result.tokens.access_token;
  } catch (e) {
    // Network trouble: keep the tokens and let the caller show an offline error.
    if (e instanceof ApiError && (e.status === 0 || e.status === 408 || e.status >= 500)) throw e;
    await clearTokens();
    listeners.forEach((l) => l());
    return null;
  }
}

/**
 * Bearer token for the next request. Refreshes up to 60 s before expiry; concurrent
 * callers share one refresh (a second refresh with the rotated-out token would be
 * treated as token theft and revoke the session).
 */
export async function getAccessToken(): Promise<string | null> {
  await loadTokens();
  if (!current) return null;
  if (new Date(current.accessExpiresAt).getTime() - Date.now() > 60_000) return current.accessToken;
  inflight ??= refresh().finally(() => {
    inflight = null;
  });
  return inflight;
}

/** Force a refresh after a 401 (e.g. clock skew). Returns false when signed out. */
export async function forceRefresh(): Promise<boolean> {
  await loadTokens();
  if (!current) return false;
  inflight ??= refresh().finally(() => {
    inflight = null;
  });
  return (await inflight) !== null;
}
