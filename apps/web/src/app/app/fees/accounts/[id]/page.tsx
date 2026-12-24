"use client";

import { type AccountRow, CONCESSION_KIND, PAYMENT_STATUS, type StudentAccount, formatMoney, percentOf } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field } from "@schoolos/ui";
import { Download } from "lucide-react";
import Link from "next/link";
import { use, useState } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { AmountField, FormDialog, InvoiceBadge, Money, StateBadge, positive } from "@/components/fees/common";
import { ChangePlan, ConcessionForm, IndividualInvoice, RecordPayment } from "@/components/fees/forms";
import { ConfirmAction, Select, Stat, formatDay, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";
import { Input } from "@schoolos/ui";

const SOURCE = { staff: "Office", gateway: "Online", system: "Automatic" } as const;

export default function AccountPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const { can } = useSession();
  const { data: a, error, reload } = useAsync(() => api.fees.account(id), [id]);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!a) return <LoadingRows />;
  const cur = a.summary.currency;
  const student: AccountRow = {
    student_id: a.student_id,
    student_name: a.student_name,
    admission_number: a.admission_number,
    section_label: a.section_label,
    plans: 0,
    balance_minor: 0,
    overdue_minor: 0,
  };
  const finish = (done: () => void) => () => {
    done();
    reload();
  };
  return (
    <RequirePermission permission="fees.manage">
      <PageHeader
        title={a.student_name}
        description={`${a.admission_number}${a.section_label ? ` · ${a.section_label}` : ""}`}
        actions={
          <>
            <FormDialog label="Record payment" title={`Payment for ${a.student_name}`} variant="primary">
              {(done) => <RecordPayment student={student} onDone={finish(done)} />}
            </FormDialog>
            <FormDialog label="New invoice" title={`Invoice for ${a.student_name}`}>
              {(done) => <IndividualInvoice student={student} onDone={finish(done)} />}
            </FormDialog>
            <Button asChild variant="secondary">
              <a href={api.fees.documentUrl("statements", a.student_id)} download>
                <Download aria-hidden /> Statement
              </a>
            </Button>
          </>
        }
      />
      <div className="grid gap-6">
        <div className="grid gap-4 sm:grid-cols-3">
          <Stat
            label="To pay"
            value={formatMoney(a.summary.outstanding_minor, cur)}
            detail={a.summary.next_due_on ? `Next due ${formatDay(a.summary.next_due_on)}` : undefined}
          />
          <Stat label="Overdue" value={formatMoney(a.summary.overdue_minor, cur)} tone={a.summary.overdue_minor ? "danger" : undefined} />
          <Stat label="Paid in advance" value={formatMoney(a.summary.credit_minor, cur)} />
        </div>
        <div className="grid gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
              <CardTitle>Fee plans</CardTitle>
              <FormDialog label="Change" title="Change the fee plan" size="sm">
                {(done) => <ChangePlan account={a} onDone={finish(done)} />}
              </FormDialog>
            </CardHeader>
            <CardContent className="grid gap-3 text-sm">
              {a.assignments.length === 0 ? <Callout tone="warning">No plan: this student isn&apos;t billed automatically.</Callout> : null}
              {a.assignments.map((p) => (
                <div key={p.id}>
                  <p className="flex flex-wrap items-center gap-2 font-medium">
                    {p.plan_name}{" "}
                    <Badge tone={p.status === "active" ? "success" : "neutral"}>{p.status === "active" ? "Running" : "Ended"}</Badge>
                  </p>
                  <p className="text-muted-foreground">
                    {p.academic_year}, from {formatDay(p.starts_on)}
                    {p.ended_on ? ` to ${formatDay(p.ended_on)}` : ""}
                    {p.assigned_by_name ? ` · by ${p.assigned_by_name}` : ""}
                    {p.end_reason ? ` · ${p.end_reason}` : ""}
                  </p>
                </div>
              ))}
              <Categories a={a} onDone={reload} />
            </CardContent>
          </Card>
          <Card>
            <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
              <CardTitle>Concessions</CardTitle>
              <FormDialog label="Request" title={`Concession for ${a.student_name}`} size="sm">
                {(done) => <ConcessionForm student={student} onDone={finish(done)} />}
              </FormDialog>
            </CardHeader>
            <CardContent className="grid gap-3 text-sm">
              {a.concessions.length === 0 ? <p className="text-muted-foreground">None.</p> : null}
              {a.concessions.map((c) => (
                <div key={c.id} className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <p className="flex flex-wrap items-center gap-2 font-medium">
                      {CONCESSION_KIND[c.kind]}: {c.percent_bp ? percentOf(c.percent_bp) : formatMoney(c.amount_minor, cur)} on{" "}
                      {c.head_name ?? "all fees"}
                      <Badge tone={c.status === "approved" ? "success" : c.status === "pending" ? "warning" : "neutral"}>{c.status}</Badge>
                    </p>
                    <p className="text-muted-foreground">
                      {formatDay(c.starts_on)} to {formatDay(c.ends_on)} · {c.reason}
                    </p>
                  </div>
                  {c.status === "approved" ? (
                    <span className="flex gap-2">
                      <Button asChild size="sm" variant="ghost">
                        <a
                          href={api.fees.documentUrl("concessions", c.id)}
                          download
                          aria-label={`Download the ${CONCESSION_KIND[c.kind]} approval`}
                        >
                          <Download aria-hidden />
                        </a>
                      </Button>
                      {can("fees.approve") ? (
                        <ConfirmAction
                          label="End"
                          title="End this concession?"
                          description="Later invoices won't have it. Invoices already issued keep it."
                          confirmLabel="End concession"
                          reason="required"
                          danger
                          onConfirm={(r) => api.fees.revokeConcession(c.id, r).then(reload)}
                        />
                      ) : null}
                    </span>
                  ) : null}
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
        <Card>
          <CardHeader>
            <CardTitle>Invoices</CardTitle>
          </CardHeader>
          <CardContent>
            {a.invoices.length === 0 ? (
              <p className="text-sm text-muted-foreground">No invoices yet.</p>
            ) : (
              <Table caption="Invoices" head={["Invoice", "Due", "Total", "Still to pay", "Status"]}>
                {a.invoices.map((i) => (
                  <Row key={i.id}>
                    <Cell>
                      <Link className="font-medium hover:underline" href={`/app/fees/invoices/${i.id}`}>
                        {i.title}
                      </Link>
                      <span className="block text-xs text-muted-foreground">{i.number ?? "Not numbered yet"}</span>
                    </Cell>
                    <Cell>{formatDay(i.due_on)}</Cell>
                    <Cell>
                      <Money minor={i.total_minor} currency={cur} />
                    </Cell>
                    <Cell>
                      <Money minor={i.outstanding_minor} currency={cur} />
                    </Cell>
                    <Cell>
                      <InvoiceBadge status={i.status} />
                    </Cell>
                  </Row>
                ))}
              </Table>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Payments</CardTitle>
          </CardHeader>
          <CardContent>
            {a.payments.length === 0 ? (
              <p className="text-sm text-muted-foreground">No payments yet.</p>
            ) : (
              <Table caption="Payments" head={["Date", "Amount", "How", "Receipt", "Status"]}>
                {a.payments.map((p) => (
                  <Row key={p.id}>
                    <Cell>{formatDay(p.received_on)}</Cell>
                    <Cell>
                      <Money minor={p.amount_minor} currency={cur} />
                    </Cell>
                    <Cell>{p.method_label}</Cell>
                    <Cell>
                      <Link className="hover:underline" href={`/app/fees/payments?id=${p.id}`}>
                        {p.receipt_number ?? "Details"}
                      </Link>
                    </Cell>
                    <Cell>
                      <StateBadge state={PAYMENT_STATUS[p.status]} />
                    </Cell>
                  </Row>
                ))}
              </Table>
            )}
          </CardContent>
        </Card>
        <Card>
          <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
            <CardTitle>Ledger</CardTitle>
            {can("fees.approve") ? (
              <FormDialog label="Opening balance" title="Dues from before SchoolOS" size="sm">
                {(done) => <OpeningBalance a={a} onDone={finish(done)} />}
              </FormDialog>
            ) : null}
          </CardHeader>
          <CardContent>
            <p className="mb-3 text-sm text-muted-foreground">
              Every entry that changed the balance. Entries are never edited or removed: a correction is a new entry.
            </p>
            {a.ledger.length === 0 ? (
              <p className="text-sm text-muted-foreground">No entries yet.</p>
            ) : (
              <Table caption="Ledger" head={["Date", "Entry", "From", "Charged", "Credited", "Balance"]}>
                {a.ledger.map((l) => (
                  <Row key={l.id}>
                    <Cell className="whitespace-nowrap">{formatDay(l.occurred_on)}</Cell>
                    <Cell>{l.description}</Cell>
                    <Cell>{SOURCE[l.source]}</Cell>
                    <Cell>{l.amount_minor > 0 ? <Money minor={l.amount_minor} currency={cur} /> : ""}</Cell>
                    <Cell>{l.amount_minor < 0 ? <Money minor={-l.amount_minor} currency={cur} /> : ""}</Cell>
                    <Cell>
                      <Money minor={l.balance_minor} currency={cur} className="font-medium" />
                    </Cell>
                  </Row>
                ))}
              </Table>
            )}
          </CardContent>
        </Card>
      </div>
    </RequirePermission>
  );
}

/** Which of the school's own categories the student is in: plans can depend on them. */
function Categories({ a, onDone }: { a: StudentAccount; onDone: () => void }) {
  const settings = useAsync(() => api.fees.settings(), []);
  const { error, run } = useAction();
  const s = settings.data;
  if (!s || (!s.student_categories.length && !s.admission_categories.length)) return null;
  const save = (change: { student_category?: string; admission_category?: string }) =>
    void run("save", () =>
      api.fees
        .setCategories(a.student_id, {
          student_category: (change.student_category ?? a.student_category) || null,
          admission_category: (change.admission_category ?? a.admission_category) || null,
        })
        .then(onDone),
    );
  return (
    <div className="grid gap-3 border-t border-border pt-3 sm:grid-cols-2">
      {(
        [
          ["Student category", "student_category", s.student_categories, a.student_category],
          ["Admission category", "admission_category", s.admission_categories, a.admission_category],
        ] as const
      ).map(([label, key, options, value]) =>
        options.length ? (
          <Field key={key} label={label}>
            <Select value={value ?? ""} onChange={(v) => save({ [key]: v })}>
              <option value="">Not set</option>
              {options.map((o) => (
                <option key={o}>{o}</option>
              ))}
            </Select>
          </Field>
        ) : null,
      )}
      <ActionError error={error} />
    </div>
  );
}

function OpeningBalance({ a, onDone }: { a: StudentAccount; onDone: () => void }) {
  const ctx = useSchoolContext();
  const [f, setF] = useState({ amount: "", due: "", note: "" });
  const { busy, error, run } = useAction();
  const n = positive(f.amount);
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!n) return;
        void run("save", () =>
          api.fees.openingBalance({ student_id: a.student_id, amount_minor: n, due_on: f.due, note: f.note.trim() }).then(onDone),
        );
      }}
    >
      <AmountField label="Amount still owed" required value={f.amount} onChange={(v) => setF({ ...f, amount: v })} />
      <Field label="Due" required>
        <Input type="date" min={ctx.data?.today} value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />
      </Field>
      <Field label="Where this figure comes from" required>
        <Input maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={!n || !f.due || f.note.trim().length < 3}>
        Add opening balance
      </Button>
    </form>
  );
}
