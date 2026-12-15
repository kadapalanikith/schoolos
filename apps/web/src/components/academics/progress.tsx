"use client";

import type { StudentProgress } from "@schoolos/types";
import { Card, CardContent, CardHeader, CardTitle, EmptyState, Field } from "@schoolos/ui";
import { useState } from "react";
import { Select, Stat, formatDay } from "@/components/ops/common";
import { formatDateTime } from "@/lib/format";
import { Bars, Cell, ResultBadge, Row, Table, num, pct } from "./common";

/** One student's own published record. Shared by students, guardians and staff. */
export function ProgressView({ p }: { p: StudentProgress }) {
  const [subject, setSubject] = useState("");
  const chosen = p.subjects.find((s) => s.subject_id === subject) ?? null;
  const points = chosen ? chosen.points : p.exams;
  const latest = p.exams.at(-1);
  return (
    <div className="grid gap-6">
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Stat label="Latest exam" value={pct(latest?.percent)} detail={latest ? latest.exam_name : "No published results yet"} />
        <Stat label="Grade" value={latest?.grade ?? "—"} />
        <Stat label="Assignments handed in" value={`${p.assignments_submitted}/${p.assignments_set}`} />
        <Stat label="Overdue" value={p.assignments_overdue} tone={p.assignments_overdue ? "warning" : undefined} />
      </div>
      <Card>
        <CardHeader className="flex-row flex-wrap items-end justify-between gap-3">
          <CardTitle>Progress across exams</CardTitle>
          {p.subjects.length ? (
            <Field label="Show" className="min-w-44">
              <Select value={subject} onChange={setSubject}>
                <option value="">Overall</option>
                {p.subjects.map((s) => (
                  <option key={s.subject_id} value={s.subject_id}>
                    {s.subject_name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
        </CardHeader>
        <CardContent className="grid gap-6">
          {points.length === 0 ? (
            <EmptyState title="No published results yet" description="Each exam appears here when the school publishes its results." />
          ) : (
            <>
              <Bars
                label={`${chosen?.subject_name ?? "Overall"} percentage by exam, oldest first`}
                max={100}
                format={pct}
                items={points.map((x) => ({ key: x.exam_id, label: x.exam_name, value: x.percent, detail: x.grade ?? undefined }))}
              />
              <Table caption="Exam history" head={["Exam", "Term", "Date", "%", "Grade", "Result"]}>
                {points.map((x) => (
                  <Row key={x.exam_id}>
                    <Cell className="font-medium">{x.exam_name}</Cell>
                    <Cell>
                      {x.term_name ?? "—"} <span className="text-muted-foreground">{x.academic_year_name}</span>
                    </Cell>
                    <Cell className="whitespace-nowrap">{formatDay(x.starts_on)}</Cell>
                    <Cell className="tabular-nums">{num(x.percent)}</Cell>
                    <Cell>{x.grade ?? "—"}</Cell>
                    <Cell>
                      <ResultBadge result={x.result} />
                    </Cell>
                  </Row>
                ))}
              </Table>
            </>
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Feedback on assignments</CardTitle>
        </CardHeader>
        <CardContent>
          {p.feedback.length === 0 ? (
            <p className="text-sm text-muted-foreground">No feedback yet.</p>
          ) : (
            <ul className="grid gap-3 text-sm">
              {p.feedback.map((f) => (
                <li key={f.assignment_id} className="border-l-2 border-border pl-3">
                  <p className="font-medium">
                    {f.title} <span className="font-normal text-muted-foreground">· {f.subject_name}</span>
                    {f.marks !== null ? (
                      <span className="ml-2 tabular-nums">
                        {num(f.marks)}/{num(f.max_marks)}
                      </span>
                    ) : null}
                  </p>
                  {f.feedback ? <p className="whitespace-pre-wrap">{f.feedback}</p> : null}
                  <p className="text-xs text-muted-foreground">{formatDateTime(f.reviewed_at)}</p>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
