"use client";

import { type CloseStatus, type DayClose, type DayMethod, type Tone, formatMoney, parseAmount } from "@schoolos/types";
import { Badge, Button, Callout, Field, Input } from "@schoolos/ui";
import { Download } from "lucide-react";
import { useState } from "react";
import { ActionError, Cell, Row, Table, useAction } from "@/components/academics/common";
import { AmountField, FormDialog, Money } from "@/components/fees/common";
import { formatDayLong, useSchoolContext } from "@/components/ops/common";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

const STATUS: Record<CloseStatus, [string, Tone]> = {
  open: ["Not counted", "outline"],
  matched: ["Matches", "success"],
  difference: ["Difference", "danger"],
  changed: ["Records changed since", "warning"],
};

export default function DailyClosePage() {
  const ctx = useSchoolContext();
  const [day, setDay] = useState("");
  const shown = day || ctx.data?.today || "";
  const loaded = useAsync<DayClose | null>(() => (shown ? api.fees.dayClose(shown) : Promise.resolve(null)), [shown]);
  const [counted, setCounted] = useState<DayClose | null>(null);
  const d = counted?.day === shown ? counted : loaded.data;
  return (
    <RequirePermission permission="fees.record_payments">
      <PageHeader
        title="Daily close"
        description="Compare the money you hold, or your bank shows, with what SchoolOS recorded for the day."
        actions={
          <>
            <Field label="Day">
              <Input
                type="date"
                max={ctx.data?.today}
                value={shown}
                onChange={(e) => {
                  setCounted(null);
                  setDay(e.target.value);
                }}
              />
            </Field>
            {d?.methods.some((m) => m.payments) ? (
              <Button asChild variant="secondary" className="self-end">
                <a href={api.fees.receiptsOfDayUrl(shown)} download>
                  <Download aria-hidden /> All receipts
                </a>
              </Button>
            ) : null}
          </>
        }
      />
      {loaded.error ? <LoadError error={loaded.error} onRetry={loaded.reload} /> : null}
      {!d && !loaded.error ? <LoadingRows /> : null}
      {d ? (
        <div className="grid gap-4">
          <p className="font-medium">
            {formatDayLong(d.day)}: {formatMoney(d.expected_minor, d.currency)} recorded
          </p>
          {d.methods.length === 0 ? <Callout tone="info">No money was recorded on this day.</Callout> : null}
          {d.methods.length ? (
            <Table
              caption="Daily close"
              head={["How", "Payments", "Received", "Given back", "Should be", "Counted", "Difference", "Status", ""]}
            >
              {d.methods.map((m) => (
                <Row key={m.method}>
                  <Cell className="font-medium">{m.label}</Cell>
                  <Cell>{m.payments}</Cell>
                  <Cell>
                    <Money minor={m.received_minor} currency={d.currency} />
                  </Cell>
                  <Cell>
                    <Money minor={m.refunded_minor} currency={d.currency} />
                  </Cell>
                  <Cell>
                    <Money minor={m.expected_minor} currency={d.currency} className="font-semibold" />
                  </Cell>
                  <Cell>
                    {m.counted_minor === null ? "—" : <Money minor={m.counted_minor} currency={d.currency} />}
                    {m.counted_at ? (
                      <span className="block text-xs text-muted-foreground">
                        {m.counted_by_name}, {formatDateTime(m.counted_at)}
                        {m.note ? `: ${m.note}` : ""}
                      </span>
                    ) : null}
                  </Cell>
                  <Cell>{m.difference_minor === null ? "—" : <Money minor={m.difference_minor} currency={d.currency} />}</Cell>
                  <Cell>
                    <Badge tone={STATUS[m.status][1]}>{STATUS[m.status][0]}</Badge>
                  </Cell>
                  <Cell>
                    <FormDialog
                      label={m.status === "open" ? "Enter count" : "Count again"}
                      title={`${m.label}, ${formatDayLong(d.day)}`}
                      size="sm"
                    >
                      {(done) => (
                        <Count
                          m={m}
                          d={d}
                          onDone={(next) => {
                            done();
                            setCounted(next);
                          }}
                        />
                      )}
                    </FormDialog>
                  </Cell>
                </Row>
              ))}
            </Table>
          ) : null}
          <p className="text-sm text-muted-foreground">
            Counting changes no payment. A new count is kept beside the earlier ones; the history is in the “Daily close” report and the
            audit log.
          </p>
        </div>
      ) : null}
    </RequirePermission>
  );
}

function Count({ m, d, onDone }: { m: DayMethod; d: DayClose; onDone: (next: DayClose) => void }) {
  const [amount, setAmount] = useState("");
  const [negative, setNegative] = useState(false);
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  const typed = parseAmount(amount);
  const n = typed === null ? null : negative ? -typed : typed;
  const off = n !== null && n !== m.expected_minor;
  return (
    <form
      className="grid gap-4"
      onSubmit={(e) => {
        e.preventDefault();
        if (n === null) return;
        void run("save", () => api.fees.count({ day: d.day, method: m.method, counted_minor: n, note: note.trim() || null }).then(onDone));
      }}
    >
      <AmountField
        label={m.method === "cash" ? "Cash counted" : "Amount your bank or provider shows"}
        required
        value={amount}
        onChange={setAmount}
      />
      {m.expected_minor < 0 ? (
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="size-4" checked={negative} onChange={(e) => setNegative(e.target.checked)} />
          More was given back than received
        </label>
      ) : null}
      {off ? (
        <Callout tone="warning">
          That is {formatMoney(Math.abs(n - m.expected_minor), d.currency)} {n > m.expected_minor ? "more" : "less"} than SchoolOS recorded.
          Say why, or check the payments first.
        </Callout>
      ) : null}
      <Field label="Note" required={off}>
        <Input maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} />
      </Field>
      <ActionError error={error} />
      <Button type="submit" loading={!!busy} disabled={n === null || (off && note.trim().length < 3)}>
        Save count
      </Button>
    </form>
  );
}
