"use client";

import { errorMessage, fieldErrors } from "@schoolos/api-client";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input } from "@schoolos/ui";
import { useState } from "react";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { HandoverLink, LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

export default function StudentsPage() {
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const { data, error, loading, reload } = useAsync(() => api.school.students({ q: q.trim() || undefined, page }), [q, page]);
  const [admission, setAdmission] = useState("");
  const [name, setName] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [handover, setHandover] = useState<{ url: string; label: string; loginId: string | null } | null>(null);
  const [rowBusy, setRowBusy] = useState<string | null>(null);

  return (
    <RequirePermission permission="school.students.manage">
      <PageHeader title="Students" description="Student records. Full admissions, classes and sections arrive in the next phase." />
      {handover ? (
        <div className="mb-6 grid gap-2">
          {handover.loginId ? (
            <Callout tone="info" title="Student login ID">
              <span className="font-mono">{handover.loginId}</span>
            </Callout>
          ) : null}
          <HandoverLink url={handover.url} label={handover.label} />
        </div>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
        <section aria-label="Student list">
          <Input
            aria-label="Search students"
            placeholder="Search name or admission number"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            className="mb-4 max-w-xs"
          />
          {error ? <LoadError error={error} onRetry={reload} /> : null}
          {loading && !data ? <LoadingRows /> : null}
          {data && data.items.length === 0 ? (
            <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">No students yet.</p>
          ) : null}
          {data ? (
            <ul className="grid gap-2">
              {data.items.map((s) => (
                <li key={s.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-border bg-surface p-4">
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{s.full_name}</span>
                    <span className="font-mono text-sm text-muted-foreground">{s.admission_number}</span>
                  </span>
                  {s.has_login ? (
                    <Badge tone="success">Has sign-in</Badge>
                  ) : (
                    <Button
                      size="sm"
                      variant="secondary"
                      loading={rowBusy === s.id}
                      onClick={() => {
                        setRowBusy(s.id);
                        api.school
                          .inviteStudent(s.id)
                          .then((r) => {
                            if (r.activation_url)
                              setHandover({
                                url: r.activation_url,
                                label: `Activation link for ${s.full_name}`,
                                loginId: r.member.login_id,
                              });
                            reload();
                          })
                          .catch((err: unknown) => setFormError(errorMessage(err)))
                          .finally(() => setRowBusy(null));
                      }}
                    >
                      Create sign-in
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          ) : null}
          {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={setPage} /> : null}
        </section>
        <Card>
          <CardHeader>
            <CardTitle>Add a student</CardTitle>
          </CardHeader>
          <CardContent>
            <form
              className="grid gap-4"
              noValidate
              onSubmit={(e) => {
                e.preventDefault();
                setBusy(true);
                setErrors({});
                setFormError(null);
                api.school
                  .createStudent(admission, name)
                  .then(() => {
                    setAdmission("");
                    setName("");
                    reload();
                  })
                  .catch((err: unknown) => {
                    setErrors(fieldErrors(err));
                    setFormError(errorMessage(err));
                  })
                  .finally(() => setBusy(false));
              }}
            >
              <Field label="Admission number" required error={errors.admission_number} hint="Letters, numbers and / _ . - only.">
                <Input value={admission} onChange={(e) => setAdmission(e.target.value)} maxLength={40} autoComplete="off" />
              </Field>
              <Field label="Full name" required error={errors.full_name}>
                <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={120} autoComplete="off" />
              </Field>
              {formError && Object.keys(errors).length === 0 ? <Callout tone="danger">{formError}</Callout> : null}
              <Button type="submit" loading={busy} disabled={!admission || !name}>
                Add student
              </Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </RequirePermission>
  );
}
