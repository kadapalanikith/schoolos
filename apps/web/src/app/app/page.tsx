"use client";

import { workspaceNavigation } from "@schoolos/types";
import { Callout, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@schoolos/ui";
import Link from "next/link";
import { PageHeader } from "@/components/workspace/page-header";
import { NavIcon } from "@/lib/icons";
import { useSession } from "@/lib/session";

const HINTS: Record<string, string> = {
  "platform-overview": "Pending applications and platform activity.",
  applications: "Review schools that registered and approve or reject them.",
  schools: "Every school, its status, suspension and reactivation.",
  "platform-audit": "Security-relevant events across the platform.",
  setup: "Your school's details and initial setup.",
  people: "Invite staff, add parents, manage access.",
  students: "Student records and student sign-ins.",
  guardians: "Link parents to students and verify relationships.",
  "school-audit": "Who did what in your school.",
  children: "The students your school has verified you as guardian of.",
  account: "Password, signed-in devices and sign-out.",
};

export default function WorkspaceHome() {
  const { session } = useSession();
  const ctx = session.context;
  const items = workspaceNavigation(session.permissions)
    .flatMap((g) => g.items)
    .filter((i) => i.id !== "home");
  const first = session.user.full_name.split(" ")[0];
  return (
    <>
      <PageHeader
        title={`Hello, ${first}`}
        description={ctx?.kind === "platform" ? "SchoolOS platform administration." : `${ctx?.school_name ?? ""}`}
      />
      {ctx?.school_status === "approved" && session.permissions.includes("school.settings.manage") ? (
        <Callout tone="info" title="Finish setting up your school" className="mb-6">
          Your school was approved. Confirm its details to activate the workspace for your staff and parents.{" "}
          <Link className="font-semibold text-primary underline" href="/app/school/setup">
            Complete setup
          </Link>
        </Callout>
      ) : null}
      {ctx?.role === "teacher" || ctx?.role === "student" ? (
        <Callout tone="info" title="More is on the way" className="mb-6">
          Attendance, timetables and marks arrive in the next phases. Your account and access are ready.
        </Callout>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {items.map((item) => (
          <Link key={item.id} href={`/app/${item.href}`} className="group rounded-xl focus-visible:outline-2 focus-visible:outline-ring">
            <Card className="h-full transition-colors group-hover:border-border-strong">
              <CardHeader>
                <span className="mb-2 grid size-10 place-items-center rounded-md bg-primary-soft text-primary-soft-foreground">
                  <NavIcon name={item.icon} className="size-5" />
                </span>
                <CardTitle>{item.label}</CardTitle>
                <CardDescription>{HINTS[item.id]}</CardDescription>
              </CardHeader>
              <CardContent />
            </Card>
          </Link>
        ))}
      </div>
    </>
  );
}
