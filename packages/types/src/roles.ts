/**
 * Roles and permissions. The server is the authority — this module exists so
 * clients can shape navigation and UI affordances. Never treat a client-side
 * permission check as authorization. See docs/USER_ROLES_AND_PERMISSIONS.md.
 */

export const ROLES = ["platform_super_admin", "school_admin", "accountant", "teacher", "student", "parent"] as const;
export type Role = (typeof ROLES)[number];

export const ROLE_LABELS: Record<Role, string> = {
  platform_super_admin: "Platform Super Admin",
  school_admin: "School Admin",
  accountant: "Accountant",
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
  "attendance.qr.check_in",
  // students
  "students.read.assigned_classes",
  "students.read.linked_children",
  // timetable & calendar
  "school.timetable.manage",
  "timetable.read.own",
  "timetable.read.linked_children",
  "calendar.read",
  // leave
  "leave.request.self",
  "leave.request.linked_children",
  "leave.approve",
  "leave.approve.assigned_classes",
  // reports
  "school.reports.read",
  // academics & exams
  "assignments.manage.assigned",
  "assignments.read.school",
  "assignments.submit",
  "assignments.read.linked_children",
  "exams.manage",
  "marks.enter",
  "marks.publish",
  "marks.read.self",
  "marks.read.linked_children",
  // fees
  "fees.manage",
  "fees.record_payments",
  "fees.approve",
  "fees.reports.read",
  "fees.gateway.manage",
  "fees.read.self",
  "fees.read.linked_children",
  "fees.pay.linked_children",
  // communication
  "notices.publish",
  "notices.manage",
  "notices.read",
  "messages.oversee",
  "messages.assigned_classes",
  "messages.linked_children",
  "communication.manage",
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
    "school.timetable.manage",
    "school.reports.read",
    "attendance.mark",
    "attendance.read.school",
    "attendance.qr.issue",
    "calendar.read",
    "leave.approve",
    "assignments.read.school",
    "exams.manage",
    "marks.publish",
    "fees.manage",
    "fees.record_payments",
    "fees.approve",
    "fees.reports.read",
    "fees.gateway.manage",
    "notices.publish",
    "notices.manage",
    "notices.read",
    "messages.oversee",
    "communication.manage",
  ],
  accountant: ["fees.manage", "fees.record_payments", "fees.reports.read", "calendar.read", "notices.read"],
  teacher: [
    "attendance.mark",
    "attendance.read.assigned_classes",
    "attendance.qr.issue",
    "students.read.assigned_classes",
    "timetable.read.own",
    "calendar.read",
    "leave.request.self",
    "leave.approve.assigned_classes",
    "assignments.manage.assigned",
    "marks.enter",
    "notices.publish",
    "notices.read",
    "messages.assigned_classes",
  ],
  student: [
    "attendance.read.self",
    "attendance.qr.check_in",
    "timetable.read.own",
    "calendar.read",
    "assignments.submit",
    "marks.read.self",
    "fees.read.self",
    "notices.read",
  ],
  parent: [
    "students.read.linked_children",
    "attendance.read.linked_children",
    "timetable.read.linked_children",
    "calendar.read",
    "leave.request.linked_children",
    "assignments.read.linked_children",
    "marks.read.linked_children",
    "fees.read.linked_children",
    "fees.pay.linked_children",
    "notices.read",
    "messages.linked_children",
  ],
};

export function roleCan(role: Role, permission: Permission): boolean {
  return ROLE_PERMISSIONS[role].includes(permission);
}
