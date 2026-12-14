"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { SettingsOut, SettingsUpdate, YearOut } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input } from "@schoolos/ui";
import { useEffect, useState } from "react";
import { ConfirmAction, Select, WEEKDAYS_SHORT, formatDay, formatRange } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export default function SchoolSettingsPage() {
  return (
    <RequirePermission permission="school.settings.manage">
      <PageHeader
        title="Year & settings"
        description="Academic years and terms, the school week, attendance rules and numbering. Changes are recorded in the audit log."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        <Years />
        <Rules />
      </div>
    </RequirePermission>
  );
}

function Years() {
  const { data, error, loading, reload } = useAsync(() => api.config.years(), []);
  const [form, setForm] = useState({ name: "", starts_on: "", ends_on: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card className="lg:row-span-2">
      <CardHeader>
        <CardTitle>Academic years</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        {loading && !data ? <LoadingRows rows={2} /> : null}
        {data && data.length === 0 ? (
          <Callout tone="info">
            Create your first academic year, then activate it. Classes, attendance and timetables belong to a year.
          </Callout>
        ) : null}
        {data?.map((y) => (
          <YearCard key={y.id} year={y} anotherActive={data.some((o) => o.status === "active" && o.id !== y.id)} onChanged={reload} />
        ))}
        <form
          className="grid gap-3 rounded-lg border border-dashed border-border p-4 sm:grid-cols-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setFormError(null);
            api.config
              .createYear(form)
              .then(() => {
                setForm({ name: "", starts_on: "", ends_on: "" });
                reload();
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="New year" required error={errors.name} hint="For example 2026-27">
            <Input value={form.name} maxLength={40} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label="Starts" required error={errors.starts_on}>
            <Input type="date" value={form.starts_on} onChange={(e) => setForm({ ...form, starts_on: e.target.value })} />
          </Field>
          <Field label="Ends" required error={errors.ends_on}>
            <Input type="date" value={form.ends_on} onChange={(e) => setForm({ ...form, ends_on: e.target.value })} />
          </Field>
          {formError && Object.keys(errors).length === 0 ? (
            <Callout tone="danger" className="sm:col-span-3">
              {formError}
            </Callout>
          ) : null}
          <Button type="submit" className="justify-self-start" loading={busy} disabled={!form.name || !form.starts_on || !form.ends_on}>
            Add academic year
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function YearCard({ year, anotherActive, onChanged }: { year: YearOut; anotherActive: boolean; onChanged: () => void }) {
  const [term, setTerm] = useState({ name: "", starts_on: "", ends_on: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <section className="grid gap-3 rounded-lg border border-border p-4" aria-label={year.name}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-semibold">
            {year.name}{" "}
            <Badge tone={year.status === "active" ? "success" : year.status === "planned" ? "info" : "neutral"}>{year.status}</Badge>
          </p>
          <p className="text-sm text-muted-foreground">{formatRange(year.starts_on, year.ends_on)}</p>
        </div>
        <div className="flex gap-2">
          {year.status === "planned" ? (
            <ConfirmAction
              label="Activate"
              disabled={anotherActive}
              title={`Make ${year.name} the active year?`}
              description="Attendance, timetables and new placements use the active year."
              confirmLabel="Activate"
              onConfirm={() => api.config.activateYear(year.id).then(onChanged)}
            />
          ) : null}
          {year.status === "active" ? (
            <ConfirmAction
              label="Close year"
              danger
              title={`Close ${year.name}?`}
              description="Closing ends every active placement in this year (kept in each student's history). Records become read-only. Promote students to next year first."
              confirmLabel="Close year"
              onConfirm={() => api.config.closeYear(year.id).then(onChanged)}
            />
          ) : null}
        </div>
      </div>
      {anotherActive && year.status === "planned" ? (
        <p className="text-xs text-muted-foreground">Close the current year before activating this one.</p>
      ) : null}
      {year.terms.length ? (
        <ul className="grid gap-1 text-sm">
          {year.terms.map((t) => (
            <li key={t.id} className="flex justify-between">
              <span>{t.name}</span>
              <span className="text-muted-foreground">{formatRange(t.starts_on, t.ends_on)}</span>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-sm text-muted-foreground">No terms yet.</p>
      )}
      {year.status !== "closed" ? (
        <form
          className="grid gap-2 sm:grid-cols-[1fr_auto_auto_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            api.config
              .createTerm(year.id, term)
              .then(() => {
                setTerm({ name: "", starts_on: "", ends_on: "" });
                onChanged();
              })
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Term">
            <Input value={term.name} maxLength={40} placeholder="Term 1" onChange={(e) => setTerm({ ...term, name: e.target.value })} />
          </Field>
          <Field label="From">
            <Input
              type="date"
              min={year.starts_on}
              max={year.ends_on}
              value={term.starts_on}
              onChange={(e) => setTerm({ ...term, starts_on: e.target.value })}
            />
          </Field>
          <Field label="To">
            <Input
              type="date"
              min={year.starts_on}
              max={year.ends_on}
              value={term.ends_on}
              onChange={(e) => setTerm({ ...term, ends_on: e.target.value })}
            />
          </Field>
          <Button type="submit" variant="secondary" loading={busy} disabled={!term.name || !term.starts_on || !term.ends_on}>
            Add term
          </Button>
          {error ? (
            <Callout tone="danger" className="sm:col-span-4">
              {error}
            </Callout>
          ) : null}
        </form>
      ) : (
        <p className="text-xs text-muted-foreground">Closed {formatDay(year.closed_at?.slice(0, 10))}</p>
      )}
    </section>
  );
}

function Rules() {
  const { data, error, loading, reload } = useAsync(() => api.config.settings(), []);
  const [form, setForm] = useState<SettingsOut | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [busy, setBusy] = useState(false);
  useEffect(() => setForm(data ?? null), [data]);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (loading || !form || !data) return <LoadingRows rows={6} />;
  const set = (patch: Partial<SettingsOut>) => {
    setSaved(false);
    setForm({ ...form, ...patch });
  };
  const changes: SettingsUpdate = Object.fromEntries(
    Object.entries(form).filter(([k, v]) => k !== "updated_at" && JSON.stringify(v) !== JSON.stringify(data[k as keyof SettingsOut])),
  );
  const num = (k: keyof SettingsOut) => (e: React.ChangeEvent<HTMLInputElement>) =>
    set({ [k]: e.target.value === "" ? 0 : Number(e.target.value) });

  return (
    <Card>
      <CardHeader>
        <CardTitle>School week & rules</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4 sm:grid-cols-2"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setFormError(null);
            api.config
              .updateSettings(changes)
              .then((s) => {
                setForm(s);
                setSaved(true);
                reload();
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <fieldset className="sm:col-span-2">
            <legend className="mb-2 text-sm font-medium">Working days</legend>
            <div className="flex flex-wrap gap-2">
              {[1, 2, 3, 4, 5, 6, 7].map((d) => {
                const on = form.working_days.includes(d);
                return (
                  <Button
                    key={d}
                    type="button"
                    size="sm"
                    variant={on ? "soft" : "ghost"}
                    aria-pressed={on}
                    onClick={() => set({ working_days: on ? form.working_days.filter((x) => x !== d) : [...form.working_days, d].sort() })}
                  >
                    {WEEKDAYS_SHORT[d]}
                  </Button>
                );
              })}
            </div>
            {errors.working_days ? <p className="mt-1 text-sm text-danger">{errors.working_days}</p> : null}
          </fieldset>
          <Field label="School day starts" error={errors.day_starts_at}>
            <Input type="time" value={form.day_starts_at.slice(0, 5)} onChange={(e) => set({ day_starts_at: e.target.value })} />
          </Field>
          <Field label="School day ends" error={errors.day_ends_at}>
            <Input type="time" value={form.day_ends_at.slice(0, 5)} onChange={(e) => set({ day_ends_at: e.target.value })} />
          </Field>
          <Field label="Attendance taken" hint="Once a day per section, or for every period.">
            <Select value={form.attendance_mode} onChange={(v) => set({ attendance_mode: v as "daily" | "period" })}>
              <option value="daily">Once a day</option>
              <option value="period">Every period</option>
            </Select>
          </Field>
          <Field label="Late after (minutes)" error={errors.late_after_minutes} hint="QR check-ins after this are marked late.">
            <Input type="number" min={0} max={240} value={form.late_after_minutes} onChange={num("late_after_minutes")} />
          </Field>
          <Field label="Minimum attendance %" error={errors.min_attendance_percent} hint="Students below this are flagged.">
            <Input type="number" min={0} max={100} value={form.min_attendance_percent} onChange={num("min_attendance_percent")} />
          </Field>
          <Field label="Class teachers approve student leave">
            <Select
              value={form.class_teacher_approves_leave ? "yes" : "no"}
              onChange={(v) => set({ class_teacher_approves_leave: v === "yes" })}
            >
              <option value="yes">Yes</option>
              <option value="no">No, administrators only</option>
            </Select>
          </Field>
          <Field label="QR code changes every (seconds)" error={errors.qr_token_seconds}>
            <Input type="number" min={10} max={120} value={form.qr_token_seconds} onChange={num("qr_token_seconds")} />
          </Field>
          <Field label="QR check-in window (minutes)" error={errors.qr_session_minutes}>
            <Input type="number" min={1} max={120} value={form.qr_session_minutes} onChange={num("qr_session_minutes")} />
          </Field>
          <Field label="Automatic admission numbers">
            <Select value={form.admission_auto ? "yes" : "no"} onChange={(v) => set({ admission_auto: v === "yes" })}>
              <option value="yes">Yes</option>
              <option value="no">No, enter them by hand</option>
            </Select>
          </Field>
          <Field label="Admission prefix" error={errors.admission_prefix}>
            <Input value={form.admission_prefix} maxLength={12} onChange={(e) => set({ admission_prefix: e.target.value })} />
          </Field>
          <Field label="Next admission number" error={errors.admission_next_number}>
            <Input type="number" min={1} value={form.admission_next_number} onChange={num("admission_next_number")} />
          </Field>
          <Field
            label="Digits (zero-padded)"
            error={errors.admission_padding}
            hint={`Next: ${form.admission_prefix}${String(form.admission_next_number).padStart(form.admission_padding, "0")}`}
          >
            <Input type="number" min={0} max={10} value={form.admission_padding} onChange={num("admission_padding")} />
          </Field>
          <Field label="Employee ID prefix" error={errors.employee_prefix}>
            <Input value={form.employee_prefix} maxLength={12} onChange={(e) => set({ employee_prefix: e.target.value })} />
          </Field>
          <Field label="Next employee number" error={errors.employee_next_number}>
            <Input type="number" min={1} value={form.employee_next_number} onChange={num("employee_next_number")} />
          </Field>
          {formError && Object.keys(errors).length === 0 ? (
            <Callout tone="danger" className="sm:col-span-2">
              {formError}
            </Callout>
          ) : null}
          {saved ? (
            <Callout tone="success" className="sm:col-span-2">
              Settings saved.
            </Callout>
          ) : null}
          <div className="flex gap-2 sm:col-span-2">
            <Button type="submit" loading={busy} disabled={Object.keys(changes).length === 0}>
              Save settings
            </Button>
            {Object.keys(changes).length ? (
              <Button type="button" variant="ghost" onClick={() => setForm(data)}>
                Discard
              </Button>
            ) : null}
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
