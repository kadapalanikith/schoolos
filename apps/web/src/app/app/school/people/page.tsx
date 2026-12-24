"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import type { InviteResult, Member, MemberInvite, MemberStatus, SchoolRole } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, Segmented, inputClasses } from "@schoolos/ui";
import { useState } from "react";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { HandoverLink, LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate, roleLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const STATUS_TONE: Record<MemberStatus, "success" | "warning" | "danger" | "neutral"> = {
  active: "success",
  invited: "warning",
  suspended: "danger",
  revoked: "neutral",
};

function InviteForm({ onInvited }: { onInvited: (r: InviteResult) => void }) {
  const { can } = useSession();
  const roles = [
    ...(can("school.staff.manage")
      ? [
          { value: "teacher", label: "Teacher" } as const,
          { value: "accountant", label: "Accountant (fees only)" } as const,
          { value: "school_admin", label: "Administrator" } as const,
        ]
      : []),
    ...(can("school.guardians.manage") ? [{ value: "parent", label: "Parent" } as const] : []),
  ];
  const [form, setForm] = useState<MemberInvite>({ role: roles[0]?.value ?? "teacher", full_name: "", email: "", phone: "" });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isParent = form.role === "parent";
  if (roles.length === 0) return null;
  return (
    <Card>
      <CardHeader>
        <CardTitle>Add someone</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4"
          noValidate
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setErrors({});
            setError(null);
            api.school
              .invite({
                role: form.role,
                full_name: form.full_name,
                email: isParent ? null : form.email,
                phone: isParent ? form.phone : null,
              })
              .then((r) => {
                onInvited(r);
                setForm((f) => ({ ...f, full_name: "", email: "", phone: "" }));
              })
              .catch((err: unknown) => {
                setErrors(fieldErrors(err));
                setError(errorMessage(err));
              })
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Role" required>
            <select
              className={inputClasses}
              value={form.role}
              onChange={(e) => setForm((f) => ({ ...f, role: e.target.value as MemberInvite["role"] }))}
            >
              {roles.map((r) => (
                <option key={r.value} value={r.value}>
                  {r.label}
                </option>
              ))}
            </select>
          </Field>
          <Field label="Full name" required error={errors.full_name}>
            <Input
              value={form.full_name}
              onChange={(e) => setForm((f) => ({ ...f, full_name: e.target.value }))}
              maxLength={120}
              autoComplete="off"
            />
          </Field>
          {isParent ? (
            <Field label="Mobile number" required hint="Parents sign in with a one-time code sent to this number." error={errors.phone}>
              <Input
                type="tel"
                value={form.phone ?? ""}
                onChange={(e) => setForm((f) => ({ ...f, phone: e.target.value }))}
                maxLength={16}
                autoComplete="off"
              />
            </Field>
          ) : (
            <Field label="Email" required hint="They'll receive a one-time invitation link." error={errors.email}>
              <Input
                type="email"
                value={form.email ?? ""}
                onChange={(e) => setForm((f) => ({ ...f, email: e.target.value }))}
                maxLength={254}
                autoComplete="off"
              />
            </Field>
          )}
          {isParent ? (
            <p className="text-xs text-muted-foreground">
              A parent sees no student information until you link and verify them on the Guardians page.
            </p>
          ) : null}
          {error && Object.keys(errors).length === 0 ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" loading={busy} disabled={!form.full_name}>
            {isParent ? "Add parent" : "Send invitation"}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

function MemberRow({ m, onChanged, onHandover }: { m: Member; onChanged: () => void; onHandover: (url: string, label: string) => void }) {
  const { session } = useSession();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const self = session.context?.membership_id === m.membership_id;
  async function act(kind: string, fn: () => Promise<unknown>) {
    setBusy(kind);
    setError(null);
    try {
      const r = await fn();
      const url = (r as InviteResult | null)?.activation_url ?? (r as { reset_url?: string | null } | null)?.reset_url;
      if (url) onHandover(url, kind === "recovery" ? `Password reset link for ${m.full_name}` : `Invitation link for ${m.full_name}`);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <li className="rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span className="block truncate font-semibold">
            {m.full_name} {self ? <span className="text-sm font-normal text-muted-foreground">(you)</span> : null}
          </span>
          <span className="text-sm text-muted-foreground">
            {[m.email_masked, m.phone_masked, m.login_id].filter(Boolean).join(" · ")} · added {formatDate(m.created_at)}
          </span>
        </span>
        <Badge tone="primary">{roleLabel(m.role)}</Badge>
        <Badge tone={STATUS_TONE[m.status]}>{m.status}</Badge>
      </div>
      {!self && m.status !== "revoked" ? (
        <div className="mt-3 flex flex-wrap gap-2">
          {m.status === "invited" && m.role !== "parent" ? (
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "resend"}
              onClick={() => void act("resend", () => api.school.resendInvitation(m.membership_id))}
            >
              Resend invitation
            </Button>
          ) : null}
          {m.status === "active" && (m.role === "teacher" || m.role === "accountant" || m.role === "student") ? (
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "recovery"}
              onClick={() => void act("recovery", () => api.school.startRecovery(m.membership_id))}
            >
              Reset password
            </Button>
          ) : null}
          {m.status === "active" || m.status === "invited" ? (
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "suspend"}
              onClick={() => void act("suspend", () => api.school.suspendMember(m.membership_id))}
            >
              Suspend
            </Button>
          ) : null}
          {m.status === "suspended" ? (
            <Button
              size="sm"
              variant="secondary"
              loading={busy === "reactivate"}
              onClick={() => void act("reactivate", () => api.school.reactivateMember(m.membership_id))}
            >
              Reactivate
            </Button>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            className="text-danger"
            loading={busy === "revoke"}
            onClick={() => void act("revoke", () => api.school.revokeMember(m.membership_id))}
          >
            Remove access
          </Button>
        </div>
      ) : null}
      {error ? (
        <Callout tone="danger" className="mt-3">
          {error}
        </Callout>
      ) : null}
    </li>
  );
}

function People() {
  const [role, setRole] = useState<SchoolRole | "all">("all");
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const [handover, setHandover] = useState<{ url: string; label: string } | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const { data, error, loading, reload } = useAsync(
    () => api.school.members({ role: role === "all" ? undefined : role, q: q.trim() || undefined, page }),
    [role, q, page],
  );
  return (
    <>
      <PageHeader title="People" description="Everyone with access to your school. Invitations are single-use and expire after 7 days." />
      {handover ? (
        <div className="mb-6">
          <HandoverLink url={handover.url} label={handover.label} />
        </div>
      ) : null}
      {notice ? (
        <Callout tone="success" className="mb-6">
          {notice}
        </Callout>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section aria-label="Members">
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <Segmented
              aria-label="Filter by role"
              value={role}
              onValueChange={(v) => {
                setRole(v);
                setPage(1);
              }}
              options={[
                { value: "all", label: "All" },
                { value: "school_admin", label: "Admins" },
                { value: "teacher", label: "Teachers" },
                { value: "accountant", label: "Accountants" },
                { value: "parent", label: "Parents" },
                { value: "student", label: "Students" },
              ]}
            />
            <Input
              aria-label="Search people"
              placeholder="Search by name"
              value={q}
              onChange={(e) => setQ(e.target.value)}
              className="max-w-xs"
            />
          </div>
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.items.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">No one here yet.</p>
          ) : null}
          {data ? (
            <ul className="grid gap-2">
              {data.items.map((m) => (
                <MemberRow key={m.membership_id} m={m} onChanged={reload} onHandover={(url, label) => setHandover({ url, label })} />
              ))}
            </ul>
          ) : null}
          {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
        </section>
        <InviteForm
          onInvited={(r) => {
            setHandover(r.activation_url ? { url: r.activation_url, label: `Invitation link for ${r.member.full_name}` } : null);
            setNotice(
              r.member.role === "parent"
                ? `${r.member.full_name} was added. Link them to their children on the Guardians page.`
                : r.invitation_delivered
                  ? `Invitation sent to ${r.member.email_masked}.`
                  : null,
            );
            reload();
          }}
        />
      </div>
    </>
  );
}

export default function PeoplePage() {
  return (
    <RequirePermission permission={["school.staff.manage", "school.guardians.manage", "school.students.manage"]}>
      <People />
    </RequirePermission>
  );
}
