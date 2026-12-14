/**
 * Roles and permissions. The server is the authority — this module exists so
 * clients can shape navigation and UI affordances. Never treat a client-side
 * permission check as authorization. See docs/USER_ROLES_AND_PERMISSIONS.md.
 */

export const ROLES = ["platform_super_admin", "school_admin", "teacher", "student", "parent"] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<Role, string> = {
  platform_super_admin: "Platform Super Admin",
  school_admin: "School Admin",
  teacher: "Teacher",
  student: "Student",
  parent: "Parent",
};

/** Platform roles act across tenants; all others are bound to exactly one school per membership. */
export const PLATFORM_ROLES: readonly Role[] = ["platform_super_admin"];
export const isTenantRole = (role: Role): boolean => !PLATFORM_ROLES.includes(role);

export const PERMISSIONS = [
  // platform
  "platform.schools.review",
  "platform.schools.manage",
  "platform.audit.read",
  // school configuration
  "school.settings.manage",
  "school.academic_structure.manage",
  "school.staff.manage",
  "school.students.manage",
  "school.guardians.manage",
  "school.audit.read",
  // attendance
  "attendance.mark",
  "attendance.read.school",
  "attendance.read.assigned_classes",
  "attendance.read.self",
  "attendance.read.linked_children",
  "attendance.qr.issue",
  // students
  "students.read.linked_children",
  // academics & exams
  "exams.manage",
  "marks.enter",
  "marks.publish",
  "marks.read.self",
  "marks.read.linked_children",
  // fees
  "fees.manage",
  "fees.read.linked_children",
  // communication
  "notices.publish",
  "notices.read",
] as const;
export type Permission = (typeof PERMISSIONS)[number];

export const ROLE_PERMISSIONS: Record<Role, readonly Permission[]> = {
  platform_super_admin: ["platform.schools.review", "platform.schools.manage", "platform.audit.read"],
  school_admin: [
    "school.settings.manage",
    "school.academic_structure.manage",
    "school.staff.manage",
    "school.students.manage",
    "school.guardians.manage",
    "school.audit.read",
    "attendance.mark",
    "attendance.read.school",
    "attendance.qr.issue",
    "exams.manage",
    "marks.publish",
    "fees.manage",
    "notices.publish",
    "notices.read",
  ],
  teacher: ["attendance.mark", "attendance.read.assigned_classes", "attendance.qr.issue", "marks.enter", "notices.publish", "notices.read"],
  student: ["attendance.read.self", "marks.read.self", "notices.read"],
  parent: [
    "students.read.linked_children",
    "attendance.read.linked_children",
    "marks.read.linked_children",
    "fees.read.linked_children",
    "notices.read",
  ],
};

export function roleCan(role: Role, permission: Permission): boolean {
  return ROLE_PERMISSIONS[role].includes(permission);
}
