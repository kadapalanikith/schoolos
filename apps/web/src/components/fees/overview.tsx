"use client";

import { type FinanceDashboard, formatMoney } from "@schoolos/types";
import { Badge, Button, Callout, Card, CardContent, CardHeader, CardTitle, EmptyState } from "@schoolos/ui";
import { Wallet } from "lucide-react";
import Link from "next/link";
import { Stat } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

const month = new Intl.DateTimeFormat("en-IN", { month: "short", year: "2-digit" });
const monthLabel = (ym: string) => month.format(new Date(Number(ym.slice(0, 4)), Number(ym.slice(5, 7)) - 1, 1));

export function OfficeOverview() {
  const { data: d, error, reload } = useAsync(() => api.fees.dashboard(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!d) return <LoadingRows />;
  const work = [
    ["Concessions to approve", "/app/fees/approvals", d.pending_concessions],
    ["Waivers and credit notes to approve", "/app/fees/approvals", d.pending_adjustments],
    ["Refunds to approve", "/app/fees/approvals", d.pending_refunds],
    ["Payments awaiting confirmation", "/app/fees/payments?status=pending", d.pending_payments],
    ["Online payments to check", "/app/fees/payments?view=online", d.orders_in_review],
    ["Draft invoices to issue", "/app/fees/invoices?status=draft", d.drafts],
    ["Days not counted yet", "/app/fees/daily-close", d.uncounted_days],
  ] as const;
  const nothing = d.billed_minor === 0 && d.collected_minor === 0 && d.outstanding_minor === 0 && d.drafts === 0;
  return (
    <div className="grid gap-6">
      {nothing ? (
        <EmptyState
          icon={<Wallet />}
          title="No fees billed yet"
          description="Create a fee plan, give it to a class, then create the invoices."
          action={
            <Button asChild>
              <Link href="/app/fees/plans">Set up fee plans</Link>
            </Button>
          }
        />
      ) : null}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="Collected today" value={formatMoney(d.collected_today_minor, d.currency)} />
        <Stat
          label="Collected this year"
          value={formatMoney(d.collected_minor, d.currency)}
          detail={`Billed: ${formatMoney(d.billed_minor, d.currency)}`}
        />
        <Stat label="Outstanding" value={formatMoney(d.outstanding_minor, d.currency)} detail="On all issued invoices" />
        <Stat
          label="Overdue"
          value={formatMoney(d.overdue_minor, d.currency)}
          tone={d.overdue_minor ? "danger" : undefined}
          detail={`${d.overdue_students} ${d.overdue_students === 1 ? "student" : "students"}`}
        />
      </div>
      {d.credits_held_minor ? (
        <Callout tone="info">
          Families have paid {formatMoney(d.credits_held_minor, d.currency)} in advance. It is used automatically for their next invoices.
        </Callout>
      ) : null}
      <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
        <Card>
          <CardHeader>
            <CardTitle>Billed and collected by month</CardTitle>
          </CardHeader>
          <CardContent>
            <Months d={d} />
          </CardContent>
        </Card>
        <Card>
          <CardHeader>
            <CardTitle>Needs attention</CardTitle>
          </CardHeader>
          <CardContent className="grid content-start gap-2 text-sm">
            {work.map(([label, href, n]) => (
              <Link key={label} className="flex justify-between gap-2 hover:underline" href={href}>
                <span>{label}</span> <Badge tone={n ? "warning" : "neutral"}>{n}</Badge>
              </Link>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

/** Two bars per month from a shared zero, with both amounts written out, so colour isn't needed to read it. */
function Months({ d }: { d: FinanceDashboard }) {
  const max = Math.max(1, ...d.months.flatMap((m) => [m.billed_minor, m.collected_minor]));
  return (
    <>
      <p className="mb-3 flex gap-4 text-xs text-muted-foreground" aria-hidden>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-border-strong" /> Billed
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-primary" /> Collected
        </span>
      </p>
      <ul className="grid gap-3" aria-label="Billed and collected by month">
        {d.months.map((m) => (
          <li key={m.month} className="grid grid-cols-[4rem_1fr] items-center gap-3 text-sm">
            <span>{monthLabel(m.month)}</span>
            <span className="grid gap-1">
              {(
                [
                  ["Billed", m.billed_minor, "bg-border-strong"],
                  ["Collected", m.collected_minor, "bg-primary"],
                ] as const
              ).map(([label, value, colour]) => (
                <span key={label} className="grid grid-cols-[1fr_8.5rem] items-center gap-2">
                  <span className="h-2.5" aria-hidden>
                    <span
                      className={`block h-full rounded-r ${colour}`}
                      style={{ width: `${(Math.max(0, value) / max) * 100}%`, minWidth: value > 0 ? 2 : 0 }}
                    />
                  </span>
                  <span className="text-right text-xs tabular-nums">
                    <span className="sr-only">{label}: </span>
                    {formatMoney(value, d.currency)}
                  </span>
                </span>
              ))}
            </span>
          </li>
        ))}
      </ul>
    </>
  );
}
