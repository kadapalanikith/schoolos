"use client";

import { errorMessage } from "@schoolos/api-client";
import type { PeriodOut, StudentAttendance } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Spinner } from "@schoolos/ui";
import { CalendarCheck } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useRef, useState } from "react";
import {
  AttendanceBadge,
  ClosedDay,
  CountsLine,
  NoActiveYear,
  Select,
  Stat,
  formatDay,
  percentText,
  useSchoolContext,
} from "@/components/ops/common";
import { Register } from "@/components/ops/register";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function AttendancePage() {
  return (
    <Suspense fallback={<LoadingRows />}>
      <AttendanceRouter />
    </Suspense>
  );
}

function AttendanceRouter() {
  const { can } = useSession();
  return (
    <RequirePermission
      permission={["attendance.mark", "attendance.read.school", "attendance.read.self", "attendance.read.linked_children"]}
    >
      {can("attendance.mark") || can("attendance.read.school") ? (
        <StaffAttendance />
      ) : can("attendance.read.linked_children") ? (
        <ParentAttendance />
      ) : (
        <MyAttendance />
      )}
    </RequirePermission>
  );
}

function StaffAttendance() {
  const { can } = useSession();
  const router = useRouter();
  const params = useSearchParams();
  const ctx = useSchoolContext();
  const isAdmin = can("attendance.read.school");
  const [date, setDate] = useState<string>("");
  useEffect(() => {
    if (ctx.data && !date) setDate(params.get("date") ?? ctx.data.today);
  }, [ctx.data, date, params]);
  const sectionId = params.get("section");
  const periodId = params.get("period");

  // In period mode the list beside a register shows the same period as that register.
  const listPeriod = ctx.data?.attendance_mode === "period" && periodId ? periodId : undefined;
  const overview = useAsync(
    () => (isAdmin && date ? api.attendance.overview(date, listPeriod) : Promise.resolve(null)),
    [isAdmin, date, listPeriod],
  );
  const teaching = useAsync(() => (!isAdmin ? api.me.teaching() : Promise.resolve(null)), [isAdmin]);
  const periods = useAsync<PeriodOut[]>(
    () => (ctx.data?.attendance_mode === "period" && ctx.data.active_year ? api.timetable.periods() : Promise.resolve([])),
    [ctx.data?.attendance_mode, ctx.data?.active_year?.id],
  );

  const [session, setSession] = useState<{ id: string } | null>(null);
  const [openError, setOpenError] = useState<string | null>(null);
  const [opening, setOpening] = useState(false);
  const needsPeriod = ctx.data?.attendance_mode === "period";
  useEffect(() => {
    setSession(null);
    setOpenError(null);
    if (!sectionId || !date || (needsPeriod && !periodId)) return;
    setOpening(true);
    // Opening is idempotent server-side: this returns the existing register if there is one.
    api.attendance
      .open({ section_id: sectionId, session_date: date, period_id: periodId })
      .then((s) => setSession({ id: s.id }))
      .catch((err: unknown) => setOpenError(errorMessage(err)))
      .finally(() => setOpening(false));
  }, [sectionId, periodId, date, needsPeriod]);

  const unsaved = useRef(false);
  const onDirtyChange = useCallback((dirty: boolean) => {
    unsaved.current = dirty;
  }, []);
  const go = (next: Record<string, string | null>) => {
    // Opening another register would drop marks that haven't been saved yet.
    if (unsaved.current && !window.confirm("You have unsaved marks on this register. Leave without saving them?")) return false;
    const q = new URLSearchParams(params.toString());
    for (const [k, v] of Object.entries(next)) {
      if (v) q.set(k, v);
      else q.delete(k);
    }
    router.replace(`/app/attendance?${q.toString()}`);
    return true;
  };

  if (ctx.error) return <LoadError error={ctx.error} onRetry={ctx.reload} />;
  if (!ctx.data || !date) return <LoadingRows />;
  if (!ctx.data.active_year) return <NoActiveYear canManage={can("school.settings.manage")} />;

  const sections = isAdmin
    ? (overview.data?.rows ?? []).map((r) => ({
        id: r.section_id,
        label: r.section_label,
        detail: r.counts,
        status: r.session_status,
        students: r.student_count,
      }))
    : (teaching.data?.sections ?? []).map((s) => ({
        id: s.section_id,
        label: s.label,
        detail: null,
        status: null,
        students: s.student_count,
      }));
  const isToday = date === ctx.data.today;

  return (
    <>
      <PageHeader
        title="Attendance"
        description={
          isAdmin
            ? "Every section's register for the day. Open one to mark, correct or review it."
            : "Registers for the sections you teach."
        }
        actions={
          <Field label="Date" className="w-44">
            <Input
              type="date"
              value={date}
              max={ctx.data.today}
              onChange={(e) => e.target.value && go({ date: e.target.value }) && setDate(e.target.value)}
            />
          </Field>
        }
      />
      {isToday && !ctx.data.is_working_day ? <ClosedDay closure={ctx.data.closure} /> : null}
      {overview.data && !overview.data.is_working_day && !isToday ? (
        <Callout tone="info" title="School was closed on this day">
          {overview.data.closure ?? "Not a working day."}
        </Callout>
      ) : null}
      <div className="mt-4 grid gap-6 lg:grid-cols-[300px_1fr]">
        <section aria-label="Sections" className="grid content-start gap-2">
          {overview.error || teaching.error ? (
            <LoadError error={overview.error ?? teaching.error} onRetry={isAdmin ? overview.reload : teaching.reload} />
          ) : null}
          {(isAdmin ? overview.loading && !overview.data : teaching.loading && !teaching.data) ? <LoadingRows /> : null}
          {sections.length === 0 && !(overview.loading || teaching.loading) ? (
            <EmptyState
              icon={<CalendarCheck />}
              title={isAdmin ? "No sections this year" : "No classes assigned"}
              description={isAdmin ? "Add classes and sections first." : "Your administrator assigns teachers to sections."}
              action={
                isAdmin ? (
                  <Button asChild size="sm">
                    <Link href="/app/school/classes">Set up classes</Link>
                  </Button>
                ) : undefined
              }
            />
          ) : null}
          {sections.map((s) => (
            <button
              key={s.id}
              type="button"
              onClick={() => go({ section: s.id })}
              aria-current={sectionId === s.id ? "true" : undefined}
              className="grid gap-0.5 rounded-lg border border-border bg-surface p-3 text-left transition-colors hover:border-border-strong aria-[current=true]:border-primary aria-[current=true]:bg-primary-soft"
            >
              <span className="flex items-center justify-between gap-2 font-semibold">
                {s.label}
                {s.status === "closed" ? (
                  <Badge>Closed</Badge>
                ) : s.status === "open" ? (
                  <Badge tone="success">Open</Badge>
                ) : isAdmin ? (
                  <Badge tone="warning">Not taken</Badge>
                ) : null}
              </span>
              {s.detail ? <CountsLine counts={s.detail} /> : <span className="text-xs text-muted-foreground">{s.students} students</span>}
            </button>
          ))}
        </section>
        <section aria-label="Register" className="grid content-start gap-4">
          {needsPeriod && sectionId ? (
            <Field label="Period">
              <Select value={periodId ?? ""} onChange={(v) => go({ period: v || null })}>
                <option value="">Choose a period…</option>
                {(periods.data ?? [])
                  .filter((p) => p.kind === "lesson")
                  .map((p) => (
                    <option key={p.id} value={p.id}>
                      {p.name} ({p.starts_at.slice(0, 5)}–{p.ends_at.slice(0, 5)})
                    </option>
                  ))}
              </Select>
            </Field>
          ) : null}
          {needsPeriod && sectionId && !periodId ? (
            <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              Your school takes attendance every period. Choose the period to open its register.
            </p>
          ) : null}
          {!sectionId ? (
            <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
              Choose a section to open its register.
            </p>
          ) : null}
          {opening ? <Spinner label="Opening register" /> : null}
          {openError ? <Callout tone="danger">{openError}</Callout> : null}
          {session ? (
            <Register
              key={session.id}
              sessionId={session.id}
              onChanged={isAdmin ? overview.reload : undefined}
              onDirtyChange={onDirtyChange}
            />
          ) : null}
          {sectionId && !opening ? <SectionSummaryLink sectionId={sectionId} /> : null}
        </section>
      </div>
    </>
  );
}

