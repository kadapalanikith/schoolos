"use client";

import {
  FEE_CATEGORY,
  type FeeCategory,
  type FeeHeadOut,
  type FeePlanOut,
  type Tone,
  formatMoney,
  parseAmount,
  percentOf,
} from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState, Field, Input } from "@schoolos/ui";
import { Layers } from "lucide-react";
import { useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { FormDialog } from "@/components/fees/common";
import { PlanEditor } from "@/components/fees/plan-editor";
import { ConfirmAction, Select, formatDay, formatRange } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const STATUS: Record<FeePlanOut["status"], [string, Tone]> = {
  draft: ["Draft", "outline"],
  active: ["In use", "success"],
  archived: ["Archived", "neutral"],
};

export default function PlansPage() {
  const { can } = useSession();
  const heads = useAsync(() => api.fees.heads(), []);
  const plans = useAsync(() => api.fees.plans(), []);
  const [editing, setEditing] = useState<FeePlanOut | "new" | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const [archived, setArchived] = useState(false);
  const { error: failed, run, busy } = useAction();
  const changed = (message: string) => {
    setDone(message);
    plans.reload();
  };
  if (editing && heads.data) {
    return (
      <RequirePermission permission="fees.manage">
        <PlanEditor
          plan={editing === "new" ? null : editing}
          heads={heads.data}
          onClose={() => setEditing(null)}
          onSaved={(p) => {
            setEditing(null);
            changed(`${p.name} was saved as a draft. ${can("fees.approve") ? "Activate it to use it." : "An administrator activates it."}`);
          }}
        />
      </RequirePermission>
    );
  }
  const shown = plans.data?.filter((p) => archived || p.status !== "archived");
  return (
    <RequirePermission permission="fees.manage">
      <PageHeader
        title="Fee plans"
        description="What a group of students pays and when. Changing a plan makes a new version: invoices that exist stay as they were."
        actions={
          <Button disabled={!heads.data?.some((h) => h.status === "active")} onClick={() => setEditing("new")}>
            New fee plan
          </Button>
        }
      />
      {done ? (
        <Callout tone="success" className="mb-4">
          {done}
        </Callout>
      ) : null}
      <ActionError error={failed} />
      <div className="grid gap-6 lg:grid-cols-[1fr_22rem]">
        <section aria-label="Fee plans" className="grid content-start gap-4">
          {plans.error ? <LoadError error={plans.error} onRetry={plans.reload} /> : null}
          {!plans.data && !plans.error ? <LoadingRows /> : null}
          {shown?.length === 0 ? (
            <EmptyState
              icon={<Layers />}
              title="No fee plans yet"
              description={
                heads.data?.length ? "Create the first plan for a class." : "First name the fees your school charges, for example Tuition."
              }
            />
          ) : null}
          {shown?.map((p) => (
            <Card key={p.id}>
              <CardHeader className="flex-row flex-wrap items-start justify-between gap-2">
                <div>
                  <CardTitle className="flex flex-wrap items-center gap-2">
                    {p.name} <Badge tone={STATUS[p.status][1]}>{STATUS[p.status][0]}</Badge>
                    {p.version > 1 ? <Badge tone="outline">Version {p.version}</Badge> : null}
                  </CardTitle>
                  <p className="text-sm text-muted-foreground">
                    {p.applies_to} · {p.academic_year} · {p.assigned_students} student{p.assigned_students === 1 ? "" : "s"}
                  </p>
                </div>
                <p className="text-right">
                  <span className="font-display text-xl font-semibold tabular-nums">{formatMoney(p.total_minor)}</span>
                  <span className="block text-xs text-muted-foreground">for the year, before tax</span>
                </p>
              </CardHeader>
              <CardContent className="grid gap-4 text-sm">
                <div className="grid gap-4 sm:grid-cols-2">
                  <ul className="grid content-start gap-1">
                    {p.items.map((i) => (
                      <li key={i.head_id} className="flex justify-between gap-3">
                        <span>
                          {i.head_name}
                          <span className="text-muted-foreground">
                            {i.charged === "first" ? ", first installment only" : p.installments.length > 1 ? ", every installment" : ""}
                            {i.tax_rate_bp ? `, plus ${percentOf(i.tax_rate_bp)} tax` : ""}
                          </span>
                        </span>
                        <span className="tabular-nums">{formatMoney(i.amount_minor)}</span>
                      </li>
                    ))}
                  </ul>
                  <ul className="grid content-start gap-1">
                    {p.installments.map((i) => (
                      <li key={i.position} className="flex justify-between gap-3">
                        <span>
                          {i.label} <span className="text-muted-foreground">due {formatDay(i.due_on)}</span>
                        </span>
                        <span className="tabular-nums">{formatMoney(i.amount_minor)}</span>
                      </li>
                    ))}
                  </ul>
                </div>
                <p className="text-muted-foreground">
                  {p.late_fee_kind === "none"
                    ? "No late fee."
                    : `Late fee: ${p.late_fee_kind === "fixed" ? formatMoney(p.late_fee_minor) : `${percentOf(p.late_fee_bp)} of what is unpaid`}, once, ${p.late_fee_grace_days} days after the due date.`}{" "}
                  In effect {p.effective_to ? formatRange(p.effective_from, p.effective_to) : `from ${formatDay(p.effective_from)}`}.
                </p>
                <div className="flex flex-wrap gap-2">
                  {p.status === "draft" ? (
                    <Button size="sm" variant="secondary" onClick={() => setEditing(p)}>
                      Edit
                    </Button>
                  ) : null}
                  {p.status === "draft" && can("fees.approve") ? (
                    <ConfirmAction
                      label="Activate"
                      title={`Activate ${p.name}?`}
                      description="It can then be given to students and billed. To change it later you make a new version."
                      confirmLabel="Activate"
                      variant="primary"
                      onConfirm={() => api.fees.planStep(p.id, "activate").then(() => changed(`${p.name} is in use.`))}
                    />
                  ) : null}
                  {p.status === "active" ? (
                    <>
                      <ConfirmAction
                        label="Give to students"
                        title={`Give ${p.name} to every student it applies to?`}
                        description={`${p.applies_to}. Students who already have it are left as they are. No invoice is made yet.`}
                        confirmLabel="Give plan"
                        variant="primary"
                        onConfirm={() =>
                          api.fees
                            .assignPlan(p.id, {})
                            .then((r) =>
                              changed(
                                `${r.assigned} student${r.assigned === 1 ? " was" : "s were"} given ${p.name}. ${r.already} had it already.`,
                              ),
                            )
                        }
                      />
                      <Button
                        size="sm"
                        variant="secondary"
                        loading={busy === p.id}
                        onClick={() => void run(p.id, () => api.fees.planStep(p.id, "version").then((n) => setEditing(n)))}
                      >
                        New version
                      </Button>
                    </>
                  ) : null}
                  {p.status !== "archived" ? (
                    <ConfirmAction
                      label="Archive"
                      title={`Archive ${p.name}?`}
                      description="It can't be given to more students. Students who have it keep it until their plan is changed."
                      confirmLabel="Archive"
                      variant="ghost"
                      onConfirm={() => api.fees.planStep(p.id, "archive").then(() => changed(`${p.name} was archived.`))}
                    />
                  ) : null}
                </div>
              </CardContent>
            </Card>
          ))}
          {plans.data?.some((p) => p.status === "archived") ? (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" className="size-4" checked={archived} onChange={(e) => setArchived(e.target.checked)} />
              Show archived plans
            </label>
          ) : null}
        </section>
        <Heads heads={heads.data} error={heads.error} reload={heads.reload} />
      </div>
    </RequirePermission>
  );
}

function Heads({ heads, error, reload }: { heads?: FeeHeadOut[]; error: unknown; reload: () => void }) {
  const { can } = useSession();
  const { error: failed, run } = useAction();
  return (
    <Card className="self-start">
      <CardHeader className="flex-row items-center justify-between gap-2">
        <CardTitle>Fees charged</CardTitle>
        <FormDialog label="Add" title="Add a fee" size="sm">
          {(done) => (
            <HeadForm
              onDone={() => {
                done();
                reload();
              }}
            />
          )}
        </FormDialog>
      </CardHeader>
      <CardContent className="grid gap-3 text-sm">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        <ActionError error={failed} />
        {heads?.length === 0 ? (
          <p className="text-muted-foreground">Add the fees your school charges, for example Tuition or Transport.</p>
        ) : null}
        {heads?.map((h) => (
          <div key={h.id} className="flex flex-wrap items-center justify-between gap-2">
            <span>
              <span className={h.status === "archived" ? "text-muted-foreground line-through" : "font-medium"}>{h.name}</span>
              <span className="block text-muted-foreground">
                {FEE_CATEGORY[h.category]} · {h.tax_rate_bp ? `${percentOf(h.tax_rate_bp)} tax` : "no tax"}
              </span>
            </span>
            <span className="flex gap-1">
              {h.status === "active" ? (
                <FormDialog label="Edit" title={h.name} size="sm" variant="ghost">
                  {(done) => (
                    <HeadForm
                      head={h}
                      lockTax={!can("fees.approve")}
                      onDone={() => {
                        done();
                        reload();
                      }}
                    />
                  )}
                </FormDialog>
              ) : null}
              <Button
                size="sm"
                variant="ghost"
                aria-label={`${h.status === "active" ? "Archive" : "Use again"}: ${h.name}`}
                onClick={() => void run(h.id, () => api.fees.headStatus(h.id, h.status === "active" ? "archived" : "active").then(reload))}
              >
                {h.status === "active" ? "Archive" : "Use again"}
              </Button>
            </span>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function HeadForm({ head, lockTax, onDone }: { head?: FeeHeadOut; lockTax?: boolean; onDone: () => void }) {
  const [f, setF] = useState({
    name: head?.name ?? "",
    category: head?.category ?? ("tuition" as FeeCategory),
    tax: String((head?.tax_rate_bp ?? 0) / 100),
  });
  const { busy, error, run } = useAction();
  const tax = parseAmount(f.tax || "0");
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (tax === null) return;
        const body = { name: f.name.trim(), category: f.category, tax_rate_bp: tax };
        void run("save", () => (head ? api.fees.updateHead(head.id, body) : api.fees.createHead(body)).then(onDone));
      }}
    >
      <Field label="Name" required hint="As it appears on invoices.">
        <Input maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
      </Field>
      <Field label="Category" required>
        <Select value={f.category} onChange={(v) => setF({ ...f, category: v as FeeCategory })}>
          {Object.entries(FEE_CATEGORY).map(([k, label]) => (
            <option key={k} value={k}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      <Field
        label="Tax (percent)"
        hint={
          lockTax
            ? "Only an administrator can change the tax rate."
            : "0 if no tax is charged. SchoolOS doesn't know which taxes apply to your school: ask your accountant."
        }
        error={tax === null || tax > 10_000 ? "Enter a percentage up to 100." : undefined}
      >
        <Input inputMode="decimal" maxLength={6} disabled={lockTax} value={f.tax} onChange={(e) => setF({ ...f, tax: e.target.value })} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={f.name.trim().length < 2 || tax === null || tax > 10_000}>
        Save
      </Button>
    </form>
  );
}
