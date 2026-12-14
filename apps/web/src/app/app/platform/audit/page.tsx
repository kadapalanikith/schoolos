"use client";

import { Input, Segmented } from "@schoolos/ui";
import { useState } from "react";
import { AuditTable, Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export default function PlatformAuditPage() {
  const [source, setSource] = useState<"platform" | "school">("platform");
  const [outcome, setOutcome] = useState<"all" | "success" | "denied" | "failure">("all");
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(
    () => api.platform.audit({ source, outcome: outcome === "all" ? undefined : outcome, action: action.trim() || undefined, page }),
    [source, outcome, action, page],
  );
  return (
    <RequirePermission permission="platform.audit.read">
      <PageHeader title="Audit log" description="Append-only. Secrets, codes and tokens are never recorded." />
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Segmented
          aria-label="Source"
          value={source}
          onValueChange={(v) => {
            setSource(v);
            setPage(1);
          }}
          options={[
            { value: "platform", label: "Platform & sign-in" },
            { value: "school", label: "School events" },
          ]}
        />
        <Segmented
          aria-label="Outcome"
          value={outcome}
          onValueChange={(v) => {
            setOutcome(v);
            setPage(1);
          }}
          options={[
            { value: "all", label: "All" },
            { value: "success", label: "Success" },
            { value: "denied", label: "Denied" },
            { value: "failure", label: "Failure" },
          ]}
        />
        <Input
          aria-label="Filter by action prefix"
          placeholder="Action, e.g. auth.login"
          value={action}
          onChange={(e) => {
            setAction(e.target.value);
            setPage(1);
          }}
          className="max-w-xs"
        />
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data ? <AuditTable items={data.items} showSchool={source === "school"} /> : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
    </RequirePermission>
  );
}
