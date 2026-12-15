"use client";

import type { AssignmentStatus, StudentAssignment } from "@schoolos/types";
import { Badge, Button, EmptyState, Field, Input, Segmented } from "@schoolos/ui";
import { NotebookPen, Plus } from "lucide-react";
import Link from "next/link";
import { Suspense, useState } from "react";
import { FileList, ForChild, WorkBadge, num } from "@/components/academics/common";
import { Select, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const ANY = ["assignments.manage.assigned", "assignments.read.school", "assignments.submit", "assignments.read.linked_children"];

export default function AssignmentsPage() {
  const { can } = useSession();
  return (
    <RequirePermission permission={ANY}>
      <Suspense fallback={<LoadingRows />}>
        {can("assignments.manage.assigned") || can("assignments.read.school") ? (
          <StaffList />
        ) : can("assignments.submit") ? (
          <>
            <PageHeader title="Assignments" description="Work your teachers have set, with due dates and feedback." />
            <StudentList load={api.homework.mine} />
          </>
        ) : (
          <>
            <PageHeader title="Assignments" description="What your child has been asked to do, and whether it's handed in." />
            <ForChild>{(c) => <StudentList load={(q) => api.homework.child(c.student_id, q)} guardian />}</ForChild>
          </>
        )}
      </Suspense>
    </RequirePermission>
  );
}

const STATUS: Record<AssignmentStatus, [string, "outline" | "success" | "neutral"]> = {
  draft: ["Draft", "outline"],
  published: ["Open", "success"],
  closed: ["Closed", "neutral"],
};

function StaffList() {
  const { can } = useSession();
  const teacher = can("assignments.manage.assigned");
  const [status, setStatus] = useState<AssignmentStatus | "all">("all");
  const [section, setSection] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const sections = useAsync(
    () =>
      teacher
        ? api.homework
            .options()
            .then((o) => [...new Map(o.map((x) => [x.section_id, { id: x.section_id, label: x.section_label }])).values()])
        : api.academics.sections().then((s) => s.map((x) => ({ id: x.id, label: x.label }))),
    [teacher],
  );
  const { data, error, loading, reload } = useAsync(
    () =>
      api.homework.list({
        status: status === "all" ? undefined : status,
        section_id: section || undefined,
        q: query || undefined,
        page,
      }),
    [status, section, query, page],
  );
  const filter = (set: () => void) => {
    set();
    setPage(1);
  };
  return (
    <>
      <PageHeader
        title="Assignments"
        description={
          teacher ? "Set work for your classes, then review what students hand in." : "Work teachers have set across the school."
        }
        actions={
          teacher ? (
            <Button asChild>
              <Link href="/app/assignments/new">
                <Plus aria-hidden /> New assignment
              </Link>
            </Button>
          ) : null
        }
      />
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Segmented
          aria-label="Status"
          value={status}
          onValueChange={(v) => filter(() => setStatus(v))}
          options={[
            { value: "all", label: "All" },
            { value: "draft", label: "Drafts" },
            { value: "published", label: "Open" },
            { value: "closed", label: "Closed" },
          ]}
        />
        <Field label="Class" className="min-w-40">
          <Select value={section} onChange={(v) => filter(() => setSection(v))}>
            <option value="">All classes</option>
            {sections.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Search titles">
          <Input type="search" value={query} maxLength={100} onChange={(e) => filter(() => setQuery(e.target.value))} />
        </Field>
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data && data.items.length === 0 ? (
        <EmptyState
          icon={<NotebookPen />}
          title={status !== "all" || section || query ? "Nothing matches these filters" : "No assignments yet"}
          description={teacher ? "Create one to set work for a class you teach." : "Assignments appear here when teachers create them."}
        />
      ) : null}
      <ul className="grid gap-2">
        {data?.items.map((a) => (
          <li key={a.id}>
            <Link
              href={`/app/assignments/${a.id}`}
              className="grid gap-2 rounded-lg border border-border bg-surface p-4 hover:border-border-strong sm:grid-cols-[1fr_auto] sm:items-center"
            >
              <span className="grid min-w-0 gap-0.5">
                <span className="flex flex-wrap items-center gap-2 font-semibold">
                  {a.title} <Badge tone={STATUS[a.status][1]}>{STATUS[a.status][0]}</Badge>
                </span>
                <span className="text-sm text-muted-foreground">
                  {a.section_label} · {a.subject_name} · due {formatDateTime(a.due_at)}
                  {a.created_by_name && !teacher ? ` · ${a.created_by_name}` : ""}
                </span>
              </span>
              {a.status !== "draft" ? (
                <span className="flex flex-wrap items-center gap-2 text-sm tabular-nums text-muted-foreground">
                  {a.stats.submitted}/{a.stats.students} handed in
                  {a.stats.to_review ? <Badge tone="warning">{a.stats.to_review} to review</Badge> : null}
                </span>
              ) : null}
            </Link>
          </li>
        ))}
      </ul>
      {data && data.total > data.page_size ? (
        <div className="mt-4 flex items-center justify-between text-sm">
          <span className="text-muted-foreground">
            Page {data.page} of {Math.ceil(data.total / data.page_size)}
          </span>
          <span className="flex gap-2">
            <Button size="sm" variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>
              Previous
            </Button>
            <Button size="sm" variant="secondary" disabled={page * data.page_size >= data.total} onClick={() => setPage(page + 1)}>
              Next
            </Button>
          </span>
        </div>
      ) : null}
    </>
  );
}

function StudentList({
  load,
  guardian,
}: {
  load: (q: { subject_id?: string; due?: "upcoming" | "past" }) => Promise<StudentAssignment[]>;
  guardian?: boolean;
}) {
  const [due, setDue] = useState<"all" | "upcoming" | "past">("all");
  const [subject, setSubject] = useState("");
  const all = useAsync(() => load({}), []);
  const { data, error, loading, reload } = useAsync(
    () => load({ due: due === "all" ? undefined : due, subject_id: subject || undefined }),
    [due, subject],
  );
  const subjects = [...new Map((all.data ?? []).map((a) => [a.subject_id, a.subject_name])).entries()];
  return (
    <>
      <div className="mb-4 flex flex-wrap items-end gap-3">
        <Segmented
          aria-label="Due date"
          value={due}
          onValueChange={setDue}
          options={[
            { value: "all", label: "All" },
            { value: "upcoming", label: "Due" },
            { value: "past", label: "Past" },
          ]}
        />
        <Field label="Subject" className="min-w-40">
          <Select value={subject} onChange={setSubject}>
            <option value="">All subjects</option>
            {subjects.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
      </div>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data?.length === 0 ? (
        <EmptyState icon={<NotebookPen />} title="Nothing here" description="Assignments appear here when a teacher publishes them." />
      ) : null}
      <ul className="grid gap-2">
        {data?.map((a) => {
          const summary = (
            <span className="grid gap-2 sm:grid-cols-[1fr_auto] sm:items-center">
              <span className="grid min-w-0 gap-0.5">
                <span className="font-semibold">{a.title}</span>
                <span className="text-sm text-muted-foreground">
                  {a.subject_name} · given {formatDay(a.issued_on)} · due {formatDateTime(a.due_at)}
                </span>
              </span>
              <span className="flex flex-wrap items-center gap-2">
                {a.work.marks !== null ? (
                  <span className="font-semibold tabular-nums">
                    {num(a.work.marks)}/{num(a.max_marks)}
                  </span>
                ) : null}
                {a.overdue ? <Badge tone="danger">Overdue</Badge> : null}
                <WorkBadge status={a.work.status} late={a.work.is_late} />
              </span>
            </span>
          );
          const cls = "grid gap-3 rounded-lg border border-border bg-surface p-4";
          return (
            <li key={a.id}>
              {guardian ? (
                <div className={cls}>
                  {summary}
                  {a.work.feedback ? (
                    <p className="text-sm">
                      <span className="font-semibold">Teacher&apos;s feedback:</span> {a.work.feedback}
                    </p>
                  ) : null}
                  {a.instructions || a.files.length ? (
                    <details className="text-sm">
                      <summary className="cursor-pointer font-medium text-primary">What was set</summary>
                      <div className="mt-2 grid gap-3">
                        {a.instructions ? <p className="whitespace-pre-wrap">{a.instructions}</p> : null}
                        <FileList files={a.files} />
                      </div>
                    </details>
                  ) : null}
                </div>
              ) : (
                <Link className={`${cls} hover:border-border-strong`} href={`/app/assignments/${a.id}`}>
                  {summary}
                </Link>
              )}
            </li>
          );
        })}
      </ul>
    </>
  );
}
