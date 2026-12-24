"use client";

import { type GenerateResult, INVOICE_STATUS, type InvoiceStatus, formatMoney } from "@schoolos/types";
import { Button, Callout, Card, CardContent, EmptyState, Field, Input } from "@schoolos/ui";
import { FileText } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { ClassFilter, FormDialog, InvoiceBadge, Money, useDebounced } from "@/components/fees/common";
import { IndividualInvoice } from "@/components/fees/forms";
import { ConfirmAction, Select, formatDay } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

type Status = InvoiceStatus | "unpaid" | "";

export default function InvoicesPage() {
  return (
    <RequirePermission permission="fees.manage">
      <Suspense fallback={<LoadingRows />}>
        <Invoices />
      </Suspense>
    </RequirePermission>
  );
}

function Invoices() {
  const params = useSearchParams();
  const router = useRouter();
  const status = (params.get("status") ?? "") as Status;
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const [f, setF] = useState({ class_id: "", section_id: "", due_from: "", due_to: "", page: 1 });
  const { data, error, reload } = useAsync(() => api.fees.invoices({ ...f, q: term, status: status || undefined }), [term, f, status]);
  const [picked, setPicked] = useState<string[]>([]);
  const [done, setDone] = useState<string | null>(null);
  const { error: failed, run, busy } = useAction();
  const change = (next: Partial<typeof f>) => {
    setF({ ...f, page: 1, ...next });
    setPicked([]);
  };
  const changed = (message: string) => {
    setDone(message);
    setPicked([]);
    reload();
  };
  const chosen = data?.items.filter((i) => picked.includes(i.id)) ?? [];
  const drafts = chosen.filter((i) => i.status === "draft");
  const unpaid = chosen.filter((i) => i.outstanding_minor > 0 && i.status !== "draft");
  return (
    <>
      <PageHeader
        title="Invoices"
        description="Issued invoices can't be edited. Correct them with a credit note, a waiver, or by cancelling and billing again."
        actions={
          <>
            <FormDialog label="Create from plans" title="Create invoices from fee plans" variant="primary">
              {(close) => (
                <Generate
                  onDone={(r) => {
                    close();
                    changed(`${r.invoices} invoice${r.invoices === 1 ? "" : "s"} created, ${formatMoney(r.total_minor)} in total.`);
                  }}
                />
              )}
            </FormDialog>
            <FormDialog label="One invoice" title="Invoice for one student">
              {(close) => (
                <IndividualInvoice
                  onDone={() => {
                    close();
                    changed("The invoice was saved.");
                  }}
                />
              )}
            </FormDialog>
          </>
        }
      />
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-3 pt-6">
          <Field label="Search" className="min-w-48 flex-1">
            <Input
              type="search"
              placeholder="Student, admission or invoice number"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                change({});
              }}
            />
          </Field>
          <Field label="Status" className="min-w-40">
            <Select
              value={status}
              onChange={(v) => {
                change({});
                router.replace(v ? `/app/fees/invoices?status=${v}` : "/app/fees/invoices");
              }}
            >
              <option value="">All</option>
              <option value="unpaid">Anything unpaid</option>
              {Object.entries(INVOICE_STATUS).map(([k, [label]]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
          <ClassFilter
            classId={f.class_id}
            sectionId={f.section_id}
            onChange={(class_id, section_id) => change({ class_id, section_id })}
          />
          <Field label="Due from">
            <Input type="date" value={f.due_from} onChange={(e) => change({ due_from: e.target.value })} />
          </Field>
          <Field label="Due until">
            <Input type="date" value={f.due_to} onChange={(e) => change({ due_to: e.target.value })} />
          </Field>
        </CardContent>
      </Card>
      {done ? (
        <Callout tone="success" className="mb-4">
          {done}
        </Callout>
      ) : null}
      <ActionError error={failed} />
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {data ? (
        <div className="mb-3 flex min-h-10 flex-wrap items-center gap-3 text-sm">
          <span className="text-muted-foreground">
            {data.total} invoice{data.total === 1 ? "" : "s"} · {formatMoney(data.total_minor)} billed ·{" "}
            {formatMoney(data.outstanding_minor)} still to pay
          </span>
          {picked.length ? (
            <span className="ml-auto flex flex-wrap items-center gap-2" role="group" aria-label="Selected invoices">
              {picked.length} selected
              {drafts.length ? (
                <ConfirmAction
                  label={`Issue ${drafts.length}`}
                  title={`Issue ${drafts.length} invoice${drafts.length === 1 ? "" : "s"}?`}
                  description="They get their numbers, become due and can no longer be edited. Families are told in the app."
                  confirmLabel="Issue"
                  variant="primary"
                  onConfirm={() => api.fees.issue(drafts.map((i) => i.id)).then((r) => changed(`${r.done} issued.`))}
                />
              ) : null}
              {unpaid.length ? (
                <Button
                  size="sm"
                  variant="secondary"
                  loading={busy === "remind"}
                  onClick={() =>
                    void run("remind", () =>
                      api.fees
                        .remind(unpaid.map((i) => i.id))
                        .then((r) =>
                          changed(`${r.queued} reminder${r.queued === 1 ? "" : "s"} queued. Each invoice is reminded at most once a day.`),
                        ),
                    )
                  }
                >
                  Send reminder
                </Button>
              ) : null}
            </span>
          ) : null}
        </div>
      ) : null}
      {data?.items.length === 0 ? (
        <EmptyState
          icon={<FileText />}
          title="No invoices match"
          description="Change the filters, or create invoices from your fee plans."
        />
      ) : null}
      {data?.items.length ? (
        <Table
          caption="Invoices"
          head={[
            <input
              key="all"
              type="checkbox"
              className="size-4"
              aria-label="Select all on this page"
              checked={picked.length === data.items.length}
              onChange={(e) => setPicked(e.target.checked ? data.items.map((i) => i.id) : [])}
            />,
            "Invoice",
            "Student",
            "Due",
            "Total",
            "Still to pay",
            "Status",
          ]}
        >
          {data.items.map((i) => (
            <Row key={i.id}>
              <Cell>
                <input
                  type="checkbox"
                  className="size-4"
                  aria-label={`Select ${i.number ?? i.title} for ${i.student_name}`}
                  checked={picked.includes(i.id)}
                  onChange={(e) => setPicked(e.target.checked ? [...picked, i.id] : picked.filter((x) => x !== i.id))}
                />
              </Cell>
              <Cell>
                <Link className="font-medium hover:underline" href={`/app/fees/invoices/${i.id}`}>
                  {i.number ?? "Draft"}
                </Link>
                <span className="block text-xs text-muted-foreground">{i.title}</span>
              </Cell>
              <Cell>
                <Link className="hover:underline" href={`/app/fees/accounts/${i.student_id}`}>
                  {i.student_name}
                </Link>
                <span className="block text-xs text-muted-foreground">{i.section_label ?? i.admission_number}</span>
              </Cell>
              <Cell className="whitespace-nowrap">{formatDay(i.due_on)}</Cell>
              <Cell>
                <Money minor={i.total_minor} currency={i.currency} />
              </Cell>
              <Cell>
                <Money minor={i.outstanding_minor} currency={i.currency} />
              </Cell>
              <Cell>
                <InvoiceBadge status={i.status} />
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => change({ page })} /> : null}
    </>
  );
}

/** Shows what would be created before anything is. Running it twice never bills an installment twice. */
function Generate({ onDone }: { onDone: (r: GenerateResult) => void }) {
  const plans = useAsync(() => api.fees.plans({ status: "active" }), []);
  const [f, setF] = useState({ plan_id: "", class_id: "", section_id: "", up_to: "" });
  const [preview, setPreview] = useState<GenerateResult | null>(null);
  const { busy, error, run } = useAction();
  const call = async (body: { preview?: boolean; issue?: boolean }) => {
    const scope = { plan_id: f.plan_id || null, class_id: f.class_id || null, section_id: f.section_id || null, up_to: f.up_to || null };
    const total: GenerateResult = { preview: !!body.preview, students: 0, invoices: 0, total_minor: 0, remaining: 0 };
    // A large school is done in several calls; each says how many students are left.
    for (let i = 0; i < 100; i++) {
      const r = await api.fees.generate({ ...scope, ...body });
      total.students += r.students;
      total.invoices += r.invoices;
      total.total_minor += r.total_minor;
      total.remaining = r.remaining;
      if (body.preview || r.remaining === 0 || r.invoices === 0) break;
    }
    return total;
  };
  const change = (next: Partial<typeof f>) => {
    setF({ ...f, ...next });
    setPreview(null);
  };
  return (
    <div className="grid gap-4">
      <Field label="Fee plan">
        <Select value={f.plan_id} onChange={(v) => change({ plan_id: v })}>
          <option value="">All active plans</option>
          {plans.data?.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name} ({p.applies_to})
            </option>
          ))}
        </Select>
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <ClassFilter classId={f.class_id} sectionId={f.section_id} onChange={(class_id, section_id) => change({ class_id, section_id })} />
      </div>
      <Field label="Installments to be issued by" hint="Today if left empty. Later installments are not billed yet.">
        <Input type="date" value={f.up_to} onChange={(e) => change({ up_to: e.target.value })} />
      </Field>
      <ActionError error={error} />
      {preview ? (
        <Callout tone={preview.invoices ? "info" : "success"}>
          {preview.invoices
            ? `${preview.invoices} invoice${preview.invoices === 1 ? "" : "s"} for ${preview.students} student${preview.students === 1 ? "" : "s"}, ${formatMoney(preview.total_minor)} after concessions and tax.${preview.remaining ? ` ${preview.remaining} more students follow.` : ""}`
            : "Everything up to this date is billed already."}
        </Callout>
      ) : null}
      <div className="flex flex-wrap justify-end gap-2">
        {preview?.invoices ? (
          <>
            <Button
              variant="secondary"
              loading={busy === "draft"}
              onClick={() => void run("draft", () => call({ issue: false }).then(onDone))}
            >
              Create drafts
            </Button>
            <Button loading={busy === "issue"} onClick={() => void run("issue", () => call({ issue: true }).then(onDone))}>
              Create and issue
            </Button>
          </>
        ) : (
          <Button loading={busy === "preview"} onClick={() => void run("preview", () => call({ preview: true }).then(setPreview))}>
            Preview
          </Button>
        )}
      </div>
    </div>
  );
}
