"use client";

import { errorMessage } from "@schoolos/api-client";
import type { ApprovalResult } from "@schoolos/types";
import {
  Badge,
  Button,
  Callout,
  Card,
  CardContent,
  CardHeader,
  CardTitle,
  Dialog,
  DialogClose,
  DialogContent,
  DialogTrigger,
  Field,
  Textarea,
} from "@schoolos/ui";
import { ArrowLeft } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";
import { PageHeader } from "@/components/workspace/page-header";
import { HandoverLink, LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

function Row({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="grid gap-0.5 sm:grid-cols-[180px_1fr] sm:gap-4">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium">{value ?? "—"}</dd>
    </div>
  );
}

function Decision({ id, onDone }: { id: string; onDone: (r: ApprovalResult | null) => void }) {
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"approve" | "reject" | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function act(kind: "approve" | "reject") {
    setBusy(kind);
    setError(null);
    try {
      if (kind === "approve") onDone(await api.platform.approve(id, reason));
      else {
        await api.platform.reject(id, reason);
        onDone(null);
      }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }
  return (
    <Card>
      <CardHeader>
        <CardTitle>Decision</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        <Field label="Note" hint="Required when rejecting (at least 5 characters). Recorded in the audit log.">
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={1000} rows={3} />
        </Field>
        {error ? <Callout tone="danger">{error}</Callout> : null}
        <div className="flex flex-wrap gap-2">
          <Dialog>
            <DialogTrigger asChild>
              <Button disabled={busy !== null}>Approve school…</Button>
            </DialogTrigger>
            <DialogContent
              title="Approve this school?"
              description="This creates the school workspace and invites the contact person as its first administrator. They still have to accept the invitation and set up two-step verification."
            >
              <div className="mt-4 flex justify-end gap-2">
                <DialogClose asChild>
                  <Button variant="secondary">Cancel</Button>
                </DialogClose>
                <DialogClose asChild>
                  <Button loading={busy === "approve"} onClick={() => void act("approve")}>
                    Approve
                  </Button>
                </DialogClose>
              </div>
            </DialogContent>
          </Dialog>
          <Button
            variant="danger"
            disabled={busy !== null || reason.trim().length < 5}
            loading={busy === "reject"}
            onClick={() => void act("reject")}
          >
            Reject
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

export default function ApplicationDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { data: a, error, loading, reload } = useAsync(() => api.platform.application(id), [id]);
  const [approval, setApproval] = useState<ApprovalResult | null>(null);
  return (
    <RequirePermission permission="platform.schools.review">
      <Button asChild variant="link" className="mb-4">
        <Link href="/app/platform/applications">
          <ArrowLeft aria-hidden /> All applications
        </Link>
      </Button>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {loading && !a ? <LoadingRows rows={6} /> : null}
      {a ? (
        <>
          <PageHeader
            title={a.school_name}
            description={
              <>
                Reference <span className="font-mono">{a.reference_code}</span> · submitted {formatDateTime(a.created_at)}
              </>
            }
            actions={<Badge tone={a.status === "pending" ? "warning" : a.status === "approved" ? "success" : "neutral"}>{a.status}</Badge>}
          />
          {approval ? (
            <div className="mb-6 grid gap-3">
              <Callout tone="success" title="School approved">
                The workspace was created. {approval.invitation_delivered ? "An invitation was sent to the contact's email." : null}{" "}
                <Link className="font-semibold underline" href={`/app/platform/schools/${approval.school_id}`}>
                  View school
                </Link>
              </Callout>
              {approval.activation_url ? <HandoverLink url={approval.activation_url} label="Send the administrator invitation" /> : null}
            </div>
          ) : null}
          {a.possible_duplicates.length > 0 ? (
            <Callout tone="warning" title="Possible duplicates" className="mb-6">
              <ul className="list-disc pl-5">
                {a.possible_duplicates.map((d) => (
                  <li key={d.id}>
                    <Link className="underline" href={`/app/platform/applications/${d.id}`}>
                      {d.school_name}
                    </Link>{" "}
                    ({d.status}, {d.city})
                  </li>
                ))}
              </ul>
            </Callout>
          ) : null}
          <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
            <Card>
              <CardHeader>
                <CardTitle>Application</CardTitle>
              </CardHeader>
              <CardContent>
                <dl className="grid gap-3">
                  <Row
                    label="Address"
                    value={[a.address_line1, a.address_line2, a.city, a.district, a.state, a.postal_code].filter(Boolean).join(", ")}
                  />
                  <Row label="Board" value={a.board} />
                  <Row label="UDISE+ code" value={a.udise_code ? <span className="font-mono">{a.udise_code}</span> : null} />
                  <Row label="Estimated students" value={a.estimated_students} />
                  <Row label="Contact" value={`${a.contact_name} (${a.contact_role})`} />
                  <Row label="Contact email" value={a.contact_email} />
                  <Row label="Contact phone" value={a.contact_phone} />
                  {a.reviewed_at ? <Row label="Decided" value={formatDateTime(a.reviewed_at)} /> : null}
                  {a.decision_reason ? <Row label="Decision note" value={a.decision_reason} /> : null}
                </dl>
                <p className="mt-6 text-xs text-muted-foreground">
                  Verify the school independently (UDISE+ lookup, a call to the published school number) before approving.
                </p>
              </CardContent>
            </Card>
            {a.status === "pending" && !approval ? <Decision id={a.id} onDone={(r) => (r ? setApproval(r) : reload())} /> : null}
          </div>
        </>
      ) : null}
    </RequirePermission>
  );
}
