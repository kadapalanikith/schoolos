"use client";

import type { MarksStatus } from "@schoolos/types";
import { Badge, EmptyState, Field } from "@schoolos/ui";
import { PencilLine } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Cell, MARKS_STATUSES, MarksBadge, Row, Table, marksStatusLabel } from "@/components/academics/common";
import { Select, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function MarksPage() {
  const { can } = useSession();
  const reviewer = can("marks.publish");
  const [status, setStatus] = useState<MarksStatus | "">("");
  const [exam, setExam] = useState("");
  const { data, error, loading, reload } = useAsync(() => api.marks.registers(), []);
  const exams = [...new Map((data ?? []).map((r) => [r.exam_id, r.exam_name])).entries()];
  const rows = (data ?? []).filter((r) => (!status || r.marks_status === status) && (!exam || r.exam_id === exam));
  return (
    <RequirePermission permission={["marks.enter", "marks.publish"]}>
      <PageHeader
        title="Marks"
        description={
          reviewer
            ? "Check the marks teachers submit, then approve them. Teachers enter marks; administrators can only send them back."
            : "One register for each paper you teach. Enter marks, then submit them for approval."
        }
      />
      <div className="mb-4 flex flex-wrap gap-3">
        <Field label="Exam" className="min-w-48">
          <Select value={exam} onChange={setExam}>
            <option value="">All exams this year</option>
            {exams.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Status" className="min-w-48">
          <Select value={status} onChange={(v) => setStatus(v as MarksStatus | "")}>
            <option value="">Any status</option>
            {MARKS_STATUSES.map((s) => (
              <option key={s} value={s}>
                {marksStatusLabel(s)}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data && rows.length === 0 ? (
        <EmptyState
          icon={<PencilLine />}
          title={data.length ? "Nothing matches these filters" : "No registers yet"}
          description="Registers appear here when an exam timetable is published."
        />
      ) : null}
      {rows.length ? (
        <Table caption="Marks registers" head={["Paper", "Exam", "Held on", ...(reviewer ? ["Teacher"] : []), "Entered", "Status"]}>
          {rows.map((r) => (
            <Row key={r.sitting_id}>
              <Cell>
                <Link className="font-medium text-primary hover:underline" href={`/app/marks/${r.sitting_id}`}>
                  {r.section_label} · {r.subject_name}
                </Link>
              </Cell>
              <Cell>{r.exam_name}</Cell>
              <Cell className="whitespace-nowrap">{formatDay(r.held_on)}</Cell>
              {reviewer ? <Cell>{r.teacher_name ?? <Badge tone="warning">No teacher</Badge>}</Cell> : null}
              <Cell className="tabular-nums">
                {r.entered}/{r.students}
              </Cell>
              <Cell>
                <MarksBadge status={r.marks_status} />
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
    </RequirePermission>
  );
}
