"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { BloodGroup, Gender, LifecycleRequest, StudentDetail, StudentUpdate } from "@schoolos/types";
import {
  Avatar,
  Badge,
  Button,
  Callout,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Dialog,
  DialogContent,
  Field,
  Input,
  Textarea,
} from "@schoolos/ui";
import { ArrowLeft, Camera, Pencil } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useRef, useState } from "react";
import { AttendanceBadge, ConfirmAction, Select, Stat, formatDay, percentText } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { HandoverLink, LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const EVENT_TEXT: Record<string, string> = {
  admitted: "Admitted",
  enrolled: "Placed in section",
  section_changed: "Moved section",
  promoted: "Promoted",
  detained: "Kept in the same class",
  transferred: "Transferred out",
  withdrawn: "Withdrawn",
  graduated: "Graduated",
  deactivated: "Deactivated",
  reactivated: "Reactivated",
  imported: "Imported from CSV",
  profile_updated: "Profile updated",
};

const LIFECYCLE: {
  action: LifecycleRequest["action"];
  label: string;
  danger?: boolean;
  when: (s: StudentDetail) => boolean;
  help: string;
}[] = [
  {
    action: "transfer",
    label: "Transfer out",
    danger: true,
    when: (s) => s.status === "active",
    help: "The student leaves for another school. Their enrollment ends and their sign-in is suspended; all records are kept.",
  },
  {
    action: "withdraw",
    label: "Withdraw",
    danger: true,
    when: (s) => s.status === "active",
    help: "The student leaves the school. Their enrollment ends and their sign-in is suspended; all records are kept.",
  },
  { action: "graduate", label: "Mark graduated", when: (s) => s.status === "active", help: "The student completed their final year." },
  {
    action: "deactivate",
    label: "Deactivate",
    when: (s) => s.status === "active",
    help: "Temporarily inactive (for example a long absence). Their placement is kept.",
  },
  {
    action: "reactivate",
    label: "Reactivate",
    when: (s) => s.status !== "active",
    help: "Make the student active again. Place them in a section afterwards if needed.",
  },
];

export default function StudentProfilePage() {
  const { id } = useParams<{ id: string }>();
  const { data, error, loading, reload } = useAsync(() => api.students.get(id), [id]);
  const attendance = useAsync(() => api.attendance.student(id), [id]);
  const [student, setStudent] = useState<StudentDetail | null>(null);
  const s = student ?? data ?? null;
  const update = (next: StudentDetail) => {
    setStudent(next);
    attendance.reload();
  };

  return (
    <RequirePermission permission="school.students.manage">
      <Button asChild variant="link" className="mb-2">
        <Link href="/app/school/students">
          <ArrowLeft aria-hidden /> All students
        </Link>
      </Button>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !s ? <LoadingRows rows={6} /> : null}
      {s ? (
        <>
          <PageHeader
            title={s.full_name}
            description={
              <span className="flex flex-wrap items-center gap-2">
                <span className="font-mono">{s.admission_number}</span> · {s.section_label ?? "Not placed in a section"}
                {s.roll_number ? ` · Roll ${s.roll_number}` : ""}{" "}
                <Badge tone={s.status === "active" ? "success" : "warning"}>{s.status}</Badge>
              </span>
            }
            actions={<EditProfile student={s} onSaved={update} />}
          />
          <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
            <div className="grid content-start gap-6">
              <Card>
                <CardHeader>
                  <CardTitle>Profile</CardTitle>
                </CardHeader>
                <CardContent>
                  <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
                    <Item label="Date of birth" value={formatDay(s.date_of_birth)} />
                    <Item label="Gender" value={s.gender ?? "—"} />
                    <Item label="Admission date" value={formatDay(s.admission_date)} />
                    <Item label="Blood group" value={s.blood_group ?? "—"} />
                    <Item label="Previous school" value={s.previous_school ?? "—"} />
                    <Item label="Address" value={s.address ?? "—"} />
                    {s.notes ? <Item label="Notes" value={s.notes} wide /> : null}
                  </dl>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>Attendance this year</CardTitle>
                </CardHeader>
                <CardContent>
                  {attendance.error ? <LoadError error={attendance.error} onRetry={attendance.reload} /> : null}
                  {attendance.data ? (
                    <>
                      <div className="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
                        <Stat label="Attendance" value={percentText(attendance.data.summary)} />
                        <Stat label="Present" value={attendance.data.summary.present} />
                        <Stat label="Late" value={attendance.data.summary.late} />
                        <Stat
                          label="Absent"
                          value={attendance.data.summary.absent}
                          tone={attendance.data.summary.absent ? "warning" : undefined}
                        />
                      </div>
                      <ul className="grid gap-1 text-sm">
                        {attendance.data.days.slice(0, 10).map((d) => (
                          <li key={d.session_id} className="flex justify-between">
                            <span>
                              {formatDay(d.session_date)}
                              {d.period_name ? ` · ${d.period_name}` : ""}
                            </span>
                            <AttendanceBadge status={d.status} />
                          </li>
                        ))}
                      </ul>
                      <Link
                        className="mt-3 inline-block text-sm font-medium text-primary underline"
                        href={`/app/reports?kind=attendance/student&student_id=${s.id}`}
                      >
                        Full attendance history
                      </Link>
                    </>
                  ) : null}
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>History</CardTitle>
                </CardHeader>
                <CardContent>
                  <ol className="grid gap-3 border-l border-border pl-4 text-sm">
                    {s.history.map((h) => (
                      <li key={h.id}>
                        <p className="font-medium">
                          {EVENT_TEXT[h.event] ?? h.event}
                          {h.to_status && h.from_status ? ` (${h.from_status} → ${h.to_status})` : ""}
                        </p>
                        <p className="text-muted-foreground">
                          {formatDay(h.effective_on)} · {h.actor_name ?? "system"}
                          {h.reason ? ` · “${h.reason}”` : ""}
                        </p>
                      </li>
                    ))}
                  </ol>
                  {s.enrollments.length ? (
                    <>
                      <h3 className="mb-2 mt-6 text-sm font-semibold">Placements</h3>
                      <ul className="grid gap-1 text-sm">
                        {s.enrollments.map((e) => (
                          <li key={e.id} className="flex flex-wrap justify-between gap-2">
                            <span>
                              {e.academic_year_name} · {e.section_label}
                              {e.roll_number ? ` · Roll ${e.roll_number}` : ""}
                            </span>
                            <span className="text-muted-foreground">
                              {formatDay(e.enrolled_on)} –{" "}
                              {e.ended_on ? `${formatDay(e.ended_on)} (${e.end_reason?.replace("_", " ")})` : "now"}
                            </span>
                          </li>
                        ))}
                      </ul>
                    </>
                  ) : null}
                </CardContent>
              </Card>
            </div>
            <div className="grid content-start gap-6">
              <Photo student={s} onSaved={update} />
              {s.status === "active" ? <Placement student={s} onSaved={update} /> : null}
              <SignIn student={s} onChanged={reload} />
              <Card>
                <CardHeader>
                  <CardTitle>Guardians</CardTitle>
                </CardHeader>
                <CardContent className="grid gap-2 text-sm">
                  {s.guardians.length === 0 ? <p className="text-muted-foreground">No guardians linked.</p> : null}
                  {s.guardians.map((g) => (
                    <p key={g.link_id} className="flex justify-between gap-2">
                      <span>
                        {g.parent_name} <span className="text-muted-foreground">({g.relationship})</span>
                      </span>
                      <Badge tone={g.status === "verified" ? "success" : g.status === "pending" ? "warning" : "neutral"}>{g.status}</Badge>
                    </p>
                  ))}
                  <Link className="font-medium text-primary underline" href="/app/school/guardians">
                    Manage guardian links
                  </Link>
                </CardContent>
              </Card>
              <Card>
                <CardHeader>
                  <CardTitle>Status</CardTitle>
                </CardHeader>
                <CardContent className="flex flex-wrap gap-2">
                  {LIFECYCLE.filter((l) => l.when(s)).map((l) => (
                    <ConfirmAction
                      key={l.action}
                      label={l.label}
                      title={`${l.label}: ${s.full_name}`}
                      description={l.help}
                      confirmLabel={l.label}
                      reason="required"
                      danger={l.danger}
                      onConfirm={(reason) => api.students.lifecycle(s.id, { action: l.action, reason }).then(update)}
                    />
                  ))}
                </CardContent>
              </Card>
            </div>
          </div>
        </>
      ) : null}
    </RequirePermission>
  );
}

