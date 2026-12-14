import type { ApiErrorBody, HealthResponse, ReadinessResponse } from "@schoolos/types";

/**
 * Minimal, typed HTTP client for the SchoolOS API.
 *
 * - All failures surface as `ApiError` with a stable `code` and the server `requestId`
 *   so support can correlate client reports with server logs.
 * - Auth (P1) will add credentials handling here; tenant context is always derived
 *   server-side from the authenticated membership — the client never sends a
 *   trusted `school_id`.
 * - In P1+ endpoint wrappers will be generated from the FastAPI OpenAPI schema.
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string | null;
  readonly details: unknown;

  constructor(status: number, code: string, message: string, requestId: string | null = null, details?: unknown) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.requestId = requestId;
    this.details = details;
  }

  /** True when retrying later may succeed (network, timeout, 429, 5xx). */
  get retryable(): boolean {
    return this.status === 0 || this.status === 408 || this.status === 429 || this.status >= 500;
  }
}

export interface ClientOptions {
  baseUrl: string;
  /** Request timeout in ms. Low-bandwidth networks need generous defaults. */
  timeoutMs?: number;
  fetch?: typeof fetch;
  headers?: Record<string, string>;
}

export interface RequestOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

function isErrorBody(value: unknown): value is ApiErrorBody {
  return typeof value === "object" && value !== null && "error" in value && typeof (value as ApiErrorBody).error?.code === "string";
}

export function createApiClient(options: ClientOptions) {
  const baseUrl = options.baseUrl.replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? 20_000;
  const doFetch = options.fetch ?? globalThis.fetch.bind(globalThis);

  async function request<T>(path: string, init: RequestOptions = {}): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(new DOMException("timeout", "TimeoutError")), timeoutMs);
    init.signal?.addEventListener("abort", () => controller.abort(init.signal?.reason), { once: true });

    let response: Response;
    try {
      response = await doFetch(`${baseUrl}${path.startsWith("/") ? path : `/${path}`}`, {
        method: init.method ?? "GET",
        headers: {
          Accept: "application/json",
          ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
          ...options.headers,
          ...init.headers,
        },
        body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
        signal: controller.signal,
      });
    } catch {
      const timedOut = controller.signal.aborted && !init.signal?.aborted;
      throw new ApiError(
        timedOut ? 408 : 0,
        timedOut ? "timeout" : "network_error",
        timedOut ? "The server took too long to respond." : "Could not reach SchoolOS. Check your connection.",
      );
    } finally {
      clearTimeout(timer);
    }

    const requestId = response.headers.get("x-request-id");
    const text = await response.text();
    let data: unknown = null;
    if (text) {
      try {
        data = JSON.parse(text);
      } catch {
        data = null;
      }
    }

    if (!response.ok) {
      if (isErrorBody(data)) {
        const e = data.error;
        throw new ApiError(response.status, e.code, e.message, e.request_id ?? requestId, e.details);
      }
      throw new ApiError(response.status, "http_error", `Request failed with status ${response.status}.`, requestId);
    }
    return data as T;
  }

  return {
    request,
    health: () => request<HealthResponse>("/api/v1/health/live"),
    readiness: () => request<ReadinessResponse>("/api/v1/health/ready"),
  };
}

export type ApiClient = ReturnType<typeof createApiClient>;
