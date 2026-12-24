/** School registration, platform review and school workspace contracts. */

import type { SchoolRole } from "./auth";

export const BOARDS = ["CBSE", "ICSE", "STATE", "IB", "IGCSE", "OTHER"] as const;
export type Board = (typeof BOARDS)[number];

export const INDIAN_STATES = [
  "Andaman and Nicobar Islands",
  "Andhra Pradesh",
  "Arunachal Pradesh",
  "Assam",
  "Bihar",
  "Chandigarh",
  "Chhattisgarh",
  "Dadra and Nagar Haveli and Daman and Diu",
  "Delhi",
  "Goa",
  "Gujarat",
  "Haryana",
  "Himachal Pradesh",
  "Jammu and Kashmir",
  "Jharkhand",
  "Karnataka",
  "Kerala",
  "Ladakh",
  "Lakshadweep",
  "Madhya Pradesh",
  "Maharashtra",
  "Manipur",
  "Meghalaya",
  "Mizoram",
  "Nagaland",
  "Odisha",
  "Puducherry",
  "Punjab",
  "Rajasthan",
  "Sikkim",
  "Tamil Nadu",
  "Telangana",
  "Tripura",
  "Uttar Pradesh",
  "Uttarakhand",
  "West Bengal",
] as const;

export interface ApplicationCreate {
  school_name: string;
  address_line1: string;
  address_line2?: string | null;
  city: string;
  district?: string | null;
  state: string;
  postal_code: string;
  board?: Board | null;
  udise_code?: string | null;
  estimated_students?: number | null;
  contact_name: string;
  contact_role: string;
  contact_email: string;
  contact_phone: string;
  authorised: boolean;
}

export interface ApplicationReceipt {
  reference_code: string;
  status: "pending";
  message: string;
}

export interface ApplicationPublicStatus {
  reference_code: string;
  status: ApplicationStatus;
  submitted_at: string;
  decided_at: string | null;
}

export type ApplicationStatus = "pending" | "approved" | "rejected";
export type SchoolLifecycleStatus = "approved" | "active" | "suspended" | "archived";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export interface ApplicationSummary {
  id: string;
  reference_code: string;
  status: ApplicationStatus;
  school_name: string;
  city: string;
  state: string;
  contact_name: string;
  created_at: string;
  reviewed_at: string | null;
}

export interface ApplicationDetail extends ApplicationSummary {
  address_line1: string;
  address_line2: string | null;
  district: string | null;
  postal_code: string;
  board: string | null;
  udise_code: string | null;
  estimated_students: number | null;
  contact_role: string;
  contact_email: string;
  contact_phone: string;
  decision_reason: string | null;
  school_id: string | null;
  possible_duplicates: ApplicationSummary[];
}

export interface ApprovalResult {
  application: ApplicationDetail;
  school_id: string;
  invitation_delivered: boolean;
  activation_url: string | null;
}

export interface SchoolSummary {
  id: string;
  name: string;
  slug: string;
  status: SchoolLifecycleStatus;
  city: string | null;
  state: string | null;
  created_at: string;
  onboarding_completed_at: string | null;
}

export interface SchoolDetail extends SchoolSummary {
  address_line1: string | null;
  address_line2: string | null;
  district: string | null;
  postal_code: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  board: string | null;
  udise_code: string | null;
  timezone: string;
  locale: string;
  suspended_at: string | null;
  suspension_reason: string | null;
  member_counts: Partial<Record<SchoolRole, number>>;
}

export interface AuditEntry {
  id: string;
  created_at: string;
  action: string;
  outcome: "success" | "denied" | "failure";
  entity_type: string;
  entity_id: string | null;
  actor_user_id: string | null;
  actor_role: string | null;
  school_id: string | null;
  summary: string | null;
  metadata: Record<string, unknown>;
}

export interface PlatformDashboard {
  applications_pending: number;
  applications_total: number;
  schools_by_status: Partial<Record<SchoolLifecycleStatus, number>>;
  recent_events: AuditEntry[];
}

export interface SchoolProfile {
  id: string;
  name: string;
  status: SchoolLifecycleStatus;
  board: string | null;
  timezone: string;
  address_line1: string | null;
  address_line2: string | null;
  city: string | null;
  state: string | null;
  postal_code: string | null;
  contact_email: string | null;
  contact_phone: string | null;
  onboarding_completed_at: string | null;
}

export interface SetupRequest {
  name: string;
  board: Board | null;
  timezone: "Asia/Kolkata";
  address_line1: string;
  address_line2?: string | null;
  city: string;
  state: string;
  postal_code: string;
  contact_email: string;
  contact_phone: string;
}

export type MemberStatus = "invited" | "active" | "suspended" | "revoked";

export interface Member {
  membership_id: string;
  user_id: string;
  full_name: string;
  role: SchoolRole;
  status: MemberStatus;
  email_masked: string | null;
  phone_masked: string | null;
  login_id: string | null;
  created_at: string;
  invitation_expires_at: string | null;
}

export interface MemberInvite {
  role: "school_admin" | "accountant" | "teacher" | "parent";
  full_name: string;
  email?: string | null;
  phone?: string | null;
}

export interface InviteResult {
  member: Member;
  invitation_delivered: boolean;
  activation_url: string | null;
}

export interface RecoveryResult {
  delivered: boolean;
  reset_url: string | null;
}

export interface Student {
  id: string;
  admission_number: string;
  full_name: string;
  status: "active" | "inactive";
  has_login: boolean;
  created_at: string;
}

export type GuardianRelationship = "mother" | "father" | "guardian" | "grandparent" | "other";

export interface GuardianLink {
  id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  parent_membership_id: string;
  parent_name: string;
  parent_phone_masked: string | null;
  relationship: GuardianRelationship;
  status: "pending" | "verified" | "revoked";
  verified_by: string | null;
  verified_at: string | null;
  revoked_at: string | null;
  revocation_reason: string | null;
  created_at: string;
}

export interface Child {
  student_id: string;
  full_name: string;
  admission_number: string;
  relationship: GuardianRelationship;
  school_name: string;
  verified_at: string;
}
