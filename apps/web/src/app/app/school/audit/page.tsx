"use client";

import { Input } from "@schoolos/ui";
import { useState } from "react";
import { AuditTable, Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export default function SchoolAuditPage() {
  const [action, setAction] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(() => api.school.audit({ action: action.trim() || undefined, page }), [action, page]);
  return (
    <RequirePermission permission="school.audit.read">
      <PageHeader title="Audit log" description="Every sensitive change in your school. Records cannot be edited or deleted." />
      <Input
        aria-label="Filter by action prefix"
        placeholder="Action, e.g. guardian_link"
        value={action}
        onChange={(e) => {
          setAction(e.target.value);
          setPage(1);
        }}
        className="mb-4 max-w-xs"
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data ? <AuditTable items={data.items} /> : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
    </RequirePermission>
  );
}
