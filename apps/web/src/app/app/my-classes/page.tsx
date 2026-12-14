"use client";

import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState } from "@schoolos/ui";
import { Users } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { percentText } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

/** A teacher's sections: who is in each, and their attendance so far this year. */
export default function MyClassesPage() {
  const teaching = useAsync(() => api.me.teaching(), []);
  const [section, setSection] = useState("");
  useEffect(() => {
    const first = teaching.data?.sections[0];
    if (!section && first) setSection(first.section_id);
  }, [teaching.data, section]);
  const summary = useAsync(() => (section ? api.attendance.sectionSummary(section) : Promise.resolve(null)), [section]);
  const current = teaching.data?.sections.find((s) => s.section_id === section);
  return (
    <RequirePermission permission="students.read.assigned_classes">
      <PageHeader title="My classes" description="Students in the sections you teach, with attendance this year." />
      {teaching.error ? <LoadError error={teaching.error} onRetry={teaching.reload} /> : null}
      {teaching.loading && !teaching.data ? <LoadingRows /> : null}
      {teaching.data && teaching.data.sections.length === 0 ? (
        <EmptyState icon={<Users />} title="No classes assigned" description="Your administrator assigns you to sections and subjects." />
      ) : null}
      {teaching.data?.sections.length ? (
        <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
          <ul className="grid content-start gap-2">
            {teaching.data.sections.map((s) => (
              <li key={s.section_id}>
                <button
                  type="button"
                  onClick={() => setSection(s.section_id)}
                  aria-current={section === s.section_id ? "true" : undefined}
                  className="grid w-full gap-0.5 rounded-lg border border-border bg-surface p-3 text-left hover:border-border-strong aria-[current=true]:border-primary aria-[current=true]:bg-primary-soft"
                >
                  <span className="font-semibold">{s.label}</span>
                  <span className="text-xs text-muted-foreground">
                    {s.is_class_teacher ? "Class teacher · " : ""}
                    {s.subjects.map((x) => x.name).join(", ") || "—"} · {s.student_count} students
                  </span>
                </button>
              </li>
            ))}
          </ul>
          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
              <CardTitle>{current?.label}</CardTitle>
              <div className="flex gap-2">
                <Button asChild size="sm">
                  <Link href={`/app/attendance?section=${section}`}>Take attendance</Link>
                </Button>
                <Button asChild size="sm" variant="secondary">
                  <Link href={`/app/reports?kind=class-list&section_id=${section}`}>Class list</Link>
                </Button>
              </div>
            </CardHeader>
            <CardContent>
              {summary.error ? <LoadError error={summary.error} onRetry={summary.reload} /> : null}
              {summary.loading && !summary.data ? <LoadingRows /> : null}
              {summary.data ? (
                summary.data.rows.length === 0 ? (
                  <p className="text-sm text-muted-foreground">No students enrolled.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full text-sm">
                      <thead className="text-left text-muted-foreground">
                        <tr>
                          <th className="py-2 pr-3 font-medium">Roll</th>
                          <th className="py-2 pr-3 font-medium">Name</th>
                          <th className="py-2 pr-3 font-medium">Present</th>
                          <th className="py-2 pr-3 font-medium">Absent</th>
                          <th className="py-2 font-medium">Attendance</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-border">
                        {summary.data.rows.map((r) => (
                          <tr key={r.student_id}>
                            <td className="py-2 pr-3 tabular-nums">{r.roll_number ?? "—"}</td>
                            <td className="py-2 pr-3 font-medium">{r.full_name}</td>
                            <td className="py-2 pr-3 tabular-nums">{r.summary.present + r.summary.late}</td>
                            <td className="py-2 pr-3 tabular-nums">{r.summary.absent}</td>
                            <td className="py-2">
                              {percentText(r.summary)}{" "}
                              {r.below_threshold ? <Badge tone="danger">below {summary.data!.threshold}%</Badge> : null}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )
              ) : null}
            </CardContent>
          </Card>
        </div>
      ) : null}
    </RequirePermission>
  );
}
