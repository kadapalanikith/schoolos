import type { Role } from "./roles";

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
