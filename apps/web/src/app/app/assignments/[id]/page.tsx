"use client";

import type { HomeworkOut, StudentAssignment, SubmissionDetail, SubmissionRow } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, Textarea } from "@schoolos/ui";
import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { ActionError, Cell, FileList, Row, Table, UploadFile, WorkBadge, num, useAction, useUnsaved } from "@/components/academics/common";
import { HomeworkForm } from "@/components/academics/homework-form";
import { ConfirmAction, Stat, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function AssignmentPage() {
  const { id } = useParams<{ id: string }>();
  const { can } = useSession();
  return (
    <RequirePermission permission={["assignments.manage.assigned", "assignments.read.school", "assignments.submit"]}>
      {can("assignments.submit") ? <MyWork id={id} /> : <StaffView id={id} />}
    </RequirePermission>
  );
}

// ---- teachers and administrators ---------------------------------------------------------------------

function StaffView({ id }: { id: string }) {
  const router = useRouter();
  const loaded = useAsync(() => api.homework.get(id), [id]);
  const limits = useAsync(() => api.homework.limits(), []);
  const [changed, setChanged] = useState<HomeworkOut | null>(null);
  const [editing, setEditing] = useState(false);
  const [openRow, setOpenRow] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const a = changed ?? loaded.data;
  const rows = useAsync(
    () => (a && a.status !== "draft" ? api.homework.submissions(id) : Promise.resolve([])),
    [id, a?.status, a?.released_at],
  );
  const refresh = () => api.homework.get(id).then(setChanged);
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!a) return <LoadingRows />;
  if (editing) {
    return (
      <>
        <PageHeader title="Edit assignment" />
        <HomeworkForm
          homework={a}
          onCancel={() => setEditing(false)}
          onSaved={(h) => {
            setChanged(h);
            setEditing(false);
          }}
        />
      </>
    );
  }
  const step = (action: "publish" | "close" | "reopen" | "release") => api.homework.step(id, action).then(setChanged);
  const manage = a.can_manage;
  return (
    <>
      <PageHeader
        title={a.title}
        description={`${a.section_label} · ${a.subject_name} · due ${formatDateTime(a.due_at)}${a.created_by_name ? ` · set by ${a.created_by_name}` : ""}`}
        actions={
          manage ? (
            <>
              {a.status !== "closed" ? (
                <Button variant="secondary" onClick={() => setEditing(true)}>
                  Edit
                </Button>
              ) : null}
              {a.status === "draft" ? (
                <>
                  <ConfirmAction
                    label="Delete"
                    size="md"
                    danger
                    title="Delete this draft?"
                    confirmLabel="Delete draft"
                    onConfirm={() => api.homework.remove(id).then(() => router.replace("/app/assignments"))}
                  />
                  <Button loading={busy === "publish"} onClick={() => void run("publish", () => step("publish"))}>
                    Publish
                  </Button>
                </>
              ) : a.status === "published" ? (
                <ConfirmAction
                  label="Close"
                  size="md"
                  title="Stop accepting work?"
                  description="Students can't hand anything in after this, including late or returned work. You can reopen it."
                  confirmLabel="Close assignment"
                  onConfirm={() => step("close")}
                />
              ) : (
                <Button variant="secondary" loading={busy === "reopen"} onClick={() => void run("reopen", () => step("reopen"))}>
                  Reopen
                </Button>
              )}
              {a.status !== "draft" && a.release_mode === "together" ? (
                <ConfirmAction
                  label="Release marks"
                  size="md"
                  variant="primary"
                  title="Release marks and feedback?"
                  description="Every student whose work you have reviewed sees their marks and feedback now."
                  confirmLabel="Release"
                  onConfirm={() => step("release")}
                />
              ) : null}
            </>
          ) : null
        }
      />
      <ActionError error={error} />
      {a.status === "draft" ? (
        <Callout tone="info" className="mb-4">
          This is a draft. Students can&apos;t see it until you publish it.
        </Callout>
      ) : null}
      <div className="grid gap-6">
        {a.status !== "draft" ? (
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <Stat
              label="Handed in"
              value={`${a.stats.submitted}/${a.stats.students}`}
              detail={a.stats.late ? `${a.stats.late} late` : undefined}
            />
            <Stat label="To review" value={a.stats.to_review} tone={a.stats.to_review ? "warning" : undefined} />
            <Stat label="Returned for changes" value={a.stats.returned} />
            <Stat label="Reviewed" value={a.stats.reviewed} />
          </div>
        ) : null}
        <Card>
          <CardHeader>
            <CardTitle>Instructions</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            <p className="whitespace-pre-wrap text-sm">{a.instructions || "No written instructions."}</p>
            <p className="text-sm text-muted-foreground">
              Given {formatDay(a.issued_on)} · {a.max_marks ? `${num(a.max_marks)} marks` : "not marked"} ·{" "}
              {a.allow_late ? `late work accepted${a.late_until ? ` until ${formatDateTime(a.late_until)}` : ""}` : "no late work"} ·{" "}
              {a.release_mode === "together"
                ? a.released_at
                  ? `marks released ${formatDateTime(a.released_at)}`
                  : "marks released together"
                : "marks shown as reviewed"}
            </p>
            <FileList
              files={a.files}
              onRemove={
                manage && a.status === "draft" ? (f) => void run("file", () => api.homework.removeFile(id, f.id).then(refresh)) : undefined
              }
            />
            {manage && a.status !== "closed" ? (
              <UploadFile limits={limits.data} onUpload={(f) => api.homework.addFile(id, f).then(refresh)} />
            ) : null}
          </CardContent>
        </Card>
        {a.status !== "draft" ? (
          <Card>
            <CardHeader>
              <CardTitle>Students</CardTitle>
            </CardHeader>
            <CardContent>
              {rows.error ? (
                <LoadError error={rows.error} onRetry={rows.reload} />
              ) : !rows.data ? (
                <LoadingRows />
              ) : (
                <Table caption="Submissions" head={["Roll", "Student", "Status", "Handed in", "Marks", ""]}>
                  {rows.data.map((r) => (
                    <SubmissionLine
                      key={r.student_id}
                      row={r}
                      max={a.max_marks}
                      open={openRow === r.student_id}
                      onToggle={() => setOpenRow(openRow === r.student_id ? null : r.student_id)}
                      onReviewed={() => {
                        rows.reload();
                        void refresh();
                      }}
                    />
                  ))}
                </Table>
              )}
            </CardContent>
          </Card>
        ) : null}
      </div>
    </>
  );
}

