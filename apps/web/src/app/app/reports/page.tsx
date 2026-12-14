"use client";

import type { ReportKind } from "@schoolos/api-client";
import type { Report } from "@schoolos/types";
import { Button, Callout, Card, CardContent, Field, Input } from "@schoolos/ui";
import { Download, Printer } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { Select, addDays, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

type Param = "section_id" | "month" | "date" | "from" | "to" | "student_id" | "teacher_membership_id";

interface Kind {
  kind: ReportKind;
  label: string;
  params: Param[];
  required: Param[];
  /** Teachers can run these for their own sections. */
  teacher?: boolean;
}

const KINDS: Kind[] = [
  { kind: "attendance/daily", label: "Daily attendance", params: ["date"], required: [] },
  {
    kind: "attendance/monthly",
    label: "Monthly register (class)",
    params: ["section_id", "month"],
    required: ["section_id", "month"],
    teacher: true,
  },
  { kind: "attendance/class-summary", label: "Attendance by class", params: ["from", "to"], required: [] },
  { kind: "attendance/absence", label: "Absence list", params: ["from", "to"], required: [] },
  { kind: "attendance/student", label: "Student attendance history", params: ["student_id", "from", "to"], required: ["student_id"] },
  { kind: "class-list", label: "Class list", params: ["section_id"], required: ["section_id"], teacher: true },
  { kind: "students", label: "Student directory", params: ["section_id"], required: [] },
  { kind: "teacher-assignments", label: "Teacher assignments", params: [], required: [] },
  { kind: "timetable", label: "Timetable", params: ["section_id", "teacher_membership_id"], required: [] },
  { kind: "leave", label: "Leave register", params: ["from", "to"], required: [] },
];

export default function ReportsPage() {
  return (
    <RequirePermission permission={["school.reports.read", "attendance.read.assigned_classes"]}>
      <Suspense fallback={<LoadingRows />}>
        <Reports />
      </Suspense>
    </RequirePermission>
  );
}

function Reports() {
  const { can } = useSession();
  const admin = can("school.reports.read");
  const kinds = admin ? KINDS : KINDS.filter((k) => k.teacher);
  const params = useSearchParams();
  const router = useRouter();
  const ctx = useSchoolContext();
  const kind = kinds.find((k) => k.kind === params.get("kind")) ?? kinds[0]!;
  const [values, setValues] = useState<Partial<Record<Param, string>>>({});
  useEffect(() => {
    const v: Partial<Record<Param, string>> = {};
    for (const p of kind.params) {
      const q = params.get(p);
      if (q) v[p] = q;
    }
    if (ctx.data) {
      if (kind.params.includes("month") && !v.month) v.month = ctx.data.today.slice(0, 7);
      if (kind.params.includes("from") && !v.from) v.from = addDays(ctx.data.today, -30);
      if (kind.params.includes("to") && !v.to) v.to = ctx.data.today;
      if (kind.params.includes("date") && !v.date) v.date = ctx.data.today;
    }
    setValues(v);
  }, [kind, params, ctx.data]);

  const sections = useAsync(
    () => (admin ? api.academics.sections() : api.me.teaching().then((t) => t.sections.map((s) => ({ id: s.section_id, label: s.label })))),
    [admin],
  );
  const staff = useAsync(
    () =>
      admin && kind.params.includes("teacher_membership_id")
        ? api.people.staff({ role: "teacher", page_size: 200 })
        : Promise.resolve(null),
    [admin, kind],
  );
  const [studentQuery, setStudentQuery] = useState("");
  const students = useAsync(
    () =>
      kind.params.includes("student_id")
        ? api.students.list({ q: studentQuery || undefined, page_size: 50, sort: "name" })
        : Promise.resolve(null),
    [kind, studentQuery],
  );

  const ready = kind.required.every((p) => values[p]);
  const query = Object.fromEntries(Object.entries(values).filter(([k, v]) => v && kind.params.includes(k as Param)));
  const report = useAsync<Report | null>(
    () => (ready && ctx.data ? api.reports.get(kind.kind, query) : Promise.resolve(null)),
    [kind.kind, JSON.stringify(query), ready, !!ctx.data],
  );

  return (
    <>
      <div className="print:hidden">
        <PageHeader
          title="Reports"
          description="Every report prints cleanly and downloads as CSV for Excel or Google Sheets. Generating a report is recorded in the audit log."
          actions={
            report.data ? (
              <>
                <Button variant="secondary" onClick={() => window.print()}>
                  <Printer aria-hidden /> Print
                </Button>
                <Button asChild>
                  <a href={api.reports.csvUrl(kind.kind, query)} download>
                    <Download aria-hidden /> Download CSV
                  </a>
                </Button>
              </>
            ) : null
          }
        />
        <Card className="mb-6">
          <CardContent className="flex flex-wrap items-end gap-3 pt-6">
            <Field label="Report" className="min-w-56">
              <Select value={kind.kind} onChange={(v) => router.replace(`/app/reports?kind=${v}`)}>
                {kinds.map((k) => (
                  <option key={k.kind} value={k.kind}>
                    {k.label}
                  </option>
                ))}
              </Select>
            </Field>
            {kind.params.includes("section_id") ? (
              <Field label="Section" className="min-w-44">
                <Select value={values.section_id ?? ""} onChange={(v) => setValues({ ...values, section_id: v })}>
                  <option value="">{kind.required.includes("section_id") ? "Choose…" : "All sections"}</option>
                  {sections.data?.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
            {kind.params.includes("teacher_membership_id") ? (
              <Field label="Teacher" className="min-w-44">
                <Select value={values.teacher_membership_id ?? ""} onChange={(v) => setValues({ ...values, teacher_membership_id: v })}>
                  <option value="">Any</option>
                  {staff.data?.items.map((s) => (
                    <option key={s.membership_id} value={s.membership_id}>
                      {s.full_name}
                    </option>
                  ))}
                </Select>
              </Field>
            ) : null}
            {kind.params.includes("student_id") ? (
              <>
                <Field label="Find student">
                  <Input value={studentQuery} onChange={(e) => setStudentQuery(e.target.value)} />
                </Field>
                <Field label="Student" className="min-w-56">
                  <Select value={values.student_id ?? ""} onChange={(v) => setValues({ ...values, student_id: v })}>
                    <option value="">Choose…</option>
                    {students.data?.items.map((s) => (
                      <option key={s.id} value={s.id}>
                        {s.full_name} ({s.admission_number})
                      </option>
                    ))}
                  </Select>
                </Field>
              </>
            ) : null}
            {kind.params.includes("month") ? (
              <Field label="Month">
                <Input type="month" value={values.month ?? ""} onChange={(e) => setValues({ ...values, month: e.target.value })} />
              </Field>
            ) : null}
            {kind.params.includes("date") ? (
              <Field label="Date">
                <Input type="date" value={values.date ?? ""} onChange={(e) => setValues({ ...values, date: e.target.value })} />
              </Field>
            ) : null}
            {kind.params.includes("from") ? (
              <Field label="From">
                <Input type="date" value={values.from ?? ""} onChange={(e) => setValues({ ...values, from: e.target.value })} />
              </Field>
            ) : null}
            {kind.params.includes("to") ? (
              <Field label="To">
                <Input type="date" value={values.to ?? ""} onChange={(e) => setValues({ ...values, to: e.target.value })} />
              </Field>
            ) : null}
          </CardContent>
        </Card>
      </div>
      {!ready ? (
        <Callout tone="info">
          Choose {kind.required.map((r) => r.replace("_id", "").replace("_", " ")).join(" and ")} to run this report.
        </Callout>
      ) : null}
      {report.error ? <LoadError error={report.error} onRetry={report.reload} /> : null}
      {report.loading && ready ? <LoadingRows rows={8} /> : null}
      {report.data && !report.loading ? <ReportTable report={report.data} /> : null}
    </>
  );
}

function ReportTable({ report }: { report: Report }) {
  return (
    <article className="print:text-[11px]">
      <header className="mb-4">
        <p className="text-sm text-muted-foreground">{report.school_name}</p>
        <h2 className="font-display text-xl font-semibold">{report.title}</h2>
        {report.subtitle ? <p className="text-sm">{report.subtitle}</p> : null}
        <p className="text-xs text-muted-foreground">Generated {formatDateTime(report.generated_at)}</p>
      </header>
      {report.rows.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No rows for these choices.
        </p>
      ) : (
        <div className="overflow-x-auto rounded-lg border border-border print:overflow-visible print:border-0">
          <table className="w-full border-collapse text-sm print:text-[11px]">
            <thead className="bg-surface-sunken text-left print:bg-transparent">
              <tr>
                {report.columns.map((c) => (
                  <th key={c} className="whitespace-nowrap border-b border-border px-2 py-1.5 font-medium">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {report.rows.map((row, i) => (
                <tr key={i} className="border-b border-border last:border-0 print:break-inside-avoid">
                  {row.map((cell, j) => (
                    <td key={j} className="whitespace-nowrap px-2 py-1 tabular-nums">
                      {cell ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report.notes.length ? (
        <ul className="mt-3 list-disc pl-5 text-xs text-muted-foreground">
          {report.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
    </article>
  );
}
