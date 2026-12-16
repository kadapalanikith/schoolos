"use client";

import { errorMessage } from "@schoolos/api-client";
import type { ExamDetail, PaperOut, SittingChange, SittingOut } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Textarea } from "@schoolos/ui";
import { CalendarRange } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";
import {
  ActionError,
  Cell,
  ExamBadge,
  MarksBadge,
  Row,
  Table,
  num,
  useAction,
  useUnsaved,
  marksStatusLabel,
} from "@/components/academics/common";
import { ConfirmAction, Select, formatRange, hhmm } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function ExamPage() {
  const { id } = useParams<{ id: string }>();
  const loaded = useAsync(() => api.exams.get(id), [id]);
  const [changed, setChanged] = useState<ExamDetail | null>(null);
  const d = changed ?? loaded.data;
  return (
    <RequirePermission permission="exams.manage">
      {loaded.error ? (
        <LoadError error={loaded.error} onRetry={loaded.reload} />
      ) : !d ? (
        <LoadingRows />
      ) : (
        <Exam d={d} onChange={setChanged} />
      )}
    </RequirePermission>
  );
}

function Exam({ d, onChange }: { d: ExamDetail; onChange: (d: ExamDetail) => void }) {
  const e = d.exam;
  const { busy, error, run } = useAction();
  const [editing, setEditing] = useState(false);
  const open = e.status !== "cancelled";
  return (
    <>
      <PageHeader
        title={e.name}
        description={`${e.exam_type_name}${e.term_name ? ` · ${e.term_name}` : ""} · ${formatRange(e.starts_on, e.ends_on)}`}
        actions={
          <>
            <ExamBadge status={e.status} />
            {open ? (
              <Button variant="secondary" onClick={() => setEditing(!editing)}>
                Edit details
              </Button>
            ) : null}
            {open ? (
              <ConfirmAction
                label="Cancel exam"
                size="md"
                danger
                reason="required"
                title="Cancel this exam?"
                description="Its timetable disappears for students, parents and teachers. Cancelling can't be undone."
                confirmLabel="Cancel exam"
                onConfirm={(reason) => api.exams.cancel(e.id, reason).then(onChange)}
              />
            ) : null}
            {e.status === "draft" ? (
              <Button loading={busy === "publish"} onClick={() => void run("publish", () => api.exams.publish(e.id).then(onChange))}>
                Publish timetable
              </Button>
            ) : null}
          </>
        }
      />
      <div className="grid gap-6">
        <ActionError error={error} />
        {e.status === "cancelled" ? (
          <Callout tone="warning" title="This exam was cancelled">
            {e.cancelled_reason}
          </Callout>
        ) : null}
        {e.status === "draft" ? (
          <Callout tone="info">
            Only administrators can see a draft. Students, parents and teachers see the timetable once you publish it.
          </Callout>
        ) : null}
        {editing ? (
          <Details
            d={d}
            onSaved={(x) => {
              onChange(x);
              setEditing(false);
            }}
          />
        ) : null}
        <Papers d={d} onChange={onChange} />
        {d.papers.length ? <Timetable key={`${e.schedule_version}:${d.papers.length}`} d={d} onChange={onChange} /> : null}
        {e.status === "published" ? <Results d={d} onChange={onChange} /> : null}
        {d.changes.length ? (
          <Card>
            <CardHeader>
              <CardTitle>Changes since publication</CardTitle>
            </CardHeader>
            <CardContent>
              <ol className="grid gap-3 text-sm">
                {d.changes.map((c) => (
                  <li key={c.id} className="border-l-2 border-border pl-3">
                    <p className="whitespace-pre-wrap">{c.summary}</p>
                    <p className="text-muted-foreground">
                      {c.reason} · {c.actor_name ?? "Someone"} · {formatDateTime(c.created_at)}
                    </p>
                  </li>
                ))}
              </ol>
            </CardContent>
          </Card>
        ) : null}
      </div>
    </>
  );
}