function SubmissionLine({
  row,
  max,
  open,
  onToggle,
  onReviewed,
}: {
  row: SubmissionRow;
  max: number | null;
  open: boolean;
  onToggle: () => void;
  onReviewed: () => void;
}) {
  return (
    <>
      <Row>
        <Cell className="tabular-nums text-muted-foreground">{row.roll_number ?? "—"}</Cell>
        <Cell className="font-medium">{row.full_name}</Cell>
        <Cell>
          <WorkBadge status={row.status} late={row.is_late} />
        </Cell>
        <Cell className="whitespace-nowrap">{formatDateTime(row.submitted_at)}</Cell>
        <Cell className="whitespace-nowrap tabular-nums">
          {row.marks === null ? "—" : `${num(row.marks)}/${num(max)}`}{" "}
          {row.marks !== null && !row.released ? <Badge>Not released</Badge> : null}
        </Cell>
        <Cell className="text-right">
          {row.submission_id ? (
            <Button
              size="sm"
              variant="secondary"
              aria-expanded={open}
              aria-label={`${open ? "Hide" : row.status === "submitted" ? "Review" : "Open"} work by ${row.full_name}`}
              onClick={onToggle}
            >
              {open ? "Hide" : row.status === "submitted" ? "Review" : "Open"}
            </Button>
          ) : null}
        </Cell>
      </Row>
      {open && row.submission_id ? (
        <tr>
          <td colSpan={6} className="border-t border-border bg-surface-sunken p-4">
            <Review submissionId={row.submission_id} onReviewed={onReviewed} />
          </td>
        </tr>
      ) : null}
    </>
  );
}

