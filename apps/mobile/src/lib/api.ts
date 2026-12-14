import { createApiClient } from "@schoolos/api-client";
import { API_URL } from "./config";
import { getAccessToken } from "./auth/tokens";

/** Bearer-token client (no cookies, so no CSRF). Generous timeout for low-bandwidth networks. */
export const api = createApiClient({
  baseUrl: API_URL,
  timeoutMs: 30_000,
  getAccessToken,
});
