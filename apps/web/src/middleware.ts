import { NextResponse, type NextRequest } from "next/server";

/**
 * Per-request nonce-based Content Security Policy (M5 Workstream B3).
 *
 * Replaces static `'unsafe-inline'` in `script-src` with a fresh 128-bit cryptographic
 * nonce on every request (`'nonce-<nonce>' 'strict-dynamic'`). The nonce is forwarded
 * to Next.js Server Components via the `x-nonce` request header so the inline theme
 * bootstrap script in `app/layout.tsx` executes under strict CSP.
 */
export function middleware(request: NextRequest) {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  const nonce = btoa(String.fromCharCode(...bytes));

  const isDev = process.env.NODE_ENV !== "production";
  const csp = [
    "default-src 'self'",
    isDev ? `script-src 'self' 'nonce-${nonce}' 'strict-dynamic' 'unsafe-eval'` : `script-src 'self' 'nonce-${nonce}' 'strict-dynamic'`,
    // Tailwind and inline style attributes require 'unsafe-inline' for styles only;
    // scripts remain strictly nonce-gated.
    "style-src 'self' 'unsafe-inline'",
    "img-src 'self' data: blob:",
    "font-src 'self' data:",
    `connect-src 'self'${isDev ? " ws: wss:" : ""}`,
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
    ...(isDev ? [] : ["upgrade-insecure-requests"]),
  ].join("; ");

  const requestHeaders = new Headers(request.headers);
  requestHeaders.set("x-nonce", nonce);
  requestHeaders.set("content-security-policy", csp);

  const response = NextResponse.next({
    request: {
      headers: requestHeaders,
    },
  });
  response.headers.set("Content-Security-Policy", csp);
  return response;
}

export const config = {
  matcher: [
    /*
     * Apply nonce CSP to all document routes; skip static assets and the /api/v1 proxy
     * (the FastAPI backend already sets its own strict `default-src 'none'` CSP).
     */
    {
      source: "/((?!api/v1|_next/static|_next/image|favicon.ico|icon.svg|apple-icon.png|manifest.webmanifest).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