const EVENT = { submitted: "Handed in", returned: "Returned for changes", reviewed: "Reviewed", released: "Marks released" } as const;

function Review({ submissionId, onReviewed }: { submissionId: string; onReviewed: () => void }) {
  const loaded = useAsync(() => api.homework.submission(submissionId), [submissionId]);
  const [s, setS] = useState<SubmissionDetail | null>(null);
  const [marks, setMarks] = useState("");
  const [feedback, setFeedback] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!loaded.data) return;
    setS(loaded.data);
    setMarks(loaded.data.marks?.toString() ?? "");
    setFeedback(loaded.data.feedback ?? "");
  }, [loaded.data]);
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!s) return <LoadingRows rows={2} />;
  const max = s.assignment.max_marks;
  const act = (action: "review" | "return") =>
    run(action, () =>
      api.homework
        .review(s.id, {
          action,
          attempt: s.attempt,
          feedback: feedback.trim() || null,
          marks: action === "review" && marks !== "" ? Number(marks) : null,
        })
        .then((d) => {
          setS(d);
          onReviewed();
        }),
    );
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <div className="grid content-start gap-3">
        <p className="text-sm font-semibold">Answer{s.attempt > 1 ? ` (attempt ${s.attempt})` : ""}</p>
        <p className="whitespace-pre-wrap break-words rounded-lg border border-border bg-surface p-3 text-sm">
          {s.body || "No written answer."}
        </p>
        <FileList files={s.files} />
        <details className="text-sm">
          <summary className="cursor-pointer font-medium">History</summary>
          <ol className="mt-2 grid gap-2">
            {s.history.map((h, i) => (
              <li key={i} className="border-l-2 border-border pl-3">
                <p>
                  {EVENT[h.event]} · attempt {h.attempt} · {formatDateTime(h.created_at)}
                  {h.actor_name ? ` · ${h.actor_name}` : ""}
                  {h.marks !== null ? ` · ${num(h.marks)} marks` : ""}
                </p>
                {h.feedback ? <p className="text-muted-foreground">{h.feedback}</p> : null}
                {h.event === "submitted" && h.body ? (
                  <p className="line-clamp-3 whitespace-pre-wrap text-muted-foreground">{h.body}</p>
                ) : null}
              </li>
            ))}
          </ol>
        </details>
      </div>
      {s.assignment.can_manage && (s.status === "submitted" || s.status === "reviewed") ? (
        <div className="grid content-start gap-3">
          {max ? (
            <Field label={`Marks out of ${num(max)}`} className="max-w-40">
              <Input
                type="number"
                inputMode="decimal"
                min={0}
                max={max}
                step="0.01"
                value={marks}
                onChange={(e) => setMarks(e.target.value)}
              />
            </Field>
          ) : null}
          <Field label="Feedback" hint="The student sees this, and their parents if your school allows it.">
            <Textarea rows={4} maxLength={8000} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
          </Field>
          <ActionError error={error} />
          <div className="flex flex-wrap gap-2">
            <Button loading={busy === "review"} disabled={!!max && marks === ""} onClick={() => void act("review")}>
              {s.status === "reviewed" ? "Update review" : "Save review"}
            </Button>
            <Button variant="secondary" loading={busy === "return"} disabled={!feedback.trim()} onClick={() => void act("return")}>
              Return for changes
            </Button>
          </div>
        </div>
      ) : (
        <div className="grid content-start gap-2 text-sm">
          {s.marks !== null ? <p className="font-semibold">{num(s.marks)} marks</p> : null}
          {s.feedback ? <p>{s.feedback}</p> : <p className="text-muted-foreground">Nothing waiting for review.</p>}
        </div>
      )}
    </div>
  );
}

// ---- students ------------------------------------------------------------------------------------------

