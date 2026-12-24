"use client";

import {
  type AccountRow,
  type AdjustmentKind,
  CONCESSION_KIND,
  type ConcessionKind,
  type FeePlanOut,
  type InvoiceOut,
  type ManualMethod,
  type PaymentDetail,
  type StudentAccount,
  formatMoney,
  plainAmount,
} from "@schoolos/types";
import { Button, Callout, Field, Input, Textarea } from "@schoolos/ui";
import { useRef, useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { Select, formatDay, useSchoolContext } from "@/components/ops/common";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { AmountField, StudentPicker, positive } from "./common";

export const METHOD: Record<ManualMethod, string> = {
  cash: "Cash",
  upi: "UPI",
  bank_transfer: "Bank transfer",
  cheque: "Cheque",
  card: "Card machine",
  other: "Other",
};
const OPEN = new Set(["issued", "partially_paid", "overdue"]);
export const openInvoices = (list: InvoiceOut[]) => list.filter((i) => OPEN.has(i.status) && i.outstanding_minor > 0);

/** Money the office received. Oldest dues first unless the cashier names the invoices. */
export function RecordPayment({ student: fixed, onDone }: { student?: AccountRow; onDone: (p: PaymentDetail) => void }) {
  const ctx = useSchoolContext();
  const settings = useAsync(() => api.fees.settings(), []);
  const [student, setStudent] = useState<AccountRow | null>(fixed ?? null);
  const account = useAsync<StudentAccount | null>(
    () => (student ? api.fees.account(student.student_id) : Promise.resolve(null)),
    [student?.student_id],
  );
  const [f, setF] = useState({ amount: "", method: "cash" as ManualMethod, received_on: "", reference: "", bank: "", dated: "", note: "" });
  const [waiting, setWaiting] = useState(false);
  const [choose, setChoose] = useState(false);
  const [parts, setParts] = useState<Record<string, string>>({});
  const { busy, error, run } = useAction();
  const key = useRef(crypto.randomUUID()); // one form, one payment, however often it is sent
  const open = openInvoices(account.data?.invoices ?? []);
  const due = open.reduce((n, i) => n + i.outstanding_minor, 0);
  const amount = positive(f.amount);
  const allocations = Object.entries(parts)
    .filter(([, v]) => v)
    .map(([invoice_id, v]) => ({ invoice_id, amount_minor: positive(v) ?? 0 }));
  const given = allocations.reduce((n, a) => n + a.amount_minor, 0);
  const referenceMissing = !["cash", "other"].includes(f.method) && !f.reference.trim();
  const badParts = choose && (allocations.some((a) => !a.amount_minor) || given > (amount ?? 0) || !allocations.length);
  const transfer = f.method === "bank_transfer";
  const today = ctx.data?.today ?? "";
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!student || !amount) return;
        void run("save", () =>
          api.fees
            .recordPayment({
              student_id: student.student_id,
              amount_minor: amount,
              method: f.method,
              received_on: f.received_on || null,
              reference: f.reference.trim() || null,
              bank_name: f.bank.trim() || null,
              instrument_date: f.dated || null,
              note: f.note.trim() || null,
              awaiting_confirmation: transfer && waiting,
              allocations: choose ? allocations : [],
              idempotency_key: key.current,
            })
            .then(onDone),
        );
      }}
    >
      {fixed ? null : <StudentPicker value={student} onChange={setStudent} />}
      {account.data ? (
        <p className="text-sm text-muted-foreground">
          {due
            ? `${formatMoney(due, account.data.summary.currency)} is due on ${open.length} invoice${open.length === 1 ? "" : "s"}.`
            : "Nothing is due. The payment is kept as an advance."}
        </p>
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2">
        <AmountField label="Amount received" required value={f.amount} onChange={(v) => setF({ ...f, amount: v })} />
        <Field label="How it was paid" required>
          <Select value={f.method} onChange={(v) => setF({ ...f, method: v as ManualMethod })}>
            {(settings.data?.payment_methods ?? ["cash"]).map((m) => (
              <option key={m} value={m}>
                {m === "other" ? (settings.data?.other_method_label ?? METHOD.other) : METHOD[m]}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Received on" hint="Today if left empty.">
          <Input type="date" max={today} value={f.received_on} onChange={(e) => setF({ ...f, received_on: e.target.value })} />
        </Field>
        {f.method === "cash" ? null : (
          <Field label={f.method === "cheque" ? "Cheque number" : "Reference"} required={f.method !== "other"}>
            <Input maxLength={64} autoComplete="off" value={f.reference} onChange={(e) => setF({ ...f, reference: e.target.value })} />
          </Field>
        )}
        {f.method === "cheque" ? (
          <>
            <Field label="Bank">
              <Input maxLength={80} value={f.bank} onChange={(e) => setF({ ...f, bank: e.target.value })} />
            </Field>
            <Field label="Cheque date">
              <Input type="date" value={f.dated} onChange={(e) => setF({ ...f, dated: e.target.value })} />
            </Field>
          </>
        ) : null}
      </div>
      {f.method === "cheque" ? (
        <p className="text-sm text-muted-foreground">
          The dues are credited and the receipt is made when you confirm that the bank has cleared the cheque.
        </p>
      ) : null}
      {transfer ? (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4" checked={waiting} onChange={(e) => setWaiting(e.target.checked)} />
          The bank hasn&apos;t confirmed it yet. Nothing is credited and no receipt is made until you confirm it.
        </label>
      ) : null}
      {open.length > 1 ? (
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-0.5 size-4" checked={choose} onChange={(e) => setChoose(e.target.checked)} />
          Choose the invoices myself. Otherwise the oldest dues are paid first.
        </label>
      ) : null}
      {choose ? (
        <ul className="grid gap-2">
          {open.map((i) => (
            <li key={i.id} className="grid grid-cols-[1fr_9rem] items-end gap-3">
              <span className="text-sm">
                {i.title}{" "}
                <span className="block text-muted-foreground">
                  due {formatDay(i.due_on)}, {formatMoney(i.outstanding_minor, i.currency)}
                </span>
              </span>
              <AmountField
                label={`For ${i.number ?? i.title}`}
                value={parts[i.id] ?? ""}
                max={i.outstanding_minor}
                onChange={(v) => setParts({ ...parts, [i.id]: v })}
              />
            </li>
          ))}
        </ul>
      ) : null}
      {badParts && allocations.length ? (
        <p className="text-sm text-danger">The parts can&apos;t be more than the amount received.</p>
      ) : null}
      <Field label="Note" hint="For the office only.">
        <Input maxLength={300} value={f.note} onChange={(e) => setF({ ...f, note: e.target.value })} />
      </Field>
      <Callout tone="info">Check the amount. A recorded payment can&apos;t be edited, only reversed.</Callout>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={!student || !amount || badParts || referenceMissing}>
        {amount ? `Record ${formatMoney(amount)}` : "Record payment"}
      </Button>
    </form>
  );
}

export function ConcessionForm({ student: fixed, onDone }: { student?: AccountRow; onDone: () => void }) {
  const [student, setStudent] = useState<AccountRow | null>(fixed ?? null);
  const heads = useAsync(() => api.fees.heads(), []);
  const [f, setF] = useState({
    kind: "sibling" as ConcessionKind,
    head: "",
    mode: "percent" as "percent" | "amount",
    value: "",
    from: "",
    to: "",
    reason: "",
  });
  const { busy, error, run } = useAction();
  const value = positive(f.value);
  const ok = student && value && f.reason.trim().length >= 3 && (f.mode === "amount" || value <= 10_000);
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!ok) return;
        void run("save", () =>
          api.fees
            .requestConcession({
              student_id: student.student_id,
              kind: f.kind,
              head_id: f.head || null,
              percent_bp: f.mode === "percent" ? value : null,
              amount_minor: f.mode === "amount" ? value : null,
              starts_on: f.from || null,
              ends_on: f.to || null,
              reason: f.reason.trim(),
            })
            .then(onDone),
        );
      }}
    >
      {fixed ? null : <StudentPicker value={student} onChange={setStudent} />}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Kind" required>
          <Select value={f.kind} onChange={(v) => setF({ ...f, kind: v as ConcessionKind })}>
            {Object.entries(CONCESSION_KIND).map(([k, label]) => (
              <option key={k} value={k}>
                {label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="On">
          <Select value={f.head} onChange={(v) => setF({ ...f, head: v })}>
            <option value="">All fees</option>
            {heads.data
              ?.filter((h) => h.status === "active")
              .map((h) => (
                <option key={h.id} value={h.id}>
                  {h.name}
                </option>
              ))}
          </Select>
        </Field>
        <Field label="Given as">
          <Select value={f.mode} onChange={(v) => setF({ ...f, mode: v as "percent" | "amount" })}>
            <option value="percent">A percentage</option>
            <option value="amount">An amount on each invoice</option>
          </Select>
        </Field>
        {f.mode === "percent" ? (
          <Field label="Percent" required error={f.value && (!value || value > 10_000) ? "Enter a percentage up to 100." : undefined}>
            <Input inputMode="decimal" maxLength={6} value={f.value} onChange={(e) => setF({ ...f, value: e.target.value })} />
          </Field>
        ) : (
          <AmountField label="Amount" required value={f.value} onChange={(v) => setF({ ...f, value: v })} />
        )}
        <Field label="From" hint="Start of the year if left empty.">
          <Input type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
        </Field>
        <Field label="Until" hint="End of the year if left empty.">
          <Input type="date" value={f.to} onChange={(e) => setF({ ...f, to: e.target.value })} />
        </Field>
      </div>
      <Field label="Reason" required hint="Seen by the approver and kept in the record.">
        <Textarea rows={3} maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
      </Field>
      <p className="text-sm text-muted-foreground">
        It applies to invoices created after it is approved. For an invoice that is already issued, ask for a waiver.
      </p>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={!ok}>
        Ask for approval
      </Button>
    </form>
  );
}

/** A waiver or credit note on an issued invoice: the invoice itself never changes. */
export function AdjustmentForm({ invoice, onDone }: { invoice: InvoiceOut; onDone: () => void }) {
  const [kind, setKind] = useState<AdjustmentKind>("waiver");
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const n = positive(amount);
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (!n) return;
        void run("save", () =>
          api.fees
            .requestAdjustment({ kind, student_id: invoice.student_id, invoice_id: invoice.id, amount_minor: n, reason: reason.trim() })
            .then(onDone),
        );
      }}
    >
      <Field label="Kind" required>
        <Select value={kind} onChange={(v) => setKind(v as AdjustmentKind)}>
          <option value="waiver">Waiver: the school gives this up</option>
          <option value="credit_note">Credit note: this was billed wrongly</option>
        </Select>
      </Field>
      <AmountField
        label="Amount"
        required
        value={amount}
        onChange={setAmount}
        max={invoice.outstanding_minor}
        hint={`Up to ${formatMoney(invoice.outstanding_minor, invoice.currency)}`}
      />
      <Field label="Reason" required>
        <Textarea rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={!n || n > invoice.outstanding_minor || reason.trim().length < 3}>
        Ask for approval
      </Button>
    </form>
  );
}

