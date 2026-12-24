"use client";

import { FEE_REPORTS, type FeeReportKind } from "@schoolos/api-client";
import type { Report } from "@schoolos/types";
import { Button, Card, CardContent, Field, Input } from "@schoolos/ui";
import { Download, Printer } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ClassFilter, ReportTable } from "@/components/fees/common";
import { Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

const LABEL: Record<FeeReportKind, string> = {
  outstanding: "Outstanding fees",
  overdue: "Overdue fees",
  billed: "Invoices issued",
  collections: "Payments received",
  daily: "Collection by day",
  monthly: "Collection by month",
  classes: "By class",
  categories: "By fee category",
  methods: "By payment method",
  concessions: "Concessions",
  refunds: "Refunds and reversals",
  reconciliation: "Daily close",
};

export default function FeeReportsPage() {
  return (
    <RequirePermission permission="fees.reports.read">
      <Suspense fallback={<LoadingRows />}>
        <Reports />
      </Suspense>
    </RequirePermission>
  );
}

function Reports() {
  const params = useSearchParams();
  const router = useRouter();
  const kind = FEE_REPORTS.find((k) => k === params.get("kind")) ?? "outstanding";
  const now = kind === "outstanding" || kind === "overdue";
  const [f, setF] = useState({ from: "", to: "", class_id: "", section_id: "" });
  const query = now ? { section_id: f.section_id } : { from: f.from, to: f.to };
  const { data, error, loading, reload } = useAsync<Report>(() => api.fees.report(kind, query), [kind, JSON.stringify(query)]);
  return (
    <>
      <div className="print:hidden">
        <PageHeader
          title="Fee reports"
          description="Calculated from the records each time. Running or downloading a report is noted in the audit log."
          actions={
            <>
              <Button variant="secondary" onClick={() => window.print()}>
                <Printer aria-hidden /> Print
              </Button>
              <Button asChild variant="secondary">
                <a href={api.fees.reportUrl(kind, "pdf", query)} download>
                  <Download aria-hidden /> PDF
                </a>
              </Button>
              <Button asChild>
                <a href={api.fees.reportUrl(kind, "csv", query)} download>
                  <Download aria-hidden /> CSV
                </a>
              </Button>
            </>
          }
        />
        <Card className="mb-6">
          <CardContent className="flex flex-wrap items-end gap-3 pt-6">
            <Field label="Report" className="min-w-56">
              <Select value={kind} onChange={(v) => router.replace(`/app/fees/reports?kind=${v}`)}>
                {FEE_REPORTS.map((k) => (
                  <option key={k} value={k}>
                    {LABEL[k]}
                  </option>
                ))}
              </Select>
            </Field>
            {now ? (
              <ClassFilter
                classId={f.class_id}
                sectionId={f.section_id}
                onChange={(class_id, section_id) => setF({ ...f, class_id, section_id })}
              />
            ) : (
              <>
                <Field label="From" hint="Start of the financial year if empty.">
                  <Input type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
                </Field>
                <Field label="To" hint="Today if empty.">
                  <Input type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} />
                </Field>
              </>
            )}
          </CardContent>
        </Card>
        {now && f.class_id && !f.section_id ? (
          <p className="mb-4 text-sm text-muted-foreground">Choose a section to narrow the report. All sections are shown now.</p>
        ) : null}
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !error ? <LoadingRows rows={8} /> : null}
      {data && !loading ? <ReportTable report={data} /> : null}
    </>
  );
}
