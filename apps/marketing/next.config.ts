import type { NextConfig } from "next";

const securityHeaders = [
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

/** Public registration endpoints are proxied same-origin (no CORS, no cookies involved). */
const apiOrigin = (process.env.SCHOOLOS_API_URL ?? "http://127.0.0.1:8000").replace(/\/+$/, "");

const config: NextConfig = {
  reactStrictMode: true,
  poweredByHeader: false,
  transpilePackages: ["@schoolos/ui", "@schoolos/types", "@schoolos/tokens", "@schoolos/api-client"],
  async rewrites() {
    return [{ source: "/api/v1/public/:path*", destination: `${apiOrigin}/api/v1/public/:path*` }];
  },
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};

export default config;
