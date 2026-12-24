"use client";

import { CONCESSION_KIND, formatMoney, percentOf } from "@schoolos/types";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle } from "@schoolos/ui";
import { Download } from "lucide-react";
import Link from "next/link";
import { use } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { FormDialog, InvoiceBadge, Money } from "@/components/fees/common";
import { AdjustmentForm } from "@/components/fees/forms";
import { ConfirmAction, formatDay } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function InvoicePage({ params }: { params: Promise<{ id: string }> }) {
  return (
    <RequirePermission permission={["fees.manage", "fees.read.linked_children"]}>
      <InvoiceView id={use(params).id} />
    </RequirePermission>
  );
}

function InvoiceView({ id }: { id: string }) {
  const { can } = useSession();
  const office = can("fees.manage");
  const { data: d, error, reload } = useAsync(() => (office ? api.fees.invoice(id) : api.family.invoice(id)), [id, office]);
  const { busy, error: failed, run } = useAction();
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!d) return <LoadingRows />;
  const i = d.invoice;
  const cur = i.currency;
  const live = i.status !== "cancelled" && i.status !== "draft";
  return (
    <>
      <PageHeader
        title={i.title}
        description={
          <>
            {i.number ? `Invoice ${i.number}` : "Draft invoice"} for{" "}
            {office ? (
              <Link className="font-medium underline" href={`/app/fees/accounts/${i.student_id}`}>
                {i.student_name}
              </Link>
            ) : (
              i.student_name
            )}
            {i.section_label ? `, ${i.section_label}` : ""}
          </>
        }
        actions={
          <>
            {i.number ? (
              <Button asChild variant="secondary">
                <a href={api.fees.documentUrl("invoices", i.id)} download>
                  <Download aria-hidden /> Download PDF
                </a>
              </Button>
            ) : null}
            {!office && i.outstanding_minor > 0 && live ? (
              <Button asChild>
                <Link href={`/app/fees?student=${i.student_id}`}>Pay</Link>
              </Button>
            ) : null}
            {office && i.status === "draft" ? (
              <ConfirmAction
                label="Issue"
                title="Issue this invoice?"
                description="It gets its number, becomes due and can no longer be edited."
                confirmLabel="Issue"
                variant="primary"
                size="md"
                onConfirm={() => api.fees.issue([i.id]).then(reload)}
              />
            ) : null}
            {office && live && i.outstanding_minor > 0 ? (
              <FormDialog
                label="Waive or credit"
                title={`Reduce ${i.number}`}
                description="An administrator approves it. The invoice itself stays as it was issued."
              >
                {(done) => (
                  <AdjustmentForm
                    invoice={i}
                    onDone={() => {
                      done();
                      reload();
                    }}
                  />
                )}
              </FormDialog>
            ) : null}
            {office && i.status !== "cancelled" && i.paid_minor === 0 ? (
              <ConfirmAction
                label="Cancel invoice"
                title="Cancel this invoice?"
                description="It stays in the records as cancelled, with your reason. The student no longer owes it."
                confirmLabel="Cancel invoice"
                reason="required"
                danger
                size="md"
                onConfirm={(r) => api.fees.cancelInvoice(i.id, r).then(reload)}
              />
            ) : null}
          </>
        }
      />
      <div className="grid gap-6">
        <ActionError error={failed} />
        {i.status === "cancelled" ? (
          <Callout tone="warning" title={`Cancelled on ${formatDate(d.cancelled_at)}`}>
            {office ? d.cancel_reason : "Nothing is due on this invoice."}
          </Callout>
        ) : null}
        <Card>
          <CardContent className="grid gap-4 pt-6 text-sm sm:grid-cols-2 lg:grid-cols-4">
            <Fact label="Status">
              <InvoiceBadge status={i.status} />
            </Fact>
            <Fact label="Issued">{formatDay(i.issue_on)}</Fact>
            <Fact label="Due">{formatDay(i.due_on)}</Fact>
            <Fact label="Academic year">
              {d.academic_year}
              {d.plan ? <span className="block text-muted-foreground">{d.plan}</span> : null}
            </Fact>
          </CardContent>
        </Card>
        <Table caption="What was charged" head={["Fee", "Amount", "Concession", d.tax_label, "Total"]}>
          {d.lines.map((l) => (
            <Row key={l.position}>
              <Cell>
                <span className="font-medium">{l.description}</span>
                {l.concessions.map((c) => (
                  <span key={c.concession_id} className="block text-xs text-muted-foreground">
                    {CONCESSION_KIND[c.kind]} concession: {formatMoney(c.amount_minor, cur)}
                  </span>
                ))}
              </Cell>
              <Cell>
                <Money minor={l.gross_minor} currency={cur} />
              </Cell>
              <Cell>{l.concession_minor ? <Money minor={-l.concession_minor} currency={cur} /> : "—"}</Cell>
              <Cell>
                {l.tax_minor ? (
                  <>
                    <Money minor={l.tax_minor} currency={cur} />{" "}
                    <span className="text-xs text-muted-foreground">{percentOf(l.tax_rate_bp)}</span>
                  </>
                ) : (
                  "—"
                )}
              </Cell>
              <Cell>
                <Money minor={l.total_minor} currency={cur} className="font-medium" />
              </Cell>
            </Row>
          ))}
        </Table>
        <dl className="ml-auto grid w-full max-w-sm gap-1.5 text-sm">
          {(
            [
              ["Total", i.total_minor],
              ["Paid", -i.paid_minor],
              ["Credited", -i.credited_minor],
            ] as const
          ).map(([label, n]) =>
            n ? (
              <div key={label} className="flex justify-between">
                <dt className="text-muted-foreground">{label}</dt>
                <dd>
                  <Money minor={n} currency={cur} />
                </dd>
              </div>
            ) : null,
          )}
          <div className="flex justify-between border-t border-border pt-1.5 text-base font-semibold">
            <dt>Still to pay</dt>
            <dd>
              <Money minor={i.outstanding_minor} currency={cur} />
            </dd>
          </div>
        </dl>
        {d.note ? <p className="text-sm text-muted-foreground">{d.note}</p> : null}
        {d.entries.length ? (
          <Card>
            <CardHeader>
              <CardTitle>Payments and credits on this invoice</CardTitle>
            </CardHeader>
            <CardContent>
              <ul className="grid gap-2 text-sm">
                {d.entries.map((e, n) => (
                  <li key={n} className="flex justify-between gap-3">
                    <span>
                      {e.label} <span className="text-muted-foreground">{formatDate(e.at)}</span>
                    </span>
                    <Money minor={e.amount_minor} currency={cur} />
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        ) : null}
        {office && live && i.outstanding_minor > 0 ? (
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              className="size-4"
              checked={i.reminders_paused}
              disabled={busy === "pause"}
              onChange={(e) => void run("pause", () => api.fees.pauseReminders(i.id, e.target.checked).then(reload))}
            />
            Pause reminders for this invoice, for example while the family and the school are talking
          </label>
        ) : null}
      </div>
    </>
  );
}

const Fact = ({ label, children }: { label: string; children: React.ReactNode }) => (
  <div>
    <p className="text-muted-foreground">{label}</p>
    <div className="font-medium">{children}</div>
  </div>
);
