"use client";

import type { Currency, FinanceSettingsInput, FinanceSettingsOut, GatewayList, GatewayOut, ManualMethod } from "@schoolos/types";
import { plainAmount } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, Field, Input, Textarea } from "@schoolos/ui";
import { useState } from "react";
import { ActionError, useAction, useUnsaved } from "@/components/academics/common";
import { AmountField, Check, FormDialog, positive } from "@/components/fees/common";
import { METHOD } from "@/components/fees/forms";
import { ConfirmAction, Select } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

const CURRENCIES: Currency[] = ["INR", "USD", "EUR", "GBP", "AED", "SGD", "NPR", "LKR", "BDT", "ZAR", "MYR"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const list = (text: string) => [
  ...new Set(
    text
      .split("\n")
      .map((t) => t.trim())
      .filter(Boolean),
  ),
];

export default function FeeSettingsPage() {
  const { can } = useSession();
  const { data, error, reload } = useAsync(() => api.fees.settings(), []);
  return (
    <RequirePermission permission="fees.approve">
      <PageHeader title="Fee settings" description="Your school's own rules. Issued documents keep what they were issued with." />
      <div className="grid gap-6">
        {error ? <LoadError error={error} onRetry={reload} /> : null}
        {!data && !error ? <LoadingRows /> : null}
        {data ? <SettingsForm s={data} /> : null}
        {can("fees.gateway.manage") ? <Gateways /> : null}
      </div>
    </RequirePermission>
  );
}

function SettingsForm({ s }: { s: FinanceSettingsOut }) {
  const [f, setF] = useState(() => ({
    ...s,
    students: s.student_categories.join("\n"),
    admissions: s.admission_categories.join("\n"),
    minimum: plainAmount(s.min_online_minor),
  }));
  const [dirty, setDirty] = useState(false);
  const [saved, setSaved] = useState(false);
  useUnsaved(dirty);
  const { busy, error, run } = useAction();
  const set = (next: Partial<typeof f>) => {
    setDirty(true);
    setSaved(false);
    setF({ ...f, ...next });
  };
  const toggle = (m: ManualMethod, on: boolean) =>
    set({ payment_methods: on ? [...f.payment_methods, m] : f.payment_methods.filter((x) => x !== m) });
  const minimum = positive(f.minimum);
  const save = () => {
    const { students, admissions, minimum: _m, currency_locked: _l, ...rest } = f;
    const body: FinanceSettingsInput = {
      ...rest,
      student_categories: list(students),
      admission_categories: list(admissions),
      min_online_minor: minimum ?? s.min_online_minor,
      tax_registration: f.tax_registration?.trim() || null,
      other_method_label: f.payment_methods.includes("other") ? f.other_method_label?.trim() || null : null,
      document_footer: f.document_footer?.trim() || null,
    };
    void run("save", () =>
      api.fees.saveSettings(body).then(() => {
        setDirty(false);
        setSaved(true);
      }),
    );
  };
  const rule = (k: "auto_invoice" | "second_approver" | "allow_partial_online" | "students_see_fees") => ({
    checked: f[k],
    onChange: (on: boolean) => set({ [k]: on }),
  });
  return (
    <form
      className="grid gap-6"
      onSubmit={(e) => {
        e.preventDefault();
        save();
      }}
    >
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Money and documents</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <Field label="Currency" hint={s.currency_locked ? "Fixed, because invoices exist." : undefined}>
              <Select value={f.currency} disabled={s.currency_locked} onChange={(v) => set({ currency: v as Currency })}>
                {CURRENCIES.map((c) => (
                  <option key={c}>{c}</option>
                ))}
              </Select>
            </Field>
            <Field label="Financial year starts in" hint="Document numbers start again each year.">
              <Select value={String(f.year_start_month)} onChange={(v) => set({ year_start_month: Number(v) })}>
                {MONTHS.map((m, i) => (
                  <option key={m} value={i + 1}>
                    {m}
                  </option>
                ))}
              </Select>
            </Field>
            {(
              [
                ["Invoice numbers start with", "invoice_prefix"],
                ["Receipt numbers start with", "receipt_prefix"],
                ["Credit note numbers start with", "credit_prefix"],
                ["Refund numbers start with", "refund_prefix"],
              ] as const
            ).map(([label, key]) => (
              <Field key={key} label={label}>
                <Input maxLength={12} value={f[key]} onChange={(e) => set({ [key]: e.target.value })} />
              </Field>
            ))}
            <Field label="Name of the tax" hint="Shown only when a fee has a tax rate.">
              <Input maxLength={20} value={f.tax_label} onChange={(e) => set({ tax_label: e.target.value })} />
            </Field>
            <Field label="Tax registration number">
              <Input maxLength={40} value={f.tax_registration ?? ""} onChange={(e) => set({ tax_registration: e.target.value })} />
            </Field>
            <Field label="Text at the foot of documents" className="sm:col-span-2">
              <Textarea
                rows={2}
                maxLength={300}
                value={f.document_footer ?? ""}
                onChange={(e) => set({ document_footer: e.target.value })}
              />
            </Field>
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Rules</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            <Check
              {...rule("auto_invoice")}
              label="Create invoices automatically"
              hint="Each morning, for installments whose invoice date has come."
            />
            <Check
              {...rule("second_approver")}
              label="Two people for every approval"
              hint="Whoever asks for a concession, waiver or refund can't approve it."
            />
            <Check
              {...rule("allow_partial_online")}
              label="Families may pay part of an invoice online"
              hint="Otherwise they pay it in full."
            />
            <Check
              {...rule("students_see_fees")}
              label="Students may see what is due"
              hint="Only the title, date, amount and status. Never payments or concessions."
            />
            <AmountField label="Smallest online payment" value={f.minimum} onChange={(v) => set({ minimum: v })} />
            <fieldset className="grid gap-2">
              <legend className="mb-1 text-sm font-medium">The office accepts</legend>
              {(Object.keys(METHOD) as ManualMethod[]).map((m) => (
                <label key={m} className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    className="size-4"
                    checked={f.payment_methods.includes(m)}
                    onChange={(e) => toggle(m, e.target.checked)}
                  />
                  {METHOD[m]}
                </label>
              ))}
            </fieldset>
            {f.payment_methods.includes("other") ? (
              <Field label="Name of the other method" required>
                <Input maxLength={40} value={f.other_method_label ?? ""} onChange={(e) => set({ other_method_label: e.target.value })} />
              </Field>
            ) : null}
          </CardContent>
        </Card>
        <Card className="lg:col-span-2">
          <CardHeader>
            <CardTitle>Your own categories</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 sm:grid-cols-2">
            <Field label="Student categories" hint="One per line, for example Day scholar. A fee plan can be for one category.">
              <Textarea rows={4} value={f.students} onChange={(e) => set({ students: e.target.value })} />
            </Field>
            <Field label="Admission categories" hint="One per line, for example New admission.">
              <Textarea rows={4} value={f.admissions} onChange={(e) => set({ admissions: e.target.value })} />
            </Field>
          </CardContent>
        </Card>
      </div>
      <ActionError error={error} />
      {saved ? <Callout tone="success">Saved.</Callout> : null}
      <Button type="submit" className="justify-self-end" loading={!!busy} disabled={!dirty || !minimum || !f.payment_methods.length}>
        Save settings
      </Button>
    </form>
  );
}

function Gateways() {
  const loaded = useAsync(() => api.fees.gateways(), []);
  const [changed, setChanged] = useState<GatewayList | null>(null);
  const g = changed ?? loaded.data;
  return (
    <Card>
      <CardHeader className="flex-row flex-wrap items-center justify-between gap-2">
        <CardTitle>Online payments</CardTitle>
        {g ? (
          <FormDialog label="Connect a provider" title="Connect a payment provider">
            {(done) => (
              <GatewayForm
                simulator={g.simulator_available}
                onDone={(next) => {
                  done();
                  setChanged(next);
                }}
              />
            )}
          </FormDialog>
        ) : null}
      </CardHeader>
      <CardContent className="grid gap-4 text-sm">
        {loaded.error ? <LoadError error={loaded.error} onRetry={loaded.reload} /> : null}
        {g && !g.live_allowed ? (
          <Callout tone="info" title="Test mode only">
            This SchoolOS server doesn&apos;t accept live payment keys yet. With test keys no real money moves, and receipts are marked as
            tests.
          </Callout>
        ) : null}
        {g?.accounts.length === 0 ? <p className="text-muted-foreground">No provider is connected: families pay at the office.</p> : null}
        {g?.accounts.map((a) => (
          <Gateway key={a.id} a={a} onChanged={setChanged} />
        ))}
      </CardContent>
    </Card>
  );
}

function Gateway({ a, onChanged }: { a: GatewayOut; onChanged: (g: GatewayList) => void }) {
  return (
    <div className="grid gap-3 rounded-lg border border-border p-4">
      <p className="flex flex-wrap items-center gap-2 font-semibold">
        {a.label}
        <Badge tone={a.active ? "success" : "neutral"}>{a.active ? "In use" : "Off"}</Badge>
        <Badge tone={a.mode === "test" ? "warning" : "primary"}>{a.mode === "test" ? "Test" : "Live"}</Badge>
      </p>
      <p className="text-muted-foreground">
        {a.provider === "razorpay" ? "Razorpay" : "Built-in payment simulator"} · key {a.key_hint} · last message{" "}
        {a.last_webhook_at ? formatDateTime(a.last_webhook_at) : "never"}
      </p>
      {a.provider === "razorpay" ? (
        <p>
          Webhook address to enter at the provider:
          <code className="mt-1 block break-all rounded bg-surface-sunken px-2 py-1 font-mono text-xs">{a.webhook_url}</code>
        </p>
      ) : null}
      <div className="flex flex-wrap gap-2">
        {a.provider === "razorpay" ? (
          <FormDialog label="Change keys" title={`New keys for ${a.label}`} size="sm">
            {(done) => (
              <GatewayForm
                rotate={a}
                simulator={false}
                onDone={(g) => {
                  done();
                  onChanged(g);
                }}
              />
            )}
          </FormDialog>
        ) : null}
        <ConfirmAction
          label={a.active ? "Turn off" : "Turn on"}
          title={a.active ? "Turn online payment off?" : "Turn online payment on?"}
          description={
            a.active
              ? "Families can't start new payments. Payments already started are still confirmed."
              : "It becomes the provider for new payments, instead of any other."
          }
          confirmLabel={a.active ? "Turn off" : "Turn on"}
          onConfirm={() => api.fees.gatewayStatus(a.id, !a.active).then(onChanged)}
        />
      </div>
    </div>
  );
}

/** Keys go straight to the server, which stores them encrypted and never sends them back. */
function GatewayForm({ rotate, simulator, onDone }: { rotate?: GatewayOut; simulator: boolean; onDone: (g: GatewayList) => void }) {
  const [f, setF] = useState({
    provider: simulator ? ("simulator" as const) : ("razorpay" as "razorpay" | "simulator"),
    label: "",
    key: "",
    secret: "",
    hook: "",
  });
  const { busy, error, run } = useAction();
  const razorpay = rotate ? true : f.provider === "razorpay";
  const keys = { key_id: f.key.trim() || null, key_secret: f.secret || null, webhook_secret: f.hook || null };
  const ready = rotate
    ? !!(keys.key_id || keys.key_secret || keys.webhook_secret)
    : f.label.trim().length >= 2 && (!razorpay || (keys.key_id && keys.key_secret && keys.webhook_secret));
  return (
    <form
      className="grid gap-4"
      autoComplete="off"
      onSubmit={(e) => {
        e.preventDefault();
        void run("save", () =>
          (rotate
            ? api.fees.rotateGateway(rotate.id, keys)
            : api.fees.addGateway({ provider: f.provider, label: f.label.trim(), ...(razorpay ? keys : {}) })
          ).then(onDone),
        );
      }}
    >
      {rotate ? null : (
        <>
          <Field label="Provider">
            <Select value={f.provider} onChange={(v) => setF({ ...f, provider: v as "razorpay" | "simulator" })}>
              {simulator ? <option value="simulator">Built-in simulator (no account needed)</option> : null}
              <option value="razorpay">Razorpay</option>
            </Select>
          </Field>
          <Field label="Name in SchoolOS" required>
            <Input maxLength={80} value={f.label} onChange={(e) => setF({ ...f, label: e.target.value })} />
          </Field>
        </>
      )}
      {razorpay ? (
        <>
          <Field label="Key ID" required={!rotate}>
            <Input autoComplete="off" value={f.key} onChange={(e) => setF({ ...f, key: e.target.value })} />
          </Field>
          <Field label="Key secret" required={!rotate}>
            <Input type="password" autoComplete="new-password" value={f.secret} onChange={(e) => setF({ ...f, secret: e.target.value })} />
          </Field>
          <Field label="Webhook secret" required={!rotate} hint="Choose a long random value and enter the same one at the provider.">
            <Input type="password" autoComplete="new-password" value={f.hook} onChange={(e) => setF({ ...f, hook: e.target.value })} />
          </Field>
        </>
      ) : (
        <Callout tone="info">For trying things out: it follows every step of a real provider, and no money moves.</Callout>
      )}
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={!ready}>
        {rotate ? "Save new keys" : "Connect"}
      </Button>
    </form>
  );
}
