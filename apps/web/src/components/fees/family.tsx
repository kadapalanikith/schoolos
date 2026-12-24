"use client";

import {
  type Child,
  type FamilyAccount,
  type InvoiceOut,
  PAYMENT_STATUS,
  REFUND_STATUS,
  formatMoney,
  parseAmount,
  plainAmount,
} from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Input } from "@schoolos/ui";
import { Download, Wallet } from "lucide-react";
import Link from "next/link";
import { useRef, useState } from "react";
import { ActionError, Cell, ForChild, Row, Table, useAction } from "@/components/academics/common";
import { Stat, formatDay } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { InvoiceBadge, Money, StateBadge } from "./common";

const OPEN = new Set(["issued", "partially_paid", "overdue"]);

export function FamilyFees() {
  return <ForChild>{(child) => <ChildAccount child={child} />}</ForChild>;
}

function ChildAccount({ child }: { child: Child }) {
  const { data: a, error, reload } = useAsync(() => api.family.account(child.student_id), [child.student_id]);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!a) return <LoadingRows />;
  const cur = a.summary.currency;
  return (
    <div className="grid gap-6">
      <div className="grid gap-4 sm:grid-cols-3">
        <Stat
          label="To pay"
          value={formatMoney(a.summary.outstanding_minor, cur)}
          detail={a.summary.next_due_on ? `Next due ${formatDay(a.summary.next_due_on)}` : "Nothing is due"}
        />
        <Stat label="Overdue" value={formatMoney(a.summary.overdue_minor, cur)} tone={a.summary.overdue_minor ? "danger" : undefined} />
        <Stat label="Paid in advance" value={formatMoney(a.summary.credit_minor, cur)} detail="Used for the next invoices" />
      </div>
      {a.open_order ? (
        <Callout tone="warning" title="A payment is not finished">
          {formatMoney(a.open_order.amount_minor, cur)} was started but isn&apos;t confirmed. If you have already paid, don&apos;t pay
          again: it appears here once the bank confirms it.{" "}
          <Link className="font-semibold text-primary underline" href={`/pay/return?order=${a.open_order.id}`}>
            Check its status
          </Link>
        </Callout>
      ) : null}
      <Pay a={a} onChanged={reload} />
      <Card>
        <CardHeader>
          <CardTitle>Payments and receipts</CardTitle>
        </CardHeader>
        <CardContent>
          {a.payments.length === 0 ? (
            <p className="text-sm text-muted-foreground">No payments yet.</p>
          ) : (
            <Table caption="Payments and receipts" head={["Date", "Amount", "How", "Status", "Receipt"]}>
              {a.payments.map((p) => (
                <Row key={p.id}>
                  <Cell>{formatDay(p.received_on)}</Cell>
                  <Cell>
                    <Money minor={p.amount_minor} currency={cur} />
                    {p.refunded_minor ? (
                      <span className="block text-xs text-muted-foreground">{formatMoney(p.refunded_minor, cur)} returned</span>
                    ) : null}
                  </Cell>
                  <Cell>{p.method_label}</Cell>
                  <Cell>
                    <StateBadge state={PAYMENT_STATUS[p.status]} />
                  </Cell>
                  <Cell>
                    {p.receipt_id ? (
                      <a
                        className="inline-flex items-center gap-1 font-medium text-primary underline"
                        href={api.fees.documentUrl("receipts", p.receipt_id)}
                        download
                      >
                        <Download className="size-4" aria-hidden /> {p.receipt_number}
                      </a>
                    ) : (
                      "—"
                    )}
                  </Cell>
                </Row>
              ))}
            </Table>
          )}
          {a.refunds.length ? (
            <>
              <h3 className="mb-2 mt-5 font-semibold">Refunds</h3>
              <ul className="grid gap-2 text-sm">
                {a.refunds.map((r) => (
                  <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border p-3">
                    <span>
                      <Money minor={r.amount_minor} currency={cur} /> · {formatDay(r.processed_on ?? r.requested_at.slice(0, 10))}
                    </span>
                    <span className="flex items-center gap-3">
                      <StateBadge state={REFUND_STATUS[r.status]} />
                      {r.receipt_id ? (
                        <a className="font-medium text-primary underline" href={api.fees.documentUrl("receipts", r.receipt_id)} download>
                          Refund receipt
                        </a>
                      ) : null}
                    </span>
                  </li>
                ))}
              </ul>
            </>
          ) : null}
        </CardContent>
      </Card>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Fee plan</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            {a.plans.length ? <p>{a.plans.join(", ")}</p> : <p className="text-muted-foreground">No fee plan has been set yet.</p>}
            {a.concessions.length ? (
              <p className="flex flex-wrap gap-2">
                {a.concessions.map((c) => (
                  <Badge key={c} tone="success">
                    {c}
                  </Badge>
                ))}
              </p>
            ) : null}
            {a.upcoming.length ? (
              <ul className="grid gap-1">
                {a.upcoming.map((u, i) => (
                  <li key={i} className="flex justify-between gap-3">
                    <span>
                      {u.label} <span className="text-muted-foreground">due {formatDay(u.due_on)}</span>
                    </span>
                    <Money minor={u.amount_minor} currency={cur} />
                  </li>
                ))}
              </ul>
            ) : null}
            {a.upcoming.length ? <p className="text-xs text-muted-foreground">Before tax and concessions. Not billed yet.</p> : null}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Documents and questions</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-2">
            <Button asChild variant="secondary">
              <a href={api.fees.documentUrl("statements", child.student_id)} download>
                <Download aria-hidden /> Statement for this year
              </a>
            </Button>
            <Button asChild variant="secondary">
              <Link href={`/app/messages?new=fees&student=${child.student_id}`}>Ask the school office</Link>
            </Button>
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/** Choose what to pay. The server checks every amount again against its own records. */
function Pay({ a, onChanged }: { a: FamilyAccount; onChanged: () => void }) {
  const cur = a.summary.currency;
  const open = a.invoices.filter((i) => OPEN.has(i.status) && i.outstanding_minor > 0);
  const closed = a.invoices.filter((i) => !open.includes(i));
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const { busy, error, run } = useAction();
  // The same key is sent again if the request is repeated, so a second click can't start a second payment.
  const key = useRef<{ for: string; value: string } | null>(null);
  const allocations = open
    .filter((i) => i.id in chosen)
    .map((i) => ({ invoice: i, amount: a.allow_partial ? parseAmount(chosen[i.id] ?? "") : i.outstanding_minor }));
  const bad = allocations.some((x) => !x.amount || x.amount > x.invoice.outstanding_minor);
  const total = allocations.reduce((n, x) => n + (x.amount ?? 0), 0);
  const tooLittle = total > 0 && total < a.min_online_minor;
  const toggle = (i: InvoiceOut, on: boolean) =>
    setChosen((c) => {
      const next = { ...c };
      if (on) next[i.id] = plainAmount(i.outstanding_minor);
      else delete next[i.id];
      return next;
    });
  const pay = () => {
    const body = allocations.map((x) => ({ invoice_id: x.invoice.id, amount_minor: x.amount ?? 0 }));
    const what = JSON.stringify(body);
    if (key.current?.for !== what) key.current = { for: what, value: crypto.randomUUID() };
    void run("pay", () =>
      api.family.checkout({ student_id: a.student_id, allocations: body, client: "web", idempotency_key: key.current!.value }).then((o) => {
        if (o.checkout_url) window.location.assign(o.checkout_url);
        else onChanged();
      }),
    );
  };
  return (
    <Card>
      <CardHeader>
        <CardTitle>Invoices</CardTitle>
      </CardHeader>
      <CardContent className="grid gap-4">
        {a.invoices.length === 0 ? <EmptyState icon={<Wallet />} title="No invoices yet" description="New invoices appear here." /> : null}
        {a.test_mode && a.online_payments ? (
          <Callout tone="warning" title="Test payments">
            Online payment is in test mode. No real money is taken, and receipts are marked as tests.
          </Callout>
        ) : null}
        {open.length ? (
          <ul className="grid gap-2" aria-label="Invoices to pay">
            {open.map((i) => (
              <li key={i.id} className="flex flex-wrap items-center gap-3 rounded-lg border border-border p-3">
                {a.online_payments ? (
                  <input
                    type="checkbox"
                    className="size-5 accent-[var(--color-primary)]"
                    aria-label={`Pay ${i.title}`}
                    checked={i.id in chosen}
                    onChange={(e) => toggle(i, e.target.checked)}
                  />
                ) : null}
                <div className="min-w-40 flex-1">
                  <Link className="font-semibold hover:underline" href={`/app/fees/invoices/${i.id}`}>
                    {i.title}
                  </Link>
                  <p className="text-sm text-muted-foreground">
                    {i.number} · due {formatDay(i.due_on)}
                  </p>
                </div>
                <InvoiceBadge status={i.status} />
                <div className="text-right">
                  <Money minor={i.outstanding_minor} currency={cur} className="font-semibold" />
                  {i.outstanding_minor !== i.total_minor ? (
                    <p className="text-xs text-muted-foreground">of {formatMoney(i.total_minor, cur)}</p>
                  ) : null}
                </div>
                {i.id in chosen && a.allow_partial ? (
                  <Input
                    className="w-32 text-right"
                    inputMode="decimal"
                    aria-label={`Amount to pay for ${i.title}`}
                    aria-invalid={!parseAmount(chosen[i.id] ?? "") || (parseAmount(chosen[i.id] ?? "") ?? 0) > i.outstanding_minor}
                    value={chosen[i.id]}
                    onChange={(e) => setChosen({ ...chosen, [i.id]: e.target.value })}
                  />
                ) : null}
              </li>
            ))}
          </ul>
        ) : a.invoices.length ? (
          <Callout tone="success">Nothing is due. Thank you.</Callout>
        ) : null}
        {open.length && a.online_payments ? (
          <div className="flex flex-wrap items-center justify-end gap-3">
            {bad ? <p className="text-sm text-danger">An amount is missing or more than what is due.</p> : null}
            {tooLittle ? (
              <p className="text-sm text-danger">The smallest online payment is {formatMoney(a.min_online_minor, cur)}.</p>
            ) : null}
            <Button loading={busy === "pay"} disabled={!total || bad || tooLittle || !!a.open_order} onClick={pay}>
              {total ? `Pay ${formatMoney(total, cur)}` : "Choose what to pay"}
            </Button>
          </div>
        ) : open.length ? (
          <p className="text-sm text-muted-foreground">
            Your school doesn&apos;t take online payments here. Please pay at the school office.
          </p>
        ) : null}
        <ActionError error={error} />
        {closed.length ? (
          <details>
            <summary className="cursor-pointer text-sm font-medium">Earlier invoices ({closed.length})</summary>
            <ul className="mt-2 grid gap-2 text-sm">
              {closed.map((i) => (
                <li key={i.id} className="flex flex-wrap items-center justify-between gap-2">
                  <Link className="hover:underline" href={`/app/fees/invoices/${i.id}`}>
                    {i.title} <span className="text-muted-foreground">{i.number}</span>
                  </Link>
                  <span className="flex items-center gap-3">
                    <Money minor={i.total_minor} currency={cur} /> <InvoiceBadge status={i.status} />
                  </span>
                </li>
              ))}
            </ul>
          </details>
        ) : null}
      </CardContent>
    </Card>
  );
}
