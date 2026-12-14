"use client";

import { ApiError, errorMessage } from "@schoolos/api-client";
import type { ConflictCheck, PeriodKind, PeriodOut, SlotConflict, SlotCreate, SlotOut, StructureOut, VersionOut } from "@schoolos/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Dialog,
  DialogContent,
  EmptyState,
  Field,
  Input,
  Segmented,
} from "@schoolos/ui";
import { Clock } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useMemo, useState } from "react";
import { ConfirmAction, NoActiveYear, Select, WEEKDAYS, hhmm, useSchoolContext } from "@/components/ops/common";
import { TimetableGrid } from "@/components/ops/timetable-grid";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function TimetablePage() {
  const { can } = useSession();
  return (
    <RequirePermission permission={["school.timetable.manage", "timetable.read.own", "timetable.read.linked_children"]}>
      <Suspense fallback={<LoadingRows />}>
        {can("school.timetable.manage") ? <TimetableAdmin /> : can("timetable.read.linked_children") ? <ChildTimetable /> : <MyTimetable />}
      </Suspense>
    </RequirePermission>
  );
}

function MyTimetable() {
  const { session } = useSession();
  const ctx = useSchoolContext();
  const { data, error, loading, reload } = useAsync(() => api.me.timetable(), []);
  const teacher = session.context?.role === "teacher";
  return (
    <>
      <PageHeader
        title="My timetable"
        description={data?.version ? `${data.version.name}, published ${formatDateTime(data.version.published_at)}` : undefined}
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data && !data.version ? (
        <EmptyState
          icon={<Clock />}
          title="No timetable published yet"
          description="Your school hasn't published a timetable for this year."
        />
      ) : null}
      {data?.version ? <TimetableGrid view={data} show={teacher ? "section" : "teacher"} today={ctx.data?.weekday} /> : null}
    </>
  );
}

