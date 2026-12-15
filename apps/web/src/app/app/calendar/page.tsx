"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { CalendarEventCreate, CalendarKind } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Textarea } from "@schoolos/ui";
import { CalendarDays } from "lucide-react";
import { Suspense, useState } from "react";
import { Agenda } from "@/components/academics/agenda";
import { ForChild } from "@/components/academics/common";
import { ConfirmAction, Select, formatRange, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const KIND_LABEL: Record<CalendarKind, string> = { holiday: "Holiday", vacation: "Vacation", exam: "Exams", event: "Event" };

export default function CalendarPage() {
  const { can } = useSession();
  const manage = can("school.settings.manage");
  const ctx = useSchoolContext();
  const [showCancelled, setShowCancelled] = useState(false);
  const { data, error, loading, reload } = useAsync(() => api.config.calendar({ include_cancelled: showCancelled }), [showCancelled]);
  const today = ctx.data?.today ?? "";
  const upcoming = data?.filter((e) => e.ends_on >= today) ?? [];
  const past = data?.filter((e) => e.ends_on < today).reverse() ?? [];

  return (
    <RequirePermission permission="calendar.read">
      <PageHeader
        title="School calendar"
        description="Holidays and vacations close the school: no attendance is taken on those days. Exams and events are for information."
      />
      <div className={manage ? "grid gap-6 lg:grid-cols-[1fr_340px]" : "grid gap-6"}>
        <section aria-label="Events" className="grid content-start gap-4">
          {manage ? (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4" checked={showCancelled} onChange={(e) => setShowCancelled(e.target.checked)} /> Show
              cancelled
            </label>
          ) : null}
          {can("marks.read.linked_children") ? (
            <Suspense fallback={<LoadingRows rows={2} />}>
              <div>
                <ForChild>
                  {(c) => <Agenda studentId={c.student_id} title={`${c.full_name}: assignments and exams`} academicOnly />}
                </ForChild>
              </div>
            </Suspense>
          ) : (
            <Agenda title={can("exams.manage") ? "Exam papers" : "Your assignments and exams"} academicOnly />
          )}
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.length === 0 ? (
            <EmptyState
              icon={<CalendarDays />}
              title="Nothing on the calendar"
              description={manage ? "Add holidays, vacations, exams and events." : "Your school hasn't added any dates yet."}
            />
          ) : null}
          {[
            ["Upcoming", upcoming],
            ["Past", past],
          ].map(([label, list]) =>
            (list as typeof upcoming).length ? (
              <div key={label as string}>
                <h2 className="mb-2 text-sm font-semibold text-muted-foreground">{label as string}</h2>
                <ul className="grid gap-2">
                  {(list as typeof upcoming).map((e) => (
                    <li
                      key={e.id}
                      className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border bg-surface p-3"
                    >
                      <span className="grid">
                        <span className={e.status === "cancelled" ? "font-medium line-through" : "font-medium"}>{e.title}</span>
                        <span className="text-sm text-muted-foreground">
                          {formatRange(e.starts_on, e.ends_on)}
                          {e.notes ? ` · ${e.notes}` : ""}
                        </span>
                      </span>
                      <span className="flex items-center gap-2">
                        {e.status === "cancelled" ? (
                          <Badge>Cancelled</Badge>
                        ) : (
                          <Badge tone={e.closes_school ? "warning" : "info"}>{KIND_LABEL[e.kind]}</Badge>
                        )}
                        {manage && e.status === "active" && e.ends_on >= today ? (
                          <ConfirmAction
                            label="Cancel"
                            title={`Cancel “${e.title}”?`}
                            description={
                              e.closes_school ? "The school will be open on these days again and attendance can be taken." : undefined
                            }
                            confirmLabel="Cancel event"
                            danger
                            onConfirm={() => api.config.cancelEvent(e.id).then(reload)}
                          />
                        ) : null}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null,
          )}
        </section>
        {manage ? <AddEvent onAdded={reload} /> : null}
      </div>
    </RequirePermission>
  );
}

function AddEvent({ onAdded }: { onAdded: () => void }) {
  const empty: CalendarEventCreate = { title: "", kind: "holiday", starts_on: "", ends_on: "" };
  const [form, setForm] = useState<CalendarEventCreate>(empty);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Add to calendar</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-3"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setFormError(null);
            api.config
              .createEvent({ ...form, ends_on: form.ends_on || form.starts_on, notes: form.notes || null })
              .then(() => {
                setForm(empty);
                onAdded();
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Title" required error={errors.title}>
            <Input value={form.title} maxLength={120} onChange={(e) => setForm({ ...form, title: e.target.value })} />
          </Field>
          <Field label="Kind">
            <Select value={form.kind} onChange={(v) => setForm({ ...form, kind: v as CalendarKind })}>
              <option value="holiday">Holiday (school closed)</option>
              <option value="vacation">Vacation (school closed)</option>
              <option value="exam">Exams</option>
              <option value="event">Event</option>
            </Select>
          </Field>
          <Field label="From" required error={errors.starts_on}>
            <Input type="date" value={form.starts_on} onChange={(e) => setForm({ ...form, starts_on: e.target.value })} />
          </Field>
          <Field label="To" error={errors.ends_on} hint="Leave blank for a single day.">
            <Input type="date" min={form.starts_on} value={form.ends_on} onChange={(e) => setForm({ ...form, ends_on: e.target.value })} />
          </Field>
          <Field label="Notes" error={errors.notes}>
            <Textarea rows={2} maxLength={500} value={form.notes ?? ""} onChange={(e) => setForm({ ...form, notes: e.target.value })} />
          </Field>
          {formError && Object.keys(errors).length === 0 ? <Callout tone="danger">{formError}</Callout> : null}
          <Button type="submit" loading={busy} disabled={!form.title || !form.starts_on}>
            Add
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
