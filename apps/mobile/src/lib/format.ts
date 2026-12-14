import { ROLE_LABELS, type ContextUnavailableReason, type Role } from "@schoolos/types";

export const REASON_TEXT: Record<ContextUnavailableReason, string> = {
  mfa_required: "Needs two-step verification. Sign in with your password and authenticator code.",
  password_required: "Sign in with your password to open this workspace.",
  school_suspended: "This school's access is suspended.",
  school_archived: "This school is no longer on SchoolOS.",
  school_setup_pending: "Your school is still being set up by its administrator.",
};

export function roleLabel(role: string): string {
  return ROLE_LABELS[role as Role] ?? role;
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  return new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" });
}
