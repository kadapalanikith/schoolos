"use client";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@schoolos/ui";
import Link from "next/link";
import { AuditTable } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

function Stat({ label, value, href }: { label: string; value: number; href?: string }) {
  const body = (
    <Card className="h-full">
      <CardHeader>
        <CardDescription>{label}</CardDescription>
        <CardTitle className="font-display text-3xl">{value}</CardTitle>
      </CardHeader>
      <CardContent />
    </Card>
  );
  return href ? (
    <Link href={href} className="rounded-xl focus-visible:outline-2 focus-visible:outline-ring">
      {body}
    </Link>
  ) : (
    body
  );
}

export default function PlatformOverview() {
  const { data, error, loading, reload } = useAsync(() => api.platform.dashboard(), []);
  return (
    <RequirePermission permission="platform.schools.review">
      <PageHeader title="Platform overview" description="Applications awaiting review and recent platform activity." />
      {loading && !data ? <LoadingRows rows={3} /> : null}
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {data ? (
        <>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Applications pending" value={data.applications_pending} href="/app/platform/applications?status=pending" />
            <Stat label="Active schools" value={data.schools_by_status.active ?? 0} href="/app/platform/schools?status=active" />
            <Stat label="Approved, setting up" value={data.schools_by_status.approved ?? 0} href="/app/platform/schools?status=approved" />
            <Stat label="Suspended" value={data.schools_by_status.suspended ?? 0} href="/app/platform/schools?status=suspended" />
          </div>
          <h2 className="mb-3 mt-8 font-display text-lg font-semibold">Recent platform events</h2>
          <AuditTable items={data.recent_events} />
        </>
      ) : null}
    </RequirePermission>
  );
}