function SectionSummaryLink({ sectionId }: { sectionId: string }) {
  return (
    <p className="text-sm text-muted-foreground">
      Monthly register and percentages:{" "}
      <Link className="font-medium text-primary underline" href={`/app/reports?kind=attendance/monthly&section_id=${sectionId}`}>
        open the monthly report
      </Link>
      .
    </p>
  );
}

function StudentRecord({ data }: { data: StudentAttendance }) {
  const s = data.summary;
  return (
    <>
      <div className="mb-6 grid gap-3 sm:grid-cols-4">
        <Stat label="Attendance" value={percentText(s)} />
        <Stat label="Present" value={s.present} />
        <Stat label="Late" value={s.late} />
        <Stat
          label="Absent"
          value={s.absent}
          tone={s.absent ? "warning" : undefined}
          detail={s.excused ? `${s.excused} excused (leave)` : undefined}
        />
      </div>
      <Card>
        <CardHeader>
          <CardTitle>Day by day</CardTitle>
        </CardHeader>
        <CardContent>
          {data.days.length === 0 ? (
            <p className="text-sm text-muted-foreground">No attendance has been recorded yet this year.</p>
          ) : (
            <ul className="grid divide-y divide-border">
              {data.days.map((d) => (
                <li key={d.session_id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                  <span>
                    {formatDay(d.session_date)}
                    {d.period_name ? <span className="text-muted-foreground"> · {d.period_name}</span> : null}
                    {d.note ? <span className="text-muted-foreground"> · {d.note}</span> : null}
                  </span>
                  <AttendanceBadge status={d.status} />
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </>
  );
}

function MyAttendance() {
  const { data, error, loading, reload } = useAsync(() => api.me.attendance(), []);
  return (
    <>
      <PageHeader
        title="My attendance"
        description="Your record this academic year. Check in to a class with the SchoolOS app on your phone."
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data ? <StudentRecord data={data} /> : null}
    </>
  );
}

function ParentAttendance() {
  const params = useSearchParams();
  const children = useAsync(() => api.me.children(), []);
  const [studentId, setStudentId] = useState<string>(params.get("student") ?? "");
  useEffect(() => {
    const first = children.data?.[0];
    if (!studentId && first) setStudentId(first.student_id);
  }, [children.data, studentId]);
  const record = useAsync(() => (studentId ? api.attendance.student(studentId) : Promise.resolve(null)), [studentId]);
  return (
    <>
      <PageHeader title="Attendance" description="Your child's attendance this academic year." />
      {children.error ? <LoadError error={children.error} onRetry={children.reload} /> : null}
      {children.data && children.data.length === 0 ? (
        <EmptyState title="No verified children yet" description="Once the school verifies you as a guardian, attendance appears here." />
      ) : null}
      {children.data && children.data.length > 1 ? (
        <Field label="Child" className="mb-4 max-w-xs">
          <Select value={studentId} onChange={setStudentId}>
            {children.data.map((c) => (
              <option key={c.student_id} value={c.student_id}>
                {c.full_name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {record.error ? <LoadError error={record.error} onRetry={record.reload} /> : null}
      {record.loading && !record.data ? <LoadingRows /> : null}
      {record.data ? <StudentRecord data={record.data} /> : null}
    </>
  );
}
