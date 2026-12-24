"use client";

import { CONCESSION_KIND, REFUND_STATUS, type RefundOut, formatMoney, percentOf } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input } from "@schoolos/ui";
import Link from "next/link";
import { useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { DecideButtons, FormDialog, StateBadge } from "@/components/fees/common";
import { ConcessionForm } from "@/components/fees/forms";
import { formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function ApprovalsPage() {
  const { can } = useSession();
  const approve = can("fees.approve");
  const { data, error, reload } = useAsync(
    () =>
      Promise.all([api.fees.concessions(), api.fees.adjustments(), api.fees.refunds()]).then(([concessions, adjustments, refunds]) => ({
        concessions,
        adjustments,
        refunds,
      })),
    [],
  );
  const [done, setDone] = useState<string | null>(null);
  const decided = (message: string) => {
    setDone(message);
    reload();
  };
  return (
    <RequirePermission permission="fees.manage">
      <PageHeader
        title="Approvals"
        description={
          approve
            ? "Anything that reduces what a family owes, or gives money back, waits here until you decide."
            : "What you asked for and what was decided. An administrator approves these."
        }
        actions={
          <FormDialog label="Request a concession" title="Request a concession">
            {(close) => (
              <ConcessionForm
                onDone={() => {
                  close();
                  decided("The request was sent for approval.");
                }}
              />
            )}
          </FormDialog>
        }
      />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {done ? (
        <Callout tone="success" className="mb-4">
          {done}
        </Callout>
      ) : null}
      {data ? (
        <div className="grid gap-6">
          <Section title="Concessions" empty="No concession requests.">
            {sorted(data.concessions, (c) => c.status === "pending").map((c) => (
              <Item
                key={c.id}
                student={c}
                pending={c.status === "pending"}
                what={`${CONCESSION_KIND[c.kind]}: ${c.percent_bp ? percentOf(c.percent_bp) : `${formatMoney(c.amount_minor)} per invoice`} on ${c.head_name ?? "all fees"}`}
                detail={`${formatDay(c.starts_on)} to ${formatDay(c.ends_on)}`}
                row={c}
                status={
                  <Badge tone={c.status === "approved" ? "success" : c.status === "pending" ? "warning" : "neutral"}>{c.status}</Badge>
                }
                actions={
                  approve && c.status === "pending" ? (
                    <DecideButtons
                      what={`${CONCESSION_KIND[c.kind]} concession for ${c.student_name}`}
                      onDecide={(ok, note) =>
                        api.fees
                          .decideConcession(c.id, { approve: ok, note })
                          .then(() => decided(`The concession for ${c.student_name} was ${ok ? "approved" : "rejected"}.`))
                      }
                    />
                  ) : null
                }
              />
            ))}
          </Section>
          <Section title="Waivers and credit notes" empty="No waivers or credit notes.">
            {sorted(data.adjustments, (a) => a.status === "pending").map((a) => (
              <Item
                key={a.id}
                student={a}
                pending={a.status === "pending"}
                what={`${a.kind === "waiver" ? "Waiver" : a.kind === "credit_note" ? "Credit note" : "Opening credit"} of ${formatMoney(a.amount_minor)}${a.invoice_number ? ` on ${a.invoice_number}` : ""}`}
                detail={a.number ?? undefined}
                row={a}
                status={
                  <Badge tone={a.status === "approved" ? "success" : a.status === "pending" ? "warning" : "neutral"}>{a.status}</Badge>
                }
                actions={
                  approve && a.status === "pending" ? (
                    <DecideButtons
                      what={`${formatMoney(a.amount_minor)} for ${a.student_name}`}
                      onDecide={(ok, note) =>
                        api.fees
                          .decideAdjustment(a.id, { approve: ok, note })
                          .then(() => decided(`The request for ${a.student_name} was ${ok ? "approved" : "rejected"}.`))
                      }
                    />
                  ) : null
                }
              />
            ))}
          </Section>
          <Section title="Refunds and reversals" empty="No refunds or reversals.">
            {sorted(data.refunds, (r) => r.status === "requested" || r.status === "failed" || r.status === "processing").map((r) => (
              <Item
                key={r.id}
                student={r}
                pending={r.status === "requested"}
                what={`${r.kind === "refund" ? "Refund" : "Reversal"} of ${formatMoney(r.amount_minor, r.currency)}`}
                detail={r.number ?? undefined}
                row={r}
                status={<StateBadge state={REFUND_STATUS[r.status]} />}
                actions={
                  approve && r.status === "requested" ? (
                    <DecideButtons
                      what={`${r.kind} of ${formatMoney(r.amount_minor, r.currency)} for ${r.student_name}`}
                      onDecide={(ok, note) =>
                        api.fees
                          .decideRefund(r.id, { approve: ok, note })
                          .then(() => decided(`The ${r.kind} for ${r.student_name} was ${ok ? "approved" : "rejected"}.`))
                      }
                    />
                  ) : approve && r.method === "gateway" && (r.status === "processing" || r.status === "failed") ? (
                    <FormDialog label="Settle by hand" title="Settle this refund by hand" size="sm">
                      {(close) => (
                        <Resolve
                          r={r}
                          onDone={() => {
                            close();
                            decided("The refund was settled.");
                          }}
                        />
                      )}
                    </FormDialog>
                  ) : null
                }
              />
            ))}
          </Section>
        </div>
      ) : null}
    </RequirePermission>
  );
}

/** Waiting ones first, otherwise newest first as the server sends them. */
function sorted<T>(items: T[], waiting: (t: T) => boolean): T[] {
  return [...items.filter(waiting), ...items.filter((i) => !waiting(i))];
}

function Section({ title, empty, children }: { title: string; empty: string; children: React.ReactNode[] }) {
  const [all, setAll] = useState(false);
  return (
    <Card>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-3">
        {children.length === 0 ? <p className="text-sm text-muted-foreground">{empty}</p> : null}
        <ul className="grid gap-3">{all ? children : children.slice(0, 10)}</ul>
        {children.length > 10 && !all ? (
          <Button variant="ghost" size="sm" className="justify-self-start" onClick={() => setAll(true)}>
            Show all {children.length}
          </Button>
        ) : null}
      </CardContent>
    </Card>
  );
}

interface Asked {
  reason: string;
  requested_by_name: string | null;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
}

function Item({
  student,
  what,
  detail,
  row,
  status,
  actions,
  pending,
}: {
  student: { student_id: string; student_name: string };
  what: string;
  detail?: string;
  row: Asked;
  status: React.ReactNode;
  actions: React.ReactNode;
  pending: boolean;
}) {
  return (
    <li
      className={`flex flex-wrap items-start justify-between gap-3 rounded-lg border p-4 text-sm ${pending ? "border-border-strong" : "border-border"}`}
    >
      <div className="min-w-0 flex-1">
        <p className="flex flex-wrap items-center gap-2">
          <Link className="font-semibold hover:underline" href={`/app/fees/accounts/${student.student_id}`}>
            {student.student_name}
          </Link>
          {status}
        </p>
        <p className="font-medium">
          {what}
          {detail ? <span className="font-normal text-muted-foreground"> · {detail}</span> : null}
        </p>
        <p>{row.reason}</p>
        <p className="text-muted-foreground">
          Asked by {row.requested_by_name ?? "the system"}, {formatDateTime(row.requested_at)}
          {row.decided_at ? `. Decided by ${row.decided_by_name ?? "the system"}, ${formatDateTime(row.decided_at)}` : ""}
          {row.decision_note ? `: ${row.decision_note}` : ""}
        </p>
      </div>
      {actions}
    </li>
  );
}

/** When the provider can't say what became of a refund, an administrator checks its dashboard and records it. */
function Resolve({ r, onDone }: { r: RefundOut; onDone: () => void }) {
  const [reference, setReference] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  const send = (approve: boolean) =>
    void run(approve ? "yes" : "no", () =>
      api.fees.resolveRefund(r.id, { approve, note: note.trim(), reference: reference.trim() || null }).then(onDone),
    );
  return (
    <div className="grid gap-4">
      <p className="text-sm">Look the refund up in your payment provider&apos;s dashboard first, then record what it shows.</p>
      <Field label="Provider's refund number">
        <Input maxLength={80} value={reference} onChange={(e) => setReference(e.target.value)} />
      </Field>
      <Field label="What you found" required>
        <Input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ActionError error={error} />
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" loading={busy === "no"} disabled={note.trim().length < 3} onClick={() => send(false)}>
          The money was not returned
        </Button>
        <Button loading={busy === "yes"} disabled={note.trim().length < 3 || !reference.trim()} onClick={() => send(true)}>
          The money was returned
        </Button>
      </div>
    </div>
  );
}
