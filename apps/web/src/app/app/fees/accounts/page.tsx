"use client";

import type { AccountRow, Page } from "@schoolos/types";
import { Badge, Card, CardContent, EmptyState, Field, Input } from "@schoolos/ui";
import { Users } from "lucide-react";
import Link from "next/link";
import { useState } from "react";
import { Cell, Row, Table } from "@/components/academics/common";
import { ClassFilter, Money, useDebounced } from "@/components/fees/common";
import { Select } from "@/components/ops/common";
import { Pager } from "@/components/workspace/audit-table";
import { PageHeader } from "@/components/workspace/page-header";
import { LoadError, LoadingRows, RequirePermission } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

type Show = "all" | "due" | "overdue" | "credit" | "no_plan";
const SHOW: Record<Show, string> = {
  all: "Everyone",
  due: "With something to pay",
  overdue: "With overdue invoices",
  credit: "Paid in advance",
  no_plan: "Without a fee plan",
};

export default function AccountsPage() {
  const [q, setQ] = useState("");
  const term = useDebounced(q.trim());
  const [f, setF] = useState({ class_id: "", section_id: "", show: "all" as Show, page: 1 });
  const { data, error, reload } = useAsync<Page<AccountRow>>(() => api.fees.accounts({ ...f, q: term }), [term, f]);
  return (
    <RequirePermission permission="fees.manage">
      <PageHeader title="Student accounts" description="Each student's fee plan, balance and full history." />
      <Card className="mb-4">
        <CardContent className="flex flex-wrap items-end gap-3 pt-6">
          <Field label="Search" className="min-w-56 flex-1">
            <Input
              type="search"
              placeholder="Name or admission number"
              value={q}
              onChange={(e) => {
                setQ(e.target.value);
                setF({ ...f, page: 1 });
              }}
            />
          </Field>
          <ClassFilter
            classId={f.class_id}
            sectionId={f.section_id}
            onChange={(class_id, section_id) => setF({ ...f, class_id, section_id, page: 1 })}
          />
          <Field label="Show" className="min-w-48">
            <Select value={f.show} onChange={(v) => setF({ ...f, show: v as Show, page: 1 })}>
              {Object.entries(SHOW).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </Select>
          </Field>
        </CardContent>
      </Card>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!data && !error ? <LoadingRows /> : null}
      {data?.items.length === 0 ? (
        <EmptyState icon={<Users />} title="No students match" description="Change the search or the filters." />
      ) : null}
      {data?.items.length ? (
        <Table caption="Student accounts" head={["Student", "Class", "Fee plan", "Overdue", "Balance"]}>
          {data.items.map((s) => (
            <Row key={s.student_id}>
              <Cell>
                <Link className="font-medium hover:underline" href={`/app/fees/accounts/${s.student_id}`}>
                  {s.student_name}
                </Link>
                <span className="block text-xs text-muted-foreground">{s.admission_number}</span>
              </Cell>
              <Cell>{s.section_label ?? "—"}</Cell>
              <Cell>{s.plans ? `${s.plans}` : <Badge tone="warning">None</Badge>}</Cell>
              <Cell>{s.overdue_minor ? <Money minor={s.overdue_minor} className="font-medium text-danger" /> : "—"}</Cell>
              <Cell>
                {s.balance_minor < 0 ? (
                  <span>
                    <Money minor={-s.balance_minor} /> <span className="text-muted-foreground">in advance</span>
                  </span>
                ) : (
                  <Money minor={s.balance_minor} className="font-medium" />
                )}
              </Cell>
            </Row>
          ))}
        </Table>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => setF({ ...f, page })} /> : null}
    </RequirePermission>
  );
}
