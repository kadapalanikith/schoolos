"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import type { MarkRow, MarkStatus, RegisterDetail } from "@schoolos/types";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, cn } from "@schoolos/ui";
import { useParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { MarksBadge, num, pct, useUnsaved } from "@/components/academics/common";
import { ConfirmAction, Select, Stat, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

interface Draft {
  status: MarkStatus | "";
  marks: string;
  remark: string;
}
const draftOf = (r: MarkRow): Draft => ({ status: r.status ?? "", marks: r.marks?.toString() ?? "", remark: r.remark ?? "" });
const STATUS_TEXT = { scored: "Marks", absent: "Absent", exempt: "Exempt" } as const;
const word = (s: string | null, m: number | null) =>
  s === "scored" ? num(m) : s === "absent" ? "absent" : s === "exempt" ? "exempt" : "nothing";

export default function RegisterPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <RequirePermission permission={["marks.enter", "marks.publish"]}>
      <RegisterView id={id} />
    </RequirePermission>
  );
}

function RegisterView({ id }: { id: string }) {
  const loaded = useAsync(() => api.marks.register(id), [id]);
  const [d, setD] = useState<RegisterDetail | null>(null);
  const [draft, setDraft] = useState<Record<string, Draft>>({});
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<{ text: string; stale: boolean } | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (loaded.data) setD(loaded.data);
  }, [loaded.data]);

  const changed = useMemo(
    () =>
      (d?.rows ?? []).filter((r) => {
        const x = draft[r.student_id];
        return x && JSON.stringify(x) !== JSON.stringify(draftOf(r)) && x.status !== "";
      }),
    [d, draft],
  );
  useUnsaved(changed.length > 0);

  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!d) return <LoadingRows />;
  const i = d.info;
  const max = i.max_marks;
  const reopened = i.marks_status === "reopened";

  /** Catches slips before they are sent. The server applies the same rules. */
  const problem = (x: Draft): string | null => {
    if (x.status !== "scored") return null;
    if (x.marks === "") return "Enter marks, or choose absent or exempt.";
    const n = Number(x.marks);
    if (!Number.isFinite(n) || n < 0) return "Marks can't be below zero.";
    if (n > max) return `The maximum is ${num(max)}.`;
    if (Math.round(n * 100) !== Number((n * 100).toFixed(6))) return "Use at most two decimal places.";
    return null;
  };
  const invalid = changed.some((r) => problem(draft[r.student_id]!));

  const act = (name: string, call: () => Promise<RegisterDetail>) => {
    setBusy(name);
    setError(null);
    setRowErrors({});
    setSaved(false);
    return call()
      .then((x) => {
        setD(x);
        setDraft({});
        setReason("");
        setSaved(true);
      })
      .catch((e: unknown) => {
        setError({ text: errorMessage(e), stale: e instanceof ApiError && e.code === "marks_changed" });
        if (e instanceof ApiError && Array.isArray(e.details)) {
          const list = e.details as { student_id?: string; message?: string }[];
          setRowErrors(Object.fromEntries(list.filter((x) => x.student_id).map((x) => [x.student_id!, x.message ?? "Check this entry."])));
        }
      })
      .finally(() => setBusy(null));
  };
  const save = () =>
    act("save", () =>
      api.marks.save(id, {
        entries: changed.map((r) => {
          const x = draft[r.student_id]!;
          return {
            student_id: r.student_id,
            status: x.status as MarkStatus,
            marks: x.status === "scored" ? Number(x.marks) : null,
            remark: x.remark.trim() || null,
            revision: r.revision,
          };
        }),
        reason: reopened ? reason.trim() : null,
      }),
    );
  const s = d.summary;
  return (
    <>
      <PageHeader
        title={`${i.subject_name}: ${i.section_label}`}
        description={`${i.exam_name} · ${i.held_on ? `held ${formatDay(i.held_on)}` : "no date yet"} · out of ${num(max)}${i.pass_marks !== null ? `, pass mark ${num(i.pass_marks)}` : ""}${i.teacher_name ? ` · ${i.teacher_name}` : ""}`}
        actions={<MarksBadge status={i.marks_status} />}
      />
      <div className="grid gap-6">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Entered" value={`${i.entered}/${i.students}`} detail={`${s.absent} absent, ${s.exempt} exempt`} />
          <Stat label="Average" value={pct(s.average_percent)} detail={`of ${s.scored} who sat the paper`} />
          <Stat label="Highest and lowest" value={s.highest === null ? "—" : `${num(s.highest)} / ${num(s.lowest)}`} />
          <Stat label="Below pass mark" value={s.below_pass ?? "—"} />
        </div>
        {!i.can_enter && !i.can_review ? (
          <Callout tone="info">
            {i.marks_status === "draft" || i.marks_status === "reopened"
              ? i.held_on
                ? "Marks are entered by the subject's teacher once the paper has been held."
                : "This paper has no date yet."
              : "These marks have been submitted. An administrator can reopen them if something needs correcting."}
          </Callout>
        ) : null}
        {reopened && i.can_enter ? (
          <Callout tone="warning" title="Reopened for correction">
            {d.history.find((h) => h.to_status === "reopened")?.reason} Each change needs a reason, and the old mark stays in the history.
          </Callout>
        ) : null}
        <Card>
          <CardHeader>
            <CardTitle>Register</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            {d.rows.length === 0 ? (
              <p className="text-sm text-muted-foreground">No students were enrolled in this class on the day.</p>
            ) : null}
            <ul className="divide-y divide-border rounded-lg border border-border">
              {d.rows.map((r) => {
                const x = draft[r.student_id] ?? draftOf(r);
                const bad = rowErrors[r.student_id] ?? (draft[r.student_id] ? problem(x) : null);
                const set = (patch: Partial<Draft>) => {
                  setSaved(false);
                  setDraft({ ...draft, [r.student_id]: { ...x, ...patch } });
                };
                return (
                  <li
                    key={r.student_id}
                    className={cn("grid gap-2 p-3", i.can_enter && "lg:grid-cols-[1fr_8rem_7rem_16rem] lg:items-center")}
                  >
                    <p className="min-w-0">
                      <span className="mr-2 tabular-nums text-muted-foreground">{r.roll_number ?? "—"}</span>
                      <span className="font-medium">{r.full_name}</span>
                      {!i.can_enter ? (
                        <span className="float-right font-semibold tabular-nums">
                          {r.status === "scored" ? `${num(r.marks)}/${num(max)}` : r.status ? STATUS_TEXT[r.status] : "Not entered"}
                        </span>
                      ) : null}
                      {!i.can_enter && r.remark ? <span className="block text-sm text-muted-foreground">{r.remark}</span> : null}
                    </p>
                    {i.can_enter ? (
                      <>
                        <Select
                          aria-label={`Attendance, ${r.full_name}`}
                          value={x.status}
                          onChange={(v) => set({ status: v as MarkStatus, marks: v === "scored" ? x.marks : "" })}
                        >
                          <option value="" disabled>
                            Not entered
                          </option>
                          <option value="scored">Marks</option>
                          <option value="absent">Absent</option>
                          <option value="exempt">Exempt</option>
                        </Select>
                        <Input
                          aria-label={`Marks, ${r.full_name}`}
                          aria-invalid={!!bad}
                          type="number"
                          inputMode="decimal"
                          min={0}
                          max={max}
                          step="0.01"
                          placeholder={`/${num(max)}`}
                          disabled={x.status === "absent" || x.status === "exempt"}
                          value={x.marks}
                          onChange={(e) => set({ marks: e.target.value, status: e.target.value === "" && !r.status ? "" : "scored" })}
                          onKeyDown={(e) => {
                            // Enter moves down the column, as it would in a spreadsheet.
                            if (e.key !== "Enter") return;
                            e.preventDefault();
                            const inputs = [...document.querySelectorAll<HTMLInputElement>("input[data-mark]:not(:disabled)")];
                            inputs[inputs.indexOf(e.currentTarget) + 1]?.focus();
                          }}
                          data-mark
                        />
                        <Input
                          aria-label={`Remark, ${r.full_name}`}
                          placeholder="Remark (optional)"
                          maxLength={300}
                          value={x.remark}
                          onChange={(e) => set({ remark: e.target.value })}
                        />
                      </>
                    ) : null}
                    {bad ? (
                      <p role="alert" className="text-sm text-danger lg:col-span-4">
                        {bad}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
            {reopened && changed.length ? (
              <Field label="Reason for the correction" required>
                <Input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
              </Field>
            ) : null}
            {error ? (
              <Callout tone="danger">
                {error.text}
                {error.stale ? (
                  <Button
                    variant="link"
                    onClick={() => {
                      setDraft({});
                      setError(null);
                      loaded.reload();
                    }}
                  >
                    Load the latest marks (drops what you typed here)
                  </Button>
                ) : null}
              </Callout>
            ) : null}
            {saved && changed.length === 0 ? <Callout tone="success">Saved.</Callout> : null}
            {i.can_enter ? (
              <div className="flex flex-wrap items-center gap-2">
                <Button
                  loading={busy === "save"}
                  disabled={!changed.length || invalid || (reopened && reason.trim().length < 3)}
                  onClick={() => void save()}
                >
                  Save {changed.length ? `${changed.length} ${changed.length === 1 ? "entry" : "entries"}` : "marks"}
                </Button>
                <ConfirmAction
                  label="Submit for approval"
                  size="md"
                  disabled={changed.length > 0 || i.entered < i.students || i.students === 0}
                  title="Submit these marks?"
                  description="You can't change them after this unless an administrator reopens the register."
                  confirmLabel="Submit marks"
                  onConfirm={() => api.marks.submit(id).then(setD)}
                />
                <span className="text-sm text-muted-foreground">
                  {changed.length ? "Save before submitting." : i.entered < i.students ? `${i.students - i.entered} still to enter.` : ""}
                </span>
              </div>
            ) : null}
            {i.can_review ? (
              <div className="flex flex-wrap gap-2">
                {i.marks_status === "submitted" ? (
                  <Button
                    variant="secondary"
                    loading={busy === "start"}
                    onClick={() => void act("start", () => api.marks.review(id, { action: "start_review" }))}
                  >
                    Start review
                  </Button>
                ) : null}
                {i.marks_status === "submitted" || i.marks_status === "under_review" ? (
                  <Button
                    loading={busy === "approve"}
                    onClick={() => void act("approve", () => api.marks.review(id, { action: "approve" }))}
                  >
                    Approve marks
                  </Button>
                ) : null}
                <ConfirmAction
                  label="Send back for correction"
                  size="md"
                  reason="required"
                  title="Reopen this register?"
                  description={
                    i.marks_status === "published"
                      ? "The published result stays visible until you publish a corrected version or withdraw it."
                      : "The teacher can change the marks again. Every change is kept in the history."
                  }
                  confirmLabel="Reopen"
                  onConfirm={(r) => api.marks.review(id, { action: "reopen", reason: r }).then(setD)}
                />
              </div>
            ) : null}
          </CardContent>
        </Card>
        {d.history.length ? (
          <details className="rounded-lg border border-border bg-surface p-4">
            <summary className="cursor-pointer font-semibold">History ({d.history.length})</summary>
            <ol className="mt-3 grid gap-2 text-sm">
              {d.history.map((h, n) => (
                <li key={n} className="border-l-2 border-border pl-3">
                  {h.event === "mark"
                    ? `${h.student_name}: ${word(h.from_status, h.from_marks)} → ${word(h.to_status, h.to_marks)}`
                    : `Register ${(h.to_status ?? "").replace("_", " ")}`}
                  <span className="text-muted-foreground">
                    {" "}
                    · {h.actor_name ?? "Someone"} · {formatDateTime(h.created_at)}
                    {h.reason ? ` · ${h.reason}` : ""}
                  </span>
                </li>
              ))}
            </ol>
          </details>
        ) : null}
      </div>
    </>
  );
}
