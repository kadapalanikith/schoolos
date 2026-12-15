"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { ExamSlot, MarksStatus } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Textarea } from "@schoolos/ui";
import { ClipboardList } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { Suspense, useState } from "react";
import { ExamBadge, ForChild, marksStatusLabel, num } from "@/components/academics/common";
import { NoActiveYear, Select, formatDayLong, formatRange, hhmm, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function ExamsPage() {
  const { can } = useSession();
  return (
    <RequirePermission permission={["exams.manage", "marks.enter", "marks.read.self", "marks.read.linked_children"]}>
      <Suspense fallback={<LoadingRows />}>
        {can("exams.manage") ? (
          <ManageExams />
        ) : can("marks.read.linked_children") ? (
          <>
            <PageHeader title="Exams" description="Your child's exam timetable for this year." />
            <ForChild>{(c) => <Schedule load={() => api.exams.child(c.student_id)} />}</ForChild>
          </>
        ) : (
          <>
            <PageHeader
              title="Exams"
              description={
                can("marks.enter") ? "Papers for the subjects you teach, and papers you supervise." : "Your exam timetable for this year."
              }
            />
            <Schedule load={api.exams.mine} staff={can("marks.enter")} />
          </>
        )}
      </Suspense>
    </RequirePermission>
  );
}

function ManageExams() {
  const ctx = useSchoolContext();
  const { data, error, loading, reload } = useAsync(() => api.exams.list(), []);
  if (ctx.data && !ctx.data.active_year) return <NoActiveYear canManage />;
  return (
    <>
      <PageHeader title="Exams" description="Plan exams, publish timetables, then approve marks and publish results." />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section aria-label="Exams" className="grid content-start gap-2">
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data?.length === 0 ? (
            <EmptyState
              icon={<ClipboardList />}
              title="No exams this year"
              description="Create the first one. It stays a draft until you publish it."
            />
          ) : null}
          {data?.map((e) => (
            <Link
              key={e.id}
              href={`/app/exams/${e.id}`}
              className="grid gap-2 rounded-lg border border-border bg-surface p-4 hover:border-border-strong"
            >
              <span className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold">{e.name}</span>
                <ExamBadge status={e.status} />
              </span>
              <span className="text-sm text-muted-foreground">
                {e.exam_type_name}
                {e.term_name ? ` · ${e.term_name}` : ""} · {formatRange(e.starts_on, e.ends_on)} · {e.papers}{" "}
                {e.papers === 1 ? "paper" : "papers"}
              </span>
              {e.status === "published" && e.sittings ? (
                <span className="flex flex-wrap gap-2 text-xs">
                  {Object.entries(e.marks_progress).map(([s, n]) => (
                    <Badge key={s}>
                      {n} {marksStatusLabel(s as MarksStatus).toLowerCase()}
                    </Badge>
                  ))}
                </span>
              ) : null}
            </Link>
          ))}
        </section>
        <NewExam />
      </div>
    </>
  );
}

function NewExam() {
  const router = useRouter();
  const types = useAsync(() => api.exams.types(), []);
  const years = useAsync(() => api.config.years(), []);
  const year = years.data?.find((y) => y.status === "active");
  const [form, setForm] = useState({ name: "", exam_type_id: "", term_id: "", starts_on: "", ends_on: "", instructions: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const active = types.data?.filter((t) => t.status === "active") ?? [];
  const type = form.exam_type_id || active[0]?.id || "";
  const set = (patch: Partial<typeof form>) => setForm({ ...form, ...patch });
  return (
    <Card className="self-start">
      <CardHeader>
        <CardTitle>New exam</CardTitle>
      </CardHeader>
      <CardContent>
        {types.error ? <LoadError error={types.error} onRetry={types.reload} /> : null}
        {types.data && active.length === 0 ? (
          <Callout tone="info" title="Add an exam type first">
            For example unit test, half-yearly or annual. Your school names its own in{" "}
            <Link className="font-semibold text-primary underline" href="/app/school/academic-settings">
              Grading &amp; exams setup
            </Link>
            .
          </Callout>
        ) : (
          <form
            className="grid gap-3"
            noValidate
            onSubmit={(e) => {
              e.preventDefault();
              setBusy(true);
              setErrors({});
              setError(null);
              api.exams
                .create({
                  name: form.name.trim(),
                  exam_type_id: type,
                  term_id: form.term_id || null,
                  starts_on: form.starts_on,
                  ends_on: form.ends_on || form.starts_on,
                  instructions: form.instructions.trim() || null,
                })
                .then((d) => router.push(`/app/exams/${d.exam.id}`))
                .catch((err: unknown) => {
                  setErrors(fieldErrors(err));
                  setError(errorMessage(err));
                  setBusy(false);
                });
            }}
          >
            <Field label="Name" required error={errors.name}>
              <Input value={form.name} maxLength={120} onChange={(e) => set({ name: e.target.value })} />
            </Field>
            <Field label="Type">
              <Select value={type} onChange={(v) => set({ exam_type_id: v })}>
                {active.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Term">
              <Select value={form.term_id} onChange={(v) => set({ term_id: v })}>
                <option value="">Not tied to a term</option>
                {year?.terms.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.name}
                  </option>
                ))}
              </Select>
            </Field>
            <div className="grid grid-cols-2 gap-3">
              <Field label="First day" required error={errors.starts_on}>
                <Input type="date" value={form.starts_on} onChange={(e) => set({ starts_on: e.target.value })} />
              </Field>
              <Field label="Last day" error={errors.ends_on}>
                <Input type="date" min={form.starts_on} value={form.ends_on} onChange={(e) => set({ ends_on: e.target.value })} />
              </Field>
            </div>
            <Field label="Instructions for students" error={errors.instructions}>
              <Textarea rows={3} maxLength={2000} value={form.instructions} onChange={(e) => set({ instructions: e.target.value })} />
            </Field>
            {error ? <Callout tone="danger">{error}</Callout> : null}
            <Button type="submit" loading={busy} disabled={!form.name.trim() || !form.starts_on || !type}>
              Create draft
            </Button>
          </form>
        )}
      </CardContent>
    </Card>
  );
}

