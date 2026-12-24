import type { Permission, Role } from "./roles";

/** Development phase in which a destination becomes functional. */
export type Phase = "P1" | "P2" | "P3" | "P4";

export interface NavItem {
  id: string;
  label: string;
  /** Path relative to the role workspace root. */
  path: string;
  /** lucide icon name (kebab-case), resolved per platform. */
  icon: string;
  /** One-line description shown in empty states and tooltips. */
  description: string;
  availableIn: Phase;
  /** Shown as a bottom tab on mobile (max 5 per role — Hick's Law). */
  mobileTab?: boolean;
}

export interface NavGroup {
  label: string | null;
  items: NavItem[];
}

/**
 * Role-specific information architecture. Each role sees only what it needs,
 * grouped by task rather than by database entity.
 */
export const NAVIGATION: Record<Role, NavGroup[]> = {
  platform_super_admin: [
    {
      label: null,
      items: [
        {
          id: "overview",
          label: "Overview",
          path: "",
          icon: "layout-dashboard",
          description: "Platform health and pending work.",
          availableIn: "P1",
          mobileTab: true,
        },
        {
          id: "applications",
          label: "School applications",
          path: "applications",
          icon: "inbox",
          description: "Review and approve schools that registered.",
          availableIn: "P1",
          mobileTab: true,
        },
        {
          id: "schools",
          label: "Schools",
          path: "schools",
          icon: "building-2",
          description: "Every school on SchoolOS and its status.",
          availableIn: "P1",
          mobileTab: true,
        },
      ],
    },
    {
      label: "Governance",
      items: [
        {
          id: "audit",
          label: "Audit log",
          path: "audit",
          icon: "scroll-text",
          description: "Sensitive actions across the platform.",
          availableIn: "P1",
          mobileTab: true,
        },
        {
          id: "system",
          label: "System health",
          path: "system",
          icon: "activity",
          description: "Service status, queues and errors.",
          availableIn: "P4",
        },
        {
          id: "settings",
          label: "Settings",
          path: "settings",
          icon: "settings",
          description: "Platform configuration.",
          availableIn: "P1",
          mobileTab: true,
        },
      ],
    },
  ],
  school_admin: [
    {
      label: null,
      items: [
        {
          id: "today",
          label: "Today",
          path: "",
          icon: "sun",
          description: "Attendance, notices and tasks that need you today.",
          availableIn: "P2",
          mobileTab: true,
        },
      ],
    },
    {
      label: "People",
      items: [
        {
          id: "students",
          label: "Students",
          path: "students",
          icon: "users",
          description: "Admissions, profiles and guardians.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "staff",
          label: "Staff",
          path: "staff",
          icon: "id-card",
          description: "Teachers and staff, their roles and classes.",
          availableIn: "P1",
        },
      ],
    },
    {
      label: "Academics",
      items: [
        {
          id: "attendance",
          label: "Attendance",
          path: "attendance",
          icon: "calendar-check",
          description: "Daily registers for every class.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "classes",
          label: "Classes & subjects",
          path: "classes",
          icon: "layers",
          description: "Academic years, classes, sections, subjects and timetable.",
          availableIn: "P2",
        },
        {
          id: "exams",
          label: "Exams & results",
          path: "exams",
          icon: "clipboard-list",
          description: "Exam schedules, marks and report cards.",
          availableIn: "P3",
        },
      ],
    },
    {
      label: "Operations",
      items: [
        { id: "fees", label: "Fees", path: "fees", icon: "wallet", description: "Fee structures, dues and receipts.", availableIn: "P3" },
        {
          id: "notices",
          label: "Notices",
          path: "notices",
          icon: "megaphone",
          description: "Messages to classes, parents and staff.",
          availableIn: "P3",
          mobileTab: true,
        },
        {
          id: "reports",
          label: "Reports",
          path: "reports",
          icon: "chart-column",
          description: "Attendance, results and fee reports.",
          availableIn: "P4",
        },
        {
          id: "settings",
          label: "School settings",
          path: "settings",
          icon: "settings",
          description: "School profile, users and permissions.",
          availableIn: "P1",
        },
      ],
    },
  ],
  accountant: [
    {
      label: null,
      items: [
        {
          id: "fees",
          label: "Fees",
          path: "",
          icon: "wallet",
          description: "Collections, dues and what needs attention.",
          availableIn: "P3",
          mobileTab: true,
        },
        {
          id: "notices",
          label: "Notices",
          path: "notices",
          icon: "megaphone",
          description: "Messages from your school.",
          availableIn: "P3",
          mobileTab: true,
        },
      ],
    },
  ],
  teacher: [
    {
      label: null,
      items: [
        {
          id: "today",
          label: "Today",
          path: "",
          icon: "sun",
          description: "Your periods today, with attendance one tap away.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "attendance",
          label: "Attendance",
          path: "attendance",
          icon: "calendar-check",
          description: "Mark and review attendance for your classes.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "classes",
          label: "My classes",
          path: "classes",
          icon: "users",
          description: "Students in the classes you teach.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "marks",
          label: "Marks entry",
          path: "marks",
          icon: "pencil-line",
          description: "Enter and review marks for your subjects.",
          availableIn: "P3",
        },
        {
          id: "notices",
          label: "Notices",
          path: "notices",
          icon: "megaphone",
          description: "School notices and messages to your classes.",
          availableIn: "P3",
          mobileTab: true,
        },
      ],
    },
  ],
  student: [
    {
      label: null,
      items: [
        {
          id: "today",
          label: "Today",
          path: "",
          icon: "sun",
          description: "Your timetable and notices for today.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "attendance",
          label: "Attendance",
          path: "attendance",
          icon: "calendar-check",
          description: "Your attendance record.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "results",
          label: "Results",
          path: "results",
          icon: "award",
          description: "Your marks and report cards.",
          availableIn: "P3",
          mobileTab: true,
        },
        {
          id: "notices",
          label: "Notices",
          path: "notices",
          icon: "megaphone",
          description: "Messages from your school.",
          availableIn: "P3",
          mobileTab: true,
        },
      ],
    },
  ],
  parent: [
    {
      label: null,
      items: [
        {
          id: "overview",
          label: "Overview",
          path: "",
          icon: "house",
          description: "Today's attendance, recent marks and notices for your child.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "attendance",
          label: "Attendance",
          path: "attendance",
          icon: "calendar-check",
          description: "Day-by-day attendance.",
          availableIn: "P2",
          mobileTab: true,
        },
        {
          id: "results",
          label: "Results",
          path: "results",
          icon: "award",
          description: "Marks and report cards.",
          availableIn: "P3",
          mobileTab: true,
        },
        {
          id: "fees",
          label: "Fees",
          path: "fees",
          icon: "wallet",
          description: "Dues, payments and receipts.",
          availableIn: "P3",
          mobileTab: true,
        },
        {
          id: "notices",
          label: "Notices",
          path: "notices",
          icon: "megaphone",
          description: "Messages from the school and class teacher.",
          availableIn: "P3",
        },
      ],
    },
  ],
};

