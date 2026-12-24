"use client";

import { formatMoney } from "@schoolos/types";
import { Button, Callout, Skeleton } from "@schoolos/ui";
import { use } from "react";
import { ActionError, useAction } from "@/components/academics/common";
import { LoadError } from "@/components/workspace/states";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";

/** Stands in for a payment provider's own page. The API has these routes in development only. */
export default function SimulatorPage({ params }: { params: Promise<{ ref: string }> }) {
  const { ref } = use(params);
  const { data: o, error, reload } = useAsync(() => api.simulator.order(ref), [ref]);
  const { busy, error: failed, run } = useAction();
  const choose = (outcome: "paid" | "paid_late" | "failed" | "expired") =>
    void run(outcome, () => api.simulator.choose(ref, outcome).then((r) => window.location.assign(r.return_url)));
  return (
    <main className="mx-auto grid min-h-dvh max-w-md content-center gap-5 p-6">
      <h1 className="font-display text-2xl font-semibold">Payment simulator</h1>
      <Callout tone="warning" title="Not a real payment page">
        For testing only. No card, bank or UPI details are asked for, and no money moves.
      </Callout>
      {error ? <LoadError error={error} onRetry={reload} /> : null}
      {!o && !error ? <Skeleton className="h-40" /> : null}
      {o ? (
        <>
          <p className="text-lg">
            <strong>{formatMoney(o.amount_minor, o.currency)}</strong>{" "}
            <span className="block text-sm text-muted-foreground">{o.description}</span>
          </p>
          {o.status === "open" ? (
            <div className="grid gap-2">
              <Button size="lg" loading={busy === "paid"} onClick={() => choose("paid")}>
                Pay
              </Button>
              <Button variant="secondary" loading={busy === "paid_late"} onClick={() => choose("paid_late")}>
                Pay, but lose the provider&apos;s message
              </Button>
              <Button variant="secondary" loading={busy === "failed"} onClick={() => choose("failed")}>
                Decline the payment
              </Button>
              <Button variant="ghost" loading={busy === "expired"} onClick={() => choose("expired")}>
                Let it expire
              </Button>
            </div>
          ) : (
            <>
              <p>This payment page is already finished ({o.status}).</p>
              <Button asChild>
                <a href={o.return_url}>Continue</a>
              </Button>
            </>
          )}
          <ActionError error={failed} />
        </>
      ) : null}
    </main>
  );
}
