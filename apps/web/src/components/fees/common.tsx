"use client";

import {
  INVOICE_STATUS,
  type InvoiceStatus,
  type Page,
  type AccountRow,
  type Report,
  type Tone,
  formatMoney,
  parseAmount,
} from "@schoolos/types";
import { Badge, Button, Dialog, DialogContent, Field, Input } from "@schoolos/ui";
import { useEffect, useId, useState } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { Select } from "@/components/ops/common";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export const StateBadge = ({ state }: { state: [string, Tone] }) => <Badge tone={state[1]}>{state[0]}</Badge>;
export const InvoiceBadge = ({ status }: { status: InvoiceStatus }) => <StateBadge state={INVOICE_STATUS[status]} />;

export function Money({ minor, currency, className = "" }: { minor: number | null | undefined; currency?: string; className?: string }) {
  return <span className={`whitespace-nowrap tabular-nums ${className}`}>{formatMoney(minor, currency)}</span>;
}

/** A value that only changes once typing stops, so a search doesn't run on every key. */
export function useDebounced<T>(value: T, ms = 300): T {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}

/** `null` while the text isn't an amount above zero. */
export const positive = (text: string): number | null => {
  const n = parseAmount(text);
  return n && n > 0 ? n : null;
};

export function AmountField({
  label,
  value,
  onChange,
  hint,
  required,
  max,
  className,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  hint?: string;
  required?: boolean;
  max?: number;
  className?: string;
}) {
  const n = parseAmount(value);
  const error =
    value && n === null
      ? "Enter an amount such as 1500 or 1500.50."
      : max !== undefined && n !== null && n > max
        ? `The most here is ${formatMoney(max)}.`
        : undefined;
  return (
    <Field label={label} hint={hint} error={error} required={required} className={className}>
      <Input inputMode="decimal" autoComplete="off" maxLength={15} value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

/** A checkbox with its meaning written out. */
export function Check({
  label,
  hint,
  checked,
  onChange,
}: {
  label: string;
  hint: string;
  checked: boolean;
  onChange: (on: boolean) => void;
}) {
  return (
    <label className="flex items-start gap-2 text-sm">
      <input type="checkbox" className="mt-0.5 size-4" checked={checked} onChange={(e) => onChange(e.target.checked)} />
      <span>
        <span className="font-medium">{label}</span>
        <span className="block text-muted-foreground">{hint}</span>
      </span>
    </label>
  );
}

/** Finds one student by name or admission number. */
export function StudentPicker({
  value,
  onChange,
  label = "Student",
}: {
  value: AccountRow | null;
  onChange: (s: AccountRow | null) => void;
  label?: string;
}) {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const list = useId();
  const found = useAsync<Page<AccountRow> | null>(
    () => (term.length >= 2 ? api.fees.accounts({ q: term, page_size: 8 }) : Promise.resolve(null)),
    [term],
  );
  if (value) {
    return (
      <div className="flex items-center justify-between gap-2 rounded-lg border border-border bg-surface-sunken px-3 py-2 text-sm">
        <span>
          <span className="font-semibold">{value.student_name}</span>
          <span className="block text-muted-foreground">
            {value.admission_number}
            {value.section_label ? ` · ${value.section_label}` : ""}
          </span>
        </span>
        <Button type="button" size="sm" variant="ghost" onClick={() => onChange(null)}>
          Change
        </Button>
      </div>
    );
  }
  return (
    <div className="grid gap-2">
      <Field label={label} hint="Type at least two letters of the name, or the admission number." required>
        <Input value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" aria-controls={list} />
      </Field>
      <ul id={list} className="grid gap-1" aria-live="polite">
        {found.data?.items.map((s) => (
          <li key={s.student_id}>
            <button
              type="button"
              className="w-full rounded-md border border-border px-3 py-2 text-left text-sm hover:bg-surface-sunken focus-visible:outline-2 focus-visible:outline-ring"
              onClick={() => onChange(s)}
            >
              <span className="font-medium">{s.student_name}</span>{" "}
              <span className="text-muted-foreground">
                {s.admission_number}
                {s.section_label ? ` · ${s.section_label}` : ""}
              </span>
            </button>
          </li>
        ))}
        {found.data?.items.length === 0 ? <li className="text-sm text-muted-foreground">No student matches.</li> : null}
      </ul>
    </div>
  );
}

/** Class, then (optionally) one of its sections. */
export function ClassFilter({
  classId,
  sectionId,
  onChange,
}: {
  classId: string;
  sectionId: string;
  onChange: (classId: string, sectionId: string) => void;
}) {
  const classes = useAsync(() => api.fees.classes(), []);
  const sections = classes.data?.find((c) => c.id === classId)?.sections ?? [];
  return (
    <>
      <Field label="Class" className="min-w-36">
        <Select value={classId} onChange={(v) => onChange(v, "")}>
          <option value="">All classes</option>
          {classes.data?.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </Select>
      </Field>
      {sections.length ? (
        <Field label="Section" className="min-w-36">
          <Select value={sectionId} onChange={(v) => onChange(classId, v)}>
            <option value="">All sections</option>
            {sections.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </Select>
        </Field>
      ) : null}
    </>
  );
}

/** A button that opens a form in a dialog. The form closes it through `done`. */
export function FormDialog({
  label,
  title,
  description,
  variant = "secondary",
  size = "md",
  disabled,
  children,
}: {
  label: React.ReactNode;
  title: string;
  description?: string;
  variant?: "primary" | "secondary" | "ghost";
  size?: "sm" | "md";
  disabled?: boolean;
  children: (done: () => void) => React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <Button variant={variant} size={size} disabled={disabled} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <DialogContent title={title} description={description} className="max-h-[90dvh] overflow-y-auto">
        {open ? children(() => setOpen(false)) : null}
      </DialogContent>
    </Dialog>
  );
}

/** Approve in one step; a rejection needs a reason. */
export function DecideButtons({
  what,
  onDecide,
  approveLabel = "Approve",
}: {
  what: string;
  approveLabel?: string;
  onDecide: (approve: boolean, note: string | null) => Promise<unknown>;
}) {
  return (
    <span className="flex gap-2">
      <FormDialog label={approveLabel} title={`${approveLabel}: ${what}`} size="sm" variant="primary">
        {(done) => <Decide approve label={approveLabel} onDecide={onDecide} done={done} />}
      </FormDialog>
      <FormDialog label="Reject" title={`Reject: ${what}`} size="sm">
        {(done) => <Decide approve={false} label="Reject" onDecide={onDecide} done={done} />}
      </FormDialog>
    </span>
  );
}

function Decide({
  approve,
  label,
  onDecide,
  done,
}: {
  approve: boolean;
  label: string;
  onDecide: (approve: boolean, note: string | null) => Promise<unknown>;
  done: () => void;
}) {
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        void run("decide", () => onDecide(approve, note.trim() || null).then(done));
      }}
    >
      <Field label={approve ? "Note (optional)" : "Reason"} required={!approve}>
        <Input value={note} maxLength={500} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" variant={approve ? "primary" : "danger"} loading={!!busy} disabled={!approve && note.trim().length < 3}>
        {label}
      </Button>
    </form>
  );
}

/** A report as a printable table: text left, figures right. */
export function ReportTable({ report }: { report: Report }) {
  return (
    <article className="print:text-[11px]">
      <header className="mb-4">
        <p className="text-sm text-muted-foreground">{report.school_name}</p>
        <h2 className="font-display text-xl font-semibold">{report.title}</h2>
        {report.subtitle ? <p className="text-sm">{report.subtitle}</p> : null}
        <p className="text-xs text-muted-foreground">Generated {formatDateTime(report.generated_at)}</p>
      </header>
      {report.rows.length === 0 ? (
        <p className="rounded-lg border border-dashed border-border p-8 text-center text-sm text-muted-foreground">
          No records for these choices.
        </p>
      ) : (
        <div
          className="overflow-x-auto rounded-lg border border-border print:overflow-visible print:border-0"
          tabIndex={0}
          role="region"
          aria-label={report.title}
        >
          <table className="w-full border-collapse text-sm print:text-[11px]">
            <thead className="bg-surface-sunken text-left print:bg-transparent">
              <tr>
                {report.columns.map((c) => (
                  <th key={c} scope="col" className="whitespace-nowrap border-b border-border px-3 py-2 font-semibold">
                    {c}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {report.rows.map((row, i) => (
                <tr key={i} className="border-b border-border last:border-0 print:break-inside-avoid">
                  {row.map((cell, j) => (
                    <td
                      key={j}
                      className={`whitespace-nowrap px-3 py-1.5 ${/^-?[\d,]+(\.\d+)?$/.test(String(cell ?? "")) ? "text-right tabular-nums" : ""}`}
                    >
                      {cell ?? ""}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {report.notes.length ? (
        <ul className="mt-3 list-disc pl-5 text-xs text-muted-foreground">
          {report.notes.map((n) => (
            <li key={n}>{n}</li>
          ))}
        </ul>
      ) : null}
    </article>
  );
}
