"use client";

import type { ApplicationStatus } from "@schoolos/types";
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

const STATUS_TONE = { pending: "warning", approved: "success", rejected: "neutral" } as const;

function Applications() {
  const initial = (useSearchParams().get("status") as ApplicationStatus | null) ?? "pending";
  const [status, setStatus] = useState<ApplicationStatus | "all">(initial);
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(
    () => api.platform.applications({ status: status === "all" ? undefined : status, q: q.trim() || undefined, page, page_size: 20 }),
    [status, q, page],
  );
  return (
    <>
      <PageHeader title="School applications" description="Schools that registered on the website. Nothing is granted until you approve." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          aria-label="Filter by status"
          value={status}
          onValueChange={(v) => {
            setStatus(v);
            setPage(1);
          }}
          options={[
            { value: "pending", label: "Pending" },
            { value: "approved", label: "Approved" },
            { value: "rejected", label: "Rejected" },
            { value: "all", label: "All" },
          ]}
        />
        <Input
          aria-label="Search applications"
          placeholder="Search name, city, reference or email"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
          className="max-w-xs"
        />
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data ? (
        data.items.length === 0 ? (
          <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
            No applications match.
          </p>
        ) : (
          <ul className="grid gap-2" aria-busy={loading}>
            {data.items.map((a) => (
              <li key={a.id}>
                <Link
                  href={`/app/platform/applications/${a.id}`}
                  className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface p-4 hover:bg-muted"
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{a.school_name}</span>
                    <span className="text-sm text-muted-foreground">
                      {a.city}, {a.state} · {a.contact_name} · <span className="font-mono">{a.reference_code}</span>
                    </span>
                  </span>
                  <span className="text-sm text-muted-foreground">{formatDate(a.created_at)}</span>
                  <Badge tone={STATUS_TONE[a.status]}>{a.status}</Badge>
                </Link>
              </li>
            ))}
          </ul>
        )
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
    </>
  );
}

export default function ApplicationsPage() {
  return (
    <RequirePermission permission="platform.schools.review">
      <Suspense>
        <Applications />
      </Suspense>
    </RequirePermission>
  );
}
