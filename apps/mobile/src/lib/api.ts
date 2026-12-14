import { createApiClient } from "@schoolos/api-client";

/** Generous timeout for low-bandwidth mobile networks. */
export const api = createApiClient({
  baseUrl: process.env.EXPO_PUBLIC_API_URL ?? "http://localhost:8000",
  timeoutMs: 30_000,
});
