"use client";

import type { SchoolLifecycleStatus } from "@schoolos/types";
import { Badge, Input, Segmented } from "@schoolos/ui";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const SCHOOL_TONE = { approved: "warning", active: "success", suspended: "danger", archived: "neutral" } as const;

function Schools() {
  const initial = (useSearchParams().get("status") as SchoolLifecycleStatus | null) ?? "all";
  const [status, setStatus] = useState<SchoolLifecycleStatus | "all">(initial);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(
    () => api.platform.schools({ status: status === "all" ? undefined : status, q: q.trim() || undefined, page }),
    [status, q, page],
  );
  return (
    <>
      <PageHeader title="Schools" description="Schools on SchoolOS. Suspension blocks every member of the school on their next request." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          aria-label="Filter by status"
          value={status}
          onValueChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={[
            { value: "all", label: "All" },
            { value: "active", label: "Active" },
            { value: "approved", label: "Setting up" },
            { value: "suspended", label: "Suspended" },
          ]}
        />
        <Input
          aria-label="Search schools"
          placeholder="Search name or city"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          className="max-w-xs"
        />
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data && data.items.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">No schools match.</p>
      ) : null}
      {data && data.items.length > 0 ? (
        <ul className="grid gap-2">
          {data.items.map((s) => (
            <li key={s.id}>
              <Link
                href={`/app/platform/schools/${s.id}`}
                className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface p-4 hover:bg-muted"
              >
                <span className="min-w-0 flex-1">
                  <span className="block truncate font-semibold">{s.name}</span>
                  <span className="text-sm text-muted-foreground">{[s.city, s.state].filter(Boolean).join(", ") || "—"}</span>
                </span>
                <span className="text-sm text-muted-foreground">Since {formatDate(s.created_at)}</span>
                <Badge tone={SCHOOL_TONE[s.status]}>{s.status === "approved" ? "setting up" : s.status}</Badge>
              </Link>
            </li>
          ))}
        </ul>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
    </>
  );
}

export default function SchoolsPage() {
  return (
    <RequirePermission permission="platform.schools.manage">
      <Suspense>
        <Schools />
      </Suspense>
    </RequirePermission>
  );
}
