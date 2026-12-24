"use client";

import { Callout, EmptyState } from "@schoolos/ui";
import { Wallet } from "lucide-react";
import { Cell, Row, Table } from "@/components/academics/common";
import { formatDay } from "@/components/ops/common";
import { LoadError, LoadingRows } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { InvoiceBadge, Money } from "./common";

/** A student sees what is due and when, only if the school switched it on: no payments, no family details. */
export function OwnFees() {
  const { data, error, reload } = useAsync(() => api.family.own(), []);
  if (error) return <LoadError error={error} onRetry={reload} />;
  if (!data) return <LoadingRows />;
  if (!data.enabled) {
    return (
      <Callout tone="info" title="Fees are shown to your parents">
        Your school shares fee information with your parents or guardians only.
      </Callout>
    );
  }
  if (data.items.length === 0) return <EmptyState icon={<Wallet />} title="Nothing is due" description="New fees appear here." />;
  return (
    <Table caption="Fees" head={["Fee", "Due", "Amount", "Still to pay", "Status"]}>
      {data.items.map((i, n) => (
        <Row key={n}>
          <Cell className="font-medium">{i.title}</Cell>
          <Cell>{formatDay(i.due_on)}</Cell>
          <Cell>
            <Money minor={i.total_minor} currency={data.currency} />
          </Cell>
          <Cell>
            <Money minor={i.outstanding_minor} currency={data.currency} />
          </Cell>
          <Cell>
            <InvoiceBadge status={i.status} />
          </Cell>
        </Row>
      ))}
    </Table>
  );
}