function Schedule({ load, staff }: { load: () => Promise<ExamSlot[]>; staff?: boolean }) {
  const { data, error, loading, reload } = useAsync(load, []);
  const ctx = useSchoolContext();
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !data) return <LoadingRows />;
  if (!data?.length) {
    return (
      <EmptyState
        icon={<ClipboardList />}
        title="No exam timetable yet"
        description="It appears here as soon as the school publishes one."
      />
    );
  }
  const today = ctx.data?.today ?? "";
  const upcoming = data.filter((s) => (s.held_on ?? "9999") >= today);
  const past = data.filter((s) => (s.held_on ?? "9999") < today).reverse();
  const days = (list: ExamSlot[]) => {
    const groups = new Map<string, ExamSlot[]>();
    for (const s of list) {
      const key = `${s.exam_id}|${s.held_on ?? ""}`;
      groups.set(key, [...(groups.get(key) ?? []), s]);
    }
    return [...groups.values()];
  };
  return (
    <div className="grid gap-8">
      {(
        [
          ["Coming up", upcoming],
          ["Already held", past],
        ] as const
      ).map(([title, list]) =>
        list.length ? (
          <section key={title} className="grid gap-3">
            <h2 className="text-sm font-semibold text-muted-foreground">{title}</h2>
            {days(list).map((slots) => (
              <Card key={`${slots[0]!.exam_id}${slots[0]!.held_on}`}>
                <CardHeader>
                  <CardTitle>{slots[0]!.held_on ? formatDayLong(slots[0]!.held_on) : "Date to be announced"}</CardTitle>
                  <p className="text-sm text-muted-foreground">
                    {slots[0]!.exam_name} · {slots[0]!.exam_type_name}
                  </p>
                </CardHeader>
                <CardContent className="grid gap-3">
                  {slots.map((s) => (
                    <div key={`${s.sitting_id}${s.role}`} className="grid gap-1 rounded-lg border border-border p-3 text-sm">
                      <p className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-semibold">
                          {s.subject_name}
                          {staff ? ` · ${s.section_label}` : ""}
                        </span>
                        <span className="flex items-center gap-2 tabular-nums">
                          {s.role === "invigilator" ? <Badge tone="info">You supervise</Badge> : null}
                          {s.starts_at && s.ends_at ? `${hhmm(s.starts_at)} to ${hhmm(s.ends_at)}` : "Time to be announced"}
                        </span>
                      </p>
                      <p className="text-muted-foreground">
                        {num(s.max_marks)} marks{s.room_name ? ` · ${s.room_name}` : ""}
                      </p>
                      {s.syllabus ? <p className="whitespace-pre-wrap">Syllabus: {s.syllabus}</p> : null}
                    </div>
                  ))}
                  {slots[0]!.instructions ? (
                    <p className="whitespace-pre-wrap text-sm text-muted-foreground">{slots[0]!.instructions}</p>
                  ) : null}
                </CardContent>
              </Card>
            ))}
          </section>
        ) : null,
      )}
    </div>
  );
}