function Details({ d, onSaved }: { d: ExamDetail; onSaved: (d: ExamDetail) => void }) {
  const e = d.exam;
  const [form, setForm] = useState({ name: e.name, starts_on: e.starts_on, ends_on: e.ends_on, instructions: e.instructions ?? "" });
  const { busy, error, run } = useAction();
  return (
    <Card>
      <CardContent className="grid gap-3 pt-6">
        <Field label="Name" required>
          <Input value={form.name} maxLength={120} onChange={(x) => setForm({ ...form, name: x.target.value })} />
        </Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="First day" required>
            <Input type="date" value={form.starts_on} onChange={(x) => setForm({ ...form, starts_on: x.target.value })} />
          </Field>
          <Field label="Last day" required>
            <Input type="date" min={form.starts_on} value={form.ends_on} onChange={(x) => setForm({ ...form, ends_on: x.target.value })} />
          </Field>
        </div>
        <Field label="Instructions for students">
          <Textarea
            rows={3}
            maxLength={2000}
            value={form.instructions}
            onChange={(x) => setForm({ ...form, instructions: x.target.value })}
          />
        </Field>
        <ActionError error={error} />
        <Button
          className="justify-self-start"
          loading={!!busy}
          disabled={!form.name.trim()}
          onClick={() =>
            void run("save", () => api.exams.update(e.id, { ...form, instructions: form.instructions.trim() || null }).then(onSaved))
          }
        >
          Save details
        </Button>
      </CardContent>
    </Card>
  );
}

// ---- papers ------------------------------------------------------------------------------------------

