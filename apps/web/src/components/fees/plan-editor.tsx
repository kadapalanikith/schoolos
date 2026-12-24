"use client";

import {
  type BillingFrequency,
  type FeeHeadOut,
  type FeePlanInput,
  type FeePlanOut,
  type LateFeeKind,
  formatMoney,
  parseAmount,
  plainAmount,
} from "@schoolos/types";
import { Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input } from "@schoolos/ui";
import { useState } from "react";
import { ActionError, useAction, useUnsaved } from "@/components/academics/common";
import { NoActiveYear, Select, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";
import { AmountField, positive } from "./common";

const FREQUENCY: Record<BillingFrequency, [string, number]> = {
  one_time: ["Once", 1],
  annual: ["Once a year", 1],
  half_yearly: ["Twice a year", 2],
  quarterly: ["Every three months", 4],
  monthly: ["Every month", 12],
  custom: ["My own dates", 1],
};

interface Item {
  head: string;
  amount: string;
  first: boolean;
}
interface Part {
  label: string;
  issue_on: string;
  due_on: string;
}

const two = (n: number) => String(n).padStart(2, "0");

/** Evenly spaced suggestions from the plan's first day; every date stays editable. */
function suggest(frequency: BillingFrequency, from: string, until: string): Part[] {
  const [, n] = FREQUENCY[frequency];
  const [y, m, d] = from.split("-").map(Number) as [number, number, number];
  const step = { one_time: 0, annual: 0, half_yearly: 6, quarterly: 3, monthly: 1, custom: 0 }[frequency];
  const out: Part[] = [];
  for (let i = 0; i < n; i++) {
    const at = new Date(y, m - 1 + i * step, 1);
    const last = new Date(at.getFullYear(), at.getMonth() + 1, 0).getDate();
    const day = `${at.getFullYear()}-${two(at.getMonth() + 1)}`;
    const issue_on = `${day}-${two(Math.min(d, last))}`;
    if (until && issue_on > until) break;
    const label =
      frequency === "monthly"
        ? at.toLocaleDateString("en-IN", { month: "long", year: "numeric" })
        : n > 1
          ? `Installment ${i + 1}`
          : "Full fee";
    const due = `${day}-${two(Math.min(Math.max(d, 10), last))}`;
    out.push({ label, issue_on, due_on: due });
  }
  return out;
}

export function PlanEditor({
  plan,
  heads,
  onClose,
  onSaved,
}: {
  plan: FeePlanOut | null;
  heads: FeeHeadOut[];
  onClose: () => void;
  onSaved: (p: FeePlanOut) => void;
}) {
  const { can } = useSession();
  const ctx = useSchoolContext();
  if (ctx.loading) return <LoadingRows />;
  const year = ctx.data?.active_year;
  if (!year) return <NoActiveYear canManage={can("school.settings.manage")} />;
  return <Editor plan={plan} heads={heads} year={{ from: year.starts_on, to: year.ends_on }} onClose={onClose} onSaved={onSaved} />;
}

function Editor({
  plan,
  heads,
  year,
  onClose,
  onSaved,
}: {
  plan: FeePlanOut | null;
  heads: FeeHeadOut[];
  year: { from: string; to: string };
  onClose: () => void;
  onSaved: (p: FeePlanOut) => void;
}) {
  const classes = useAsync(() => api.fees.classes(), []);
  const settings = useAsync(() => api.fees.settings(), []);
  const [f, setF] = useState({
    name: plan?.name ?? "",
    class_id: plan?.class_id ?? "",
    section_id: plan?.section_id ?? "",
    student_category: plan?.student_category ?? "",
    admission_category: plan?.admission_category ?? "",
    frequency: plan?.frequency ?? ("quarterly" as BillingFrequency),
    from: plan?.effective_from ?? year.from,
    to: plan?.effective_to ?? year.to,
    late: plan?.late_fee_kind ?? ("none" as LateFeeKind),
    lateValue: plan ? plainAmount(plan.late_fee_kind === "percent" ? plan.late_fee_bp : plan.late_fee_minor) : "",
    grace: String(plan?.late_fee_grace_days ?? 7),
  });
  const [items, setItems] = useState<Item[]>(
    plan?.items.map((i) => ({ head: i.head_id, amount: plainAmount(i.amount_minor), first: i.charged === "first" })) ?? [
      { head: "", amount: "", first: false },
    ],
  );
  const [parts, setParts] = useState<Part[]>(
    plan?.installments.map(({ label, issue_on, due_on }) => ({ label, issue_on, due_on })) ?? suggest("quarterly", year.from, year.to),
  );
  const [touched, setTouched] = useState(false);
  useUnsaved(touched);
  const { busy, error, run } = useAction();
  const set = (next: Partial<typeof f>) => {
    setTouched(true);
    setF({ ...f, ...next });
  };
  const redo = (frequency: BillingFrequency, from = f.from, to = f.to) => {
    set({ frequency, from, to });
    if (from) setParts(suggest(frequency, from, to));
  };
  const amounts = items.map((i) => positive(i.amount) ?? 0);
  const perPart = (n: number) => items.reduce((sum, i, k) => sum + (i.first && n > 0 ? 0 : (amounts[k] ?? 0)), 0);
  const total = parts.reduce((sum, _, n) => sum + perPart(n), 0);
  const late = f.late === "none" ? 0 : parseAmount(f.lateValue);
  const ready =
    f.name.trim().length >= 2 &&
    f.from &&
    items.every((i) => i.head && positive(i.amount)) &&
    parts.length > 0 &&
    parts.every((p) => p.label && p.issue_on && p.due_on) &&
    (f.late === "none" || late);
  const save = () => {
    const body: FeePlanInput = {
      name: f.name.trim(),
      class_id: f.class_id || null,
      section_id: f.section_id || null,
      student_category: f.student_category || null,
      admission_category: f.admission_category || null,
      frequency: f.frequency,
      effective_from: f.from,
      effective_to: f.to || null,
      late_fee_kind: f.late,
      late_fee_minor: f.late === "fixed" ? (late ?? 0) : 0,
      late_fee_bp: f.late === "percent" ? (late ?? 0) : 0,
      late_fee_grace_days: f.late === "none" ? 0 : Number(f.grace) || 0,
      items: items.map((i, n) => ({ head_id: i.head, amount_minor: amounts[n] ?? 0, charged: i.first ? "first" : "every" })),
      installments: parts,
    };
    void run("save", () => (plan ? api.fees.updatePlan(plan.id, body) : api.fees.createPlan(body)).then(onSaved));
  };
  const sections = classes.data?.find((c) => c.id === f.class_id)?.sections ?? [];
  const editItem = (n: number, next: Partial<Item>) => {
    setTouched(true);
    setItems(items.map((x, k) => (k === n ? { ...x, ...next } : x)));
  };
  const editPart = (n: number, next: Partial<Part>) => {
    setTouched(true);
    setParts(parts.map((x, k) => (k === n ? { ...x, ...next } : x)));
  };
  return (
    <form
      className="grid gap-6"
      noValidate
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <PageHeader title={plan ? `Edit ${plan.name}` : "New fee plan"} description="Saved as a draft until an administrator activates it." />
      <Card>
        <CardHeader>
          <CardTitle>Who it is for</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Plan name" required>
            <Input maxLength={120} value={f.name} onChange={(e) => set({ name: e.target.value })} />
          </Field>
          <Field label="Class">
            <Select value={f.class_id} onChange={(v) => set({ class_id: v, section_id: "" })}>
              <option value="">Every class</option>
              {classes.data?.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </Select>
          </Field>
          {sections.length ? (
            <Field label="Section">
              <Select value={f.section_id} onChange={(v) => set({ section_id: v })}>
                <option value="">Every section</option>
                {sections.map((s) => (
                  <option key={s.id} value={s.id}>
                    {s.label}
                  </option>
                ))}
              </Select>
            </Field>
          ) : null}
          {(
            [
              ["Student category", "student_category", settings.data?.student_categories],
              ["Admission category", "admission_category", settings.data?.admission_categories],
            ] as const
          ).map(([label, key, options]) =>
            options?.length ? (
              <Field key={key} label={label}>
                <Select value={f[key]} onChange={(v) => set({ [key]: v })}>
                  <option value="">Any</option>
                  {options.map((o) => (
                    <option key={o}>{o}</option>
                  ))}
                </Select>
              </Field>
            ) : null,
          )}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>What is charged</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-3">
          {items.map((item, n) => (
            <div key={n} className="grid items-end gap-3 sm:grid-cols-[1fr_9rem_13rem_auto]">
              <Field label={`Fee ${n + 1}`} required>
                <Select value={item.head} onChange={(v) => editItem(n, { head: v })}>
                  <option value="">Choose…</option>
                  {heads
                    .filter((h) => h.id === item.head || (h.status === "active" && !items.some((x) => x.head === h.id)))
                    .map((h) => (
                      <option key={h.id} value={h.id}>
                        {h.name}
                      </option>
                    ))}
                </Select>
              </Field>
              <AmountField label="Amount" required value={item.amount} onChange={(v) => editItem(n, { amount: v })} />
              <Field label="Charged with">
                <Select value={item.first ? "first" : "every"} onChange={(v) => editItem(n, { first: v === "first" })}>
                  <option value="every">Every installment</option>
                  <option value="first">The first installment only</option>
                </Select>
              </Field>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={items.length === 1}
                onClick={() => setItems(items.filter((_, k) => k !== n))}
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
            onClick={() => setItems([...items, { head: "", amount: "", first: false }])}
          >
            Add a fee
          </Button>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>When it is charged</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4">
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="How often">
              <Select value={f.frequency} onChange={(v) => redo(v as BillingFrequency)}>
                {Object.entries(FREQUENCY).map(([k, [label]]) => (
                  <option key={k} value={k}>
                    {label}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="In effect from" required>
              <Input type="date" value={f.from} onChange={(e) => redo(f.frequency, e.target.value, f.to)} />
            </Field>
            <Field label="Until">
              <Input type="date" value={f.to} onChange={(e) => redo(f.frequency, f.from, e.target.value)} />
            </Field>
          </div>
          {parts.map((p, n) => (
            <div key={n} className="grid items-end gap-3 sm:grid-cols-[1fr_10rem_10rem_7rem_auto]">
              <Field label={`Installment ${n + 1}`} required>
                <Input maxLength={60} value={p.label} onChange={(e) => editPart(n, { label: e.target.value })} />
              </Field>
              <Field label="Invoice date" required>
                <Input type="date" value={p.issue_on} onChange={(e) => editPart(n, { issue_on: e.target.value })} />
              </Field>
              <Field label="Due" required>
                <Input type="date" min={p.issue_on} value={p.due_on} onChange={(e) => editPart(n, { due_on: e.target.value })} />
              </Field>
              <p className="pb-2 text-right text-sm font-medium tabular-nums">{formatMoney(perPart(n))}</p>
              {f.frequency === "custom" || f.frequency === "monthly" ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  disabled={parts.length === 1}
                  onClick={() => setParts(parts.filter((_, k) => k !== n))}
                >
                  Remove
                </Button>
              ) : (
                <span />
              )}
            </div>
          ))}
          {f.frequency === "custom" && parts.length < 36 ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              className="justify-self-start"
              onClick={() => setParts([...parts, { label: `Installment ${parts.length + 1}`, issue_on: "", due_on: "" }])}
            >
              Add an installment
            </Button>
          ) : null}
          <p className="text-right font-semibold">{formatMoney(total)} for the year, before tax and concessions</p>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>If it is paid late</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-4 sm:grid-cols-3">
          <Field label="Late fee">
            <Select value={f.late} onChange={(v) => set({ late: v as LateFeeKind, lateValue: "" })}>
              <option value="none">None</option>
              <option value="fixed">A fixed amount</option>
              <option value="percent">A percentage of what is unpaid</option>
            </Select>
          </Field>
          {f.late === "fixed" ? (
            <AmountField label="Amount" required value={f.lateValue} onChange={(v) => set({ lateValue: v })} />
          ) : f.late === "percent" ? (
            <Field label="Percent" required error={f.lateValue && (!late || late > 10_000) ? "Enter a percentage up to 100." : undefined}>
              <Input inputMode="decimal" maxLength={6} value={f.lateValue} onChange={(e) => set({ lateValue: e.target.value })} />
            </Field>
          ) : null}
          {f.late !== "none" ? (
            <Field label="Days after the due date" hint="Charged once per invoice, as a separate invoice.">
              <Input type="number" min={0} max={180} value={f.grace} onChange={(e) => set({ grace: e.target.value })} />
            </Field>
          ) : null}
        </CardContent>
      </Card>
      {plan && plan.version > 1 ? (
        <Callout tone="info">
          This is a new version. Students move to it only when you give it to them, and invoices that exist don&apos;t change.
        </Callout>
      ) : null}
      <ActionError error={error} />
      <div className="flex justify-end gap-2">
        <Button type="button" variant="ghost" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" loading={!!busy} disabled={!ready}>
          Save draft
        </Button>
      </div>
    </form>
  );
}
