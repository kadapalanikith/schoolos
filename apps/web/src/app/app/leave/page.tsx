"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { LeaveCategory, LeaveCreate, LeaveOut, LeaveStatus } from "@schoolos/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  EmptyState,
  Field,
  Input,
  Segmented,
  Textarea,
} from "@schoolos/ui";
import { Plane } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";
import { ConfirmAction, Select, formatRange, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const CATEGORIES: Record<LeaveCategory, string> = {
  sick: "Sick",
  medical: "Medical",
  family: "Family",
  casual: "Casual",
  earned: "Earned",
  official: "Official duty",
  other: "Other",
};
const STUDENT_CATEGORIES: LeaveCategory[] = ["sick", "medical", "family", "other"];
const STAFF_CATEGORIES: LeaveCategory[] = ["casual", "sick", "medical", "earned", "official", "family", "other"];
const TONE: Record<LeaveStatus, "warning" | "success" | "danger" | "neutral"> = {
  pending: "warning",
  approved: "success",
  rejected: "danger",
  cancelled: "neutral",
};

export default function LeavePage() {
  return (
    <RequirePermission
      permission={["leave.request.self", "leave.request.linked_children", "leave.approve", "leave.approve.assigned_classes"]}
    >
      <Suspense fallback={<LoadingRows />}>
        <LeaveWorkspace />
      </Suspense>
    </RequirePermission>
  );
}

function LeaveWorkspace() {
  const { can } = useSession();
  const approver = can("leave.approve") || can("leave.approve.assigned_classes");
  const [status, setStatus] = useState<LeaveStatus | "all">(approver ? "pending" : "all");
  const { data, error, loading, reload } = useAsync(() => api.leave.list({ status: status === "all" ? undefined : status }), [status]);
  const canRequest = can("leave.request.self") || can("leave.request.linked_children") || can("leave.approve");
  return (
    <>
      <PageHeader
        title="Leave"
        description={
          approver
            ? "Requests waiting for a decision, and your own leave. Approving a student's leave marks those days as excused in attendance."
            : "Request leave and follow its status. Approved leave shows as excused in attendance."
        }
      />
      <div className={canRequest ? "grid gap-6 lg:grid-cols-[1fr_360px]" : "grid gap-6"}>
        <section aria-label="Leave requests" className="grid content-start gap-4">
          <Segmented
            aria-label="Filter"
            value={status}
            onValueChange={setStatus}
            options={[
              { value: "pending", label: "Pending" },
              { value: "approved", label: "Approved" },
              { value: "rejected", label: "Rejected" },
              { value: "all", label: "All" },
            ]}
          />
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.length === 0 ? (
            <EmptyState icon={<Plane />} title={status === "pending" ? "Nothing waiting" : "No leave requests"} />
          ) : null}
          <ul className="grid gap-2">
            {data?.map((l) => (
              <LeaveItem key={l.id} leave={l} onChanged={reload} />
            ))}
          </ul>
        </section>
        {canRequest ? <RequestForm onCreated={reload} /> : null}
      </div>
    </>
  );
}

function LeaveItem({ leave: l, onChanged }: { leave: LeaveOut; onChanged: () => void }) {
  return (
    <li className="grid gap-2 rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <p className="font-semibold">
            {l.subject_name}
            {l.section_label ? <span className="font-normal text-muted-foreground"> · {l.section_label}</span> : null}
            {l.kind === "staff" ? <span className="font-normal text-muted-foreground"> · staff</span> : null}
          </p>
          <p className="text-sm text-muted-foreground">
            {CATEGORIES[l.category]} · {formatRange(l.starts_on, l.ends_on)} ({l.days} day{l.days > 1 ? "s" : ""})
          </p>
        </div>
        <Badge tone={TONE[l.status]}>{l.status}</Badge>
      </div>
      <p className="text-sm">“{l.reason}”</p>
      <p className="text-xs text-muted-foreground">
        Requested by {l.requested_by_name ?? "—"} · {formatDateTime(l.requested_at)}
        {l.decided_by_name ? ` · ${l.status} by ${l.decided_by_name}, ${formatDateTime(l.decided_at)}` : ""}
        {l.decision_note ? ` · “${l.decision_note}”` : ""}
      </p>
      {l.can_decide || l.can_cancel ? (
        <div className="flex flex-wrap gap-2">
          {l.can_decide ? (
            <>
              <ConfirmAction
                label="Approve"
                variant="primary"
                title={`Approve leave for ${l.subject_name}?`}
                description={
                  l.kind === "student" ? "Any absences already marked on these days become excused (recorded as corrections)." : undefined
                }
                confirmLabel="Approve"
                reason="optional"
                reasonLabel="Note"
                onConfirm={(note) => api.leave.decide(l.id, { decision: "approve", note: note || null }).then(onChanged)}
              />
              <ConfirmAction
                label="Reject"
                title={`Reject leave for ${l.subject_name}?`}
                confirmLabel="Reject"
                danger
                reason="required"
                reasonHint="The requester sees this reason."
                onConfirm={(note) => api.leave.decide(l.id, { decision: "reject", note }).then(onChanged)}
              />
            </>
          ) : null}
          {l.can_cancel ? (
            <ConfirmAction
              label="Cancel request"
              variant="ghost"
              title="Cancel this leave request?"
              confirmLabel="Cancel request"
              onConfirm={() => api.leave.cancel(l.id).then(onChanged)}
            />
          ) : null}
        </div>
      ) : null}
    </li>
  );
}

