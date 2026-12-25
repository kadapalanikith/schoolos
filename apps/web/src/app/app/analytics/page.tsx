"use client";

import type { ExamAnalytics, SectionStats, SubjectStats, TrendPoint } from "@schoolos/types";
import { Badge, Card, CardContent, CardHeader, CardTitle, EmptyState, Field } from "@schoolos/ui";
import { ChartColumn } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Bars, Cell, Row, Table, num, pct } from "@/components/academics/common";
import { InstitutionalIntelligencePanel } from "@/components/analytics/intelligence-panel";
import { Select, Stat, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function AnalyticsPage() {
  const { can } = useSession();
  const admin = can("exams.manage");
  return (
    <RequirePermission permission={["exams.manage", "marks.enter"]}>
      <PageHeader
        title="Analytics"
        description={
          admin
            ? "Calculated from published results only. Drafts and unapproved marks are never counted."
            : "Your subjects' published results, and full results for the class you are class teacher of."
        }
      />
      <div className="grid gap-8">
        <InstitutionalIntelligencePanel />
        {can("marks.enter") ? <Workload /> : null}
        <Exams admin={admin} />
      </div>
    </RequirePermission>
  );
}

/** What still needs the teacher, and how much of each assignment has come in. */
function Workload() {
  const { data, error, reload } = useAsync(() => api.analytics.teacher(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows rows={2} />;
  return (
    <section className="grid gap-4" aria-label="Your work">
      <div className="grid gap-3 sm:grid-cols-2">
        <Stat
          label="Registers waiting for marks"
          value={data.pending_marks.length}
          tone={data.pending_marks.length ? "warning" : undefined}
        />
        <Stat label="Submissions to review" value={data.to_review} tone={data.to_review ? "warning" : undefined} />
      </div>
      {data.pending_marks.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Marks to enter</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="grid gap-2 text-sm">
              {data.pending_marks.map((r) => (
                <li key={r.sitting_id} className="flex flex-wrap justify-between gap-2">
                  <Link className="font-medium text-primary hover:underline" href={`/app/marks/${r.sitting_id}`}>
                    {r.section_label} · {r.subject_name}
                  </Link>
                  <span className="text-muted-foreground">
                    {r.exam_name} · held {formatDay(r.held_on)} · {r.entered}/{r.students} entered
                  </span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
      {data.assignments.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Assignment completion</CardTitle>
          </CardHeader>
          <CardContent>
            <Table caption="Assignment completion" head={["Assignment", "Class", "Due", "Handed in", "Reviewed"]}>
              {data.assignments.map((a) => (
                <Row key={a.assignment_id}>
                  <Cell>
                    <Link className="font-medium text-primary hover:underline" href={`/app/assignments/${a.assignment_id}`}>
                      {a.title}
                    </Link>
                  </Cell>
                  <Cell>
                    {a.section_label} · {a.subject_name}
                  </Cell>
                  <Cell className="whitespace-nowrap">{formatDateTime(a.due_at)}</Cell>
                  <Cell className="tabular-nums">
                    {a.submitted}/{a.students}
                  </Cell>
                  <Cell className="tabular-nums">{a.reviewed}</Cell>
                </Row>
              ))}
            </Table>
          </CardContent>
        </Card>
      ) : null}
    </section>
  );
}

function Exams({ admin }: { admin: boolean }) {
  const exams = useAsync(
    () =>
      admin
        ? api.exams.list().then((l) => l.filter((e) => e.status === "published").map((e) => ({ id: e.id, name: e.name })))
        : api.marks.registers().then((l) => [...new Map(l.map((r) => [r.exam_id, { id: r.exam_id, name: r.exam_name }])).values()]),
    [admin],
  );
  const trend = useAsync(() => api.analytics.trend(), []);
  const [chosen, setChosen] = useState("");
  const recent = trend.data?.reduce<TrendPoint | null>((a, b) => (a && a.starts_on > b.starts_on ? a : b), null);
  const examId = chosen || recent?.exam_id || exams.data?.[0]?.id || "";
  const ready = !!exams.data && !!trend.data;
  const stats = useAsync(() => (ready && examId ? api.analytics.exam(examId) : Promise.resolve(null)), [examId, ready]);
  if (exams.error || trend.error)
    return <LoadError error={exams.error ?? trend.error} onRetry={exams.error ? exams.reload : trend.reload} />;
  if (!ready) return <LoadingRows />;
  if (!exams.data!.length) {
    return (
      <EmptyState
        icon={<ChartColumn />}
        title="No exams to analyse yet"
        description="Figures appear here when an exam's results are published."
      />
    );
  }
  return (
    <>
      <Field label="Exam" className="max-w-sm">
        <Select value={examId} onChange={setChosen}>
          {exams.data!.map((e) => (
            <option key={e.id} value={e.id}>
              {e.name}
            </option>
          ))}
        </Select>
      </Field>
      {stats.error ? <LoadError error={stats.error} onRetry={stats.reload} /> : null}
      {stats.data ? <OneExam a={stats.data} admin={admin} /> : stats.loading ? <LoadingRows rows={6} /> : null}
      <Trend points={trend.data!} />
    </>
  );
}

function OneExam({ a, admin }: { a: ExamAnalytics; admin: boolean }) {
  if (!a.sections.length && !a.subjects.length) {
    return (
      <EmptyState
        icon={<ChartColumn />}
        title="No published results for this exam"
        description={
          admin ? "Approve the marks, then publish results from the exam's page." : "Figures appear once the school publishes results."
        }
      />
    );
  }
  const total = a.sections.reduce((n, s) => n + s.students, 0);
  const passed = a.sections.reduce((n, s) => n + s.passed, 0);
  const failed = a.sections.reduce((n, s) => n + s.failed, 0);
  const undecided = a.sections.reduce((n, s) => n + s.undecided, 0);
  return (
    <div className="grid gap-6">
      {a.sections.length ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat
            label="Students with results"
            value={total}
            detail={`${a.sections.length} ${a.sections.length === 1 ? "class" : "classes"}`}
          />
          <Stat
            label="Passed"
            value={passed}
            detail={passed + failed ? `${pct((passed / (passed + failed)) * 100)} of those decided` : undefined}
          />
          <Stat label="Not passed" value={failed} />
          <Stat label="No pass or fail" value={undecided} detail="Incomplete marks, or no pass rule" />
        </div>
      ) : null}
      {a.sections.length ? (
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader>
              <CardTitle>Average by class</CardTitle>
            </CardHeader>
            <CardContent>
              <Bars
                label="Average percentage by class"
                max={100}
                format={pct}
                items={a.sections.map((s) => ({
                  key: s.section_id,
                  label: s.section_label,
                  value: s.average_percent,
                  detail: `${s.students} students`,
                }))}
              />
            </CardContent>
          </Card>
          <Grades title="Overall grades" rows={a.sections} />
        </div>
      ) : null}
      <Subjects rows={a.subjects} />
      {a.sections.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Classes</CardTitle>
          </CardHeader>
          <CardContent>
            <Table caption="Classes" head={["Class", "Students", "Average", "Passed", "Not passed", ""]}>
              {a.sections.map((s) => (
                <Row key={s.section_id}>
                  <Cell className="font-medium">{s.section_label}</Cell>
                  <Cell className="tabular-nums">{s.students}</Cell>
                  <Cell className="tabular-nums">{pct(s.average_percent)}</Cell>
                  <Cell className="tabular-nums">{s.passed}</Cell>
                  <Cell className="tabular-nums">{s.failed}</Cell>
                  <Cell className="text-right">
                    <Link
                      className="font-medium text-primary hover:underline"
                      href={`/app/exams/${a.exam_id}/results/${s.section_id}`}
                      aria-label={`Full results, ${s.section_label}`}
                    >
                      Full results
                    </Link>
                  </Cell>
                </Row>
              ))}
            </Table>
          </CardContent>
        </Card>
      ) : null}
      {a.sections.length ? (
        <Card>
          <CardHeader>
            <CardTitle>May need support</CardTitle>
            <p className="text-sm text-muted-foreground">
              Students who didn&apos;t pass a subject
              {a.support_below_percent !== null ? ` or scored below ${num(a.support_below_percent)}% overall` : ""}. A starting point for a
              conversation, not a judgement.
            </p>
          </CardHeader>
          <CardContent>
            {a.support.length === 0 ? (
              <p className="text-sm text-muted-foreground">Nobody in these results.</p>
            ) : (
              <Table caption="Students who may need support" head={["Student", "Class", "Overall", "Subjects not passed"]}>
                {a.support.map((s) => (
                  <Row key={s.student_id}>
                    <Cell>
                      <Link className="font-medium text-primary hover:underline" href={`/app/analytics/students/${s.student_id}`}>
                        {s.student_name}
                      </Link>
                    </Cell>
                    <Cell>{s.section_label}</Cell>
                    <Cell className="tabular-nums">{pct(s.percent)}</Cell>
                    <Cell>{s.failed_subjects.join(", ") || "—"}</Cell>
                  </Row>
                ))}
              </Table>
            )}
          </CardContent>
        </Card>
      ) : null}
      {a.publication.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Publication</CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="grid gap-2 text-sm">
              {a.publication.map((p) => (
                <li key={p.section_id} className="flex flex-wrap justify-between gap-2">
                  <span className="font-medium">{p.section_label}</span>
                  {p.published_version ? (
                    <span className="text-muted-foreground">Published {formatDateTime(p.published_at)}</span>
                  ) : (
                    <Badge tone={p.ready ? "info" : "outline"}>
                      {p.ready ? "Ready to publish" : `${p.approved}/${p.registers} approved`}
                    </Badge>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

/** Adds up grade counts across the chosen rows, keeping the grading scheme's own order. */
function Grades({ title, rows }: { title: string; rows: (SectionStats | SubjectStats)[] }) {
  const counts = new Map<string, number>();
  for (const r of rows) for (const g of r.grades) counts.set(g.grade, (counts.get(g.grade) ?? 0) + g.students);
  const items = [...counts].map(([label, value]) => ({ key: label, label, value }));
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent>
        {items.length === 0 ? (
          <p className="text-sm text-muted-foreground">No grades: no grading scheme was in use when these results were published.</p>
        ) : (
          <Bars
            label={`${title}, students per grade`}
            max={Math.max(...items.map((i) => i.value))}
            format={(n) => String(n ?? 0)}
            items={items}
          />
        )}
      </CardContent>
    </Card>
  );
}

function Subjects({ rows }: { rows: SubjectStats[] }) {
  const [subject, setSubject] = useState("");
  if (!rows.length) return null;
  const names = [...new Map(rows.map((r) => [r.subject_id, r.subject_name])).entries()];
  const current = names.some(([id]) => id === subject) ? subject : names[0]![0];
  const shown = rows.filter((r) => r.subject_id === current);
  return (
    <section className="grid gap-4" aria-label="Subjects">
      <Field label="Subject" className="max-w-xs">
        <Select value={current} onChange={setSubject}>
          {names.map(([id, name]) => (
            <option key={id} value={id}>
              {name}
            </option>
          ))}
        </Select>
      </Field>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Average by class</CardTitle>
          </CardHeader>
          <CardContent>
            <Bars
              label="Subject average by class"
              max={100}
              format={pct}
              items={shown.map((r) => ({ key: r.section_id, label: r.section_label, value: r.average_percent, detail: `${r.scored} sat` }))}
            />
          </CardContent>
        </Card>
        <Grades title="Subject grades" rows={shown} />
      </div>
      <Table
        caption="Subject figures"
        head={["Class", "Subject", "Sat", "Absent", "Exempt", "Average", "Highest", "Lowest", "Passed", "Not passed"]}
      >
        {rows.map((r) => (
          <Row key={`${r.section_id}${r.subject_id}`}>
            <Cell className="whitespace-nowrap font-medium">{r.section_label}</Cell>
            <Cell>{r.subject_name}</Cell>
            <Cell className="tabular-nums">{r.scored}</Cell>
            <Cell className="tabular-nums">{r.absent}</Cell>
            <Cell className="tabular-nums">{r.exempt}</Cell>
            <Cell className="tabular-nums">{pct(r.average_percent)}</Cell>
            <Cell className="tabular-nums">{pct(r.highest_percent)}</Cell>
            <Cell className="tabular-nums">{pct(r.lowest_percent)}</Cell>
            <Cell className="tabular-nums">{r.passed}</Cell>
            <Cell className="tabular-nums">{r.failed}</Cell>
          </Row>
        ))}
      </Table>
    </section>
  );
}

/** The same class across exams and terms. Classes aren't ranked against each other. */
function Trend({ points }: { points: TrendPoint[] }) {
  const [section, setSection] = useState("");
  if (!points.length) return null;
  const sections = [...new Map(points.map((p) => [p.section_id, p.section_label])).entries()];
  const current = section || sections[0]![0];
  const shown = points.filter((p) => p.section_id === current);
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-end justify-between gap-3">
        <div>
          <CardTitle>Across the year</CardTitle>
          <p className="text-sm text-muted-foreground">One class&apos;s average in each exam, oldest first.</p>
        </div>
        <Field label="Class" className="min-w-40">
          <Select value={current} onChange={setSection}>
            {sections.map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
      </CardHeader>
      <CardContent>
        <Bars
          label="Class average by exam"
          max={100}
          format={pct}
          items={shown.map((p) => ({
            key: p.exam_id,
            label: p.exam_name,
            value: p.average_percent,
            detail: p.term_name ?? formatDay(p.starts_on),
          }))}
        />
      </CardContent>
    </Card>
  );
}