export function mobileTabs(role: Role): NavItem[] {
  return NAVIGATION[role].flatMap((g) => g.items).filter((i) => i.mobileTab);
}

export function findNavItem(role: Role, path: string): NavItem | undefined {
  return NAVIGATION[role].flatMap((g) => g.items).find((i) => i.path === path);
}

/* ------------------------------------------------------------------------------------
 * Authenticated workspace navigation (P1+). Items are shown only when the server-granted
 * session permissions include `permission` — derived, never hard-coded per role. Hiding an
 * item is a convenience: every endpoint behind it enforces the same permission server-side.
 * ---------------------------------------------------------------------------------- */

export interface WorkspaceNavItem {
  id: string;
  label: string;
  /** Path relative to the workspace root ("" = home). */
  href: string;
  icon: string;
  /** Required permission (any of, when a list), or null for items every signed-in user sees. */
  permission: Permission | readonly Permission[] | null;
  /** Bottom tab on mobile: always, or only for sessions holding any of these permissions. */
  mobileTab?: boolean | readonly Permission[];
}

export interface WorkspaceNavGroup {
  label: string | null;
  items: WorkspaceNavItem[];
}

export const WORKSPACE_NAVIGATION: WorkspaceNavGroup[] = [
  { label: null, items: [{ id: "home", label: "Home", href: "", icon: "house", permission: null, mobileTab: true }] },
  {
    label: "Platform",
    items: [
      { id: "platform-overview", label: "Overview", href: "platform", icon: "layout-dashboard", permission: "platform.schools.review" },
      {
        id: "applications",
        label: "School applications",
        href: "platform/applications",
        icon: "inbox",
        permission: "platform.schools.review",
        mobileTab: true,
      },
      {
        id: "schools",
        label: "Schools",
        href: "platform/schools",
        icon: "building-2",
        permission: "platform.schools.manage",
        mobileTab: true,
      },
      { id: "platform-audit", label: "Audit log", href: "platform/audit", icon: "scroll-text", permission: "platform.audit.read" },
    ],
  },
  {
    label: "Daily work",
    items: [
      {
        id: "attendance",
        label: "Attendance",
        href: "attendance",
        icon: "calendar-check",
        permission: ["attendance.mark", "attendance.read.school", "attendance.read.self", "attendance.read.linked_children"],
        mobileTab: true,
      },
      {
        id: "timetable",
        label: "Timetable",
        href: "timetable",
        icon: "clock",
        permission: ["school.timetable.manage", "timetable.read.own", "timetable.read.linked_children"],
        mobileTab: ["timetable.read.own"],
      },
      {
        id: "my-classes",
        label: "My classes",
        href: "my-classes",
        icon: "users",
        permission: "students.read.assigned_classes",
      },
      {
        id: "leave",
        label: "Leave",
        href: "leave",
        icon: "plane",
        permission: ["leave.request.self", "leave.request.linked_children", "leave.approve", "leave.approve.assigned_classes"],
      },
      { id: "calendar", label: "Calendar", href: "calendar", icon: "calendar-days", permission: "calendar.read" },
      {
        id: "reports",
        label: "Reports",
        href: "reports",
        icon: "chart-column",
        permission: ["school.reports.read", "attendance.read.assigned_classes"],
      },
    ],
  },
  {
    label: "Academics",
    items: [
      {
        id: "assignments",
        label: "Assignments",
        href: "assignments",
        icon: "notebook-pen",
        permission: ["assignments.manage.assigned", "assignments.read.school", "assignments.submit", "assignments.read.linked_children"],
        mobileTab: ["assignments.manage.assigned", "assignments.submit", "assignments.read.linked_children"],
      },
      {
        id: "exams",
        label: "Exams",
        href: "exams",
        icon: "clipboard-list",
        permission: ["exams.manage", "marks.enter", "marks.read.self", "marks.read.linked_children"],
      },
      { id: "marks", label: "Marks", href: "marks", icon: "pencil-line", permission: ["marks.enter", "marks.publish"] },
      {
        id: "report-cards",
        label: "Report cards",
        href: "report-cards",
        icon: "graduation-cap",
        permission: ["exams.manage", "marks.enter"],
      },
      { id: "results", label: "Results", href: "results", icon: "award", permission: ["marks.read.self", "marks.read.linked_children"] },
      { id: "analytics", label: "Analytics", href: "analytics", icon: "trending-up", permission: ["exams.manage", "marks.enter"] },
    ],
  },
  {
    label: "Fees & communication",
    items: [
      {
        id: "fees",
        label: "Fees",
        href: "fees",
        icon: "wallet",
        permission: ["fees.manage", "fees.read.linked_children", "fees.read.self"],
        mobileTab: ["fees.manage"],
      },
      { id: "announcements", label: "Announcements", href: "announcements", icon: "megaphone", permission: "notices.read" },
      {
        id: "messages",
        label: "Messages",
        href: "messages",
        icon: "message-square",
        permission: ["messages.oversee", "messages.assigned_classes", "messages.linked_children"],
      },
    ],
  },
  {
    label: "School",
    items: [
      { id: "students", label: "Students", href: "school/students", icon: "id-card", permission: "school.students.manage" },
      {
        id: "classes",
        label: "Classes & subjects",
        href: "school/classes",
        icon: "layers",
        permission: "school.academic_structure.manage",
      },
      { id: "staff", label: "Staff directory", href: "school/staff", icon: "briefcase", permission: "school.staff.manage" },
      {
        id: "people",
        label: "Accounts & invites",
        href: "school/people",
        icon: "users",
        permission: "school.staff.manage",
        mobileTab: true,
      },
      { id: "guardians", label: "Guardians", href: "school/guardians", icon: "shield-check", permission: "school.guardians.manage" },
      {
        id: "settings",
        label: "Year & settings",
        href: "school/settings",
        icon: "sliders-horizontal",
        permission: "school.settings.manage",
      },
      {
        id: "academic-settings",
        label: "Grading & exams setup",
        href: "school/academic-settings",
        icon: "ruler",
        permission: "exams.manage",
      },
      {
        id: "communication",
        label: "Channels & reminders",
        href: "school/communication",
        icon: "send",
        permission: "communication.manage",
      },
      { id: "setup", label: "School profile", href: "school/setup", icon: "settings", permission: "school.settings.manage" },
      { id: "school-audit", label: "Audit log", href: "school/audit", icon: "scroll-text", permission: "school.audit.read" },
    ],
  },
  {
    label: "Family",
    items: [
      {
        id: "children",
        label: "My children",
        href: "children",
        icon: "users",
        permission: "students.read.linked_children",
        mobileTab: true,
      },
    ],
  },
  {
    label: null,
    items: [
      { id: "notices", label: "Notifications", href: "notices", icon: "bell", permission: "notices.read" },
      { id: "account", label: "Account & security", href: "account", icon: "user-cog", permission: null, mobileTab: true },
    ],
  },
];

function grantedAny(granted: ReadonlySet<string>, required: Permission | readonly Permission[]): boolean {
  return typeof required === "string" ? granted.has(required) : required.some((p) => granted.has(p));
}

/** Navigation for a session: only items whose permission the server granted. */
export function workspaceNavigation(permissions: readonly string[]): WorkspaceNavGroup[] {
  const granted = new Set(permissions);
  return WORKSPACE_NAVIGATION.map((g) => ({
    ...g,
    items: g.items.filter((i) => i.permission === null || grantedAny(granted, i.permission)),
  })).filter((g) => g.items.length > 0);
}

/** At most five bottom tabs on mobile; "Account" is always kept as the last tab. */
export function workspaceTabs(permissions: readonly string[]): WorkspaceNavItem[] {
  const granted = new Set(permissions);
  const tabs = workspaceNavigation(permissions)
    .flatMap((g) => g.items)
    .filter((i) => i.mobileTab === true || (Array.isArray(i.mobileTab) && grantedAny(granted, i.mobileTab)));
  const account = tabs.find((t) => t.id === "account");
  const rest = tabs.filter((t) => t.id !== "account").slice(0, account ? 4 : 5);
  return account ? [...rest, account] : rest;
}
