"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { HomeworkOut, ReleaseMode } from "@schoolos/types";
import { Button, Callout, Card, CardContent, Field, Input, Textarea } from "@schoolos/ui";
import { useState } from "react";
import { Select, useSchoolContext } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { toInstant, toLocalInput } from "./common";

/**
 * Create or edit an assignment. After publication the server only accepts changes that can't
 * disadvantage a student who has already started, so those are the only fields shown.
 */
export function HomeworkForm({
  homework,
  onSaved,
  onCancel,
}: {
  homework?: HomeworkOut;
  onSaved: (h: HomeworkOut) => void;
  onCancel: () => void;
}) {
  const options = useAsync(() => (homework ? Promise.resolve([]) : api.homework.options()), [homework?.id]);
  const ctx = useSchoolContext();
  const published = !!homework && homework.status !== "draft";
  const [target, setTarget] = useState("");
  const [title, setTitle] = useState(homework?.title ?? "");
  const [instructions, setInstructions] = useState(homework?.instructions ?? "");
  const [issued, setIssued] = useState(homework?.issued_on ?? "");
  const [due, setDue] = useState(toLocalInput(homework?.due_at));
  const [max, setMax] = useState(homework?.max_marks?.toString() ?? "");
  const [late, setLate] = useState(homework?.allow_late ?? false);
  const [lateUntil, setLateUntil] = useState(toLocalInput(homework?.late_until));
  const [resubmit, setResubmit] = useState(homework?.allow_resubmission ?? true);
  const [text, setText] = useState(homework?.accepts_text ?? true);
  const [files, setFiles] = useState(homework?.accepts_files ?? true);
  const [maxFiles, setMaxFiles] = useState(String(homework?.max_files ?? 3));
  const [release, setRelease] = useState<ReleaseMode>(homework?.release_mode ?? "on_review");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (options.error) return <LoadError error={options.error} onRetry={options.reload} />;
  if (!options.data) return <LoadingRows />;
  if (!homework && options.data.length === 0) {
    return (
      <Callout tone="info" title="No classes to set work for yet">
        Your administrator assigns you to subjects and sections. You can set work for those.
      </Callout>
    );
  }
  const key = (o: { section_id: string; subject_id: string }) => `${o.section_id}:${o.subject_id}`;
  const selected = options.data.find((o) => key(o) === target) ?? options.data[0];

  const submit = () => {
    setBusy(true);
    setErrors({});
    setError(null);
    const always = {
      title: title.trim(),
      instructions: instructions.trim(),
      // An untouched deadline is sent back exactly as it was, seconds included.
      due_at: homework && due === toLocalInput(homework.due_at) ? homework.due_at : toInstant(due),
      allow_late: late,
      late_until: late && lateUntil ? toInstant(lateUntil) : null,
      allow_resubmission: resubmit,
    };
    const draftOnly = {
      max_marks: max ? Number(max) : null,
      accepts_text: text,
      accepts_files: files,
      max_files: Number(maxFiles) || 1,
      release_mode: release,
    };
    const saved = homework
      ? api.homework.update(homework.id, published ? always : { ...always, ...draftOnly, issued_on: issued || homework.issued_on })
      : api.homework.create({
          ...always,
          ...draftOnly,
          issued_on: issued || null,
          section_id: selected!.section_id,
          subject_id: selected!.subject_id,
        });
    saved
      .then(onSaved)
      .catch((e: unknown) => {
        setErrors(fieldErrors(e));
        setError(errorMessage(e));
      })
      .finally(() => setBusy(false));
  };

  const check = (label: string, value: boolean, set: (v: boolean) => void, disabled = false) => (
    <label className="flex min-h-11 items-center gap-2 text-sm">
      <input type="checkbox" className="size-4" checked={value} disabled={disabled} onChange={(e) => set(e.target.checked)} /> {label}
    </label>
  );

  return (
    <Card>
      <CardContent className="pt-6">
        <form
          noValidate
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          {homework ? (
            <p className="text-sm text-muted-foreground">
              {homework.section_label} · {homework.subject_name}
            </p>
          ) : (
            <Field label="Class and subject" required>
              <Select value={selected ? key(selected) : ""} onChange={setTarget}>
                {options.data.map((o) => (
                  <option key={key(o)} value={key(o)}>
                    {o.section_label} · {o.subject_name}
                  </option>
                ))}
              </Select>
            </Field>
          )}
          {published ? (
            <Callout tone="info">
              Students can already see this. You can change the instructions and the deadlines; the title, marks and how work is handed in
              stay as they were announced.
            </Callout>
          ) : null}
          <Field label="Title" required error={errors.title}>
            <Input value={title} maxLength={160} disabled={published} onChange={(e) => setTitle(e.target.value)} />
          </Field>
          <Field label="Instructions" error={errors.instructions}>
            <Textarea rows={6} maxLength={8000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </Field>
          <div className="grid gap-4 sm:grid-cols-3">
            {!published ? (
              <Field label="Show to students from" hint="Leave blank for straight away." error={errors.issued_on}>
                <Input type="date" min={ctx.data?.today} value={issued} onChange={(e) => setIssued(e.target.value)} />
              </Field>
            ) : null}
            <Field label="Due" required error={errors.due_at}>
              <Input type="datetime-local" value={due} onChange={(e) => setDue(e.target.value)} />
            </Field>
            {!published ? (
              <Field label="Maximum marks" hint="Leave blank if it isn't marked." error={errors.max_marks}>
                <Input type="number" inputMode="decimal" min={0.5} step={0.5} value={max} onChange={(e) => setMax(e.target.value)} />
              </Field>
            ) : null}
          </div>
          <fieldset className="grid gap-1">
            <legend className="mb-1 text-sm font-semibold">Handing in</legend>
            {check("Accept a written answer", text, setText, published)}
            {check("Accept files", files, setFiles, published)}
            {files && !published ? (
              <Field label="Files per student" className="max-w-40" error={errors.max_files}>
                <Input type="number" min={1} max={5} value={maxFiles} onChange={(e) => setMaxFiles(e.target.value)} />
              </Field>
            ) : null}
            {check("Students can take work back and hand it in again before the due date", resubmit, setResubmit)}
            {check("Accept late work (it's marked as late)", late, setLate)}
            {late ? (
              <Field
                label="Accept late work until"
                hint="Leave blank to accept it until you close the assignment."
                className="max-w-xs"
                error={errors.late_until}
              >
                <Input type="datetime-local" value={lateUntil} min={due} onChange={(e) => setLateUntil(e.target.value)} />
              </Field>
            ) : null}
          </fieldset>
          {!published ? (
            <Field label="Marks and feedback reach students" className="max-w-md">
              <Select value={release} onChange={(v) => setRelease(v as ReleaseMode)}>
                <option value="on_review">As soon as I review each one</option>
                <option value="together">All together, when I release them</option>
              </Select>
            </Field>
          ) : null}
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <div className="flex flex-wrap gap-2">
            <Button type="submit" loading={busy} disabled={!title.trim() || !due}>
              {homework ? "Save changes" : "Save as draft"}
            </Button>
            <Button type="button" variant="ghost" onClick={onCancel}>
              Cancel
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
