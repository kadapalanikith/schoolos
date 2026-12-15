import type { NextConfig } from "next";

/** Baseline Content-Security-Policy (P1). Scripts and connections are same-origin only, so an
 * injected script can't load code from, or send data (e.g. an invitation token held in the
 * URL fragment) to, another origin. 'unsafe-inline' remains for Next.js's inline bootstrap
 * and the theme script; a nonce-based policy replaces it before production
 * (docs/TECHNICAL_DECISIONS.md, TD-032). */
const isDev = process.env.NODE_ENV !== "production";
const contentSecurityPolicy = [
  "default-src 'self'",
  `script-src 'self' 'unsafe-inline'${isDev ? " 'unsafe-eval'" : ""}`,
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

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  // Browsers ignore this over plain http, so it doesn't affect local development.
  { key: "Strict-Transport-Security", value: "max-age=31536000" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
  { key: "Cross-Origin-Opener-Policy", value: "same-origin" },
];

/** The browser talks only to this origin; /api/v1 is proxied to the API server so the
 * session cookie is first-party, HttpOnly and never exposed to scripts. */
const apiOrigin = (process.env.SCHOOLOS_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  transpilePackages: ["@schoolos/ui", "@schoolos/types", "@schoolos/tokens", "@schoolos/api-client"],
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${apiOrigin}/api/v1/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default config;
