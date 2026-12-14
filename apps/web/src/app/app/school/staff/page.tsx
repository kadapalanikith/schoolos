"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { EmploymentStatus, StaffDetail, StaffProfileUpdate } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Textarea } from "@schoolos/ui";
import { Briefcase } from "lucide-react";
import Link from "next/link";
import { useEffect, useState } from "react";
import { ConfirmAction, Select } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { roleLabel } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const EMPLOYMENT: Record<EmploymentStatus, string> = {
  active: "Working",
  on_leave: "On long leave",
  inactive: "Inactive",
  left: "Left the school",
};

export default function StaffPage() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState<string | null>(null);
  const { data, error, loading, reload } = useAsync(() => api.people.staff({ q: q.trim() || undefined, page, page_size: 50 }), [q, page]);
  return (
    <RequirePermission permission="school.staff.manage">
      <PageHeader
        title="Staff directory"
        description={
          <>
            Employee records, roles and teaching load. To invite someone or change their sign-in access, use{" "}
            <Link className="font-medium text-primary underline" href="/app/school/people">
              Accounts &amp; invites
            </Link>
            .
          </>
        }
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_400px]">
        <section aria-label="Staff">
          <Input
            aria-label="Search staff"
            placeholder="Search name or employee ID"
            value={q}
            onChange={(e) => (setQ(e.target.value), setPage(1))}
            className="mb-4 max-w-xs"
          />
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.items.length === 0 ? (
            <EmptyState
              icon={<Briefcase />}
              title="No staff found"
              description="Invite teachers and administrators on the Accounts & invites page."
            />
          ) : null}
          <ul className="grid gap-2">
            {data?.items.map((s) => (
              <li key={s.membership_id}>
                <button
                  type="button"
                  onClick={() => setSelected(s.membership_id)}
                  aria-current={selected === s.membership_id ? "true" : undefined}
                  className="grid w-full gap-1 rounded-lg border border-border bg-surface p-3 text-left hover:border-border-strong aria-[current=true]:border-primary"
                >
                  <span className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold">{s.full_name}</span>
                    <span className="flex gap-1">
                      <Badge tone="primary">{roleLabel(s.role)}</Badge>
                      {s.employment_status !== "active" ? <Badge tone="warning">{EMPLOYMENT[s.employment_status]}</Badge> : null}
                      {s.access_status !== "active" ? <Badge>{s.access_status}</Badge> : null}
                    </span>
                  </span>
                  <span className="text-sm text-muted-foreground">
                    {s.employee_id ? <span className="font-mono">{s.employee_id}</span> : "No employee ID"}
                    {s.designation ? ` · ${s.designation}` : ""}
                    {s.class_teacher_of.length ? ` · Class teacher of ${s.class_teacher_of.join(", ")}` : ""}
                    {s.subject_count ? ` · ${s.subject_count} subject assignment${s.subject_count > 1 ? "s" : ""}` : ""}
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
        </section>
        {selected ? (
          <StaffPanel membershipId={selected} onChanged={reload} />
        ) : (
          <p className="text-sm text-muted-foreground">Choose someone to see and edit their record.</p>
        )}
      </div>
    </RequirePermission>
  );
}

function StaffPanel({ membershipId, onChanged }: { membershipId: string; onChanged: () => void }) {
  const { data, error, loading, reload } = useAsync(() => api.people.staffMember(membershipId), [membershipId]);
  const [form, setForm] = useState<StaffProfileUpdate>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  const [detail, setDetail] = useState<StaffDetail | null>(null);
  useEffect(() => {
    setForm({});
    setDetail(null);
    setSaved(false);
    setErrors({});
    setFormError(null);
  }, [membershipId]);
  const d = detail ?? data;
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading && !d) return <LoadingRows />;
  if (!d) return null;
  const v = (k: keyof StaffProfileUpdate) => String((k in form ? form[k] : d[k as keyof StaffDetail]) ?? "");
  const set = (p: StaffProfileUpdate) => (setSaved(false), setForm({ ...form, ...p }));
  const done = (next: StaffDetail) => {
    setDetail(next);
    setForm({});
    onChanged();
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>{d.full_name}</CardTitle>
        <p className="text-sm text-muted-foreground">
          {roleLabel(d.role)} · {d.email_masked ?? "no email"} · {d.weekly_periods} periods a week in the published timetable
        </p>
      </CardHeader>
      <CardContent className="grid gap-4">
        {d.assignments.length ? (
          <ul className="grid gap-1 text-sm">
            {d.assignments.map((a) => (
              <li key={a.id}>
                {a.section_label} · {a.subject_name}
              </li>
            ))}
          </ul>
        ) : null}
        {!d.employee_id ? (
          <ConfirmAction
            label="Assign next employee ID"
            title="Assign the next employee ID?"
            description="Uses the prefix and sequence from Year & settings."
            confirmLabel="Assign"
            onConfirm={() => api.people.assignEmployeeId(d.membership_id).then(done)}
          />
        ) : null}
        <form
          className="grid gap-3 sm:grid-cols-2"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setFormError(null);
            const body = Object.fromEntries(Object.entries(form).map(([k, val]) => [k, val === "" ? null : val])) as StaffProfileUpdate;
            api.people
              .updateStaffProfile(d.membership_id, body)
              .then((next) => {
                done(next);
                setSaved(true);
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Employee ID" error={errors.employee_id}>
            <Input value={v("employee_id")} maxLength={40} onChange={(e) => set({ employee_id: e.target.value })} />
          </Field>
          <Field label="Status" error={errors.employment_status}>
            <Select value={v("employment_status")} onChange={(val) => set({ employment_status: val as EmploymentStatus })}>
              {Object.entries(EMPLOYMENT).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="Designation" error={errors.designation}>
            <Input
              value={v("designation")}
              maxLength={80}
              placeholder="PGT Mathematics"
              onChange={(e) => set({ designation: e.target.value })}
            />
          </Field>
          <Field label="Department" error={errors.department}>
            <Input value={v("department")} maxLength={80} onChange={(e) => set({ department: e.target.value })} />
          </Field>
          <Field label="Work phone" error={errors.work_phone}>
            <Input value={v("work_phone")} maxLength={20} inputMode="tel" onChange={(e) => set({ work_phone: e.target.value })} />
          </Field>
          <Field label="Joined" error={errors.joined_on}>
            <Input type="date" value={v("joined_on")} onChange={(e) => set({ joined_on: e.target.value })} />
          </Field>
          <Field label="Left" error={errors.left_on}>
            <Input type="date" value={v("left_on")} onChange={(e) => set({ left_on: e.target.value })} />
          </Field>
          <Field label="Qualifications" error={errors.qualifications} className="sm:col-span-2">
            <Textarea rows={2} maxLength={500} value={v("qualifications")} onChange={(e) => set({ qualifications: e.target.value })} />
          </Field>
          <Field label="Notes" error={errors.notes} className="sm:col-span-2">
            <Textarea rows={2} maxLength={1000} value={v("notes")} onChange={(e) => set({ notes: e.target.value })} />
          </Field>
          {formError && Object.keys(errors).length === 0 ? (
            <Callout tone="danger" className="sm:col-span-2">
              {formError}
            </Callout>
          ) : null}
          {saved ? (
            <Callout tone="success" className="sm:col-span-2">
              Saved.
            </Callout>
          ) : null}
          <Button type="submit" className="justify-self-start" loading={busy} disabled={Object.keys(form).length === 0}>
            Save record
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
