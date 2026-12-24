"use client";

import {
  ORDER_STATUS,
  PAYMENT_STATUS,
  type PaymentMethod,
  type PaymentStatus,
  type PaymentDetail,
  REFUND_STATUS,
  type GatewayCheck,
  formatMoney,
} from "@schoolos/types";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input, Segmented } from "@schoolos/ui";
import { Download, Receipt } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { FormDialog, Money, StateBadge, useDebounced } from "@/components/fees/common";
import { METHOD, RecordPayment, RefundForm } from "@/components/fees/forms";
import { ConfirmAction, Select, formatDay } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime, roleLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export default function PaymentsPage() {
  return (
    <RequirePermission permission="fees.record_payments">
      <Suspense fallback={<LoadingRows />}>
        <Payments />
      </Suspense>
    </RequirePermission>
  );
}

function Payments() {
  const params = useSearchParams();
  const router = useRouter();
  const id = params.get("id");
  const view = params.get("view") === "online" ? "online" : "all";
  return (
    <>
      <PageHeader
        title="Payments"
        description="Every payment, however it was made. A confirmed payment can't be edited: give money back or reverse it instead."
        actions={
          <FormDialog label="Record payment" title="Record a payment" variant="primary">
            {(done) => (
              <RecordPayment
                onDone={(p) => {
                  done();
                  router.push(`/app/fees/payments?id=${p.payment.id}`);
                }}
              />
            )}
          </FormDialog>
        }
      />
      {id ? (
        <Detail key={id} id={id} onBack={() => router.push("/app/fees/payments")} />
      ) : (
        <>
          <Segmented
            aria-label="Which payments"
            className="mb-4"
            value={view}
            onValueChange={(v) => router.replace(v === "online" ? "/app/fees/payments?view=online" : "/app/fees/payments")}
            options={[
              { value: "all", label: "All payments" },
              { value: "online", label: "Online checkouts" },
            ]}
          />
          {view === "online" ? <Online /> : <List status={(params.get("status") ?? "") as PaymentStatus | ""} />}
        </>
      )}
    </>
  );
}

