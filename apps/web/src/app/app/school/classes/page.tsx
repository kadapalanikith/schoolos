"use client";

import { errorMessage } from "@schoolos/api-client";
import type { ActiveStatus, StructureOut } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Segmented } from "@schoolos/ui";
import { Layers } from "lucide-react";
import { useState } from "react";
import { ConfirmAction, NoActiveYear, Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

type Tab = "sections" | "subjects" | "teachers" | "rooms";

export default function ClassesPage() {
  const [tab, setTab] = useState<Tab>("sections");
  const { data, error, loading, reload } = useAsync(() => api.academics.structure(), []);
  return (
    <RequirePermission permission="school.academic_structure.manage">
      <PageHeader
        title="Classes & subjects"
        description="Classes and their sections for the active year, which subjects each class studies, who teaches them, and rooms. Nothing is deleted: deactivate instead, so history stays intact."
      />
      <Segmented
        aria-label="Show"
        value={tab}
        onValueChange={setTab}
        className="mb-6"
        options={[
          { value: "sections", label: "Classes & sections" },
          { value: "subjects", label: "Subjects" },
          { value: "teachers", label: "Teachers" },
          { value: "rooms", label: "Rooms" },
        ]}
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows rows={6} /> : null}
      {data ? (
        tab === "sections" ? (
          <Sections s={data} reload={reload} />
        ) : tab === "subjects" ? (
          <Subjects s={data} reload={reload} />
        ) : tab === "teachers" ? (
          <Teachers s={data} />
        ) : (
          <Rooms s={data} reload={reload} />
        )
      ) : null}
    </RequirePermission>
  );
}

/** Small inline "add" form: one or two text inputs and a button, with server errors. */
function InlineAdd({
  fields,
  submitLabel,
  onSubmit,
}: {
  fields: { key: string; label: string; type?: string; maxLength?: number; placeholder?: string }[];
  submitLabel: string;
  onSubmit: (values: Record<string, string>) => Promise<unknown>;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <form
      className="flex flex-wrap items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        setBusy(true);
        setError(null);
        onSubmit(values)
          .then(() => setValues({}))
          .catch((err: unknown) => setError(errorMessage(err)))
          .finally(() => setBusy(false));
      }}
    >
      {fields.map((f) => (
        <Field key={f.key} label={f.label} className="min-w-32 flex-1">
          <Input
            type={f.type ?? "text"}
            value={values[f.key] ?? ""}
            maxLength={f.maxLength ?? 80}
            placeholder={f.placeholder}
            onChange={(e) => setValues({ ...values, [f.key]: e.target.value })}
          />
        </Field>
      ))}
      <Button type="submit" variant="secondary" loading={busy} disabled={!values[fields[0]!.key]}>
        {submitLabel}
      </Button>
      {error ? (
        <Callout tone="danger" className="w-full">
          {error}
        </Callout>
      ) : null}
    </form>
  );
}

function StatusToggle({
  status,
  name,
  onToggle,
}: {
  status: ActiveStatus;
  name: string;
  onToggle: (next: ActiveStatus) => Promise<unknown>;
}) {
  return status === "active" ? (
    <ConfirmAction
      label="Deactivate"
      size="sm"
      variant="ghost"
      title={`Deactivate ${name}?`}
      description="It's hidden from new choices but kept in history."
      confirmLabel="Deactivate"
      onConfirm={() => onToggle("inactive")}
    />
  ) : (
    <Button size="sm" variant="ghost" onClick={() => void onToggle("active")}>
      Reactivate
    </Button>
  );
}

