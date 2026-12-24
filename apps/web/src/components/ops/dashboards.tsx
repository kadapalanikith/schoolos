"use client";

import type { AdminDashboard, CalendarEventOut, ParentDashboard, StudentDashboard, TeacherDashboard } from "@schoolos/types";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from "@schoolos/ui";
import { CalendarCheck, Check, Circle } from "lucide-react";
import Link from "next/link";
import { Agenda } from "@/components/academics/agenda";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { AttendanceBadge, ClosedDay, CountsLine, formatDayLong, formatRange, hhmm, percentText, Stat } from "./common";

function Upcoming({ events }: { events: CalendarEventOut[] }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Coming up</CardTitle>
      </CardHeader>
      <CardContent>
        {events.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nothing on the school calendar for the next few weeks.</p>
        ) : (
          <ul className="grid gap-2">
            {events.map((e) => (
              <li key={e.id} className="flex flex-wrap items-center justify-between gap-2 text-sm">
                <span className="font-medium">{e.title}</span>
                <span className="flex items-center gap-2 text-muted-foreground">
                  {e.closes_school ? <Badge tone="warning">School closed</Badge> : <Badge>{e.kind}</Badge>}
                  {formatRange(e.starts_on, e.ends_on)}
                </span>
              </li>
            ))}
          </ul>
        )}
      </CardContent>
    </Card>
  );
}

function DayHeading({ today, closure, isWorkingDay }: { today: string; closure: string | null; isWorkingDay: boolean }) {
  return (
    <div className="mb-4 grid gap-3">
      <p className="text-sm font-medium text-muted-foreground">{formatDayLong(today)}</p>
      {!isWorkingDay ? <ClosedDay closure={closure} /> : null}
    </div>
  );
}

/** Academic work waiting for an administrator: marks to approve, results and cards to publish. */
function AcademicQueue() {
  const { data } = useAsync(
    () =>
      Promise.all([api.marks.registers(), api.exams.list(), api.reportCards.runs({ status: "in_review" })]).then(
        ([registers, exams, runs]) => ({
          marks: registers.filter((r) => r.marks_status === "submitted" || r.marks_status === "under_review").length,
          drafts: exams.filter((e) => e.status === "draft").length,
          cards: runs.length,
        }),
      ),
    [],
  );
  if (!data) return null;
  return (
    <>
      {(
        [
          ["Marks to approve", "/app/marks", data.marks],
          ["Report cards to review", "/app/report-cards", data.cards],
          ["Exams not published yet", "/app/exams", data.drafts],
        ] as const
      ).map(([label, href, n]) => (
        <Link key={href} className="flex justify-between hover:underline" href={href}>
          <span>{label}</span> <Badge tone={n ? "warning" : "neutral"}>{n}</Badge>
        </Link>
      ))}
    </>
  );
}

/** Marks and submissions waiting for a teacher. */
function TeacherQueue() {
  const { data, error, reload } = useAsync(() => api.analytics.teacher(), []);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Marking</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-2 text-sm">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        {data ? (
          <>
            <Link className="flex justify-between hover:underline" href="/app/assignments">
              <span>Submissions to review</span> <Badge tone={data.to_review ? "warning" : "neutral"}>{data.to_review}</Badge>
            </Link>
            {data.pending_marks.length === 0 ? <p className="text-muted-foreground">No exam marks waiting for you.</p> : null}
            {data.pending_marks.slice(0, 5).map((r) => (
              <Link key={r.sitting_id} className="flex justify-between gap-2 hover:underline" href={`/app/marks/${r.sitting_id}`}>
                <span>
                  {r.exam_name}: {r.section_label} {r.subject_name}
                </span>
                <span className="tabular-nums text-muted-foreground">
                  {r.entered}/{r.students} entered
                </span>
              </Link>
            ))}
          </>
        ) : null}
      </CardContent>
    </Card>
  );
}

