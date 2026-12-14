/** Contract types shared with the FastAPI backend (apps/api). Keep in sync with app/schemas. */

/** Every non-2xx API response uses this envelope. */
export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    request_id: string | null;
    details?: unknown;
  };
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
}

export interface ReadinessResponse extends HealthResponse {
  checks: Record<string, { ok: boolean; detail?: string }>;
}

/** Opaque identifiers — UUIDv7 strings generated server-side. */
export type SchoolId = string & { readonly __brand: "SchoolId" };
export type UserId = string & { readonly __brand: "UserId" };

export type SchoolStatus = "pending_review" | "active" | "suspended" | "rejected" | "archived";
