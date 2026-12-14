"use client";

import { ROLE_LABELS, type Role } from "@schoolos/types";
import { Badge, cn } from "@schoolos/ui";
import { Building2, GraduationCap, HeartHandshake, School, UserRound } from "lucide-react";
import { useState } from "react";

const ROLES: Array<{ role: Role; Icon: typeof School; promise: string; jobs: string[] }> = [
  {
    role: "teacher",
    Icon: UserRound,
    promise: "Spend the period teaching, not filling registers.",
    jobs: [
      "Mark a class in seconds — only tap the exceptions",
      "See today's periods the moment you open the app",
      "Enter marks in a grid that works on a phone",
      "Send a notice to one class without a WhatsApp group",
    ],
  },
  {
    role: "parent",
    Icon: HeartHandshake,
    promise: "Know how your child's day went — at a glance.",
    jobs: [
      "Today's attendance on the first screen",
      "Marks and report cards in plain language",
      "Fee dues and receipts in one place",
      "Switch between children in one tap",
    ],
  },
  {
    role: "student",
    Icon: GraduationCap,
    promise: "Your timetable, results and notices — without the noise.",
    jobs: [
      "Today's timetable and what to bring",
      "Your own attendance and results",
      "School notices that matter to you",
      "No streaks, badges or pressure to keep scrolling",
    ],
  },
  {
    role: "school_admin",
    Icon: School,
    promise: "Run the school from one screen called Today.",
    jobs: [
      "See which classes haven't taken attendance yet",
      "Admissions, staff and class setup without spreadsheets",
      "Exam schedules, report cards and fee structures",
      "An audit trail for every sensitive change",
    ],
  },
  {
    role: "platform_super_admin",
    Icon: Building2,
    promise: "Approve and support schools safely, at scale.",
    jobs: [
      "Review school registrations before they go live",
      "Each school's data isolated from every other school",
      "Platform-wide audit log",
      "Health and status of the service",
    ],
  },
];

export function RoleTabs() {
  const [active, setActive] = useState<Role>("teacher");
  const current = ROLES.find((r) => r.role === active) ?? ROLES[0]!;

  return (
    <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
      <div
        role="tablist"
        aria-label="Choose a role"
        aria-orientation="vertical"
        className="flex min-w-0 gap-2 overflow-x-auto pb-1 lg:flex-col lg:overflow-visible"
      >
        {ROLES.map(({ role, Icon }) => (
          <button
            key={role}
            id={`tab-${role}`}
            role="tab"
            type="button"
            aria-selected={active === role}
            aria-controls={`panel-${role}`}
            tabIndex={active === role ? 0 : -1}
            onClick={() => setActive(role)}
            onKeyDown={(e) => {
              const i = ROLES.findIndex((r) => r.role === active);
              const next = e.key === "ArrowDown" || e.key === "ArrowRight" ? 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? -1 : 0;
              if (!next) return;
              e.preventDefault();
              const target = ROLES[(i + next + ROLES.length) % ROLES.length]!.role;
              setActive(target);
              document.getElementById(`tab-${target}`)?.focus();
            }}
            className={cn(
              "flex min-h-12 shrink-0 items-center gap-3 rounded-lg border px-4 text-left text-sm font-semibold transition-colors",
              active === role
                ? "border-primary bg-primary-soft text-primary-soft-foreground"
                : "border-border bg-surface text-muted-foreground hover:text-foreground",
            )}
          >
            <Icon className="size-5" aria-hidden />
            {ROLE_LABELS[role]}
          </button>
        ))}
      </div>
      <div
        id={`panel-${current.role}`}
        role="tabpanel"
        aria-labelledby={`tab-${current.role}`}
        key={current.role}
        className="min-w-0 animate-pop-in rounded-xl border border-border bg-surface p-6 sm:p-8"
      >
        <Badge tone="accent">{ROLE_LABELS[current.role]}</Badge>
        <p className="mt-4 font-display text-2xl font-semibold tracking-tight sm:text-3xl">{current.promise}</p>
        <ul className="mt-6 grid gap-3 sm:grid-cols-2">
          {current.jobs.map((j) => (
            <li key={j} className="flex gap-3 rounded-lg bg-surface-sunken p-4 text-sm">
              <span aria-hidden className="mt-1.5 size-2 shrink-0 rounded-full bg-accent" />
              {j}
            </li>
          ))}
        </ul>
        <p className="mt-6 text-xs text-muted-foreground">
          These describe the experience we are building. See the roadmap for what is available today.
        </p>
      </div>
    </div>
  );
}
