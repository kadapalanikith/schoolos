"use client";

import { workspaceNavigation } from "@schoolos/types";
import { Callout, Card, CardContent, CardDescription, CardHeader, CardTitle } from "@schoolos/ui";
import Link from "next/link";
import { AdminHome, ParentHome, StudentHome, TeacherHome } from "@/components/ops/dashboards";
import { OfficeOverview } from "@/components/fees/overview";
import { PageHeader } from "@/components/workspace/page-header";
import { NavIcon } from "@/lib/icons";
import { useSession } from "@/lib/session";

const HINTS: Record<string, string> = {
  "platform-overview": "Pending applications and platform activity.",
  applications: "Review schools that registered and approve or reject them.",
  schools: "Every school, its status, suspension and reactivation.",
  "platform-audit": "Security-relevant events across the platform.",
};

/** Role home: a real-data dashboard for school roles, quick links for the platform. */
export default function WorkspaceHome() {
  const { session } = useSession();
  const ctx = session.context;
  const first = session.user.full_name.split(" ")[0];
  const setupPending = ctx?.school_status === "approved";
  return (
    <>
      <PageHeader
        title={`Hello, ${first}`}
        description={ctx?.kind === "platform" ? "SchoolOS platform administration." : (ctx?.school_name ?? "")}
      />
      {setupPending && session.permissions.includes("school.settings.manage") ? (
        <Callout tone="info" title="Finish setting up your school" className="mb-6">
          Your school was approved. Confirm its details to activate the workspace for your staff and parents.{" "}
          <Link className="font-semibold text-primary underline" href="/app/school/setup">
            Complete setup
          </Link>
        </Callout>
      ) : null}
      {ctx?.kind === "platform" ? (
        <PlatformLinks permissions={session.permissions} />
      ) : setupPending ? null : ctx?.role === "school_admin" ? (
        <AdminHome />
      ) : ctx?.role === "accountant" ? (
        <OfficeOverview />
      ) : ctx?.role === "teacher" ? (
        <TeacherHome />
      ) : ctx?.role === "student" ? (
        <StudentHome />
      ) : ctx?.role === "parent" ? (
        <ParentHome />
      ) : null}
    </>
  );
}

function PlatformLinks({ permissions }: { permissions: readonly string[] }) {
  const items = workspaceNavigation(permissions)
    .flatMap((g) => g.items)
    .filter((i) => i.id in HINTS);
  return (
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
  );
}
