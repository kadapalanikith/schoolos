import type * as Ops from "@schoolos/types";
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
  /** Overrides the client's timeout: file uploads need longer on slow networks. */
  timeoutMs?: number;
}

const UPLOAD_TIMEOUT = 120_000;

function isErrorBody(value: unknown): value is ApiErrorBody {
  return typeof value === "object" && value !== null && "error" in value && typeof (value as ApiErrorBody).error?.code === "string";
}

const SLASH = 47; // "/".charCodeAt(0)

/** Scans back from the end: linear, unlike /\/+$/, which is quadratic on long runs of slashes. */
export function stripTrailingSlashes(value: string): string {
  let end = value.length;
  while (end > 0 && value.charCodeAt(end - 1) === SLASH) end--;
  return value.slice(0, end);
}

export function createApiClient(options: ClientOptions) {
  const baseUrl = stripTrailingSlashes(options.baseUrl);
  const timeoutMs = options.timeoutMs ?? 20_000;
  const doFetch = options.fetch ?? globalThis.fetch.bind(globalThis);

  async function request<T>(path: string, init: RequestOptions = {}): Promise<T> {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(new DOMException("timeout", "TimeoutError")), init.timeoutMs ?? timeoutMs);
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
  const put = <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", body });
  const patch = <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", body });
  const id = encodeURIComponent;
  /** Absolute URL for a GET the browser fetches itself (CSV downloads, images): web only,
   * where the session cookie authenticates it. */
  const url = (path: string, query?: Query) => `${baseUrl}${path}${qs(query)}`;
  const del = <T>(path: string) => request<T>(path, { method: "DELETE" });
  const get = <T>(path: string, query?: Query) => request<T>(path + qs(query));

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
      invitation: (token: string) => post<InvitationPreview>("/api/v1/auth/invitations/preview", { token }),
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
      teaching: () => get<Ops.MyTeaching>("/api/v1/me/teaching"),
      timetable: (student_id?: string) => get<Ops.TimetableView>("/api/v1/me/timetable", { student_id }),
      attendance: (q: { from?: string; to?: string } = {}) => get<Ops.StudentAttendance>("/api/v1/me/attendance", q),
    },

    /** M2: school configuration, academic years, terms and calendar. */
    config: {
      updateProfile: (body: Ops.ProfileUpdate) => patch<SchoolProfile>("/api/v1/school/profile", body),
      settings: () => get<Ops.SettingsOut>("/api/v1/school/settings"),
      updateSettings: (body: Ops.SettingsUpdate) => patch<Ops.SettingsOut>("/api/v1/school/settings", body),
      context: () => get<Ops.SchoolContext>("/api/v1/school/context"),
      years: () => get<Ops.YearOut[]>("/api/v1/school/academic-years"),
      createYear: (body: Ops.YearCreate) => post<Ops.YearOut>("/api/v1/school/academic-years", body),
      updateYear: (yearId: string, body: Ops.YearUpdate) => patch<Ops.YearOut>(`/api/v1/school/academic-years/${id(yearId)}`, body),
      activateYear: (yearId: string) => post<Ops.YearOut>(`/api/v1/school/academic-years/${id(yearId)}/activate`),
      closeYear: (yearId: string) => post<Ops.YearOut>(`/api/v1/school/academic-years/${id(yearId)}/close`),
      createTerm: (yearId: string, body: Ops.TermCreate) => post<Ops.TermOut>(`/api/v1/school/academic-years/${id(yearId)}/terms`, body),
      updateTerm: (termId: string, body: Ops.TermUpdate) => patch<Ops.TermOut>(`/api/v1/school/terms/${id(termId)}`, body),
      calendar: (q: { from?: string; to?: string; academic_year_id?: string; include_cancelled?: boolean } = {}) =>
        get<Ops.CalendarEventOut[]>("/api/v1/school/calendar", q),
      createEvent: (body: Ops.CalendarEventCreate) => post<Ops.CalendarEventOut>("/api/v1/school/calendar", body),
      updateEvent: (eventId: string, body: Ops.CalendarEventUpdate) =>
        patch<Ops.CalendarEventOut>(`/api/v1/school/calendar/${id(eventId)}`, body),
      cancelEvent: (eventId: string) => post<Ops.CalendarEventOut>(`/api/v1/school/calendar/${id(eventId)}/cancel`),
    },

    /** M2: classes, sections, subjects, rooms and teaching assignments. */
    academics: {
      structure: (academic_year_id?: string) => get<Ops.StructureOut>("/api/v1/school/structure", { academic_year_id }),
      classes: () => get<Ops.ClassOut[]>("/api/v1/school/classes"),
      createClass: (body: Ops.ClassCreate) => post<Ops.ClassOut>("/api/v1/school/classes", body),
      updateClass: (classId: string, body: Ops.ClassUpdate) => patch<Ops.ClassOut>(`/api/v1/school/classes/${id(classId)}`, body),
      subjects: () => get<Ops.SubjectOut[]>("/api/v1/school/subjects"),
      createSubject: (body: Ops.SubjectCreate) => post<Ops.SubjectOut>("/api/v1/school/subjects", body),
      updateSubject: (subjectId: string, body: Ops.SubjectUpdate) =>
        patch<Ops.SubjectOut>(`/api/v1/school/subjects/${id(subjectId)}`, body),
      rooms: () => get<Ops.RoomOut[]>("/api/v1/school/rooms"),
      createRoom: (body: Ops.RoomCreate) => post<Ops.RoomOut>("/api/v1/school/rooms", body),
      updateRoom: (roomId: string, body: Ops.RoomUpdate) => patch<Ops.RoomOut>(`/api/v1/school/rooms/${id(roomId)}`, body),
      sections: (academic_year_id?: string) => get<Ops.SectionOut[]>("/api/v1/school/sections", { academic_year_id }),
      createSection: (body: Ops.SectionCreate) => post<Ops.SectionOut>("/api/v1/school/sections", body),
      updateSection: (sectionId: string, body: Ops.SectionUpdate) =>
        patch<Ops.SectionOut>(`/api/v1/school/sections/${id(sectionId)}`, body),
      classSubjects: (q: { academic_year_id?: string; class_id?: string } = {}) =>
        get<Ops.ClassSubjectOut[]>("/api/v1/school/class-subjects", q),
      setClassSubject: (body: Ops.ClassSubjectSet) => put<Ops.ClassSubjectOut>("/api/v1/school/class-subjects", body),
      assignments: (q: { academic_year_id?: string; section_id?: string; teacher_membership_id?: string; include_ended?: boolean } = {}) =>
        get<Ops.AssignmentOut[]>("/api/v1/school/teaching-assignments", q),
      assign: (body: Ops.AssignmentCreate) => post<Ops.AssignmentOut>("/api/v1/school/teaching-assignments", body),
      endAssignment: (assignmentId: string) => post<Ops.AssignmentOut>(`/api/v1/school/teaching-assignments/${id(assignmentId)}/end`),
    },

    /** M2: student records, enrollment, lifecycle, photos and CSV import. */
    students: {
      list: (
        q: {
          q?: string;
          status?: Ops.StudentStatus;
          section_id?: string;
          class_id?: string;
          academic_year_id?: string;
          unenrolled?: boolean;
          sort?: "name" | "admission_number" | "roll_number" | "created_at" | "class";
          order?: "asc" | "desc";
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Page<Ops.StudentRow>>("/api/v1/school/students", q),
      ofSection: (sectionId: string) => get<Ops.StudentRow[]>(`/api/v1/school/sections/${id(sectionId)}/students`),
      create: (body: Ops.StudentCreateFull) => post<Ops.StudentRow>("/api/v1/school/students", body),
      get: (studentId: string) => get<Ops.StudentDetail>(`/api/v1/school/students/${id(studentId)}`),
      update: (studentId: string, body: Ops.StudentUpdate) => patch<Ops.StudentDetail>(`/api/v1/school/students/${id(studentId)}`, body),
      enroll: (studentId: string, body: Ops.EnrollRequest) =>
        post<Ops.StudentDetail>(`/api/v1/school/students/${id(studentId)}/enrollment`, body),
      lifecycle: (studentId: string, body: Ops.LifecycleRequest) =>
        post<Ops.StudentDetail>(`/api/v1/school/students/${id(studentId)}/lifecycle`, body),
      uploadPhoto: (studentId: string, content_base64: string) =>
        put<Ops.StudentDetail>(`/api/v1/school/students/${id(studentId)}/photo`, { content_base64 }),
      photoUrl: (studentId: string, version?: string) => url(`/api/v1/school/students/${id(studentId)}/photo`, { v: version }),
      promote: (body: Ops.PromoteRequest) => post<Ops.PromoteResult>("/api/v1/school/students/promote", body),
      importTemplateUrl: () => url("/api/v1/school/students/import/template"),
      importPreview: (csv_text: string, file_name?: string) =>
        post<Ops.ImportPreview>("/api/v1/school/students/import/preview", { csv_text, file_name: file_name ?? null }),
      importBatch: (batchId: string) => get<Ops.ImportPreview>(`/api/v1/school/students/import/${id(batchId)}`),
      importCommit: (batchId: string) => post<Ops.ImportPreview>(`/api/v1/school/students/import/${id(batchId)}/commit`),
      importDiscard: (batchId: string) => post<Ops.ImportPreview>(`/api/v1/school/students/import/${id(batchId)}/discard`),
    },

    /** M2: staff directory and guardian directory. */
    people: {
      staff: (q: { q?: string; role?: string; access_status?: string; page?: number; page_size?: number } = {}) =>
        get<Page<Ops.StaffRow>>("/api/v1/school/staff", q),
      staffMember: (membershipId: string) => get<Ops.StaffDetail>(`/api/v1/school/staff/${id(membershipId)}`),
      updateStaffProfile: (membershipId: string, body: Ops.StaffProfileUpdate) =>
        patch<Ops.StaffDetail>(`/api/v1/school/staff/${id(membershipId)}/profile`, body),
      assignEmployeeId: (membershipId: string) => post<Ops.StaffDetail>(`/api/v1/school/staff/${id(membershipId)}/employee-id`),
      guardians: (q: { q?: string; link_status?: "pending" | "verified" | "revoked"; page?: number; page_size?: number } = {}) =>
        get<Page<Ops.GuardianDirectoryEntry>>("/api/v1/school/guardians", q),
    },

    /** M2: bell schedule, timetable versions, slots with conflict checks, and views. */
    timetable: {
      periods: (academic_year_id?: string) => get<Ops.PeriodOut[]>("/api/v1/school/timetable/periods", { academic_year_id }),
      createPeriod: (body: Ops.PeriodCreate) => post<Ops.PeriodOut>("/api/v1/school/timetable/periods", body),
      updatePeriod: (periodId: string, body: Ops.PeriodUpdate) =>
        patch<Ops.PeriodOut>(`/api/v1/school/timetable/periods/${id(periodId)}`, body),
      versions: (academic_year_id?: string) => get<Ops.VersionOut[]>("/api/v1/school/timetable/versions", { academic_year_id }),
      createVersion: (body: Ops.VersionCreate) => post<Ops.VersionOut>("/api/v1/school/timetable/versions", body),
      publish: (versionId: string, body: Ops.PublishRequest = {}) =>
        post<Ops.VersionOut>(`/api/v1/school/timetable/versions/${id(versionId)}/publish`, body),
      check: (versionId: string, body: Ops.SlotCreate) =>
        post<Ops.ConflictCheck>(`/api/v1/school/timetable/versions/${id(versionId)}/check`, body),
      slots: (versionId: string, q: { section_id?: string; teacher_membership_id?: string; room_id?: string } = {}) =>
        get<Ops.SlotOut[]>(`/api/v1/school/timetable/versions/${id(versionId)}/slots`, q),
      createSlot: (versionId: string, body: Ops.SlotCreate) =>
        post<Ops.SlotOut>(`/api/v1/school/timetable/versions/${id(versionId)}/slots`, body),
      updateSlot: (slotId: string, body: Ops.SlotCreate) => put<Ops.SlotOut>(`/api/v1/school/timetable/slots/${id(slotId)}`, body),
      deleteSlot: (slotId: string) => del<null>(`/api/v1/school/timetable/slots/${id(slotId)}`),
      view: (q: { version_id?: string; section_id?: string; teacher_membership_id?: string; room_id?: string }) =>
        get<Ops.TimetableView>("/api/v1/school/timetable/view", q),
    },

    /** M2: registers, marking, corrections, QR check-in and summaries. */
    attendance: {
      open: (body: Ops.SessionOpen) => post<Ops.SessionDetail>("/api/v1/attendance/sessions", body),
      sessions: (q: { date?: string; section_id?: string } = {}) => get<Ops.SessionOut[]>("/api/v1/attendance/sessions", q),
      session: (sessionId: string) => get<Ops.SessionDetail>(`/api/v1/attendance/sessions/${id(sessionId)}`),
      mark: (sessionId: string, body: Ops.RecordsUpdate) =>
        put<Ops.SessionDetail>(`/api/v1/attendance/sessions/${id(sessionId)}/records`, body),
      close: (sessionId: string, body: Ops.CloseRequest = {}) =>
        post<Ops.SessionDetail>(`/api/v1/attendance/sessions/${id(sessionId)}/close`, body),
      correct: (recordId: string, body: Ops.CorrectionRequest) =>
        post<Ops.SessionDetail>(`/api/v1/attendance/records/${id(recordId)}/correct`, body),
      qrToken: (sessionId: string) => get<Ops.QrToken>(`/api/v1/attendance/sessions/${id(sessionId)}/qr`),
      restartQr: (sessionId: string) => post<Ops.SessionDetail>(`/api/v1/attendance/sessions/${id(sessionId)}/qr/restart`),
      checkIn: (token: string) => post<Ops.QrCheckInResult>("/api/v1/attendance/qr/check-in", { token }),
      overview: (date?: string, periodId?: string) =>
        get<Ops.AttendanceOverview>("/api/v1/attendance/overview", { date, period_id: periodId }),
      sectionSummary: (sectionId: string, q: { from?: string; to?: string } = {}) =>
        get<Ops.SectionSummary>(`/api/v1/attendance/sections/${id(sectionId)}/summary`, q),
      student: (studentId: string, q: { from?: string; to?: string } = {}) =>
        get<Ops.StudentAttendance>(`/api/v1/attendance/students/${id(studentId)}`, q),
    },

    /** M2: leave requests and decisions. */
    leave: {
      list: (
        q: { status?: Ops.LeaveStatus; kind?: "student" | "staff"; student_id?: string; from?: string; to?: string; mine?: boolean } = {},
      ) => get<Ops.LeaveOut[]>("/api/v1/leave", q),
      create: (body: Ops.LeaveCreate) => post<Ops.LeaveOut>("/api/v1/leave", body),
      decide: (leaveId: string, body: Ops.LeaveDecision) => post<Ops.LeaveOut>(`/api/v1/leave/${id(leaveId)}/decide`, body),
      cancel: (leaveId: string) => post<Ops.LeaveOut>(`/api/v1/leave/${id(leaveId)}/cancel`),
    },

    dashboard: {
      admin: () => get<Ops.AdminDashboard>("/api/v1/dashboard/admin"),
      teacher: () => get<Ops.TeacherDashboard>("/api/v1/dashboard/teacher"),
      student: () => get<Ops.StudentDashboard>("/api/v1/dashboard/student"),
      parent: () => get<Ops.ParentDashboard>("/api/v1/dashboard/parent"),
    },

    /** M2: printable reports (JSON) and their CSV downloads (`csvUrl`, web only). */
    reports: {
      get: (kind: ReportKind, q: Query = {}) => get<Ops.Report>(`/api/v1/reports/${kind}`, q),
      csvUrl: (kind: ReportKind, q: Query = {}) => url(`/api/v1/reports/${kind}`, { ...q, format: "csv" }),
    },

    /** M3: homework. Staff routes manage it, `mine`/`child` routes are the student and guardian side. */
    homework: {
      options: () => get<Ops.TeachingOption[]>("/api/v1/assignments/options"),
      list: (
        q: {
          section_id?: string;
          subject_id?: string;
          status?: Ops.AssignmentStatus;
          academic_year_id?: string;
          q?: string;
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Page<Ops.HomeworkOut>>("/api/v1/assignments", q),
      get: (homeworkId: string) => get<Ops.HomeworkOut>(`/api/v1/assignments/${id(homeworkId)}`),
      create: (body: Ops.HomeworkCreate) => post<Ops.HomeworkOut>("/api/v1/assignments", body),
      update: (homeworkId: string, body: Ops.HomeworkUpdate) => patch<Ops.HomeworkOut>(`/api/v1/assignments/${id(homeworkId)}`, body),
      remove: (homeworkId: string) => del<null>(`/api/v1/assignments/${id(homeworkId)}`),
      step: (homeworkId: string, action: "publish" | "close" | "reopen" | "release") =>
        post<Ops.HomeworkOut>(`/api/v1/assignments/${id(homeworkId)}/${action}`),
      limits: () => get<Ops.UploadLimits>("/api/v1/academic-files/limits"),
      addFile: (homeworkId: string, body: Ops.FileUpload) =>
        request<Ops.FileOut>(`/api/v1/assignments/${id(homeworkId)}/files`, { method: "POST", body, timeoutMs: UPLOAD_TIMEOUT }),
      removeFile: (homeworkId: string, fileId: string) => del<null>(`/api/v1/assignments/${id(homeworkId)}/files/${id(fileId)}`),
      fileUrl: (fileId: string) => url(`/api/v1/academic-files/${id(fileId)}`),
      submissions: (homeworkId: string) => get<Ops.SubmissionRow[]>(`/api/v1/assignments/${id(homeworkId)}/submissions`),
      submission: (submissionId: string) => get<Ops.SubmissionDetail>(`/api/v1/submissions/${id(submissionId)}`),
      review: (submissionId: string, body: Ops.ReviewInput) =>
        post<Ops.SubmissionDetail>(`/api/v1/submissions/${id(submissionId)}/review`, body),
      mine: (q: { subject_id?: string; due?: "upcoming" | "past" } = {}) => get<Ops.StudentAssignment[]>("/api/v1/me/assignments", q),
      child: (studentId: string, q: { subject_id?: string; due?: "upcoming" | "past" } = {}) =>
        get<Ops.StudentAssignment[]>(`/api/v1/me/children/${id(studentId)}/assignments`, q),
      mineOne: (homeworkId: string) => get<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}`),
      saveWork: (homeworkId: string, body: string) =>
        put<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}/submission`, { body }),
      addWorkFile: (homeworkId: string, body: Ops.FileUpload) =>
        request<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}/files`, {
          method: "POST",
          body,
          timeoutMs: UPLOAD_TIMEOUT,
        }),
      removeWorkFile: (homeworkId: string, fileId: string) =>
        del<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}/files/${id(fileId)}`),
      submit: (homeworkId: string) => post<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}/submit`),
      withdraw: (homeworkId: string) => post<Ops.StudentAssignment>(`/api/v1/me/assignments/${id(homeworkId)}/withdraw`),
    },

    /** M3: exam types, exams, papers and timetables. */
    exams: {
      types: () => get<Ops.ExamTypeOut[]>("/api/v1/exam-types"),
      createType: (body: Ops.ExamTypeInput) => post<Ops.ExamTypeOut>("/api/v1/exam-types", body),
      updateType: (typeId: string, body: Ops.ExamTypeUpdate) => patch<Ops.ExamTypeOut>(`/api/v1/exam-types/${id(typeId)}`, body),
      list: (academic_year_id?: string) => get<Ops.ExamOut[]>("/api/v1/exams", { academic_year_id }),
      get: (examId: string) => get<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}`),
      create: (body: Ops.ExamCreate) => post<Ops.ExamDetail>("/api/v1/exams", body),
      update: (examId: string, body: Ops.ExamUpdate) => patch<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}`, body),
      addPapers: (examId: string, body: Ops.PapersAdd) => post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/papers`, body),
      updatePaper: (examId: string, paperId: string, body: Ops.PaperUpdate) =>
        patch<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/papers/${id(paperId)}`, body),
      removePaper: (examId: string, paperId: string) => del<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/papers/${id(paperId)}`),
      schedule: (examId: string, body: Ops.ScheduleUpdate) => put<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/schedule`, body),
      generate: (examId: string, body: Ops.ScheduleGenerate) => post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/schedule/generate`, body),
      publish: (examId: string) => post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/publish`),
      cancel: (examId: string, reason: string) => post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/cancel`, { reason }),
      mine: () => get<Ops.ExamSlot[]>("/api/v1/me/exams"),
      child: (studentId: string) => get<Ops.ExamSlot[]>(`/api/v1/me/children/${id(studentId)}/exams`),
    },

    /** M3: marks registers, approval and published results. */
    marks: {
      registers: (q: { exam_id?: string; status?: Ops.MarksStatus } = {}) => get<Ops.RegisterOut[]>("/api/v1/marks/registers", q),
      register: (sittingId: string) => get<Ops.RegisterDetail>(`/api/v1/marks/registers/${id(sittingId)}`),
      save: (sittingId: string, body: Ops.MarksSave) => put<Ops.RegisterDetail>(`/api/v1/marks/registers/${id(sittingId)}`, body),
      submit: (sittingId: string) => post<Ops.RegisterDetail>(`/api/v1/marks/registers/${id(sittingId)}/submit`),
      review: (sittingId: string, body: Ops.RegisterReview) =>
        post<Ops.RegisterDetail>(`/api/v1/marks/registers/${id(sittingId)}/review`, body),
      publishResults: (examId: string, body: Ops.ResultsPublish) =>
        post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/results/publish`, body),
      withdrawResults: (examId: string, body: Ops.ResultsWithdraw) =>
        post<Ops.ExamDetail>(`/api/v1/exams/${id(examId)}/results/withdraw`, body),
      results: (examId: string, sectionId: string, version?: number) =>
        get<Ops.SectionResults>(`/api/v1/exams/${id(examId)}/results/${id(sectionId)}`, { version }),
      mine: () => get<Ops.ResultOut[]>("/api/v1/me/results"),
      child: (studentId: string) => get<Ops.ResultOut[]>(`/api/v1/me/children/${id(studentId)}/results`),
    },

    /** M3: grading schemes and academic policy. */
    grading: {
      settings: () => get<Ops.AcademicSettingsOut>("/api/v1/school/academic-settings"),
      updateSettings: (body: Ops.AcademicSettingsUpdate) => patch<Ops.AcademicSettingsOut>("/api/v1/school/academic-settings", body),
      uploadLogo: (content_base64: string) => put<Ops.AcademicSettingsOut>("/api/v1/school/academic-settings/logo", { content_base64 }),
      removeLogo: () => del<Ops.AcademicSettingsOut>("/api/v1/school/academic-settings/logo"),
      logoUrl: (version?: string) => url("/api/v1/school/academic-settings/logo", { v: version }),
      schemes: (q: { academic_year_id?: string; include_archived?: boolean } = {}) =>
        get<Ops.GradingSchemeOut[]>("/api/v1/school/grading-schemes", q),
      setScheme: (body: Ops.GradingSchemeSet) => put<Ops.GradingSchemeOut>("/api/v1/school/grading-schemes", body),
      archiveScheme: (schemeId: string) => post<Ops.GradingSchemeOut>(`/api/v1/school/grading-schemes/${id(schemeId)}/archive`),
    },

    /** M3: report card runs, cards and their PDFs. */
    reportCards: {
      runs: (q: { section_id?: string; status?: Ops.RunStatus } = {}) => get<Ops.RunOut[]>("/api/v1/report-cards/runs", q),
      createRun: (body: Ops.RunCreate) => request<Ops.RunDetail>("/api/v1/report-cards/runs", { method: "POST", body, timeoutMs: 60_000 }),
      run: (runId: string) => get<Ops.RunDetail>(`/api/v1/report-cards/runs/${id(runId)}`),
      step: (runId: string, action: "send" | "publish" | "discard") =>
        post<Ops.RunDetail>(`/api/v1/report-cards/runs/${id(runId)}/${action}`),
      returnRun: (runId: string, reason: string) => post<Ops.RunDetail>(`/api/v1/report-cards/runs/${id(runId)}/return`, { reason }),
      revise: (runId: string, reason: string) => post<Ops.RunDetail>(`/api/v1/report-cards/runs/${id(runId)}/revise`, { reason }),
      remarks: (cardId: string, body: Ops.RemarksInput) => put<Ops.ReportCardRow>(`/api/v1/report-cards/${id(cardId)}/remarks`, body),
      card: (cardId: string) => get<Ops.ReportCardOut>(`/api/v1/report-cards/${id(cardId)}`),
      pdfUrl: (cardId: string) => url(`/api/v1/report-cards/${id(cardId)}/pdf`),
      runPdfUrl: (runId: string) => url(`/api/v1/report-cards/runs/${id(runId)}/pdf`),
      mine: () => get<Ops.ReportCardListItem[]>("/api/v1/me/report-cards"),
      child: (studentId: string) => get<Ops.ReportCardListItem[]>(`/api/v1/me/children/${id(studentId)}/report-cards`),
    },

    /** M3: figures calculated from published results. */
    analytics: {
      trend: (q: { class_id?: string; academic_year_id?: string } = {}) => get<Ops.TrendPoint[]>("/api/v1/analytics/exams", q),
      exam: (examId: string) => get<Ops.ExamAnalytics>(`/api/v1/analytics/exams/${id(examId)}`),
      teacher: () => get<Ops.TeacherAnalytics>("/api/v1/analytics/teacher"),
      student: (studentId: string) => get<Ops.StudentProgress>(`/api/v1/analytics/students/${id(studentId)}`),
      mine: () => get<Ops.StudentProgress>("/api/v1/me/progress"),
      child: (studentId: string) => get<Ops.StudentProgress>(`/api/v1/me/children/${id(studentId)}/progress`),
    },

    /** M3: in-app notices, the personal agenda and the background worker's health. */
    notices: {
      list: (q: { unread_only?: boolean; limit?: number; before?: string } = {}) =>
        get<Ops.NotificationList>("/api/v1/me/notifications", q),
      read: (noticeId: string) => post<Ops.NotificationList>(`/api/v1/me/notifications/${id(noticeId)}/read`),
      readAll: () => post<Ops.NotificationList>("/api/v1/me/notifications/read-all"),
      agenda: (q: { from?: string; to?: string; student_id?: string } = {}) => get<Ops.AgendaItem[]>("/api/v1/me/agenda", q),
      jobs: () => get<Ops.JobsHealth>("/api/v1/school/jobs"),
      retryJob: (jobId: string) => post<Ops.JobsHealth>(`/api/v1/school/jobs/${id(jobId)}/retry`),
    },

    /** M4: fee configuration, invoices, payments and reports for the school office. */
    fees: {
      settings: () => get<Ops.FinanceSettingsOut>("/api/v1/fees/settings"),
      saveSettings: (body: Ops.FinanceSettingsInput) => put<Ops.FinanceSettingsOut>("/api/v1/fees/settings", body),
      classes: () => get<Ops.FeeClass[]>("/api/v1/fees/classes"),
      heads: () => get<Ops.FeeHeadOut[]>("/api/v1/fees/heads"),
      createHead: (body: Ops.FeeHeadInput) => post<Ops.FeeHeadOut>("/api/v1/fees/heads", body),
      updateHead: (headId: string, body: Ops.FeeHeadInput) => put<Ops.FeeHeadOut>(`/api/v1/fees/heads/${id(headId)}`, body),
      headStatus: (headId: string, status: "active" | "archived") =>
        post<Ops.FeeHeadOut>(`/api/v1/fees/heads/${id(headId)}/status`, { status }),
      plans: (q: { academic_year_id?: string; status?: Ops.PlanStatus } = {}) => get<Ops.FeePlanOut[]>("/api/v1/fees/plans", q),
      plan: (planId: string) => get<Ops.FeePlanOut>(`/api/v1/fees/plans/${id(planId)}`),
      createPlan: (body: Ops.FeePlanInput) => post<Ops.FeePlanOut>("/api/v1/fees/plans", body),
      updatePlan: (planId: string, body: Ops.FeePlanInput) => put<Ops.FeePlanOut>(`/api/v1/fees/plans/${id(planId)}`, body),
      planStep: (planId: string, action: "version" | "activate" | "archive") =>
        post<Ops.FeePlanOut>(`/api/v1/fees/plans/${id(planId)}/${action}`),
      assignPlan: (planId: string, body: Ops.AssignPlanInput) =>
        request<Ops.AssignResult>(`/api/v1/fees/plans/${id(planId)}/assign`, { method: "POST", body, timeoutMs: 60_000 }),
      changePlan: (studentId: string, body: Ops.ChangePlanInput) =>
        post<Ops.FeeAssignmentOut[]>(`/api/v1/fees/students/${id(studentId)}/plan`, body),
      setCategories: (studentId: string, body: Ops.AccountCategories) =>
        put<Ops.AccountCategories>(`/api/v1/fees/students/${id(studentId)}/categories`, body),

      concessions: (q: { status?: Ops.ConcessionStatus; student_id?: string } = {}) =>
        get<Ops.ConcessionOut[]>("/api/v1/fees/concessions", q),
      requestConcession: (body: Ops.ConcessionInput) => post<Ops.ConcessionOut>("/api/v1/fees/concessions", body),
      decideConcession: (concessionId: string, body: Ops.Decision) =>
        post<Ops.ConcessionOut>(`/api/v1/fees/concessions/${id(concessionId)}/decide`, body),
      revokeConcession: (concessionId: string, reason: string) =>
        post<Ops.ConcessionOut>(`/api/v1/fees/concessions/${id(concessionId)}/revoke`, { reason }),

      accounts: (
        q: {
          q?: string;
          class_id?: string;
          section_id?: string;
          show?: "all" | "due" | "overdue" | "credit" | "no_plan";
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Page<Ops.AccountRow>>("/api/v1/fees/accounts", q),
      account: (studentId: string) => get<Ops.StudentAccount>(`/api/v1/fees/accounts/${id(studentId)}`),
      openingBalance: (body: Ops.OpeningBalanceInput) => post<Ops.InvoiceDetail>("/api/v1/fees/opening-balances", body),

      invoices: (
        q: {
          q?: string;
          status?: Ops.InvoiceStatus | "unpaid";
          class_id?: string;
          section_id?: string;
          plan_id?: string;
          due_from?: string;
          due_to?: string;
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Ops.InvoiceList>("/api/v1/fees/invoices", q),
      invoice: (invoiceId: string) => get<Ops.InvoiceDetail>(`/api/v1/fees/invoices/${id(invoiceId)}`),
      createInvoice: (body: Ops.InvoiceInput) => post<Ops.InvoiceDetail>("/api/v1/fees/invoices", body),
      generate: (body: Ops.GenerateInput) =>
        request<Ops.GenerateResult>("/api/v1/fees/invoices/generate", { method: "POST", body, timeoutMs: 60_000 }),
      issue: (invoice_ids: string[]) =>
        request<Ops.BulkResult>("/api/v1/fees/invoices/issue", { method: "POST", body: { invoice_ids }, timeoutMs: 60_000 }),
      cancelInvoice: (invoiceId: string, reason: string) =>
        post<Ops.InvoiceDetail>(`/api/v1/fees/invoices/${id(invoiceId)}/cancel`, { reason }),
      pauseReminders: (invoiceId: string, paused: boolean) =>
        post<Ops.InvoiceOut>(`/api/v1/fees/invoices/${id(invoiceId)}/reminders`, { paused }),
      remind: (invoice_ids?: string[]) => post<Ops.RemindResult>("/api/v1/fees/reminders", { invoice_ids: invoice_ids ?? null }),

      adjustments: (q: { status?: Ops.AdjustmentStatus; student_id?: string } = {}) =>
        get<Ops.AdjustmentOut[]>("/api/v1/fees/adjustments", q),
      requestAdjustment: (body: Ops.AdjustmentInput) => post<Ops.AdjustmentOut>("/api/v1/fees/adjustments", body),
      decideAdjustment: (adjustmentId: string, body: Ops.Decision) =>
        post<Ops.AdjustmentOut>(`/api/v1/fees/adjustments/${id(adjustmentId)}/decide`, body),

      payments: (
        q: {
          q?: string;
          status?: Ops.PaymentStatus;
          method?: Ops.PaymentMethod;
          from?: string;
          to?: string;
          page?: number;
          page_size?: number;
        } = {},
      ) => get<Page<Ops.PaymentOut>>("/api/v1/fees/payments", q),
      payment: (paymentId: string) => get<Ops.PaymentDetail>(`/api/v1/fees/payments/${id(paymentId)}`),
      recordPayment: (body: Ops.PaymentInput) => post<Ops.PaymentDetail>("/api/v1/fees/payments", body),
      settlePayment: (paymentId: string, body: Ops.PaymentDecision) =>
        post<Ops.PaymentDetail>(`/api/v1/fees/payments/${id(paymentId)}/outcome`, body),
      refunds: (q: { status?: Ops.RefundStatus } = {}) => get<Ops.RefundOut[]>("/api/v1/fees/refunds", q),
      requestRefund: (paymentId: string, body: Ops.RefundInput) =>
        post<Ops.RefundOut>(`/api/v1/fees/payments/${id(paymentId)}/refunds`, body),
      decideRefund: (refundId: string, body: Ops.RefundDecision) =>
        request<Ops.RefundOut>(`/api/v1/fees/refunds/${id(refundId)}/decide`, { method: "POST", body, timeoutMs: 60_000 }),
      resolveRefund: (refundId: string, body: Ops.RefundDecision) =>
        post<Ops.RefundOut>(`/api/v1/fees/refunds/${id(refundId)}/resolve`, body),

      gateways: () => get<Ops.GatewayList>("/api/v1/fees/gateway"),
      addGateway: (body: Ops.GatewayInput) => post<Ops.GatewayList>("/api/v1/fees/gateway", body),
      rotateGateway: (accountId: string, body: Ops.GatewayRotate) =>
        post<Ops.GatewayList>(`/api/v1/fees/gateway/${id(accountId)}/secrets`, body),
      gatewayStatus: (accountId: string, active: boolean) =>
        post<Ops.GatewayList>(`/api/v1/fees/gateway/${id(accountId)}/status`, { active }),
      orders: () => get<Ops.GatewayActivity>("/api/v1/fees/orders"),
      compareOrders: () => request<Ops.GatewayCheck>("/api/v1/fees/orders/compare", { method: "POST", timeoutMs: 60_000 }),
      acceptOrder: (orderId: string) => post<Ops.GatewayActivity>(`/api/v1/fees/orders/${id(orderId)}/accept`),

      dashboard: () => get<Ops.FinanceDashboard>("/api/v1/fees/dashboard"),
      dayClose: (day?: string) => get<Ops.DayClose>("/api/v1/fees/reconciliation", { day }),
      count: (body: Ops.CountInput) => post<Ops.DayClose>("/api/v1/fees/reconciliation", body),
      report: (kind: FeeReportKind, q: { from?: string; to?: string; section_id?: string } = {}) =>
        get<Ops.Report>(`/api/v1/fees/reports/${kind}`, q),
      reportUrl: (kind: FeeReportKind, format: "csv" | "pdf", q: { from?: string; to?: string; section_id?: string } = {}) =>
        url(`/api/v1/fees/reports/${kind}`, { ...q, format }),
      receiptsOfDayUrl: (day: string) => url("/api/v1/fee-documents/receipts/pdf", { day }),
      documentUrl: (
        kind: "invoices" | "receipts" | "statements" | "concessions",
        documentId: string,
        q: { from?: string; to?: string } = {},
      ) => url(`/api/v1/fee-documents/${kind}/${id(documentId)}/pdf`, q),
    },

    /** M4: what a guardian sees and pays. `status: "paid"` is the provider's confirmation, nothing else is. */
    family: {
      children: () => get<Ops.ChildFees[]>("/api/v1/me/fees/children"),
      account: (studentId: string) => get<Ops.FamilyAccount>(`/api/v1/me/fees/children/${id(studentId)}`),
      invoice: (invoiceId: string) => get<Ops.InvoiceDetail>(`/api/v1/me/fees/invoices/${id(invoiceId)}`),
      checkout: (body: Ops.CheckoutInput) =>
        request<Ops.CheckoutOut>("/api/v1/me/fees/checkout", { method: "POST", body, timeoutMs: 45_000 }),
      order: (orderId: string) => get<Ops.CheckoutOut>(`/api/v1/me/fees/orders/${id(orderId)}`),
      own: () => get<Ops.StudentFees>("/api/v1/me/fees/own"),
    },

    /** M4: announcements, for their readers and their authors. */
    announcements: {
      mine: () => get<Ops.MyAnnouncement[]>("/api/v1/me/announcements", { limit: 100 }),
      read: (announcementId: string) => post<null>(`/api/v1/me/announcements/${id(announcementId)}/read`),
      acknowledge: (announcementId: string) => post<null>(`/api/v1/me/announcements/${id(announcementId)}/acknowledge`),
      list: (q: { status?: Ops.AnnouncementStatus; q?: string; limit?: number; offset?: number } = {}) =>
        get<Ops.AnnouncementRow[]>("/api/v1/announcements", q),
      get: (announcementId: string) => get<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}`),
      preview: (body: Ops.Audience) => post<Ops.AudiencePreview>("/api/v1/announcements/audience", body),
      create: (body: Ops.AnnouncementInput) => post<Ops.AnnouncementDetail>("/api/v1/announcements", body),
      update: (announcementId: string, body: Ops.AnnouncementInput) =>
        put<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}`, body),
      publish: (announcementId: string, at?: string | null) =>
        post<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}/publish`, { at: at ?? null }),
      unschedule: (announcementId: string) => post<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}/unschedule`),
      end: (announcementId: string, action: "cancel" | "archive", reason: string) =>
        post<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}/${action}`, { reason }),
      recipients: (announcementId: string) => get<Ops.RecipientRow[]>(`/api/v1/announcements/${id(announcementId)}/recipients`),
      addFile: (announcementId: string, body: Ops.AttachmentInput) =>
        request<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}/files`, {
          method: "POST",
          body,
          timeoutMs: UPLOAD_TIMEOUT,
        }),
      removeFile: (announcementId: string, fileId: string) =>
        del<Ops.AnnouncementDetail>(`/api/v1/announcements/${id(announcementId)}/files/${id(fileId)}`),
      fileUrl: (fileId: string) => url(`/api/v1/communication-files/${id(fileId)}`),
    },

    /** M4: conversations between guardians and the school. */
    conversations: {
      list: (q: { status?: Ops.ConversationStatus; escalated?: boolean; q?: string; limit?: number; offset?: number } = {}) =>
        get<Ops.ConversationRow[]>("/api/v1/conversations", q),
      contacts: (q?: string) => get<Ops.WritableStudent[]>("/api/v1/conversations/contacts", { q }),
      get: (conversationId: string) => get<Ops.ConversationDetail>(`/api/v1/conversations/${id(conversationId)}`),
      start: (body: Ops.ConversationInput) => post<Ops.ConversationDetail>("/api/v1/conversations", body),
      send: (conversationId: string, body: Ops.MessageInput) =>
        request<Ops.ConversationDetail>(`/api/v1/conversations/${id(conversationId)}/messages`, {
          method: "POST",
          body,
          timeoutMs: UPLOAD_TIMEOUT,
        }),
      end: (conversationId: string, action: "escalate" | "close", reason: string) =>
        post<Ops.ConversationDetail>(`/api/v1/conversations/${id(conversationId)}/${action}`, { reason }),
    },

    /** M4: channels, reminder rules, delivery history and personal preferences. */
    communication: {
      settings: () => get<Ops.CommunicationSettingsOut>("/api/v1/communication/settings"),
      saveSettings: (body: Ops.CommunicationSettingsInput) => put<Ops.CommunicationSettingsOut>("/api/v1/communication/settings", body),
      saveRule: (body: Ops.ReminderRuleInput) => put<Ops.CommunicationSettingsOut>("/api/v1/communication/rules", body),
      templates: () => get<Ops.TemplateOut[]>("/api/v1/communication/templates"),
      deliveries: (q: { channel?: Ops.Channel; status?: Ops.DeliveryStatus; page?: number; page_size?: number } = {}) =>
        get<Ops.DeliveryPage>("/api/v1/communication/deliveries", q),
      retry: (deliveryId: string) => post<null>(`/api/v1/communication/deliveries/${id(deliveryId)}/retry`),
      preferences: () => get<Ops.ChannelPreference[]>("/api/v1/me/contact-preferences"),
      savePreference: (body: Ops.PreferenceInput) => put<Ops.ChannelPreference[]>("/api/v1/me/contact-preferences", body),
      sendEmailCode: () => post<null>("/api/v1/me/contact-preferences/email/code"),
      confirmEmail: (code: string) => post<Ops.ChannelPreference[]>("/api/v1/me/contact-preferences/email/confirm", { code }),
    },

    /** M5: institutional intelligence, operational insights, and analytics reports. */
    intelligence: {
      admin: (
        q: {
          academic_year_id?: string;
          class_id?: string;
          section_id?: string;
          from?: string;
          to?: string;
          period?: "daily" | "weekly" | "monthly";
        } = {},
      ) => get<Ops.AdminIntelligence>("/api/v1/intelligence/admin", q),
      academic: (q: { academic_year_id?: string; class_id?: string; section_id?: string } = {}) =>
        get<Ops.AcademicIntelligence>("/api/v1/intelligence/academic", q),
      finance: (q: { from?: string; to?: string; class_id?: string; section_id?: string } = {}) =>
        get<Ops.FinanceIntelligence>("/api/v1/intelligence/finance", q),
      insights: () => get<Ops.InsightsResponse>("/api/v1/intelligence/insights"),
      reportUrl: (kind: string, format: "csv" | "pdf", q: Query = {}) =>
        `${baseUrl}/api/v1/intelligence/reports/${encodeURIComponent(kind)}${qs({ ...q, format })}`,
    },

    /** M5: DPDP parental consents and data-principal privacy requests. */
    privacy: {
      consents: () => get<Ops.GuardianConsentOut[]>("/api/v1/me/consents"),
      recordConsent: (body: { student_id: string; purpose: string; status: "granted" | "withdrawn"; policy_version?: string }) =>
        post<Ops.GuardianConsentOut>("/api/v1/me/consents", body),
      myRequests: () => get<Ops.PrivacyRequestOut[]>("/api/v1/me/privacy-requests"),
      submitRequest: (body: {
        student_id?: string | null;
        request_type: "access_export" | "correction" | "erasure" | "grievance";
        description: string;
      }) => post<Ops.PrivacyRequestOut>("/api/v1/me/privacy-requests", body),
      exportData: () => get<Record<string, unknown>>("/api/v1/me/privacy-export"),
      schoolRequests: (status_filter?: string) => get<Ops.PrivacyRequestOut[]>("/api/v1/school/privacy-requests", { status_filter }),
      updateRequest: (
        requestId: string,
        body: { status: "submitted" | "in_review" | "completed" | "rejected"; resolution_note?: string },
      ) => patch<Ops.PrivacyRequestOut>(`/api/v1/school/privacy-requests/${id(requestId)}`, body),
    },

    /** Development only: the payment simulator's own page. These routes don't exist in production. */
    simulator: {
      order: (ref: string) => get<SimulatedOrder>(`/api/v1/dev/payments/${id(ref)}`),
      choose: (ref: string, outcome: "paid" | "paid_late" | "failed" | "expired") =>
        post<{ status: string; return_url: string; webhook: string | null }>(`/api/v1/dev/payments/${id(ref)}`, { outcome }),
    },
  };
}

export interface SimulatedOrder {
  id: string;
  amount_minor: number;
  currency: string;
  description: string;
  status: string;
  return_url: string;
}

export const FEE_REPORTS = [
  "outstanding",
  "overdue",
  "billed",
  "collections",
  "daily",
  "monthly",
  "classes",
  "categories",
  "methods",
  "concessions",
  "refunds",
  "reconciliation",
] as const;
export type FeeReportKind = (typeof FEE_REPORTS)[number];

type Query = Record<string, string | number | boolean | null | undefined>;

function qs(query?: Query): string {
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

export type ReportKind =
  | "students"
  | "class-list"
  | "teacher-assignments"
  | "attendance/daily"
  | "attendance/monthly"
  | "attendance/student"
  | "attendance/class-summary"
  | "attendance/absence"
  | "leave"
  | "timetable";

export type ApiClient = ReturnType<typeof createApiClient>;
