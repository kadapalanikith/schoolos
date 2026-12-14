/** Identity, session and workspace contracts. Mirrors apps/api/app/schemas. */

import type { Permission, Role } from "./roles";

export type ClientKind = "web" | "mobile";
export type SchoolRole = Exclude<Role, "platform_super_admin">;
export type ContextUnavailableReason =
  "mfa_required" | "password_required" | "school_suspended" | "school_archived" | "school_setup_pending";

export interface ContextOption {
  kind: "platform" | "school";
  membership_id: string | null;
  school_id: string | null;
  school_name: string | null;
  school_status: string | null;
  role: Role;
  available: boolean;
  unavailable_reason: ContextUnavailableReason | null;
}

export interface ActiveContext {
  kind: "platform" | "school";
  role: Role;
  membership_id: string | null;
  school_id: string | null;
  school_name: string | null;
  school_status: string | null;
}

export interface SessionUser {
  id: string;
  full_name: string;
  email_masked: string | null;
  phone_masked: string | null;
  mfa_enabled: boolean;
}

export interface SessionInfo {
  user: SessionUser;
  session_id: string;
  client: ClientKind;
  auth_method: "password" | "otp";
  context: ActiveContext | null;
  contexts: ContextOption[];
  permissions: Permission[];
}

export interface MobileTokens {
  access_token: string;
  refresh_token: string;
  access_expires_at: string;
  session_expires_at: string;
}

export interface AuthResult {
  status: "authenticated" | "mfa_required" | "mfa_enrollment_required";
  mfa_token: string | null;
  session: SessionInfo | null;
  tokens: MobileTokens | null;
}

export interface MfaEnrollment {
  secret: string;
  otpauth_uri: string;
}

export interface OtpRequestAccepted {
  status: "sent_if_eligible";
  retry_after: number;
}

export interface SessionSummary {
  id: string;
  client: ClientKind;
  auth_method: string;
  created_at: string;
  last_seen_at: string;
  user_agent: string | null;
  current: boolean;
}

export interface InvitationPreview {
  school_name: string;
  role: SchoolRole;
  full_name: string;
  email_masked: string | null;
  requires_new_password: boolean;
  expires_at: string;
}

export interface StatusMessage {
  status: string;
  message: string | null;
}
