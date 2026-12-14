import type {
  ApiErrorBody,
  ApplicationCreate,
  ApplicationDetail,
  ApplicationPublicStatus,
  ApplicationReceipt,
  ApplicationStatus,
  ApprovalResult,
  AuditEntry,
  AuthResult,
  Child,
  ClientKind,
  GuardianLink,
  GuardianRelationship,
  HealthResponse,
  InvitationPreview,
  InviteResult,
  Member,
  MemberInvite,
  MemberStatus,
  MfaEnrollment,
  OtpRequestAccepted,
  Page,
  PlatformDashboard,
  ReadinessResponse,
  RecoveryResult,
  SchoolDetail,
  SchoolLifecycleStatus,
  SchoolProfile,
  SchoolRole,
  SchoolSummary,
  SessionInfo,
  SessionSummary,
  SetupRequest,
  StatusMessage,
  Student,
  ApplicationSummary,
} from "@schoolos/types";

/**
 * Typed HTTP client for the SchoolOS API, shared by web and mobile.
 *
 * - All failures surface as `ApiError` with a stable `code` and the server `requestId`
 *   so support can correlate client reports with server logs.
 * - Web: the session lives in an HttpOnly cookie the client never sees; unsafe requests
 *   carry the CSRF token from `getCsrfToken`. Mobile: `getAccessToken` supplies a bearer
 *   token held in the OS keystore. Tokens are never put in browser storage.
 * - Tenant context is always derived server-side from the authenticated membership —
 *   the client never sends a `school_id`.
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
  /** Web: "include" or "same-origin" so the session cookie is sent. */
  credentials?: RequestCredentials;
  /** Web: returns the CSRF token (from the readable schoolos_csrf cookie). */
  getCsrfToken?: () => string | null | undefined;
  /** Mobile: returns the current bearer access token. */
  getAccessToken?: () => string | null | undefined | Promise<string | null | undefined>;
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

    const method = init.method ?? "GET";
    const authHeaders: Record<string, string> = {};
    const access = options.getAccessToken ? await options.getAccessToken() : null;
    if (access) authHeaders.Authorization = `Bearer ${access}`;
    if (method !== "GET") {
      const csrf = options.getCsrfToken?.();
      if (csrf) authHeaders["X-CSRF-Token"] = csrf;
    }

    let response: Response;
    try {
      response = await doFetch(`${baseUrl}${path.startsWith("/") ? path : `/${path}`}`, {
        method,
        headers: {
          Accept: "application/json",
          ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}),
          ...options.headers,
          ...authHeaders,
          ...init.headers,
        },
        body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
        credentials: options.credentials,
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

  const post = <T>(path: string, body: unknown = {}) => request<T>(path, { method: "POST", body });
  const del = <T>(path: string) => request<T>(path, { method: "DELETE" });
  const get = <T>(path: string, query?: Record<string, string | number | null | undefined>) => request<T>(path + qs(query));

  return {
    request,
    health: () => request<HealthResponse>("/api/v1/health/live"),
    readiness: () => request<ReadinessResponse>("/api/v1/health/ready"),

    auth: {
      login: (identifier: string, password: string, client: ClientKind) =>
        post<AuthResult>("/api/v1/auth/login", { identifier, password, client }),
      mfaVerify: (mfa_token: string, code: string) => post<AuthResult>("/api/v1/auth/mfa/verify", { mfa_token, code }),
      mfaEnrollStart: (mfa_token: string) => post<MfaEnrollment>("/api/v1/auth/mfa/enroll/start", { mfa_token }),
      mfaEnrollConfirm: (mfa_token: string, code: string) => post<AuthResult>("/api/v1/auth/mfa/enroll/confirm", { mfa_token, code }),
      otpRequest: (phone: string) => post<OtpRequestAccepted>("/api/v1/auth/otp/request", { phone }),
      otpVerify: (phone: string, code: string, client: ClientKind) => post<AuthResult>("/api/v1/auth/otp/verify", { phone, code, client }),
      session: () => get<SessionInfo>("/api/v1/auth/session"),
      selectContext: (kind: "platform" | "school", membership_id?: string) =>
        post<SessionInfo>("/api/v1/auth/session/context", { kind, membership_id: membership_id ?? null }),
      refresh: (refresh_token: string) => post<AuthResult>("/api/v1/auth/refresh", { refresh_token }),
      logout: () => post<StatusMessage>("/api/v1/auth/logout"),
      logoutAll: () => post<StatusMessage>("/api/v1/auth/logout-all"),
      sessions: () => get<SessionSummary[]>("/api/v1/auth/sessions"),
      revokeSession: (id: string) => del<StatusMessage>(`/api/v1/auth/sessions/${encodeURIComponent(id)}`),
      invitation: (token: string) => get<InvitationPreview>(`/api/v1/auth/invitations/${encodeURIComponent(token)}`),
      acceptInvitation: (token: string, password: string) => post<StatusMessage>("/api/v1/auth/invitations/accept", { token, password }),
      activate: (token: string, password: string) => post<StatusMessage>("/api/v1/auth/account/activate", { token, password }),
      forgotPassword: (email: string) => post<StatusMessage>("/api/v1/auth/password/forgot", { email }),
      resetPassword: (token: string, password: string) => post<StatusMessage>("/api/v1/auth/password/reset", { token, password }),
      changePassword: (current_password: string, new_password: string) =>
        post<StatusMessage>("/api/v1/auth/password/change", { current_password, new_password }),
    },

    public: {
      submitApplication: (body: ApplicationCreate) => post<ApplicationReceipt>("/api/v1/public/school-applications", body),
      applicationStatus: (reference_code: string, contact_email: string) =>
        post<ApplicationPublicStatus>("/api/v1/public/school-applications/status", { reference_code, contact_email }),
    },

    platform: {
      dashboard: () => get<PlatformDashboard>("/api/v1/platform/dashboard"),
      applications: (q: { status?: ApplicationStatus; q?: string; page?: number; page_size?: number } = {}) =>
        get<Page<ApplicationSummary>>("/api/v1/platform/applications", q),
      application: (id: string) => get<ApplicationDetail>(`/api/v1/platform/applications/${encodeURIComponent(id)}`),
      approve: (id: string, reason?: string) =>
        post<ApprovalResult>(`/api/v1/platform/applications/${encodeURIComponent(id)}/approve`, { reason: reason || null }),
      reject: (id: string, reason: string) =>
        post<ApplicationDetail>(`/api/v1/platform/applications/${encodeURIComponent(id)}/reject`, { reason }),
      schools: (q: { status?: SchoolLifecycleStatus; q?: string; page?: number; page_size?: number } = {}) =>
        get<Page<SchoolSummary>>("/api/v1/platform/schools", q),
      school: (id: string) => get<SchoolDetail>(`/api/v1/platform/schools/${encodeURIComponent(id)}`),
      suspend: (id: string, reason: string) => post<SchoolDetail>(`/api/v1/platform/schools/${encodeURIComponent(id)}/suspend`, { reason }),
      reactivate: (id: string) => post<SchoolDetail>(`/api/v1/platform/schools/${encodeURIComponent(id)}/reactivate`, {}),
      audit: (
        q: {
          source?: "platform" | "school";
          school_id?: string;
          action?: string;
          outcome?: string;
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Page<AuditEntry>>("/api/v1/platform/audit", q),
    },

    school: {
      profile: () => get<SchoolProfile>("/api/v1/school/profile"),
      completeSetup: (body: SetupRequest) => post<SchoolProfile>("/api/v1/school/setup", body),
      members: (q: { role?: SchoolRole; status?: MemberStatus; q?: string; page?: number; page_size?: number } = {}) =>
        get<Page<Member>>("/api/v1/school/members", q),
      invite: (body: MemberInvite) => post<InviteResult>("/api/v1/school/members", body),
      suspendMember: (id: string) => post<Member>(`/api/v1/school/members/${encodeURIComponent(id)}/suspend`),
      reactivateMember: (id: string) => post<Member>(`/api/v1/school/members/${encodeURIComponent(id)}/reactivate`),
      revokeMember: (id: string) => post<Member>(`/api/v1/school/members/${encodeURIComponent(id)}/revoke`),
      resendInvitation: (id: string) => post<InviteResult>(`/api/v1/school/members/${encodeURIComponent(id)}/invitation`),
      startRecovery: (id: string) => post<RecoveryResult>(`/api/v1/school/members/${encodeURIComponent(id)}/recovery`),
      students: (q: { q?: string; page?: number; page_size?: number } = {}) => get<Page<Student>>("/api/v1/school/students", q),
      createStudent: (admission_number: string, full_name: string) =>
        post<Student>("/api/v1/school/students", { admission_number, full_name }),
      inviteStudent: (id: string) => post<InviteResult>(`/api/v1/school/students/${encodeURIComponent(id)}/login`),
      guardianLinks: (q: { student_id?: string; parent_membership_id?: string; status?: "pending" | "verified" | "revoked" } = {}) =>
        get<GuardianLink[]>("/api/v1/school/guardian-links", q),
      createGuardianLink: (student_id: string, parent_membership_id: string, relationship: GuardianRelationship) =>
        post<GuardianLink>("/api/v1/school/guardian-links", { student_id, parent_membership_id, relationship }),
      verifyGuardianLink: (id: string) => post<GuardianLink>(`/api/v1/school/guardian-links/${encodeURIComponent(id)}/verify`),
      revokeGuardianLink: (id: string, reason: string) =>
        post<GuardianLink>(`/api/v1/school/guardian-links/${encodeURIComponent(id)}/revoke`, { reason }),
      audit: (q: { action?: string; page?: number; page_size?: number } = {}) => get<Page<AuditEntry>>("/api/v1/school/audit", q),
    },

    me: {
      children: () => get<Child[]>("/api/v1/me/children"),
      child: (id: string) => get<Child>(`/api/v1/me/children/${encodeURIComponent(id)}`),
    },
  };
}

function qs(query?: Record<string, string | number | null | undefined>): string {
  if (!query) return "";
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query)) if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  const s = params.toString();
  return s ? `?${s}` : "";
}

/** User-presentable message for any thrown value. */
export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  return "Something went wrong. Please try again.";
}

/** Field-level validation messages from a 422 `validation_error`, keyed by field name. */
export function fieldErrors(error: unknown): Record<string, string> {
  if (!(error instanceof ApiError) || error.code !== "validation_error" || !Array.isArray(error.details)) return {};
  const out: Record<string, string> = {};
  for (const d of error.details as { loc?: unknown[]; msg?: string }[]) {
    const field = Array.isArray(d.loc) ? String(d.loc[d.loc.length - 1]) : "";
    if (field && !out[field]) out[field] = (d.msg ?? "Invalid value").replace(/^Value error, /, "");
  }
  return out;
}

export type ApiClient = ReturnType<typeof createApiClient>;