export function IndividualInvoice({ student: fixed, onDone }: { student?: AccountRow; onDone: () => void }) {
  const [student, setStudent] = useState<AccountRow | null>(fixed ?? null);
  const heads = useAsync(() => api.fees.heads(), []);
  const ctx = useSchoolContext();
  const [f, setF] = useState({ title: "", due: "", note: "", concessions: true });
  const [lines, setLines] = useState([{ head: "", amount: "" }]);
  const { busy, error, run } = useAction();
  const ok = student && f.title.trim().length >= 2 && f.due && lines.every((l) => l.head && positive(l.amount));
  const save = (issue: boolean) =>
    void run(issue ? "issue" : "draft", () =>
      api.fees
        .createInvoice({
          student_id: student!.student_id,
          title: f.title.trim(),
          due_on: f.due,
          note: f.note.trim() || null,
          apply_concessions: f.concessions,
          issue,
          lines: lines.map((l) => ({ head_id: l.head, amount_minor: positive(l.amount)! })),
        })
        .then(onDone),
    );
  return (
    <div className="grid gap-4">
      {fixed ? null : <StudentPicker value={student} onChange={setStudent} />}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Title" required hint="For example: Sports kit">
          <Input maxLength={120} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        </Field>
        <Field label="Due" required>
          <Input type="date" min={ctx.data?.today} value={f.due} onChange={(e) => setF({ ...f, due: e.target.value })} />
        </Field>
      </div>
      {lines.map((l, i) => (
        <div key={i} className="grid grid-cols-[1fr_8rem_auto] items-end gap-2">
          <Field label={`Fee ${i + 1}`} required>
            <Select value={l.head} onChange={(v) => setLines(lines.map((x, j) => (j === i ? { ...x, head: v } : x)))}>
              <option value="">Choose…</option>
              {heads.data
                ?.filter((h) => h.status === "active")
                .map((h) => (
                  <option key={h.id} value={h.id}>
                    {h.name}
                  </option>
                ))}
            </Select>
          </Field>
          <AmountField
            label="Amount"
            required
            value={l.amount}
            onChange={(v) => setLines(lines.map((x, j) => (j === i ? { ...x, amount: v } : x)))}
          />
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={lines.length === 1}
            onClick={() => setLines(lines.filter((_, j) => j !== i))}
          >
            Remove
          </Button>
        </div>
      ))}
      <Button
        type="button"
        variant="secondary"
        size="sm"
        className="justify-self-start"
        onClick={() => setLines([...lines, { head: "", amount: "" }])}
      >
        Add a fee
      </Button>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="size-4" checked={f.concessions} onChange={(e) => setF({ ...f, concessions: e.target.checked })} />
        Take off the student&apos;s approved concessions
      </label>
      <ActionError error={error} />
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="secondary" loading={busy === "draft"} disabled={!ok} onClick={() => save(false)}>
          Save as draft
        </Button>
        <Button loading={busy === "issue"} disabled={!ok} onClick={() => save(true)}>
          Issue invoice
        </Button>
      </div>
    </div>
  );
}

