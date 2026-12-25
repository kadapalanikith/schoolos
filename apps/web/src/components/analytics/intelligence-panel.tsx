"use client";

import { formatMoney } from "@schoolos/types";
import { Badge, Button, Card, CardContent, CardHeader, CardTitle, EmptyState, Field } from "@schoolos/ui";
import { Download, Lightbulb } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Cell, Row, Table } from "@/components/academics/common";
import { Select, Stat } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useAsync } from "@/lib/use-async";

export function InstitutionalIntelligencePanel() {
  const { can } = useSession();
  const canOps = can("school.reports.read");
  const canFin = can("fees.reports.read");
  const [period, setPeriod] = useState<"daily" | "weekly" | "monthly">("monthly");

  const admin = useAsync(() => (canOps ? api.intelligence.admin({ period }) : Promise.resolve(null)), [canOps, period]);
  const academic = useAsync(() => (canOps ? api.intelligence.academic() : Promise.resolve(null)), [canOps]);
  const finance = useAsync(() => (canFin ? api.intelligence.finance() : Promise.resolve(null)), [canFin]);
  const insights = useAsync(() => (canOps || canFin ? api.intelligence.insights() : Promise.resolve(null)), [canOps, canFin]);

  if (!canOps && !canFin) return null;

  return (
    <section className="grid gap-6" aria-label="Institutional intelligence">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h2 className="text-lg font-semibold tracking-tight">Institutional intelligence</h2>
          <p className="text-sm text-muted-foreground">
            Traceable operational, academic, and ledger-derived financial metrics with explainable insights.
          </p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          {canOps ? (
            <Field label="Comparison window">
              <Select id="intel-period" value={period} onChange={(v) => setPeriod(v as "daily" | "weekly" | "monthly")}>
                <option value="daily">Daily</option>
                <option value="weekly">Weekly (7 days)</option>
                <option value="monthly">Monthly (30 days)</option>
              </Select>
            </Field>
          ) : null}
          {canOps ? (
            <Button asChild variant="secondary" size="sm">
              <a href={api.intelligence.reportUrl("admin_overview", "csv")}>
                <Download className="mr-1.5 size-4" aria-hidden="true" />
                Overview CSV
              </a>
            </Button>
          ) : null}
          {canFin ? (
            <Button asChild variant="secondary" size="sm">
              <a href={api.intelligence.reportUrl("finance_summary", "pdf")}>
                <Download className="mr-1.5 size-4" aria-hidden="true" />
                Finance PDF
              </a>
            </Button>
          ) : null}
        </div>
      </div>

      {/* Actionable operational insights */}
      {insights.error ? (
        <LoadError error={insights.error} onRetry={insights.reload} />
      ) : !insights.data ? (
        <LoadingRows rows={2} />
      ) : (
        <Card>
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              <Lightbulb className="size-4 text-primary" aria-hidden="true" />
              Actionable operational insights
            </CardTitle>
          </CardHeader>
          <CardContent>
            {insights.data.insights.length === 0 ? (
              <EmptyState
                title="No operational alerts right now"
                description="Attendance, collections, announcements, and worker queues are within normal thresholds."
              />
            ) : (
              <ul className="grid gap-3">
                {insights.data.insights.map((ins) => (
                  <li key={ins.id} className="rounded-lg border border-border p-3 text-sm">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-medium">{ins.title}</span>
                      <Badge tone={ins.severity === "attention" ? "danger" : ins.severity === "warning" ? "warning" : "neutral"}>
                        {ins.category} · {ins.current_value}
                      </Badge>
                    </div>
                    <p className="mt-1 text-muted-foreground">{ins.reason}</p>
                    <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
                      <span>Period: {ins.comparison_period}</span>
                      <Link className="font-medium text-primary hover:underline" href={ins.action_href}>
                        {ins.recommended_action}
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      )}

      {/* School administration operational KPIs */}
      {canOps && admin.data ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <Stat label="Active enrollments" value={admin.data.active_enrollments} detail={`${admin.data.total_students} total students`} />
          <Stat
            label="Attendance rate"
            value={admin.data.attendance_rate ? `${admin.data.attendance_rate}%` : "—"}
            detail={
              admin.data.attendance_comparison.delta
                ? `${Number(admin.data.attendance_comparison.delta) >= 0 ? "+" : ""}${admin.data.attendance_comparison.delta} pp vs prior`
                : admin.data.attendance_comparison.current_label
            }
          />
          <Stat
            label="Net collected"
            value={formatMoney(admin.data.collected_minor, admin.data.currency)}
            detail={`Outstanding: ${formatMoney(admin.data.outstanding_minor, admin.data.currency)}`}
          />
          <Stat
            label="Pending admin tasks"
            value={
              admin.data.outstanding_tasks.pending_student_leave +
              admin.data.outstanding_tasks.pending_staff_leave +
              admin.data.outstanding_tasks.pending_guardian_links +
              admin.data.pending_fee_approvals
            }
            detail={`${admin.data.outstanding_tasks.unmarked_registers_today} unmarked registers today`}
          />
        </div>
      ) : null}

      {/* Attendance vs Academic aggregate bands */}
      {canOps && academic.data && academic.data.attendance_vs_academics.length > 0 ? (
        <Card>
          <CardHeader>
            <CardTitle>Attendance vs academic performance (aggregate bands)</CardTitle>
          </CardHeader>
          <CardContent>
            <Table caption="Attendance vs academic performance" head={["Attendance band", "Students", "Average %", "Pass rate"]}>
              {academic.data.attendance_vs_academics.map((b) => (
                <Row key={b.band}>
                  <Cell className="font-medium">{b.band}</Cell>
                  <Cell className="tabular-nums">{b.student_count}</Cell>
                  <Cell className="tabular-nums">{b.average_percent ? `${b.average_percent}%` : "—"}</Cell>
                  <Cell className="tabular-nums">{b.pass_rate ? `${b.pass_rate}%` : "—"}</Cell>
                </Row>
              ))}
            </Table>
          </CardContent>
        </Card>
      ) : null}

      {/* Finance intelligence summary */}
      {canFin && finance.data ? (
        <Card>
          <CardHeader>
            <CardTitle>Financial intelligence ({finance.data.currency})</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4">
            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <Stat label="Total invoiced" value={formatMoney(finance.data.total_invoiced_minor, finance.data.currency)} />
              <Stat
                label="Total collected"
                value={formatMoney(finance.data.total_collected_minor, finance.data.currency)}
                detail={finance.data.collection_rate_percent ? `${finance.data.collection_rate_percent}% collection rate` : undefined}
              />
              <Stat
                label="Overdue amount"
                value={formatMoney(finance.data.overdue_amount_minor, finance.data.currency)}
                detail={`${finance.data.overdue_installments_count} overdue invoices`}
                tone={finance.data.overdue_amount_minor > 0 ? "warning" : undefined}
              />
              <Stat
                label="Upcoming 30-day dues"
                value={formatMoney(finance.data.upcoming_30d_minor, finance.data.currency)}
                detail={`Next 7d: ${formatMoney(finance.data.upcoming_7d_minor, finance.data.currency)}`}
              />
            </div>
          </CardContent>
        </Card>
      ) : null}
    </section>
  );
}
