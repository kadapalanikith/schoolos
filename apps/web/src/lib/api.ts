import { createApiClient } from "@schoolos/api-client";

function readCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return match ? decodeURIComponent(match.slice(name.length + 1)) : null;
}

/**
 * Same-origin client: requests go to /api/v1 on this host (proxied to the API), so the
 * HttpOnly session cookie is sent automatically and never touched by scripts. Unsafe
 * requests carry the CSRF token from the readable `schoolos_csrf` cookie.
 */
export const api = createApiClient({
  baseUrl: "",
  credentials: "same-origin",
  timeoutMs: 20_000,
  getCsrfToken: () => readCookie("schoolos_csrf"),
});

/** Reads a one-time token from the URL fragment (#token=…). Fragments are never sent to
 * servers or written to access logs; the fragment is cleared after reading. */
export function takeFragmentToken(): string | null {
  if (typeof window === "undefined") return null;
  const params = new URLSearchParams(window.location.hash.replace(/^#/, ""));
  const token = params.get("token");
  if (token) window.history.replaceState(null, "", window.location.pathname + window.location.search);
  return token;
}

/** Only same-site relative paths are accepted as post-login destinations. */
export function safeNext(next: string | null): string {
  return next && next.startsWith("/app") && !next.startsWith("//") ? next : "/app";
}