function RequestForm({ onCreated }: { onCreated: () => void }) {
  const { can } = useSession();
  const params = useSearchParams();
  const ctx = useSchoolContext();
  const parent = can("leave.request.linked_children");
  const admin = can("leave.approve");
  const children = useAsync(() => (parent ? api.me.children() : Promise.resolve([])), [parent]);
  const [who, setWho] = useState<"self" | "student" | "staff">(parent || admin ? "student" : "self");
  const [studentQuery, setStudentQuery] = useState("");
  const students = useAsync(
    () =>
      admin && who === "student"
        ? api.students.list({ q: studentQuery || undefined, status: "active", page_size: 50, sort: "name" })
        : Promise.resolve(null),
    [admin, who, studentQuery],
  );
  const staff = useAsync(() => (admin && who === "staff" ? api.people.staff({ page_size: 200 }) : Promise.resolve(null)), [admin, who]);
  const empty = {
    student_id: params.get("student") ?? "",
    staff_membership_id: "",
    category: "sick" as LeaveCategory,
    starts_on: "",
    ends_on: "",
    reason: "",
  };
  const [form, setForm] = useState(empty);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    const first = children.data?.[0];
    if (parent && !form.student_id && first) setForm((f) => ({ ...f, student_id: first.student_id }));
  }, [children.data, parent, form.student_id]);
  const kind = who === "self" || who === "staff" ? "staff" : "student";
  const categories = kind === "student" ? STUDENT_CATEGORIES : STAFF_CATEGORIES;

  return (
    <Card className="content-start">
      <CardHeader>
        <CardTitle>Request leave</CardTitle>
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
            setDone(null);
            const body: LeaveCreate = {
              kind,
              student_id: kind === "student" ? form.student_id : null,
              staff_membership_id: who === "staff" ? form.staff_membership_id : null,
              category: categories.includes(form.category) ? form.category : categories[0]!,
              starts_on: form.starts_on,
              ends_on: form.ends_on || form.starts_on,
              reason: form.reason,
            };
            api.leave
              .create(body)
              .then((l) => {
                setDone(`Leave requested for ${l.subject_name}, ${formatRange(l.starts_on, l.ends_on)}.`);
                setForm({ ...empty, student_id: form.student_id });
                onCreated();
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setFormError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          {admin ? (
            <Field label="For">
              <Select value={who} onChange={(v) => setWho(v as typeof who)}>
                <option value="student">A student</option>
                <option value="staff">A staff member</option>
                <option value="self">Myself</option>
              </Select>
            </Field>
          ) : null}
          {parent ? (
            <Field label="Child" required>
              <Select value={form.student_id} onChange={(v) => setForm({ ...form, student_id: v })}>
                {children.data?.length === 0 ? <option value="">No verified children</option> : null}
                {children.data?.map((c) => (
                  <option key={c.student_id} value={c.student_id}>
                    {c.full_name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          {admin && who === "student" ? (
            <>
              <Field label="Find student">
                <Input value={studentQuery} onChange={(e) => setStudentQuery(e.target.value)} placeholder="Name or admission number" />
              </Field>
              <Field label="Student" required>
                <Select value={form.student_id} onChange={(v) => setForm({ ...form, student_id: v })}>
                  <option value="">Choose…</option>
                  {students.data?.items.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.full_name} ({s.section_label ?? s.admission_number})
                    </option>
                  ))}
                </Select>
              </Field>
            </>
          ) : null}
          {admin && who === "staff" ? (
            <Field label="Staff member" required>
              <Select value={form.staff_membership_id} onChange={(v) => setForm({ ...form, staff_membership_id: v })}>
                <option value="">Choose…</option>
                {staff.data?.items.map((s) => (
                  <option key={s.membership_id} value={s.membership_id}>
                    {s.full_name}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          <Field label="Type" error={errors.category}>
            <Select
              value={categories.includes(form.category) ? form.category : categories[0]!}
              onChange={(v) => setForm({ ...form, category: v as LeaveCategory })}
            >
              {categories.map((c) => (
                <option key={c} value={c}>
                  {CATEGORIES[c]}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="From" required error={errors.starts_on}>
            <Input type="date" value={form.starts_on} onChange={(e) => setForm({ ...form, starts_on: e.target.value })} />
          </Field>
          <Field label="To" error={errors.ends_on} hint="Leave blank for one day.">
            <Input type="date" min={form.starts_on} value={form.ends_on} onChange={(e) => setForm({ ...form, ends_on: e.target.value })} />
          </Field>
          <Field label="Reason" required error={errors.reason}>
            <Textarea rows={3} maxLength={1000} value={form.reason} onChange={(e) => setForm({ ...form, reason: e.target.value })} />
          </Field>
          {ctx.data && form.starts_on && form.starts_on < ctx.data.today ? (
            <p className="text-xs text-muted-foreground">Past dates are allowed up to 30 days back, for absences already taken.</p>
          ) : null}
          {formError && Object.keys(errors).length === 0 ? <Callout tone="danger">{formError}</Callout> : null}
          {done ? <Callout tone="success">{done}</Callout> : null}
          <Button
            type="submit"
            loading={busy}
            disabled={
              !form.starts_on ||
              form.reason.trim().length < 3 ||
              (kind === "student" && !form.student_id) ||
              (who === "staff" && !form.staff_membership_id)
            }
          >
            Send request
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