export function AdminHome() {
  const { data, error, loading, reload } = useAsync<AdminDashboard>(() => api.dashboard.admin(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !data) return <LoadingRows rows={6} />;
  if (!data) return null;
  const pendingSetup = data.setup_checklist.filter((c) => !c.done);
  const a = data.attendance;
  return (
    <>
      <DayHeading today={data.today} closure={data.closure} isWorkingDay={data.is_working_day} />
      {pendingSetup.length ? (
        <Card className="mb-6">
          <CardHeader>
            <CardTitle>Get your school ready</CardTitle>
          </CardHeader>
          <CardContent>
            <ol className="grid gap-2 sm:grid-cols-2">
              {data.setup_checklist.map((c) => (
                <li key={c.id} className="flex items-center gap-2 text-sm">
                  {c.done ? (
                    <Check className="size-4 text-success" aria-label="Done" />
                  ) : (
                    <Circle className="size-4 text-muted-foreground" aria-label="To do" />
                  )}
                  {c.done ? (
                    <span className="text-muted-foreground line-through">{c.label}</span>
                  ) : (
                    <Link className="font-medium text-primary underline-offset-4 hover:underline" href={c.href}>
                      {c.label}
                    </Link>
                  )}
                </li>
              ))}
            </ol>
          </CardContent>
        </Card>
      ) : null}
      <div className="mb-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat
          label="Active students"
          value={data.students_active}
          detail={data.students_unenrolled ? `${data.students_unenrolled} not in a section` : undefined}
          tone={data.students_unenrolled ? "warning" : undefined}
        />
        <Stat label="Registers taken today" value={`${data.sections_marked}/${data.sections}`} detail="sections" />
        <Stat
          label="Present today"
          value={a.marked ? a.present + a.late : "—"}
          detail={a.marked ? `${a.marked} of ${a.total} marked` : "No attendance marked yet"}
        />
        <Stat
          label="Absent today"
          value={a.marked ? a.absent : "—"}
          tone={a.absent ? "danger" : undefined}
          detail={a.excused ? `${a.excused} on approved leave` : undefined}
        />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Registers not yet taken</CardTitle>
          </CardHeader>
          <CardContent>
            {!data.is_working_day ? (
              <p className="text-sm text-muted-foreground">No registers on a closed day.</p>
            ) : data.sections_unmarked.length === 0 ? (
              <p className="text-sm text-muted-foreground">{data.sections ? "Every section's register is in." : "No sections yet."}</p>
            ) : (
              <ul className="grid gap-1.5 text-sm">
                {data.sections_unmarked.map((s) => (
                  <li key={s.id} className="flex justify-between gap-2">
                    <span className="font-medium">{s.label}</span>
                    <span className="text-muted-foreground">{s.detail}</span>
                  </li>
                ))}
              </ul>
            )}
            <Button asChild variant="link" className="mt-3">
              <Link href="/app/attendance">Open attendance</Link>
            </Button>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Absent today</CardTitle>
          </CardHeader>
          <CardContent>
            {data.absentees.length === 0 ? (
              <p className="text-sm text-muted-foreground">No absences recorded today.</p>
            ) : (
              <ul className="grid gap-1.5 text-sm">
                {data.absentees.map((s) => (
                  <li key={s.id} className="flex justify-between gap-2">
                    <Link className="font-medium hover:underline" href={`/app/school/students/${s.id}`}>
                      {s.label}
                    </Link>
                    <span className="text-muted-foreground">{s.detail}</span>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Waiting for you</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm">
            <AcademicQueue />
            <Link className="flex justify-between hover:underline" href="/app/leave">
              <span>Student leave requests</span>{" "}
              <Badge tone={data.pending_student_leave ? "warning" : "neutral"}>{data.pending_student_leave}</Badge>
            </Link>
            <Link className="flex justify-between hover:underline" href="/app/leave">
              <span>Staff leave requests</span>{" "}
              <Badge tone={data.pending_staff_leave ? "warning" : "neutral"}>{data.pending_staff_leave}</Badge>
            </Link>
            <Link className="flex justify-between hover:underline" href="/app/school/guardians">
              <span>Guardian links to verify</span>{" "}
              <Badge tone={data.pending_guardian_links ? "warning" : "neutral"}>{data.pending_guardian_links}</Badge>
            </Link>
            {data.staff_on_leave_today.length ? (
              <p className="mt-2 text-muted-foreground">On leave today: {data.staff_on_leave_today.map((s) => s.label).join(", ")}</p>
            ) : null}
          </CardContent>
        </Card>
        <Upcoming events={data.upcoming_events} />
      </div>
    </>
  );
}

export function TeacherHome() {
  const { data, error, loading, reload } = useAsync<TeacherDashboard>(() => api.dashboard.teacher(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !data) return <LoadingRows rows={5} />;
  if (!data) return null;
  return (
    <>
      <DayHeading today={data.today} closure={data.closure} isWorkingDay={data.is_working_day} />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>{data.attendance_mode === "period" ? "Your periods today" : "Your classes today"}</CardTitle>
          </CardHeader>
          <CardContent>
            {data.attendance_mode === "period" ? (
              data.periods_today.length === 0 ? (
                <p className="text-sm text-muted-foreground">No periods for you in today&apos;s published timetable.</p>
              ) : (
                <ul className="grid gap-2">
                  {data.periods_today.map((p) => (
                    <li
                      key={p.slot.id}
                      className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3 text-sm"
                    >
                      <span>
                        <span className="font-semibold">
                          {hhmm(p.slot.starts_at)} {p.slot.period_name}
                        </span>{" "}
                        · {p.slot.section_label} · {p.slot.subject_name}
                        {p.slot.room_name ? ` · ${p.slot.room_name}` : ""}
                      </span>
                      <Button asChild size="sm" variant={p.session_status === "closed" ? "ghost" : "secondary"}>
                        <Link href={`/app/attendance?section=${p.slot.section_id}&period=${p.slot.period_id}`}>
                          {p.session_status === "closed"
                            ? "View register"
                            : p.session_status === "open"
                              ? "Continue register"
                              : "Take attendance"}
                        </Link>
                      </Button>
                    </li>
                  ))}
                </ul>
              )
            ) : data.sections.length === 0 ? (
              <EmptyState
                icon={<CalendarCheck />}
                title="No classes assigned yet"
                description="When your administrator assigns you to a section or makes you a class teacher, it appears here."
              />
            ) : (
              <ul className="grid gap-2">
                {data.sections.map((s) => (
                  <li key={s.section_id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3">
                    <span className="grid">
                      <span className="font-semibold">
                        {s.label} {s.is_class_teacher ? <Badge tone="primary">Class teacher</Badge> : null}
                      </span>
                      {s.counts ? (
                        <CountsLine counts={s.counts} />
                      ) : (
                        <span className="text-sm text-muted-foreground">{s.student_count} students · not taken</span>
                      )}
                    </span>
                    {data.is_working_day ? (
                      <Button asChild size="sm" variant={s.session_status === "closed" ? "ghost" : "primary"}>
                        <Link href={`/app/attendance?section=${s.section_id}`}>
                          {s.session_status === "closed" ? "View" : s.session_status === "open" ? "Continue" : "Take attendance"}
                        </Link>
                      </Button>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Leave</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-2 text-sm">
            {data.pending_leave_approvals ? (
              <Link className="flex justify-between font-medium hover:underline" href="/app/leave">
                Requests from your class to decide <Badge tone="warning">{data.pending_leave_approvals}</Badge>
              </Link>
            ) : (
              <p className="text-muted-foreground">No leave requests waiting for you.</p>
            )}
            {data.my_leave.map((l) => (
              <p key={l.id} className="flex justify-between gap-2">
                <span>
                  Your {l.category} leave, {formatRange(l.starts_on, l.ends_on)}
                </span>
                <Badge tone={l.status === "approved" ? "success" : l.status === "rejected" ? "danger" : "warning"}>{l.status}</Badge>
              </p>
            ))}
            <Button asChild variant="link" className="justify-self-start">
              <Link href="/app/leave">Request leave</Link>
            </Button>
          </CardContent>
        </Card>
        <TeacherQueue />
        <Agenda limit={8} />
      </div>
    </>
  );
}

export function StudentHome() {
  const { data, error, loading, reload } = useAsync<StudentDashboard>(() => api.dashboard.student(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !data) return <LoadingRows rows={5} />;
  if (!data) return null;
  return (
    <>
      <DayHeading today={data.today} closure={data.closure} isWorkingDay={data.is_working_day} />
      <div className="mb-6 grid gap-3 sm:grid-cols-3">
        <Stat
          label="Today"
          value={<AttendanceBadge status={data.today_status} />}
          detail={data.section_label ?? "Not placed in a section yet"}
        />
        <Stat
          label="Attendance this year"
          value={percentText(data.attendance)}
          detail={`${data.attendance.present + data.attendance.late} of ${data.attendance.total - data.attendance.excused} counted days`}
        />
        <Stat label="Absences" value={data.attendance.absent} tone={data.attendance.absent ? "warning" : undefined} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Today&apos;s timetable</CardTitle>
          </CardHeader>
          <CardContent>
            {data.timetable_today.length === 0 ? (
              <p className="text-sm text-muted-foreground">No published timetable for today.</p>
            ) : (
              <ol className="grid gap-1.5 text-sm">
                {data.timetable_today.map((s) => (
                  <li key={s.id} className="flex justify-between gap-2">
                    <span>
                      <span className="tabular-nums text-muted-foreground">{hhmm(s.starts_at)}</span>{" "}
                      <span className="font-medium">{s.subject_name}</span>
                    </span>
                    <span className="text-muted-foreground">{s.teacher_name}</span>
                  </li>
                ))}
              </ol>
            )}
          </CardContent>
        </Card>
        <Agenda limit={8} />
      </div>
      <p className="mt-6 text-sm text-muted-foreground">To check in with a class QR code, use the SchoolOS app on your phone.</p>
    </>
  );
}

export function ParentHome() {
  const { data, error, loading, reload } = useAsync<ParentDashboard>(() => api.dashboard.parent(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !data) return <LoadingRows rows={4} />;
  if (!data) return null;
  return (
    <>
      <DayHeading today={data.today} closure={data.closure} isWorkingDay={data.is_working_day} />
      {data.children.length === 0 ? (
        <EmptyState
          title="No verified children yet"
          description="Once the school verifies you as a guardian, your child's attendance and timetable appear here."
        />
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {data.children.map((c) => (
            <Card key={c.student_id}>
              <CardHeader>
                <CardTitle>{c.full_name}</CardTitle>
                <p className="text-sm text-muted-foreground">{c.section_label ?? "Not placed in a section yet"}</p>
              </CardHeader>
              <CardContent className="grid gap-3 text-sm">
                <p className="flex items-center justify-between">
                  Today <AttendanceBadge status={c.today_status} />
                </p>
                <p className="flex items-center justify-between">
                  Attendance this year <span className="font-semibold tabular-nums">{percentText(c.attendance)}</span>
                </p>
                {c.recent_absences.length ? (
                  <p className="text-muted-foreground">
                    Recent absences: {c.recent_absences.map((d) => formatRange(d.session_date, d.session_date)).join(", ")}
                  </p>
                ) : null}
                {c.pending_leave ? <Badge tone="warning">{c.pending_leave} leave request pending</Badge> : null}
                <div className="flex flex-wrap gap-2">
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/attendance?student=${c.student_id}`}>Attendance</Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/timetable?student=${c.student_id}`}>Timetable</Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/leave?student=${c.student_id}`}>Request leave</Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/assignments?student=${c.student_id}`}>Assignments</Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/fees?student=${c.student_id}`}>Fees</Link>
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link href={`/app/results?student=${c.student_id}`}>Results</Link>
                  </Button>
                </div>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        {data.children.length === 0 ? <Upcoming events={data.upcoming_events} /> : null}
        {data.children.map((c) => (
          <Agenda key={c.student_id} studentId={c.student_id} title={`Coming up for ${c.full_name}`} limit={8} />
        ))}
      </div>
    </>
  );
}