function Papers({ d, onChange }: { d: ExamDetail; onChange: (d: ExamDetail) => void }) {
  const [adding, setAdding] = useState(d.papers.length === 0);
  const [editing, setEditing] = useState<string | null>(null);
  const open = d.exam.status !== "cancelled";
  return (
    <Card>
      <CardHeader className="flex-row items-center justify-between">
        <CardTitle>Papers</CardTitle>
        {open && !adding ? (
          <Button size="sm" variant="secondary" onClick={() => setAdding(true)}>
            Add papers
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-4">
        {adding && open ? (
          <AddPapers
            examId={d.exam.id}
            onAdded={(x) => {
              onChange(x);
              setAdding(false);
            }}
          />
        ) : null}
        {d.papers.length ? (
          <Table caption="Papers" head={["Class", "Subject", "Maximum", "Pass mark", "Sections", ""]}>
            {d.papers.map((p) =>
              editing === p.id ? (
                <EditPaper
                  key={p.id}
                  examId={d.exam.id}
                  p={p}
                  onDone={(x) => {
                    if (x) onChange(x);
                    setEditing(null);
                  }}
                />
              ) : (
                <Row key={p.id}>
                  <Cell>{p.class_name}</Cell>
                  <Cell className="font-medium">
                    {p.subject_name}
                    {p.syllabus ? (
                      <span className="block max-w-xs truncate text-xs font-normal text-muted-foreground">{p.syllabus}</span>
                    ) : null}
                  </Cell>
                  <Cell className="tabular-nums">{num(p.max_marks)}</Cell>
                  <Cell className="tabular-nums">{num(p.pass_marks)}</Cell>
                  <Cell>{p.sittings.map((s) => s.section_label.split(" · ").pop()).join(", ")}</Cell>
                  <Cell className="text-right">
                    {open ? (
                      <span className="inline-flex gap-1">
                        <Button
                          size="sm"
                          variant="ghost"
                          aria-label={`Edit ${p.class_name} ${p.subject_name}`}
                          onClick={() => setEditing(p.id)}
                        >
                          Edit
                        </Button>
                        {d.exam.status === "draft" ? (
                          <ConfirmAction
                            label="Remove"
                            variant="ghost"
                            danger
                            title={`Remove ${p.class_name} ${p.subject_name}?`}
                            confirmLabel="Remove paper"
                            onConfirm={() => api.exams.removePaper(d.exam.id, p.id).then(onChange)}
                          />
                        ) : null}
                      </span>
                    ) : null}
                  </Cell>
                </Row>
              ),
            )}
          </Table>
        ) : null}
      </CardContent>
    </Card>
  );
}

function EditPaper({ examId, p, onDone }: { examId: string; p: PaperOut; onDone: (d?: ExamDetail) => void }) {
  const [max, setMax] = useState(String(p.max_marks));
  const [pass, setPass] = useState(p.pass_marks?.toString() ?? "");
  const [syllabus, setSyllabus] = useState(p.syllabus ?? "");
  const { busy, error, run } = useAction();
  return (
    <tr className="border-t border-border bg-surface-sunken">
      <td colSpan={6} className="p-3">
        <div className="grid gap-3">
          <p className="font-medium">
            {p.class_name} · {p.subject_name}
          </p>
          <div className="grid gap-3 sm:grid-cols-[8rem_8rem_1fr]">
            <Field label="Maximum">
              <Input type="number" min={1} step="0.5" value={max} onChange={(e) => setMax(e.target.value)} />
            </Field>
            <Field label="Pass mark">
              <Input type="number" min={0} step="0.5" value={pass} onChange={(e) => setPass(e.target.value)} />
            </Field>
            <Field label="Syllabus">
              <Textarea rows={2} maxLength={2000} value={syllabus} onChange={(e) => setSyllabus(e.target.value)} />
            </Field>
          </div>
          <ActionError error={error} />
          <div className="flex gap-2">
            <Button
              size="sm"
              loading={!!busy}
              onClick={() =>
                void run("save", () =>
                  api.exams
                    .updatePaper(examId, p.id, {
                      max_marks: Number(max),
                      pass_marks: pass === "" ? null : Number(pass),
                      syllabus: syllabus.trim() || null,
                    })
                    .then(onDone),
                )
              }
            >
              Save paper
            </Button>
            <Button size="sm" variant="ghost" onClick={() => onDone()}>
              Cancel
            </Button>
          </div>
        </div>
      </td>
    </tr>
  );
}

function AddPapers({ examId, onAdded }: { examId: string; onAdded: (d: ExamDetail) => void }) {
  const subjects = useAsync(() => api.academics.classSubjects(), []);
  const sections = useAsync(() => api.academics.sections(), []);
  const [classId, setClassId] = useState("");
  const [chosen, setChosen] = useState<string[] | null>(null);
  const [chosenSections, setChosenSections] = useState<string[] | null>(null);
  const [max, setMax] = useState("100");
  const [pass, setPass] = useState("");
  const { busy, error, run } = useAction();
  if (subjects.error) return <LoadError error={subjects.error} onRetry={subjects.reload} />;
  if (!subjects.data || !sections.data) return <LoadingRows rows={2} />;
  const active = subjects.data.filter((s) => s.status === "active");
  const classes = [...new Map(sections.data.filter((s) => s.status === "active").map((s) => [s.class_id, s.class_name])).entries()];
  if (classes.length === 0 || active.length === 0) {
    return (
      <Callout tone="info" title="Set up classes and subjects first">
        Exams use the sections and subjects of this year.{" "}
        <Link className="font-semibold text-primary underline" href="/app/school/classes">
          Classes &amp; subjects
        </Link>
      </Callout>
    );
  }
  const cls = classId || classes[0]![0];
  const studied = active.filter((s) => s.class_id === cls);
  const own = sections.data.filter((s) => s.class_id === cls && s.status === "active");
  const subjectIds = chosen ?? studied.map((s) => s.subject_id);
  const sectionIds = chosenSections ?? own.map((s) => s.id);
  const toggle = (list: string[], id: string) => (list.includes(id) ? list.filter((x) => x !== id) : [...list, id]);
  return (
    <form
      className="grid gap-4 rounded-lg border border-border p-4"
      onSubmit={(e) => {
        e.preventDefault();
        void run("add", () =>
          api.exams
            .addPapers(examId, {
              class_id: cls,
              subject_ids: subjectIds,
              section_ids: sectionIds,
              max_marks: Number(max),
              pass_marks: pass === "" ? null : Number(pass),
            })
            .then(onAdded),
        );
      }}
    >
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Class">
          <Select
            value={cls}
            onChange={(v) => {
              setClassId(v);
              setChosen(null);
              setChosenSections(null);
            }}
          >
            {classes.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Maximum marks" required>
          <Input type="number" min={1} step="0.5" value={max} onChange={(e) => setMax(e.target.value)} />
        </Field>
        <Field label="Pass mark" hint="Leave blank to use the grading scheme.">
          <Input type="number" min={0} step="0.5" value={pass} onChange={(e) => setPass(e.target.value)} />
        </Field>
      </div>
      <fieldset>
        <legend className="mb-1 text-sm font-semibold">Subjects</legend>
        <div className="flex flex-wrap gap-x-5">
          {studied.length === 0 ? <p className="text-sm text-muted-foreground">This class has no subjects yet.</p> : null}
          {studied.map((s) => (
            <label key={s.subject_id} className="flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4"
                checked={subjectIds.includes(s.subject_id)}
                onChange={() => setChosen(toggle(subjectIds, s.subject_id))}
              />
              {s.subject_name}
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="mb-1 text-sm font-semibold">Sections</legend>
        <div className="flex flex-wrap gap-x-5">
          {own.map((s) => (
            <label key={s.id} className="flex min-h-11 items-center gap-2 text-sm">
              <input
                type="checkbox"
                className="size-4"
                checked={sectionIds.includes(s.id)}
                onChange={() => setChosenSections(toggle(sectionIds, s.id))}
              />
              {s.label}
            </label>
          ))}
        </div>
      </fieldset>
      <ActionError error={error} />
      <Button
        type="submit"
        className="justify-self-start"
        loading={!!busy}
        disabled={!subjectIds.length || !sectionIds.length || !Number(max)}
      >
        Add {subjectIds.length} {subjectIds.length === 1 ? "paper" : "papers"}
      </Button>
    </form>
  );
}

// ---- timetable ----------------------------------------------------------------------------------------

type Slot = Required<Omit<SittingChange, "sitting_id">>;
const slotOf = (s: SittingOut): Slot => ({
  held_on: s.held_on,
  starts_at: s.starts_at ? hhmm(s.starts_at) : null,
  ends_at: s.ends_at ? hhmm(s.ends_at) : null,
  room_id: s.room_id,
  invigilator_membership_id: s.invigilator_membership_id,
  status: s.status,
});

/** Edits are collected and saved together, so two papers can swap places in one step. */
function Timetable({ d, onChange }: { d: ExamDetail; onChange: (d: ExamDetail) => void }) {
  const rooms = useAsync(() => api.academics.rooms(), []);
  const staff = useAsync(() => api.people.staff({ role: "teacher", access_status: "active", page_size: 200 }), []);
  const [draft, setDraft] = useState<Record<string, Slot>>({});
  const [reason, setReason] = useState("");
  const [generating, setGenerating] = useState(false);
  const { busy, error, run } = useAction();
  const published = d.exam.status === "published";
  const open = d.exam.status !== "cancelled";
  const lines = useMemo(
    () =>
      d.papers
        .flatMap((p) => p.sittings.map((s) => ({ p, s })))
        .sort((a, b) =>
          `${a.s.held_on ?? "~"}${a.s.starts_at ?? ""}${a.s.section_label}`.localeCompare(
            `${b.s.held_on ?? "~"}${b.s.starts_at ?? ""}${b.s.section_label}`,
          ),
        ),
    [d.papers],
  );
  const changes: SittingChange[] = lines
    .filter(({ s }) => draft[s.id] && JSON.stringify(draft[s.id]) !== JSON.stringify(slotOf(s)))
    .map(({ s }) => ({ sitting_id: s.id, ...draft[s.id]! }));
  useUnsaved(changes.length > 0);
  const undated = lines.filter(({ s }) => s.status === "active" && !s.held_on).length;
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Timetable</CardTitle>
          <p className="text-sm text-muted-foreground">
            {undated ? `${undated} without a date. ` : ""}A class, room or supervising teacher can&apos;t be in two papers at once.
          </p>
        </div>
        {d.exam.status === "draft" && undated ? (
          <Button size="sm" variant="secondary" onClick={() => setGenerating(!generating)}>
            <CalendarRange aria-hidden /> Fill in dates for me
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-4">
        {generating && d.exam.status === "draft" ? (
          <Generate
            examId={d.exam.id}
            onDone={(x) => {
              onChange(x);
              setGenerating(false);
            }}
          />
        ) : null}
        <Table caption="Exam timetable" head={["Paper", "Date", "From", "To", "Room", "Supervised by", "Marks", ""]}>
          {lines.map(({ p, s }) => {
            const v = draft[s.id] ?? slotOf(s);
            const locked = !open || !["draft", "reopened"].includes(s.marks_status);
            const set = (patch: Partial<Slot>) => setDraft({ ...draft, [s.id]: { ...v, ...patch } });
            const name = `${s.section_label} ${p.subject_name}`;
            return (
              <Row key={s.id}>
                <Cell className={`min-w-44 ${v.status === "cancelled" ? "line-through" : ""}`}>
                  <span className="font-medium">{p.subject_name}</span>
                  <span className="block text-xs text-muted-foreground">
                    {s.section_label}
                    {s.teacher_name ? ` · ${s.teacher_name}` : " · no teacher assigned"}
                  </span>
                </Cell>
                <Cell>
                  <Input
                    type="date"
                    aria-label={`Date, ${name}`}
                    className="min-w-36"
                    disabled={locked}
                    min={d.exam.starts_on}
                    max={d.exam.ends_on}
                    value={v.held_on ?? ""}
                    onChange={(e) => set({ held_on: e.target.value || null })}
                  />
                </Cell>
                <Cell>
                  <Input
                    type="time"
                    aria-label={`Starts, ${name}`}
                    className="min-w-28"
                    disabled={locked}
                    value={v.starts_at ?? ""}
                    onChange={(e) => set({ starts_at: e.target.value || null })}
                  />
                </Cell>
                <Cell>
                  <Input
                    type="time"
                    aria-label={`Ends, ${name}`}
                    className="min-w-28"
                    disabled={locked}
                    value={v.ends_at ?? ""}
                    onChange={(e) => set({ ends_at: e.target.value || null })}
                  />
                </Cell>
                <Cell>
                  <Select
                    aria-label={`Room, ${name}`}
                    className="min-w-32"
                    disabled={locked}
                    value={v.room_id ?? ""}
                    onChange={(x) => set({ room_id: x || null })}
                  >
                    <option value="">None</option>
                    {(rooms.data ?? [])
                      .filter((r) => r.status === "active" || r.id === v.room_id)
                      .map((r) => (
                        <option key={r.id} value={r.id}>
                          {r.name}
                        </option>
                      ))}
                  </Select>
                </Cell>
                <Cell>
                  <Select
                    aria-label={`Supervised by, ${name}`}
                    className="min-w-40"
                    disabled={locked}
                    value={v.invigilator_membership_id ?? ""}
                    onChange={(x) => set({ invigilator_membership_id: x || null })}
                  >
                    <option value="">Not assigned</option>
                    {s.invigilator_membership_id && !staff.data?.items.some((m) => m.membership_id === s.invigilator_membership_id) ? (
                      <option value={s.invigilator_membership_id}>{s.invigilator_name}</option>
                    ) : null}
                    {staff.data?.items.map((m) => (
                      <option key={m.membership_id} value={m.membership_id}>
                        {m.full_name}
                      </option>
                    ))}
                  </Select>
                </Cell>
                <Cell>
                  <Link href={`/app/marks/${s.id}`} aria-label={`${marksStatusLabel(s.marks_status)}: marks register, ${name}`}>
                    <MarksBadge status={s.marks_status} />
                  </Link>
                </Cell>
                <Cell className="text-right">
                  {!locked ? (
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-label={`${v.status === "cancelled" ? "Restore" : "Drop"} ${name}`}
                      onClick={() => set({ status: v.status === "cancelled" ? "active" : "cancelled" })}
                    >
                      {v.status === "cancelled" ? "Restore" : "Drop"}
                    </Button>
                  ) : null}
                </Cell>
              </Row>
            );
          })}
        </Table>
        <ActionError error={error} />
        {changes.length ? (
          <div className="grid gap-3 rounded-lg border border-border bg-surface-sunken p-4">
            <p className="text-sm font-medium">
              {changes.length} {changes.length === 1 ? "change" : "changes"} not saved yet
            </p>
            {published ? (
              <Field
                label="Why is the published timetable changing?"
                required
                hint="Kept in the history. Students and parents are told it changed."
              >
                <Input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} />
              </Field>
            ) : null}
            <div className="flex gap-2">
              <Button
                loading={busy === "save"}
                disabled={published && reason.trim().length < 3}
                onClick={() =>
                  void run("save", () =>
                    api.exams.schedule(d.exam.id, { changes, reason: published ? reason.trim() : null }).then((x) => {
                      setDraft({});
                      setReason("");
                      onChange(x);
                    }),
                  )
                }
              >
                Save timetable
              </Button>
              <Button variant="ghost" onClick={() => setDraft({})}>
                Undo changes
              </Button>
            </div>
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}

function Generate({ examId, onDone }: { examId: string; onDone: (d: ExamDetail) => void }) {
  const [sessions, setSessions] = useState([{ starts_at: "10:00", ends_at: "12:00" }]);
  const [perDay, setPerDay] = useState("1");
  const [rooms, setRooms] = useState(true);
  const [people, setPeople] = useState(true);
  const { busy, error, run } = useAction();
  return (
    <div className="grid gap-3 rounded-lg border border-border p-4">
      <p className="text-sm text-muted-foreground">
        Places every undated paper on a working day of the exam, skipping holidays. Papers you have already dated stay where they are. You
        can change anything afterwards.
      </p>
      {sessions.map((s, i) => (
        <div key={i} className="flex flex-wrap items-end gap-3">
          <Field label={`Session ${i + 1} from`}>
            <Input
              type="time"
              value={s.starts_at}
              onChange={(e) => setSessions(sessions.map((x, j) => (j === i ? { ...x, starts_at: e.target.value } : x)))}
            />
          </Field>
          <Field label="to">
            <Input
              type="time"
              value={s.ends_at}
              onChange={(e) => setSessions(sessions.map((x, j) => (j === i ? { ...x, ends_at: e.target.value } : x)))}
            />
          </Field>
          {sessions.length > 1 ? (
            <Button variant="ghost" size="sm" onClick={() => setSessions(sessions.filter((_, j) => j !== i))}>
              Remove
            </Button>
          ) : null}
        </div>
      ))}
      <div className="flex flex-wrap items-end gap-4">
        {sessions.length < 4 ? (
          <Button size="sm" variant="secondary" onClick={() => setSessions([...sessions, { starts_at: "13:00", ends_at: "15:00" }])}>
            Add a session
          </Button>
        ) : null}
        <Field label="Papers per class per day" className="w-44">
          <Select value={perDay} onChange={setPerDay}>
            {sessions.map((_, i) => (
              <option key={i} value={i + 1}>
                {i + 1}
              </option>
            ))}
          </Select>
        </Field>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="size-4" checked={rooms} onChange={(e) => setRooms(e.target.checked)} /> Choose rooms
        </label>
        <label className="flex min-h-11 items-center gap-2 text-sm">
          <input type="checkbox" className="size-4" checked={people} onChange={(e) => setPeople(e.target.checked)} /> Choose supervising
          teachers
        </label>
      </div>
      <ActionError error={error} />
      <Button
        className="justify-self-start"
        loading={!!busy}
        onClick={() =>
          void run("go", () =>
            api.exams
              .generate(examId, { sessions, papers_per_day: Number(perDay), assign_rooms: rooms, assign_invigilators: people })
              .then(onDone),
          )
        }
      >
        Create timetable
      </Button>
    </div>
  );
}

// ---- results -------------------------------------------------------------------------------------------

function Results({ d, onChange }: { d: ExamDetail; onChange: (d: ExamDetail) => void }) {
  const [reasonFor, setReasonFor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const firstReady = d.results.filter((r) => r.ready && !r.published_version);
  const publish = (ids: string[], reason?: string) =>
    api.marks.publishResults(d.exam.id, { section_ids: ids, reason: reason || null }).then(onChange);
  if (!d.results.length) {
    return <EmptyState title="No results yet" description="Results appear here once papers have been sat." />;
  }
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <div>
          <CardTitle>Results</CardTitle>
          <p className="text-sm text-muted-foreground">
            A class is ready when every register is approved. Students and parents see results only after you publish them.
          </p>
        </div>
        {firstReady.length > 1 ? (
          <Button
            size="sm"
            loading={busy}
            onClick={() => {
              setBusy(true);
              setError(null);
              publish(firstReady.map((r) => r.section_id))
                .catch((e: unknown) => setError(errorMessage(e)))
                .finally(() => setBusy(false));
            }}
          >
            Publish all {firstReady.length} ready classes
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-3">
        <ActionError error={error} />
        <Table caption="Results by class" head={["Class", "Registers approved", "Results", ""]}>
          {d.results.map((r) => (
            <Row key={r.section_id}>
              <Cell className="font-medium">{r.section_label}</Cell>
              <Cell className="tabular-nums">
                {r.approved}/{r.registers}
              </Cell>
              <Cell>
                {r.published_version ? (
                  <span className="grid">
                    <Badge tone="success" className="justify-self-start">
                      Published{r.published_version > 1 ? `, version ${r.published_version}` : ""}
                    </Badge>
                    <span className="text-xs text-muted-foreground">{formatDateTime(r.published_at)}</span>
                  </span>
                ) : (
                  <Badge tone={r.ready ? "info" : "outline"}>{r.ready ? "Ready to publish" : "Waiting for marks"}</Badge>
                )}
              </Cell>
              <Cell>
                <span className="flex flex-wrap justify-end gap-2">
                  {r.ready ? (
                    <ConfirmAction
                      label={r.published_version ? "Publish correction" : "Publish results"}
                      variant="primary"
                      reason={r.published_version || reasonFor === r.section_id ? "required" : undefined}
                      title={`Publish results for ${r.section_label}?`}
                      description="Students and their parents can see these results straight away. Earlier versions are kept for the school."
                      confirmLabel="Publish"
                      onConfirm={(reason) =>
                        publish([r.section_id], reason).catch((e: unknown) => {
                          // Results withdrawn earlier also need a reason; the server is the one that knows.
                          if (e && typeof e === "object" && "code" in e && e.code === "reason_needed") setReasonFor(r.section_id);
                          throw e;
                        })
                      }
                    />
                  ) : null}
                  {r.published_version ? (
                    <>
                      <Button asChild size="sm" variant="secondary">
                        <Link href={`/app/exams/${d.exam.id}/results/${r.section_id}`} aria-label={`View results, ${r.section_label}`}>
                          View
                        </Link>
                      </Button>
                      <ConfirmAction
                        label="Withdraw"
                        danger
                        reason="required"
                        title={`Withdraw results for ${r.section_label}?`}
                        description="Students and parents stop seeing them immediately. The published version stays in the school's history."
                        confirmLabel="Withdraw results"
                        onConfirm={(reason) => api.marks.withdrawResults(d.exam.id, { section_id: r.section_id, reason }).then(onChange)}
                      />
                    </>
                  ) : null}
                </span>
              </Cell>
            </Row>
          ))}
        </Table>
      </CardContent>
    </Card>
  );
}