function Item({ label, value, wide }: { label: string; value: string; wide?: boolean }) {
  return (
    <div className={wide ? "sm:col-span-2" : undefined}>
      <dt className="text-muted-foreground">{label}</dt>
      <dd className="font-medium">{value}</dd>
    </div>
  );
}

function EditProfile({ student, onSaved }: { student: StudentDetail; onSaved: (s: StudentDetail) => void }) {
  const [open, setOpen] = useState(false);
  const [form, setForm] = useState<StudentUpdate>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const v = <K extends keyof StudentUpdate>(k: K) => (k in form ? form[k] : (student as unknown as StudentUpdate)[k]) ?? "";
  const set = (patch: StudentUpdate) => setForm({ ...form, ...patch });
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        if (!o) {
          setForm({});
          setErrors({});
          setFormError(null);
        }
      }}
    >
      <Button variant="secondary" onClick={() => setOpen(true)}>
        <Pencil aria-hidden /> Edit profile
      </Button>
      <DialogContent title="Edit profile" className="max-w-2xl">
        <form
          className="grid gap-4 sm:grid-cols-2"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setFormError(null);
            const body = Object.fromEntries(Object.entries(form).map(([k, val]) => [k, val === "" ? null : val])) as StudentUpdate;
            api.students
              .update(student.id, body)
              .then((s) => {
                onSaved(s);
                setOpen(false);
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Full name" required error={errors.full_name}>
            <Input value={String(v("full_name"))} onChange={(e) => set({ full_name: e.target.value })} maxLength={120} />
          </Field>
          <Field
            label="Admission number"
            error={errors.admission_number}
            hint={student.has_login ? "Locked: the student's sign-in ID is based on it." : undefined}
          >
            <Input
              value={String(v("admission_number"))}
              disabled={student.has_login}
              onChange={(e) => set({ admission_number: e.target.value })}
              maxLength={40}
            />
          </Field>
          <Field label="Date of birth" error={errors.date_of_birth}>
            <Input type="date" value={String(v("date_of_birth"))} onChange={(e) => set({ date_of_birth: e.target.value })} />
          </Field>
          <Field label="Admission date" error={errors.admission_date}>
            <Input type="date" value={String(v("admission_date"))} onChange={(e) => set({ admission_date: e.target.value })} />
          </Field>
          <Field label="Gender" error={errors.gender}>
            <Select value={String(v("gender"))} onChange={(val) => set({ gender: (val || null) as Gender | null })}>
              <option value="">Not recorded</option>
              <option value="female">Female</option>
              <option value="male">Male</option>
              <option value="other">Other</option>
              <option value="undisclosed">Prefer not to say</option>
            </Select>
          </Field>
          <Field label="Blood group" error={errors.blood_group}>
            <Select value={String(v("blood_group"))} onChange={(val) => set({ blood_group: (val || null) as BloodGroup | null })}>
              <option value="">Not recorded</option>
              {["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"].map((b) => (
                <option key={b} value={b}>
                  {b}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Previous school" error={errors.previous_school} className="sm:col-span-2">
            <Input value={String(v("previous_school"))} onChange={(e) => set({ previous_school: e.target.value })} maxLength={160} />
          </Field>
          <Field label="Address" error={errors.address} className="sm:col-span-2">
            <Textarea value={String(v("address"))} onChange={(e) => set({ address: e.target.value })} maxLength={300} rows={2} />
          </Field>
          <Field label="Notes" error={errors.notes} hint="Visible to school administrators only." className="sm:col-span-2">
            <Textarea value={String(v("notes"))} onChange={(e) => set({ notes: e.target.value })} maxLength={1000} rows={2} />
          </Field>
          {formError && Object.keys(errors).length === 0 ? (
            <Callout tone="danger" className="sm:col-span-2">
              {formError}
            </Callout>
          ) : null}
          <div className="flex justify-end gap-2 sm:col-span-2">
            <Button type="button" variant="ghost" onClick={() => setOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={busy} disabled={Object.keys(form).length === 0}>
              Save changes
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}

function Photo({ student, onSaved }: { student: StudentDetail; onSaved: (s: StudentDetail) => void }) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(() => String(Date.now()));
  return (
    <Card>
      <CardContent className="flex items-center gap-4 pt-6">
        {student.has_photo ? (
          // eslint-disable-next-line @next/next/no-img-element -- authenticated, uncached API image
          <img
            src={api.students.photoUrl(student.id, version)}
            alt={student.full_name}
            className="size-20 rounded-full border border-border object-cover"
          />
        ) : (
          <Avatar name={student.full_name} size={80} />
        )}
        <div className="grid gap-1">
          <input
            ref={input}
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="sr-only"
            aria-label="Choose a photo"
            onChange={(e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              if (file.size > 512 * 1024) return setError("Choose a photo under 512 KB.");
              setBusy(true);
              setError(null);
              const reader = new FileReader();
              reader.onload = () => {
                const b64 = String(reader.result).split(",")[1] ?? "";
                api.students
                  .uploadPhoto(student.id, b64)
                  .then((s) => {
                    setVersion(String(Date.now()));
                    onSaved(s);
                  })
                  .catch((err: unknown) => setError(errorMessage(err)))
                  .finally(() => setBusy(false));
              };
              reader.onerror = () => {
                setBusy(false);
                setError("Couldn't read that file.");
              };
              reader.readAsDataURL(file);
            }}
          />
          <Button size="sm" variant="secondary" loading={busy} onClick={() => input.current?.click()}>
            <Camera aria-hidden /> {student.has_photo ? "Replace photo" : "Add photo"}
          </Button>
          <p className="text-xs text-muted-foreground">JPEG, PNG or WebP, up to 512 KB.</p>
          {error ? <p className="text-xs text-danger">{error}</p> : null}
        </div>
      </CardContent>
    </Card>
  );
}

function Placement({ student, onSaved }: { student: StudentDetail; onSaved: (s: StudentDetail) => void }) {
  const sections = useAsync(() => api.academics.sections(), []);
  const [section, setSection] = useState(student.section_id ?? "");
  const [roll, setRoll] = useState(student.roll_number ? String(student.roll_number) : "");
  const changed = section !== (student.section_id ?? "") || roll !== (student.roll_number ? String(student.roll_number) : "");
  return (
    <Card>
      <CardHeader>
        <CardTitle>Class placement</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        <Field label="Section">
          <Select value={section} onChange={setSection}>
            <option value="">Choose a section…</option>
            {sections.data?.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Roll number">
          <Input type="number" min={1} inputMode="numeric" value={roll} onChange={(e) => setRoll(e.target.value)} />
        </Field>
        <ConfirmAction
          label={student.section_id ? "Save placement" : "Place in section"}
          variant="primary"
          disabled={!section || !changed}
          title={student.section_id && section !== student.section_id ? "Move to another section?" : "Save placement"}
          description={
            student.section_id && section !== student.section_id
              ? "The current placement ends today and the new one starts. Attendance already taken stays with the old section."
              : undefined
          }
          confirmLabel="Save"
          reason={student.section_id && section !== student.section_id ? "optional" : undefined}
          onConfirm={(reason) =>
            api.students
              .enroll(student.id, { section_id: section, roll_number: roll ? Number(roll) : null, reason: reason || null })
              .then(onSaved)
          }
        />
      </CardContent>
    </Card>
  );
}

function SignIn({ student, onChanged }: { student: StudentDetail; onChanged: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [handover, setHandover] = useState<{ url: string; loginId: string | null } | null>(null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Student sign-in</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {student.has_login ? (
          <p>
            Signs in as <span className="font-mono font-semibold">{student.login_id}</span>
          </p>
        ) : (
          <>
            <p className="text-muted-foreground">
              Students need their own sign-in to see their timetable and check in with a class QR code.
            </p>
            <Button
              size="sm"
              loading={busy}
              disabled={student.status !== "active"}
              onClick={() => {
                setBusy(true);
                setError(null);
                api.school
                  .inviteStudent(student.id)
                  .then((r) => {
                    if (r.activation_url) setHandover({ url: r.activation_url, loginId: r.member.login_id });
                    onChanged();
                  })
                  .catch((err: unknown) => setError(errorMessage(err)))
                  .finally(() => setBusy(false));
              }}
            >
              Create sign-in
            </Button>
          </>
        )}
        {handover ? (
          <>
            {handover.loginId ? (
              <p>
                Sign-in ID: <span className="font-mono font-semibold">{handover.loginId}</span>
              </p>
            ) : null}
            <HandoverLink url={handover.url} label={`Activation link for ${student.full_name}`} />
          </>
        ) : null}
        {error ? <Callout tone="danger">{error}</Callout> : null}
        <p className="text-xs text-muted-foreground">Added {formatDateTime(student.created_at)}</p>
      </CardContent>
    </Card>
  );
}