function Sections({ s, reload }: { s: StructureOut; reload: () => void }) {
  if (!s.year) return <NoActiveYear canManage />;
  const activeTeachers = s.teachers.filter((t) => t.status === "active");
  return (
    <div className="grid gap-6">
      <Card>
        <CardHeader>
          <CardTitle>Add a class</CardTitle>
        </CardHeader>
        <CardContent>
          <InlineAdd
            fields={[
              { key: "name", label: "Class name", placeholder: "Class 6" },
              { key: "sort_order", label: "Order", type: "number", placeholder: "6" },
            ]}
            submitLabel="Add class"
            onSubmit={(v) =>
              api.academics.createClass({ name: v.name!, sort_order: v.sort_order ? Number(v.sort_order) : undefined }).then(reload)
            }
          />
        </CardContent>
      </Card>
      {s.classes.length === 0 ? (
        <EmptyState
          icon={<Layers />}
          title="No classes yet"
          description="Add classes (for example Class 1 to Class 10), then their sections for this year."
        />
      ) : null}
      {s.classes.map((c) => {
        const sections = s.sections.filter((x) => x.class_id === c.id);
        const subjects = s.class_subjects.filter((x) => x.class_id === c.id && x.status === "active");
        return (
          <Card key={c.id}>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
              <CardTitle>
                {c.name} {c.status === "inactive" ? <Badge>inactive</Badge> : null}
              </CardTitle>
              <StatusToggle
                status={c.status}
                name={c.name}
                onToggle={(st) => api.academics.updateClass(c.id, { status: st }).then(reload)}
              />
            </CardHeader>
            <CardContent className="grid gap-4">
              <ul className="grid gap-2">
                {sections.map((sec) => (
                  <li
                    key={sec.id}
                    className="grid gap-2 rounded-lg border border-border p-3 sm:grid-cols-[1fr_220px_180px_auto] sm:items-end"
                  >
                    <span>
                      <span className="font-semibold">Section {sec.name}</span>
                      <span className="block text-sm text-muted-foreground">
                        {sec.student_count} students{sec.capacity ? ` of ${sec.capacity}` : ""}
                      </span>
                    </span>
                    <Field label="Class teacher">
                      <Select
                        value={sec.class_teacher_membership_id ?? ""}
                        onChange={(v) => void api.academics.updateSection(sec.id, { class_teacher_membership_id: v || null }).then(reload)}
                      >
                        <option value="">None</option>
                        {activeTeachers.map((t) => (
                          <option key={t.membership_id} value={t.membership_id}>
                            {t.full_name}
                          </option>
                        ))}
                      </Select>
                    </Field>
                    <Field label="Home room">
                      <Select
                        value={sec.room_id ?? ""}
                        onChange={(v) => void api.academics.updateSection(sec.id, { room_id: v || null }).then(reload)}
                      >
                        <option value="">None</option>
                        {s.rooms
                          .filter((r) => r.status === "active")
                          .map((r) => (
                            <option key={r.id} value={r.id}>
                              {r.name}
                            </option>
                          ))}
                      </Select>
                    </Field>
                    <StatusToggle
                      status={sec.status}
                      name={sec.label}
                      onToggle={(st) => api.academics.updateSection(sec.id, { status: st }).then(reload)}
                    />
                  </li>
                ))}
              </ul>
              <InlineAdd
                fields={[
                  { key: "name", label: "New section", placeholder: "A", maxLength: 20 },
                  { key: "capacity", label: "Capacity", type: "number" },
                ]}
                submitLabel="Add section"
                onSubmit={(v) =>
                  api.academics
                    .createSection({ class_id: c.id, name: v.name!, capacity: v.capacity ? Number(v.capacity) : null })
                    .then(reload)
                }
              />
              <div>
                <p className="mb-2 text-sm font-medium">Subjects studied</p>
                <div className="flex flex-wrap gap-2">
                  {s.subjects
                    .filter((sub) => sub.status === "active")
                    .map((sub) => {
                      const on = subjects.some((x) => x.subject_id === sub.id);
                      return (
                        <Button
                          key={sub.id}
                          size="sm"
                          variant={on ? "soft" : "ghost"}
                          aria-pressed={on}
                          onClick={() =>
                            void api.academics
                              .setClassSubject({ class_id: c.id, subject_id: sub.id, status: on ? "inactive" : "active" })
                              .then(reload)
                          }
                        >
                          {sub.name}
                        </Button>
                      );
                    })}
                  {s.subjects.length === 0 ? <span className="text-sm text-muted-foreground">Add subjects first.</span> : null}
                </div>
              </div>
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}

function Subjects({ s, reload }: { s: StructureOut; reload: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Subjects</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <InlineAdd
          fields={[
            { key: "name", label: "Subject", placeholder: "Mathematics" },
            { key: "code", label: "Code", placeholder: "MATH", maxLength: 12 },
          ]}
          submitLabel="Add subject"
          onSubmit={(v) =>
            api.academics
              .createSubject({
                name: v.name!,
                code:
                  v.code ||
                  v
                    .name!.slice(0, 4)
                    .toUpperCase()
                    .replace(/[^A-Z0-9]/g, ""),
              })
              .then(reload)
          }
        />
        {s.subjects.length === 0 ? <p className="text-sm text-muted-foreground">No subjects yet.</p> : null}
        <ul className="grid divide-y divide-border">
          {s.subjects.map((sub) => (
            <li key={sub.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                <span className="font-medium">{sub.name}</span> <span className="font-mono text-sm text-muted-foreground">{sub.code}</span>{" "}
                {sub.status === "inactive" ? <Badge>inactive</Badge> : null}
              </span>
              <StatusToggle
                status={sub.status}
                name={sub.name}
                onToggle={(st) => api.academics.updateSubject(sub.id, { status: st }).then(reload)}
              />
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}

function Teachers({ s }: { s: StructureOut }) {
  const assignments = useAsync(() => api.academics.assignments({ include_ended: true }), []);
  const [form, setForm] = useState({ section_id: "", subject_id: "", teacher_membership_id: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!s.year) return <NoActiveYear canManage />;
  const section = s.sections.find((x) => x.id === form.section_id);
  const linked = s.class_subjects.filter((x) => x.class_id === section?.class_id && x.status === "active");
  const active = assignments.data?.filter((a) => a.status === "active") ?? [];
  const ended = assignments.data?.filter((a) => a.status === "ended") ?? [];
  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <Card>
        <CardHeader>
          <CardTitle>Who teaches what</CardTitle>
        </CardHeader>
        <CardContent>
          {assignments.error ? <LoadError error={assignments.error} onRetry={assignments.reload} /> : null}
          {assignments.loading && !assignments.data ? <LoadingRows /> : null}
          {assignments.data && active.length === 0 ? <p className="text-sm text-muted-foreground">No teaching assignments yet.</p> : null}
          <ul className="grid divide-y divide-border">
            {active.map((a) => (
              <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span>
                  <span className="font-medium">{a.section_label}</span> · {a.subject_name} · {a.teacher_name}
                </span>
                <ConfirmAction
                  label="End"
                  size="sm"
                  variant="ghost"
                  title={`End ${a.teacher_name}'s ${a.subject_name} assignment in ${a.section_label}?`}
                  description="They stop having access to this section's register unless they're its class teacher. The assignment stays in history."
                  confirmLabel="End assignment"
                  onConfirm={() => api.academics.endAssignment(a.id).then(assignments.reload)}
                />
              </li>
            ))}
          </ul>
          {ended.length ? (
            <details className="mt-4 text-sm">
              <summary className="cursor-pointer text-muted-foreground">Past assignments ({ended.length})</summary>
              <ul className="mt-2 grid gap-1 text-muted-foreground">
                {ended.map((a) => (
                  <li key={a.id}>
                    {a.section_label} · {a.subject_name} · {a.teacher_name} (until {a.ended_on})
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Assign a teacher</CardTitle>
        </CardHeader>
        <CardContent>
          <form
            className="grid gap-3"
            onSubmit={(e) => {
              e.preventDefault();
              setBusy(true);
              setError(null);
              api.academics
                .assign(form)
                .then(() => {
                  setForm({ ...form, subject_id: "", teacher_membership_id: "" });
                  assignments.reload();
                })
                .catch((err: unknown) => setError(errorMessage(err)))
                .finally(() => setBusy(false));
            }}
          >
            <Field label="Section" required>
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
            <Field label="Subject" required hint={section && linked.length === 0 ? "Link subjects to this class first." : undefined}>
              <Select value={form.subject_id} onChange={(v) => setForm({ ...form, subject_id: v })} disabled={!section}>
                <option value="">Choose…</option>
                {linked.map((x) => (
                  <option key={x.subject_id} value={x.subject_id}>
                    {x.subject_name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Teacher" required hint={s.teachers.length === 0 ? "Invite teachers on the Accounts & invites page." : undefined}>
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
            {error ? <Callout tone="danger">{error}</Callout> : null}
            <Button type="submit" loading={busy} disabled={!form.section_id || !form.subject_id || !form.teacher_membership_id}>
              Assign
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

function Rooms({ s, reload }: { s: StructureOut; reload: () => void }) {
  return (
    <Card>
      <CardHeader>
        <CardTitle>Rooms</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <InlineAdd
          fields={[
            { key: "name", label: "Room", placeholder: "Room 101 / Science lab" },
            { key: "capacity", label: "Capacity", type: "number" },
          ]}
          submitLabel="Add room"
          onSubmit={(v) => api.academics.createRoom({ name: v.name!, capacity: v.capacity ? Number(v.capacity) : null }).then(reload)}
        />
        {s.rooms.length === 0 ? (
          <p className="text-sm text-muted-foreground">
            No rooms yet. Rooms are optional; they let the timetable catch double-booked rooms.
          </p>
        ) : null}
        <ul className="grid divide-y divide-border">
          {s.rooms.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-2 py-2">
              <span>
                <span className="font-medium">{r.name}</span>
                {r.capacity ? <span className="text-sm text-muted-foreground"> · seats {r.capacity}</span> : null}{" "}
                {r.status === "inactive" ? <Badge>inactive</Badge> : null}
              </span>
              <StatusToggle
                status={r.status}
                name={r.name}
                onToggle={(st) => api.academics.updateRoom(r.id, { status: st }).then(reload)}
              />
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