function MyWork({ id }: { id: string }) {
  const loaded = useAsync(() => api.homework.mineOne(id), [id]);
  const limits = useAsync(() => api.homework.limits(), []);
  const [a, setA] = useState<StudentAssignment | null>(null);
  const [body, setBody] = useState("");
  const [saved, setSaved] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!loaded.data) return;
    setA(loaded.data);
    setBody(loaded.data.work.body ?? "");
  }, [loaded.data]);
  const dirty = !!a && body !== (a.work.body ?? "");
  useUnsaved(dirty);
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!a) return <LoadingRows />;
  const w = a.work;
  const save = () => api.homework.saveWork(id, body).then(setA);
  const submit = async () => {
    setSaved(null);
    if (dirty) await save();
    setA(await api.homework.submit(id));
    setSaved("Handed in. Your teacher can see it now.");
  };
  return (
    <>
      <PageHeader
        title={a.title}
        description={`${a.subject_name}${a.teacher_name ? ` · ${a.teacher_name}` : ""} · due ${formatDateTime(a.due_at)}`}
        actions={<WorkBadge status={w.status} late={w.is_late} />}
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>What to do</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 text-sm">
            <p className="whitespace-pre-wrap">{a.instructions || "Your teacher hasn't written any instructions."}</p>
            <FileList files={a.files} />
            <p className="text-muted-foreground">
              {a.max_marks ? `${num(a.max_marks)} marks. ` : ""}
              {a.allow_late
                ? `Late work is accepted${a.late_until ? ` until ${formatDateTime(a.late_until)}` : ""} and marked as late.`
                : "Late work isn't accepted."}
            </p>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Your work</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            {w.feedback || w.marks !== null ? (
              <Callout
                tone={w.status === "returned" ? "warning" : "success"}
                title={w.status === "returned" ? "Your teacher asked for changes" : "Feedback"}
              >
                {w.marks !== null ? (
                  <p className="font-semibold text-foreground">
                    {num(w.marks)} out of {num(a.max_marks)}
                  </p>
                ) : null}
                {w.feedback ? <p className="whitespace-pre-wrap">{w.feedback}</p> : null}
              </Callout>
            ) : null}
            {!w.can_edit && (w.status === "not_started" || w.status === "draft") ? (
              <Callout tone="warning">
                This is closed, so work can&apos;t be handed in any more. Talk to your teacher if you need more time.
              </Callout>
            ) : null}
            {a.accepts_text && w.can_edit ? (
              <Field label="Your answer">
                <Textarea rows={10} maxLength={8000} value={body} onChange={(e) => setBody(e.target.value)} />
              </Field>
            ) : null}
            {a.accepts_text && !w.can_edit && w.body ? (
              <p className="whitespace-pre-wrap break-words rounded-lg border border-border p-3 text-sm">{w.body}</p>
            ) : null}
            {a.accepts_files ? (
              <>
                <FileList
                  files={w.files}
                  onRemove={w.can_edit ? (f) => void run("file", () => api.homework.removeWorkFile(id, f.id).then(setA)) : undefined}
                />
                {w.can_edit && w.files.length < a.max_files ? (
                  <UploadFile limits={limits.data} onUpload={(f) => api.homework.addWorkFile(id, f).then(setA)} />
                ) : null}
              </>
            ) : null}
            <ActionError error={error} />
            {saved && !error ? <Callout tone="success">{saved}</Callout> : null}
            <div className="flex flex-wrap gap-2">
              {w.can_edit ? (
                <Button loading={busy === "submit"} onClick={() => void run("submit", submit)}>
                  Hand in
                </Button>
              ) : null}
              {w.can_edit && a.accepts_text ? (
                <Button
                  variant="secondary"
                  disabled={!dirty}
                  loading={busy === "save"}
                  onClick={() => void run("save", () => save().then(() => setSaved("Draft saved. It isn't handed in yet.")))}
                >
                  Save draft
                </Button>
              ) : null}
              {w.can_withdraw ? (
                <ConfirmAction
                  label="Take back and edit"
                  size="md"
                  title="Take your work back?"
                  description="It won't count as handed in until you hand it in again before the due date."
                  confirmLabel="Take back"
                  onConfirm={() =>
                    api.homework.withdraw(id).then((r) => {
                      setA(r);
                      setSaved(null);
                    })
                  }
                />
              ) : null}
            </div>
            {w.submitted_at ? <p className="text-sm text-muted-foreground">Last handed in {formatDateTime(w.submitted_at)}.</p> : null}
          </CardContent>
        </Card>
      </div>
    </>
  );
}