/** Start another plan, end one, or both at once. Invoices that are already issued stay as they are. */
export function ChangePlan({ account, onDone }: { account: StudentAccount; onDone: () => void }) {
  const plans = useAsync<FeePlanOut[]>(() => api.fees.plans({ status: "active" }), []);
  const running = account.assignments.filter((a) => a.status === "active");
  const [f, setF] = useState({ ends: "", plan: "", from: "", reason: "" });
  const { busy, error, run } = useAction();
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", () =>
          api.fees
            .changePlan(account.student_id, {
              plan_id: f.plan || null,
              ends_assignment_id: f.ends || null,
              starts_on: f.from || null,
              reason: f.reason.trim(),
            })
            .then(onDone),
        );
      }}
    >
      <Field label="End this plan">
        <Select value={f.ends} onChange={(v) => setF({ ...f, ends: v })}>
          <option value="">Don&apos;t end one</option>
          {running.map((a) => (
            <option key={a.id} value={a.id}>
              {a.plan_name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Start this plan">
        <Select value={f.plan} onChange={(v) => setF({ ...f, plan: v })}>
          <option value="">Don&apos;t start one</option>
          {plans.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.applies_to})
            </option>
          ))}
        </Select>
      </Field>
      <Field label="From" hint="Today if left empty. Installments issued from this date are billed.">
        <Input type="date" value={f.from} onChange={(e) => setF({ ...f, from: e.target.value })} />
      </Field>
      <Field label="Reason" required>
        <Textarea rows={2} maxLength={300} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={(!f.plan && !f.ends) || f.reason.trim().length < 3}>
        Save change
      </Button>
    </form>
  );
}

