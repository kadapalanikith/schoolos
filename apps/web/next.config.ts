import type { NextConfig } from "next";

/**
 * Security headers applied to all web responses.
 * Content-Security-Policy is generated per-request with a cryptographic nonce in
 * `src/middleware.ts` (replacing the P1 static `'unsafe-inline'` script-src).
 */
const securityHeaders = [
  // Browsers ignore HSTS over plain http, so it doesn't affect local development.
  { key: "Strict-Transport-Security", value: "max-age=31536000; includeSubDomains" },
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