function List({ status: first }: { status: PaymentStatus | "" }) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const [f, setF] = useState({ status: first, method: "" as PaymentMethod | "", from: "", to: "", page: 1 });
  const change = (next: Partial<typeof f>) => setF({ ...f, page: 1, ...next });
  const { data, error, reload } = useAsync(
    () => api.fees.payments({ ...f, status: f.status || undefined, method: f.method || undefined, q: term }),
    [term, f],
  );
  return (
    <>
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-3 pt-6">
          <Field label="Search" className="min-w-48 flex-1">
            <Input
              type="search"
              placeholder="Student, receipt number or reference"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                change({});
              }}
            />
          </Field>
          <Field label="Status" className="min-w-40">
            <Select value={f.status} onChange={(v) => change({ status: v as PaymentStatus | "" })}>
              <option value="">All</option>
              {Object.entries(PAYMENT_STATUS).map(([k, [label]]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="How" className="min-w-36">
            <Select value={f.method} onChange={(v) => change({ method: v as PaymentMethod | "" })}>
              <option value="">All</option>
              {Object.entries({ ...METHOD, gateway: "Online" }).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <Field label="From">
            <Input type="date" value={f.from} onChange={(e) => change({ from: e.target.value })} />
          </Field>
          <Field label="To">
            <Input type="date" value={f.to} onChange={(e) => change({ to: e.target.value })} />
          </Field>
        </CardContent>
      </Card>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {data?.items.length === 0 ? (
        <EmptyState icon={<Receipt />} title="No payments match" description="Change the filters, or record a payment." />
      ) : null}
      {data?.items.length ? (
        <Table caption="Payments" head={["Receipt", "Student", "Date", "Amount", "How", "Status"]}>
          {data.items.map((p) => (
            <Row key={p.id}>
              <Cell>
                <Link className="font-medium hover:underline" href={`/app/fees/payments?id=${p.id}`}>
                  {p.receipt_number ?? "Details"}
                </Link>
              </Cell>
              <Cell>
                {p.student_name}
                <span className="block text-xs text-muted-foreground">{p.admission_number}</span>
              </Cell>
              <Cell className="whitespace-nowrap">{formatDay(p.received_on)}</Cell>
              <Cell>
                <Money minor={p.amount_minor} currency={p.currency} />
                {p.refunded_minor ? (
                  <span className="block text-xs text-muted-foreground">{formatMoney(p.refunded_minor, p.currency)} returned</span>
                ) : null}
              </Cell>
              <Cell>{p.method_label}</Cell>
              <Cell>
                <StateBadge state={PAYMENT_STATUS[p.status]} />
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => setF({ ...f, page })} /> : null}
    </>
  );
}

function Detail({ id, onBack }: { id: string; onBack: () => void }) {
  const loaded = useAsync(() => api.fees.payment(id), [id]);
  const [changed, setChanged] = useState<PaymentDetail | null>(null);
  const d = changed ?? loaded.data;
  if (loaded.error) return <LoadError error={loaded.error} onRetry={loaded.reload} />;
  if (!d) return <LoadingRows />;
  const p = d.payment;
  const refresh = () => {
    setChanged(null);
    loaded.reload();
  };
  const settle = (outcome: "confirmed" | "failed") => (reason: string) =>
    api.fees.settlePayment(p.id, { outcome, reason: reason || null }).then(setChanged);
  return (
    <div className="grid gap-6">
      <Button variant="ghost" size="sm" className="justify-self-start" onClick={onBack}>
        ← All payments
      </Button>
      <Card>
        <CardHeader className="flex-row flex-wrap items-center justify-between gap-3">
          <CardTitle className="flex flex-wrap items-center gap-3">
            <Money minor={p.amount_minor} currency={p.currency} /> <StateBadge state={PAYMENT_STATUS[p.status]} />
          </CardTitle>
          <div className="flex flex-wrap gap-2">
            {p.receipt_id ? (
              <Button asChild>
                <a href={api.fees.documentUrl("receipts", p.receipt_id)} download>
                  <Download aria-hidden /> Receipt {p.receipt_number}
                </a>
              </Button>
            ) : null}
            {p.status === "pending" && p.source === "manual" ? (
              <>
                <ConfirmAction
                  label="Money arrived"
                  title="Confirm that the bank credited it?"
                  description="The dues are credited and a receipt is made. This can't be undone, only reversed."
                  confirmLabel="Confirm payment"
                  variant="primary"
                  size="md"
                  onConfirm={settle("confirmed")}
                />
                <ConfirmAction
                  label="Didn't arrive"
                  title="Mark as failed?"
                  description="For example a returned cheque. Nothing is credited."
                  confirmLabel="Mark as failed"
                  reason="required"
                  danger
                  size="md"
                  onConfirm={settle("failed")}
                />
              </>
            ) : null}
            {d.refundable_minor > 0 && p.status === "confirmed" ? (
              <FormDialog label="Refund or reverse" title={`Payment of ${formatMoney(p.amount_minor, p.currency)}`}>
                {(done) => (
                  <RefundForm
                    payment={d}
                    onDone={() => {
                      done();
                      refresh();
                    }}
                  />
                )}
              </FormDialog>
            ) : null}
          </div>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2 lg:grid-cols-3">
            {(
              [
                [
                  "Student",
                  <Link
                    key="s"
                    className="underline"
                    href={`/app/fees/accounts/${p.student_id}`}
                  >{`${p.student_name} (${p.admission_number})`}</Link>,
                ],
                ["How", p.method_label],
                ["Received on", formatDay(p.received_on)],
                ["Reference", p.reference ?? d.provider_payment_id],
                ["Bank", d.bank_name],
                ["Cheque date", d.instrument_date ? formatDay(d.instrument_date) : null],
                [
                  "Recorded",
                  `${formatDateTime(d.recorded_at)}${d.recorded_by_name ? ` by ${d.recorded_by_name}` : ""}${d.recorded_role ? ` (${roleLabel(d.recorded_role)})` : ""}`,
                ],
                [
                  "Confirmed",
                  d.confirmed_at
                    ? `${formatDateTime(d.confirmed_at)}${d.confirmed_by_name ? ` by ${d.confirmed_by_name}` : d.provider ? " by the payment provider" : ""}`
                    : null,
                ],
                ["Why it failed", p.failure_reason],
                ["Note", d.note],
              ] as [string, React.ReactNode][]
            ).map(([label, value]) =>
              value ? (
                <div key={label}>
                  <dt className="text-muted-foreground">{label}</dt>
                  <dd className="break-words font-medium">{value}</dd>
                </div>
              ) : null,
            )}
          </dl>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>What it paid for</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-2 text-sm">
          {d.allocations.map((a) => (
            <p key={a.invoice_id} className="flex justify-between gap-3">
              <Link className="hover:underline" href={`/app/fees/invoices/${a.invoice_id}`}>
                {a.invoice_number} · {a.title}
              </Link>
              <Money minor={a.amount_minor} currency={p.currency} />
            </p>
          ))}
          {d.credit_minor ? (
            <p className="flex justify-between gap-3">
              <span>Kept in advance</span> <Money minor={d.credit_minor} currency={p.currency} />
            </p>
          ) : null}
          {!d.allocations.length && !d.credit_minor ? <p className="text-muted-foreground">Nothing is credited.</p> : null}
        </CardContent>
      </Card>
      {d.refunds.length ? (
        <Card>
          <CardHeader>
            <CardTitle>Refunds and reversals</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-3 text-sm">
            {d.refunds.map((r) => (
              <div key={r.id} className="flex flex-wrap items-center justify-between gap-2">
                <span>
                  {r.kind === "refund" ? "Refund" : "Reversal"} of {formatMoney(r.amount_minor, r.currency)} · {r.reason}
                </span>
                <span className="flex items-center gap-3">
                  <StateBadge state={REFUND_STATUS[r.status]} />
                  {r.receipt_id ? (
                    <a className="font-medium text-primary underline" href={api.fees.documentUrl("receipts", r.receipt_id)} download>
                      {r.number}
                    </a>
                  ) : null}
                </span>
              </div>
            ))}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}

/** Checkouts and what the provider said about them. */
function Online() {
  const { can } = useSession();
  const { data, error, reload } = useAsync(() => api.fees.orders(), []);
  const [check, setCheck] = useState<GatewayCheck | null>(null);
  const { busy, error: failed, run } = useAction();
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  return (
    <div className="grid gap-6">
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="secondary"
          loading={busy === "compare"}
          onClick={() =>
            void run("compare", () =>
              api.fees.compareOrders().then((r) => {
                setCheck(r);
                reload();
              }),
            )
          }
        >
          Compare with the provider
        </Button>
        <span className="text-sm text-muted-foreground">
          Asks the provider about every recent checkout, in case a message from it was lost.
        </span>
      </div>
      <ActionError error={failed} />
      {check ? (
        <Callout tone={check.problems.length || check.unreachable ? "warning" : "success"} title={`${check.checked} checked`}>
          {check.confirmed_now} newly confirmed, {check.closed_now} closed, {check.unreachable} couldn&apos;t be reached.
          {check.problems.map((p) => (
            <span key={p} className="block">
              {p}
            </span>
          ))}
        </Callout>
      ) : null}
      {data.orders.length === 0 ? (
        <EmptyState icon={<Receipt />} title="No online checkouts" description="They appear here when a family starts to pay online." />
      ) : (
        <Table caption="Online checkouts" head={["Started", "Student", "Amount", "Provider's number", "Status", ""]}>
          {data.orders.map((o) => (
            <Row key={o.id}>
              <Cell className="whitespace-nowrap">{formatDateTime(o.created_at)}</Cell>
              <Cell>{o.student_name}</Cell>
              <Cell>
                <Money minor={o.amount_minor} />
              </Cell>
              <Cell className="font-mono text-xs">{o.provider_order_id ?? "—"}</Cell>
              <Cell>
                <StateBadge state={ORDER_STATUS[o.status]} />
                {o.failure_code ? <span className="block text-xs text-muted-foreground">{o.failure_code.replace(/_/g, " ")}</span> : null}
              </Cell>
              <Cell>
                {o.status === "review" && can("fees.approve") ? (
                  <ConfirmAction
                    label="Accept"
                    title="Accept what the provider received?"
                    description="The provider reports a different amount than the one asked for. Accepting records the amount it really received."
                    confirmLabel="Accept"
                    onConfirm={() => api.fees.acceptOrder(o.id).then(reload)}
                  />
                ) : null}
              </Cell>
            </Row>
          ))}
        </Table>
      )}
      {data.events.length ? (
        <details>
          <summary className="cursor-pointer text-sm font-medium">Messages from the provider ({data.events.length})</summary>
          <div className="mt-3">
            <Table caption="Messages from the provider" head={["Received", "Message", "Result", "Times sent"]}>
              {data.events.map((e) => (
                <Row key={e.id}>
                  <Cell className="whitespace-nowrap">{formatDateTime(e.created_at)}</Cell>
                  <Cell>{e.event_type}</Cell>
                  <Cell>{e.outcome}</Cell>
                  <Cell>{e.deliveries}</Cell>
                </Row>
              ))}
            </Table>
          </div>
        </details>
      ) : null}
    </div>
  );
}