function ChildTimetable() {
  const params = useSearchParams();
  const ctx = useSchoolContext();
  const children = useAsync(() => api.me.children(), []);
  const [studentId, setStudentId] = useState(params.get("student") ?? "");
  useEffect(() => {
    const first = children.data?.[0];
    if (!studentId && first) setStudentId(first.student_id);
  }, [children.data, studentId]);
  const view = useAsync(() => (studentId ? api.me.timetable(studentId) : Promise.resolve(null)), [studentId]);
  return (
    <>
      <PageHeader title="Timetable" description="Your child's weekly timetable." />
      {children.error ? <LoadError error={children.error} onRetry={children.reload} /> : null}
      {children.data && children.data.length === 0 ? (
        <EmptyState
          title="No verified children yet"
          description="Once the school verifies you as a guardian, the timetable appears here."
        />
      ) : null}
      {children.data && children.data.length > 1 ? (
        <Field label="Child" className="mb-4 max-w-xs">
          <Select value={studentId} onChange={setStudentId}>
            {children.data.map((c) => (
              <option key={c.student_id} value={c.student_id}>
                {c.full_name}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
      {view.error ? <LoadError error={view.error} onRetry={view.reload} /> : null}
      {view.data && !view.data.version ? <EmptyState icon={<Clock />} title="No timetable published yet" /> : null}
      {view.data?.version ? <TimetableGrid view={view.data} show="teacher" today={ctx.data?.weekday} /> : null}
    </>
  );
}

type Lens = { kind: "section" | "teacher" | "room"; id: string };

function TimetableAdmin() {
  const ctx = useSchoolContext();
  const structure = useAsync(() => api.academics.structure(), []);
  const periods = useAsync(() => (ctx.data?.active_year ? api.timetable.periods() : Promise.resolve([])), [ctx.data?.active_year?.id]);
  const versions = useAsync(() => (ctx.data?.active_year ? api.timetable.versions() : Promise.resolve([])), [ctx.data?.active_year?.id]);
  const [versionId, setVersionId] = useState("");
  const [lens, setLens] = useState<Lens | null>(null);
  const [tab, setTab] = useState<"grid" | "bells">("grid");
  useEffect(() => {
    if (!versions.data?.length || versions.data.some((v) => v.id === versionId)) return;
    const pick = versions.data.find((v) => v.status === "draft") ?? versions.data.find((v) => v.status === "published") ?? versions.data[0];
    if (pick) setVersionId(pick.id);
  }, [versions.data, versionId]);
  useEffect(() => {
    const first = structure.data?.sections.find((s) => s.status === "active");
    if (!lens && first) setLens({ kind: "section", id: first.id });
  }, [structure.data, lens]);

  if (ctx.error) return <LoadError error={ctx.error} onRetry={ctx.reload} />;
  if (!ctx.data) return <LoadingRows />;
  if (!ctx.data.active_year) return <NoActiveYear canManage />;
  const version = versions.data?.find((v) => v.id === versionId) ?? null;

  return (
    <>
      <PageHeader
        title="Timetable"
        description="Build a draft, check it for clashes, then publish. Published timetables can't be edited; copy one into a new draft to make changes, and the old one is kept as history."
      />
      <Segmented
        aria-label="View"
        value={tab}
        onValueChange={setTab}
        className="mb-6"
        options={[
          { value: "grid", label: "Weekly timetable" },
          { value: "bells", label: "Bell schedule" },
        ]}
      />
      {tab === "bells" ? (
        <BellSchedule periods={periods.data ?? []} reload={periods.reload} />
      ) : (
        <div className="grid gap-6 lg:grid-cols-[280px_1fr]">
          <Versions versions={versions.data ?? []} selected={versionId} onSelect={setVersionId} reload={versions.reload} />
          <div className="grid content-start gap-4">
            {versions.error ? <LoadError error={versions.error} onRetry={versions.reload} /> : null}
            {structure.data && lens ? <LensPicker s={structure.data} lens={lens} onChange={setLens} /> : null}
            {structure.data && structure.data.sections.length === 0 ? (
              <Callout tone="warning">Add classes and sections before building a timetable.</Callout>
            ) : null}
            {version && lens && periods.data && structure.data ? (
              <Editor
                key={`${version.id}:${lens.kind}:${lens.id}`}
                version={version}
                lens={lens}
                periods={periods.data}
                workingDays={ctx.data.working_days}
                s={structure.data}
                onChanged={versions.reload}
              />
            ) : versions.data && versions.data.length === 0 ? (
              <EmptyState icon={<Clock />} title="No timetable yet" description="Set the bell schedule, then create a draft timetable." />
            ) : null}
          </div>
        </div>
      )}
    </>
  );
}

function Versions({
  versions,
  selected,
  onSelect,
  reload,
}: {
  versions: VersionOut[];
  selected: string;
  onSelect: (id: string) => void;
  reload: () => void;
}) {
  const [name, setName] = useState("");
  const [copyFrom, setCopyFrom] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card className="content-start">
      <CardHeader>
        <CardTitle>Versions</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        <ul className="grid gap-2">
          {versions.map((v) => (
            <li key={v.id}>
              <button
                type="button"
                onClick={() => onSelect(v.id)}
                aria-current={selected === v.id ? "true" : undefined}
                className="grid w-full gap-0.5 rounded-lg border border-border p-2.5 text-left text-sm hover:border-border-strong aria-[current=true]:border-primary aria-[current=true]:bg-primary-soft"
              >
                <span className="flex items-center justify-between gap-2 font-medium">
                  {v.name}
                  <Badge tone={v.status === "published" ? "success" : v.status === "draft" ? "info" : "neutral"}>{v.status}</Badge>
                </span>
                <span className="text-xs text-muted-foreground">
                  {v.slot_count} lessons{v.published_at ? ` · published ${formatDateTime(v.published_at)}` : ""}
                </span>
              </button>
            </li>
          ))}
        </ul>
        <form
          className="grid gap-2 border-t border-border pt-3"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            api.timetable
              .createVersion({ name, copy_from_version_id: copyFrom || null })
              .then((v) => {
                setName("");
                setCopyFrom("");
                reload();
                onSelect(v.id);
              })
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label="New draft">
            <Input value={name} maxLength={80} placeholder="Term 2 timetable" onChange={(e) => setName(e.target.value)} />
          </Field>
          {versions.length ? (
            <Field label="Start from">
              <Select value={copyFrom} onChange={setCopyFrom}>
                <option value="">Empty</option>
                {versions.map((v) => (
                  <option key={v.id} value={v.id}>
                    Copy of {v.name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" variant="secondary" loading={busy} disabled={!name.trim()}>
            Create draft
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function LensPicker({ s, lens, onChange }: { s: StructureOut; lens: Lens; onChange: (l: Lens) => void }) {
  const options =
    lens.kind === "section"
      ? s.sections.filter((x) => x.status === "active").map((x) => ({ id: x.id, label: x.label }))
      : lens.kind === "teacher"
        ? s.teachers.map((t) => ({ id: t.membership_id, label: t.full_name }))
        : s.rooms.map((r) => ({ id: r.id, label: r.name }));
  return (
    <div className="flex flex-wrap items-end gap-3">
      <Segmented
        aria-label="Show timetable for"
        value={lens.kind}
        onValueChange={(k) => {
          const first = k === "section" ? s.sections[0]?.id : k === "teacher" ? s.teachers[0]?.membership_id : s.rooms[0]?.id;
          onChange({ kind: k, id: first ?? "" });
        }}
        options={[
          { value: "section", label: "Class" },
          { value: "teacher", label: "Teacher" },
          { value: "room", label: "Room" },
        ]}
      />
      <Select aria-label="Choose" value={lens.id} onChange={(id) => onChange({ ...lens, id })} className="max-w-xs">
        {options.length === 0 ? <option value="">None yet</option> : null}
        {options.map((o) => (
          <option key={o.id} value={o.id}>
            {o.label}
          </option>
        ))}
      </Select>
    </div>
  );
}

function Editor({
  version,
  lens,
  periods,
  workingDays,
  s,
  onChanged,
}: {
  version: VersionOut;
  lens: Lens;
  periods: PeriodOut[];
  workingDays: number[];
  s: StructureOut;
  onChanged: () => void;
}) {
  const query =
    lens.kind === "section" ? { section_id: lens.id } : lens.kind === "teacher" ? { teacher_membership_id: lens.id } : { room_id: lens.id };
  const slots = useAsync(() => (lens.id ? api.timetable.slots(version.id, query) : Promise.resolve([])), [version.id, lens.kind, lens.id]);
  const [editing, setEditing] = useState<{ slot?: SlotOut; weekday: number; period: PeriodOut } | null>(null);
  const [publishError, setPublishError] = useState<string | null>(null);
  const draft = version.status === "draft";
  const changed = () => {
    slots.reload();
    onChanged();
  };
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-sm text-muted-foreground">
          {draft
            ? "Click an empty cell to add a lesson, or a lesson to change it."
            : `This version is ${version.status}; it can't be edited. Create a draft copy to make changes.`}
        </p>
        {draft ? (
          <ConfirmAction
            label="Publish"
            variant="primary"
            title={`Publish “${version.name}”?`}
            description="Teachers, students and parents will see it. The currently published timetable (if any) is archived and kept as history."
            confirmLabel="Publish"
            onConfirm={() =>
              api.timetable.publish(version.id).then(onChanged, (err: unknown) => {
                setPublishError(errorMessage(err));
                throw err;
              })
            }
          />
        ) : null}
      </div>
      {publishError ? <Callout tone="danger">{publishError}</Callout> : null}
      {slots.error ? <LoadError error={slots.error} onRetry={slots.reload} /> : null}
      {slots.loading && !slots.data ? <LoadingRows /> : null}
      {slots.data ? (
        <TimetableGrid
          view={{ periods, working_days: workingDays, slots: slots.data }}
          show={lens.kind === "section" ? "teacher" : lens.kind === "teacher" ? "section" : "both"}
          onEmpty={draft ? (weekday, period) => setEditing({ weekday, period }) : undefined}
          onSlot={
            draft ? (slot) => setEditing({ slot, weekday: slot.weekday, period: periods.find((p) => p.id === slot.period_id)! }) : undefined
          }
        />
      ) : null}
      {editing ? (
        <SlotDialog
          version={version}
          s={s}
          lens={lens}
          editing={editing}
          onClose={() => setEditing(null)}
          onSaved={() => {
            setEditing(null);
            changed();
          }}
        />
      ) : null}
    </>
  );
}

function Problems({ items, tone }: { items: SlotConflict[]; tone: "danger" | "warning" }) {
  if (!items.length) return null;
  return (
    <Callout tone={tone} title={tone === "danger" ? "Can't save: clash" : "Check before saving"}>
      <ul className="ml-4 list-disc">
        {items.map((c, i) => (
          <li key={i}>{c.message}</li>
        ))}
      </ul>
    </Callout>
  );
}

function SlotDialog({
  version,
  s,
  lens,
  editing,
  onClose,
  onSaved,
}: {
  version: VersionOut;
  s: StructureOut;
  lens: Lens;
  editing: { slot?: SlotOut; weekday: number; period: PeriodOut };
  onClose: () => void;
  onSaved: () => void;
}) {
  const [form, setForm] = useState<SlotCreate>(() =>
    editing.slot
      ? {
          weekday: editing.weekday,
          period_id: editing.period.id,
          section_id: editing.slot.section_id,
          subject_id: editing.slot.subject_id,
          teacher_membership_id: editing.slot.teacher_membership_id,
          room_id: editing.slot.room_id,
        }
      : {
          weekday: editing.weekday,
          period_id: editing.period.id,
          section_id: lens.kind === "section" ? lens.id : "",
          subject_id: "",
          teacher_membership_id: lens.kind === "teacher" ? lens.id : "",
          room_id: lens.kind === "room" ? lens.id : (s.sections.find((x) => x.id === lens.id)?.room_id ?? null),
        },
  );
  const [check, setCheck] = useState<ConflictCheck | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const section = s.sections.find((x) => x.id === form.section_id);
  const subjects = useMemo(() => s.class_subjects.filter((x) => x.class_id === section?.class_id && x.status === "active"), [s, section]);
  const complete = form.section_id && form.subject_id && form.teacher_membership_id;

  // Live clash check as the form is filled (the server re-checks on save, inside a transaction).
  useEffect(() => {
    setCheck(null);
    if (!complete) return;
    const t = setTimeout(() => {
      api.timetable
        .check(version.id, form)
        .then((c) => setCheck({ ...c, conflicts: c.conflicts.filter((x) => x.slot_id !== editing.slot?.id) }))
        .catch(() => undefined);
    }, 250);
    return () => clearTimeout(t);
  }, [form, complete, version.id, editing.slot?.id]);

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent
        title={editing.slot ? "Change lesson" : "Add lesson"}
        description={`${WEEKDAYS[editing.weekday]}, ${editing.period.name} (${hhmm(editing.period.starts_at)}–${hhmm(editing.period.ends_at)})`}
      >
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            const save = editing.slot ? api.timetable.updateSlot(editing.slot.id, form) : api.timetable.createSlot(version.id, form);
            save
              .then(onSaved)
              .catch((err: unknown) => {
                if (err instanceof ApiError && err.code === "timetable_conflict") {
                  const d = err.details as { conflicts?: SlotConflict[]; warnings?: SlotConflict[] } | undefined;
                  setCheck({ ok: false, conflicts: d?.conflicts ?? [], warnings: d?.warnings ?? [] });
                } else setError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Class & section" required>
            <Select value={form.section_id} onChange={(v) => setForm({ ...form, section_id: v, subject_id: "" })}>
              <option value="">Choose…</option>
              {s.sections
                .filter((x) => x.status === "active")
                .map((x) => (
                  <option key={x.id} value={x.id}>
                    {x.label}
                  </option>
                ))}
            </Select>
          </Field>
          <Field
            label="Subject"
            required
            hint={section && !subjects.length ? "Link subjects to this class in Classes & subjects." : undefined}
          >
            <Select value={form.subject_id} onChange={(v) => setForm({ ...form, subject_id: v })}>
              <option value="">Choose…</option>
              {subjects.map((x) => (
                <option key={x.subject_id} value={x.subject_id}>
                  {x.subject_name}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Teacher" required>
            <Select value={form.teacher_membership_id} onChange={(v) => setForm({ ...form, teacher_membership_id: v })}>
              <option value="">Choose…</option>
              {s.teachers
                .filter((t) => t.status === "active")
                .map((t) => (
                  <option key={t.membership_id} value={t.membership_id}>
                    {t.full_name}
                  </option>
                ))}
            </Select>
          </Field>
          <Field label="Room">
            <Select value={form.room_id ?? ""} onChange={(v) => setForm({ ...form, room_id: v || null })}>
              <option value="">No room</option>
              {s.rooms
                .filter((r) => r.status === "active")
                .map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
            </Select>
          </Field>
          {check ? (
            <>
              <Problems items={check.conflicts} tone="danger" />
              <Problems items={check.warnings} tone="warning" />
              {check.conflicts.length === 0 && check.warnings.length === 0 ? <Callout tone="success">No clashes.</Callout> : null}
            </>
          ) : null}
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <div className="flex flex-wrap justify-between gap-2">
            {editing.slot ? (
              <ConfirmAction
                label="Remove lesson"
                danger
                title="Remove this lesson?"
                confirmLabel="Remove"
                onConfirm={() => api.timetable.deleteSlot(editing.slot!.id).then(onSaved)}
              />
            ) : (
              <span />
            )}
            <div className="flex gap-2">
              <Button type="button" variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button type="submit" loading={busy} disabled={!complete || (check?.conflicts.length ?? 0) > 0}>
                Save lesson
              </Button>
            </div>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function BellSchedule({ periods, reload }: { periods: PeriodOut[]; reload: () => void }) {
  const next = (periods.at(-1)?.sequence ?? 0) + 1;
  const [form, setForm] = useState({ name: "", starts_at: "", ends_at: "", kind: "lesson" as PeriodKind });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Bell schedule</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        {periods.length === 0 ? (
          <p className="text-sm text-muted-foreground">No periods yet. Add the school day&apos;s periods and breaks in order.</p>
        ) : null}
        <ol className="grid divide-y divide-border">
          {periods.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span>
                <span className="tabular-nums text-muted-foreground">{p.sequence}.</span> <span className="font-medium">{p.name}</span>{" "}
                {p.kind !== "lesson" ? <Badge>{p.kind}</Badge> : null}
              </span>
              <span className="tabular-nums text-muted-foreground">
                {hhmm(p.starts_at)}–{hhmm(p.ends_at)}
              </span>
            </li>
          ))}
        </ol>
        <form
          className="grid gap-3 sm:grid-cols-[1fr_auto_auto_auto_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            api.timetable
              .createPeriod({ ...form, sequence: next })
              .then(() => {
                setForm({ name: "", starts_at: form.ends_at, ends_at: "", kind: "lesson" });
                reload();
              })
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label={`Period ${next}`}>
            <Input
              value={form.name}
              maxLength={40}
              placeholder={`Period ${next}`}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
            />
          </Field>
          <Field label="Starts">
            <Input type="time" value={form.starts_at} onChange={(e) => setForm({ ...form, starts_at: e.target.value })} />
          </Field>
          <Field label="Ends">
            <Input type="time" value={form.ends_at} onChange={(e) => setForm({ ...form, ends_at: e.target.value })} />
          </Field>
          <Field label="Kind">
            <Select value={form.kind} onChange={(v) => setForm({ ...form, kind: v as PeriodKind })}>
              <option value="lesson">Lesson</option>
              <option value="break">Break</option>
              <option value="assembly">Assembly</option>
            </Select>
          </Field>
          <Button type="submit" variant="secondary" loading={busy} disabled={!form.name || !form.starts_at || !form.ends_at}>
            Add
          </Button>
          {error ? (
            <Callout tone="danger" className="sm:col-span-5">
              {error}
            </Callout>
          ) : null}
        </form>
        <p className="text-xs text-muted-foreground">Periods belong to the active year and can&apos;t overlap.</p>
      </CardContent>
    </Card>
  );
}
