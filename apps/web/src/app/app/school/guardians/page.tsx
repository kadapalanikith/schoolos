"use client";

import { errorMessage } from "@schoolos/api-client";
import type { GuardianLink, GuardianRelationship } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, Segmented, inputClasses } from "@schoolos/ui";
import { useState } from "react";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const RELATIONSHIPS: GuardianRelationship[] = ["mother", "father", "guardian", "grandparent", "other"];
const TONE = { pending: "warning", verified: "success", revoked: "neutral" } as const;

function LinkRow({ link, onChanged }: { link: GuardianLink; onChanged: () => void }) {
  const [reason, setReason] = useState("");
  const [revoking, setRevoking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function act(fn: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await fn();
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <li className="rounded-lg border border-border bg-surface p-4">
      <div className="flex flex-wrap items-center gap-3">
        <span className="min-w-0 flex-1">
          <span className="block font-semibold">
            {link.parent_name} <span className="font-normal text-muted-foreground">({link.relationship}) →</span> {link.student_name}
          </span>
          <span className="text-sm text-muted-foreground">
            {link.parent_phone_masked} · <span className="font-mono">{link.admission_number}</span>
            {link.verified_at ? ` · verified ${formatDateTime(link.verified_at)}` : ""}
            {link.revoked_at
              ? ` · revoked ${formatDateTime(link.revoked_at)}${link.revocation_reason ? ` (${link.revocation_reason})` : ""}`
              : ""}
          </span>
        </span>
        <Badge tone={TONE[link.status]}>{link.status}</Badge>
      </div>
      {link.status !== "revoked" ? (
        <div className="mt-3 flex flex-wrap items-end gap-2">
          {link.status === "pending" ? (
            <Button size="sm" loading={busy && !revoking} onClick={() => void act(() => api.school.verifyGuardianLink(link.id))}>
              Verify relationship
            </Button>
          ) : null}
          {revoking ? (
            <>
              <Field label="Reason" className="min-w-56 flex-1">
                <Input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
              </Field>
              <Button
                size="sm"
                variant="danger"
                loading={busy}
                disabled={reason.trim().length < 3}
                onClick={() => void act(() => api.school.revokeGuardianLink(link.id, reason))}
              >
                Confirm revoke
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setRevoking(false)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button size="sm" variant="secondary" onClick={() => setRevoking(true)}>
              Revoke
            </Button>
          )}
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

function CreateLink({ onCreated }: { onCreated: () => void }) {
  const [studentQuery, setStudentQuery] = useState("");
  const students = useAsync(
    () => api.students.list({ q: studentQuery.trim() || undefined, status: "active", sort: "name", page_size: 100 }),
    [studentQuery],
  );
  const [parentQuery, setParentQuery] = useState("");
  const parents = useAsync(
    () => api.school.members({ role: "parent", status: "active", q: parentQuery.trim() || undefined, page_size: 100 }),
    [parentQuery],
  );
  const [studentId, setStudentId] = useState("");
  const [parentId, setParentId] = useState("");
  const [relationship, setRelationship] = useState<GuardianRelationship>("mother");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <Card>
      <CardHeader>
        <CardTitle>Link a parent to a student</CardTitle>
      </CardHeader>
      <CardContent>
        <form
          className="grid gap-4"
          onSubmit={(e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            api.school
              .createGuardianLink(studentId, parentId, relationship)
              .then(() => {
                setStudentId("");
                setParentId("");
                onCreated();
              })
              .catch((err: unknown) => setError(errorMessage(err)))
              .finally(() => setBusy(false));
          }}
        >
          <Field label="Find student" hint="Search by name or admission number.">
            <Input value={studentQuery} onChange={(e) => setStudentQuery(e.target.value)} />
          </Field>
          <Field label="Student" required>
            <select className={inputClasses} value={studentId} onChange={(e) => setStudentId(e.target.value)}>
              <option value="">Select a student…</option>
              {students.data?.items.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.full_name} ({s.admission_number})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Find parent" hint="Search by name. The list below shows up to 100 matches.">
            <Input value={parentQuery} onChange={(e) => (setParentQuery(e.target.value), setParentId(""))} />
          </Field>
          <Field label="Parent" required hint="Add parents on the People page first.">
            <select className={inputClasses} value={parentId} onChange={(e) => setParentId(e.target.value)}>
              <option value="">Select a parent…</option>
              {parents.data?.items.map((p) => (
                <option key={p.membership_id} value={p.membership_id}>
                  {p.full_name} ({p.phone_masked})
                </option>
              ))}
            </select>
          </Field>
          <Field label="Relationship" required>
            <select className={inputClasses} value={relationship} onChange={(e) => setRelationship(e.target.value as GuardianRelationship)}>
              {RELATIONSHIPS.map((r) => (
                <option key={r} value={r}>
                  {r[0]?.toUpperCase() + r.slice(1)}
                </option>
              ))}
            </select>
          </Field>
          <p className="text-xs text-muted-foreground">
            New links start as pending. Verify only after checking the relationship with school records.
          </p>
          {error ? <Callout tone="danger">{error}</Callout> : null}
          <Button type="submit" loading={busy} disabled={!studentId || !parentId}>
            Create pending link
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}

/** Every parent account in the school with the children they're linked to. */
function Directory() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(
    () => api.people.guardians({ q: q.trim() || undefined, page, page_size: 25 }),
    [q, page],
  );
  return (
    <div className="grid gap-3">
      <Input
        aria-label="Search parents"
        placeholder="Search parent name"
        value={q}
        onChange={(e) => (setQ(e.target.value), setPage(1))}
        className="max-w-xs"
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !data ? <LoadingRows /> : null}
      {data && data.items.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No parent accounts yet. Add parents on the Accounts &amp; invites page.
        </p>
      ) : null}
      <ul className="grid gap-2">
        {data?.items.map((g) => (
          <li key={g.membership_id} className="rounded-lg border border-border bg-surface p-4">
            <p className="flex flex-wrap items-center justify-between gap-2">
              <span className="font-semibold">{g.full_name}</span>
              <span className="text-sm text-muted-foreground">
                {g.phone_masked ?? "no phone"} · {g.status}
              </span>
            </p>
            {g.children.length === 0 ? (
              <p className="mt-1 text-sm text-muted-foreground">Not linked to any student.</p>
            ) : (
              <ul className="mt-2 flex flex-wrap gap-2">
                {g.children.map((c) => (
                  <li key={c.link_id}>
                    <Badge tone={TONE[c.status]}>
                      {c.student_name} ({c.relationship}) · {c.status}
                    </Badge>
                  </li>
                ))}
              </ul>
            )}
          </li>
        ))}
      </ul>
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
    </div>
  );
}

export default function GuardiansPage() {
  const [status, setStatus] = useState<"pending" | "verified" | "revoked" | "all" | "directory">("pending");
  const { data, error, loading, reload } = useAsync(
    () => (status === "directory" ? Promise.resolve([]) : api.school.guardianLinks({ status: status === "all" ? undefined : status })),
    [status],
  );
  return (
    <RequirePermission permission="school.guardians.manage">
      <PageHeader
        title="Guardians"
        description="A parent sees a student only after the school verifies their relationship. A phone number alone never grants access."
      />
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section aria-label="Guardian links">
          <Segmented
            aria-label="Filter by status"
            value={status}
            onValueChange={setStatus}
            className="mb-4"
            options={[
              { value: "pending", label: "Pending" },
              { value: "verified", label: "Verified" },
              { value: "revoked", label: "Revoked" },
              { value: "all", label: "All" },
              { value: "directory", label: "Directory" },
            ]}
          />
          {status === "directory" ? <Directory /> : null}
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.length === 0 && status !== "directory" ? (
            <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">Nothing here.</p>
          ) : null}
          {data ? (
            <ul className="grid gap-2">
              {data.map((l) => (
                <LinkRow key={l.id} link={l} onChanged={reload} />
              ))}
            </ul>
          ) : null}
        </section>
        <CreateLink onCreated={() => (status === "pending" ? reload() : setStatus("pending"))} />
      </div>
    </RequirePermission>
  );
}
