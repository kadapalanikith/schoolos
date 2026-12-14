import type { Role } from "@schoolos/types";
import { ROLE_LABELS } from "@schoolos/types";

const dateTime = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });
const date = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium" });

export const formatDateTime = (iso: string | null | undefined) => (iso ? dateTime.format(new Date(iso)) : "—");
export const formatDate = (iso: string | null | undefined) => (iso ? date.format(new Date(iso)) : "—");
export const roleLabel = (role: string) => ROLE_LABELS[role as Role] ?? role;

export const REASON_TEXT: Record<string, string> = {
  mfa_required: "Sign in with your password and authenticator code to use this workspace.",
  password_required: "Staff workspaces need your password sign-in.",
  school_suspended: "This school's access is suspended.",
  school_archived: "This school is archived.",
  school_setup_pending: "Your school is still being set up by its administrator.",
};