/** Give money back, or reverse an entry that was made by mistake. */
export function RefundForm({ payment, onDone }: { payment: PaymentDetail; onDone: () => void }) {
  const gateway = payment.payment.source === "gateway";
  const [f, setF] = useState({
    kind: "refund" as "refund" | "reversal",
    amount: plainAmount(payment.refundable_minor),
    method: "cash" as ManualMethod,
    reason: "",
  });
  const settings = useAsync(() => api.fees.settings(), []);
  const { busy, error, run } = useAction();
  const n = positive(f.amount);
  const refund = f.kind === "refund";
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", () =>
          api.fees
            .requestRefund(payment.payment.id, {
              kind: f.kind,
              amount_minor: refund ? n : null,
              method: refund && !gateway ? f.method : null,
              reason: f.reason.trim(),
            })
            .then(onDone),
        );
      }}
    >
      {gateway ? (
        <p className="text-sm text-muted-foreground">The money goes back the way it came, through the payment provider.</p>
      ) : (
        <Field label="What happened" required>
          <Select value={f.kind} onChange={(v) => setF({ ...f, kind: v as "refund" | "reversal" })}>
            <option value="refund">Give money back to the family</option>
            <option value="reversal">This payment was entered by mistake, or bounced</option>
          </Select>
        </Field>
      )}
      {refund ? (
        <>
          <AmountField
            label="Amount"
            required
            value={f.amount}
            max={payment.refundable_minor}
            onChange={(v) => setF({ ...f, amount: v })}
            hint={`Up to ${formatMoney(payment.refundable_minor, payment.payment.currency)}`}
          />
          {gateway ? null : (
            <Field label="Given back by" required>
              <Select value={f.method} onChange={(v) => setF({ ...f, method: v as ManualMethod })}>
                {(settings.data?.payment_methods ?? ["cash"]).map((m) => (
                  <option key={m} value={m}>
                    {METHOD[m]}
                  </option>
                ))}
              </Select>
            </Field>
          )}
        </>
      ) : null}
      <Field label="Reason" required>
        <Textarea rows={3} maxLength={500} value={f.reason} onChange={(e) => setF({ ...f, reason: e.target.value })} />
      </Field>
      <p className="text-sm text-muted-foreground">The invoice becomes due again for this amount once an administrator approves it.</p>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={f.reason.trim().length < 3 || (refund && (!n || n > payment.refundable_minor))}>
        Ask for approval
      </Button>
    </form>
  );
}
