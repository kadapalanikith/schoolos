"use client";

import { errorMessage } from "@schoolos/api-client";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Textarea } from "@schoolos/ui";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { AuditTable } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime, roleLabel } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function SchoolDetailPage() {
  const { id } = useParams<{ id: string }>();
  const school = useAsync(() => api.platform.school(id), [id]);
  const audit = useAsync(() => api.platform.audit({ source: "school", school_id: id, page_size: 20 }), [id]);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const s = school.data;

  async function act(kind: "suspend" | "reactivate") {
    setBusy(true);
    setError(null);
    try {
      if (kind === "suspend") await api.platform.suspend(id, reason);
      else await api.platform.reactivate(id);
      setReason("");
      school.reload();
      audit.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <RequirePermission permission="platform.schools.manage">
      <Button asChild variant="link" className="mb-4">
        <Link href="/app/platform/schools">
          <ArrowLeft aria-hidden /> All schools
        </Link>
      </Button>
      {school.error ? <LoadError error={school.error} onRetry={school.reload} /> : null}
      {school.loading && !s ? <LoadingRows rows={5} /> : null}
      {s ? (
        <>
          <PageHeader
            title={s.name}
            description={[s.city, s.state].filter(Boolean).join(", ")}
            actions={
              <Badge tone={s.status === "active" ? "success" : s.status === "suspended" ? "danger" : "warning"}>
                {s.status === "approved" ? "setting up" : s.status}
              </Badge>
            }
          />
          <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
            <Card>
              <CardHeader>
                <CardTitle>Details</CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="grid gap-2 text-sm">
                  {[
                    ["Address", [s.address_line1, s.address_line2, s.city, s.district, s.state, s.postal_code].filter(Boolean).join(", ")],
                    ["Board", s.board],
                    ["UDISE+", s.udise_code],
                    ["Contact", [s.contact_email, s.contact_phone].filter(Boolean).join(" · ")],
                    ["Created", formatDateTime(s.created_at)],
                    ["Setup completed", formatDateTime(s.onboarding_completed_at)],
                    [
                      "Members",
                      Object.entries(s.member_counts)
                        .map(([r, n]) => `${n} ${roleLabel(r)}`)
                        .join(", ") || "None yet",
                    ],
                  ].map(([k, v]) => (
                    <div key={k} className="grid gap-0.5 sm:grid-cols-[160px_1fr]">
                      <dt className="text-muted-foreground">{k}</dt>
                      <dd className="font-medium">{v || "—"}</dd>
                    </div>
                  ))}
                </dl>
                <p className="mt-4 text-xs text-muted-foreground">
                  Platform administrators manage the school&apos;s status only. Student and family records stay private to the school.
                </p>
              </CardContent>
            </Card>
            <Card>
              <CardHeader>
                <CardTitle>Access</CardTitle>
              </CardHeader>
              <CardContent className="grid gap-4">
                {s.status === "suspended" ? (
                  <>
                    <Callout tone="danger" title="Suspended">
                      {s.suspension_reason} ({formatDateTime(s.suspended_at)})
                    </Callout>
                    <Button loading={busy} onClick={() => void act("reactivate")}>
                      Reactivate school
                    </Button>
                  </>
                ) : (
                  <>
                    <Field label="Reason for suspension" hint="Visible to platform administrators and recorded in the audit log.">
                      <Textarea value={reason} onChange={(e) => setReason(e.target.value)} rows={3} maxLength={1000} />
                    </Field>
                    <Button variant="danger" loading={busy} disabled={reason.trim().length < 5} onClick={() => void act("suspend")}>
                      Suspend school
                    </Button>
                  </>
                )}
                {error ? <Callout tone="danger">{error}</Callout> : null}
              </CardContent>
            </Card>
          </div>
          <h2 className="mb-3 mt-8 font-display text-lg font-semibold">School audit trail</h2>
          {audit.error ? <LoadError error={audit.error} onRetry={audit.reload} /> : null}
          {audit.data ? <AuditTable items={audit.data.items} /> : <LoadingRows rows={2} />}
        </>
      ) : null}
    </RequirePermission>
  );
}
