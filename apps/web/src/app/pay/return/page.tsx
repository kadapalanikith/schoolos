"use client";

import { ApiError } from "@schoolos/api-client";
import { type CheckoutOut, formatMoney } from "@schoolos/types";
import { Button, Callout, Spinner } from "@schoolos/ui";
import { Download } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";

const WAITING = new Set(["created", "open"]);

/**
 * Where the payment provider sends the browser back to. Arriving here proves nothing: the page shows
 * only what the server has confirmed with the provider, and keeps asking until it knows.
 */
export default function ReturnPage() {
  return (
    <main className="mx-auto grid min-h-dvh max-w-md content-center gap-5 p-6">
      <Suspense fallback={<Spinner />}>
        <Outcome />
      </Suspense>
    </main>
  );
}

function Outcome() {
  const params = useSearchParams();
  const id = params.get("order") ?? "";
  if (params.get("client") === "mobile") {
    return (
      <>
        <h1 className="font-display text-2xl font-semibold">Go back to the SchoolOS app</h1>
        <p>The app shows whether your payment was confirmed. If you paid, you don&apos;t need to pay again.</p>
        <Button asChild size="lg">
          <a href={`schoolos://pay/${encodeURIComponent(id)}`}>Open SchoolOS</a>
        </Button>
      </>
    );
  }
  return <Status id={id} />;
}

function Status({ id }: { id: string }) {
  const [order, setOrder] = useState<CheckoutOut | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [tries, setTries] = useState(0);
  const check = useCallback(() => {
    api.family
      .order(id)
      .then((o) => {
        setOrder(o);
        setError(null);
      })
      .catch((e: unknown) => setError(e instanceof ApiError ? e : new ApiError(0, "network", "Couldn't reach SchoolOS.")))
      .finally(() => setTries((n) => n + 1));
  }, [id]);
  const settled = order !== null && !WAITING.has(order.status);
  useEffect(() => {
    if (settled || (error && !error.retryable && error.status !== 0) || tries > 40) return;
    const t = setTimeout(check, tries === 0 ? 0 : tries < 10 ? 2000 : 6000);
    return () => clearTimeout(t);
  }, [settled, error, tries, check]);
  const back = order ? `/app/fees?student=${order.student_id}` : "/app/fees";
  if (error && error.status === 401) {
    return (
      <>
        <h1 className="font-display text-2xl font-semibold">Sign in to see your payment</h1>
        <p>Your payment isn&apos;t affected. Sign in again to see whether it was confirmed.</p>
        <Button asChild size="lg">
          <Link href={`/login?next=${encodeURIComponent("/app/fees")}`}>Sign in</Link>
        </Button>
      </>
    );
  }
  if (error && !order) {
    return (
      <>
        <h1 className="font-display text-2xl font-semibold">{error.status === 404 ? "Payment not found" : "Couldn't check the payment"}</h1>
        <Callout tone="warning">{error.message} If you paid, don&apos;t pay again: look at your fees in a few minutes.</Callout>
        <div className="flex gap-2">
          <Button onClick={check}>Check again</Button>
          <Button asChild variant="secondary">
            <Link href="/app/fees">Go to fees</Link>
          </Button>
        </div>
      </>
    );
  }
  if (!order || !settled) {
    return (
      <div aria-live="polite" className="grid gap-4">
        <h1 className="flex items-center gap-3 font-display text-2xl font-semibold">
          {tries > 40 ? null : <Spinner />} Waiting for confirmation
        </h1>
        <p>
          We are asking the payment provider whether {order ? formatMoney(order.amount_minor, order.currency) : "your payment"} arrived.
          This can take a few minutes. You can leave this page: nothing is lost.
        </p>
        {tries > 8 ? (
          <div className="flex flex-wrap gap-2">
            {order?.checkout_url ? (
              <Button asChild variant="secondary">
                <a href={order.checkout_url}>I haven&apos;t paid yet: continue</a>
              </Button>
            ) : null}
            <Button asChild variant="ghost">
              <Link href={back}>Go to fees</Link>
            </Button>
          </div>
        ) : null}
      </div>
    );
  }
  const amount = formatMoney(order.amount_minor, order.currency);
  return (
    <div aria-live="polite" className="grid gap-4">
      {order.status === "paid" ? (
        <>
          <h1 className="font-display text-2xl font-semibold">Payment confirmed</h1>
          <Callout tone="success" title={amount}>
            For {order.student_name}. Receipt {order.receipt_number}.
          </Callout>
          {order.test_mode ? <Callout tone="warning">This was a test payment. No money was received.</Callout> : null}
          {order.receipt_id ? (
            <Button asChild variant="secondary">
              <a href={api.fees.documentUrl("receipts", order.receipt_id)} download>
                <Download aria-hidden /> Download receipt
              </a>
            </Button>
          ) : null}
        </>
      ) : order.status === "review" ? (
        <>
          <h1 className="font-display text-2xl font-semibold">The school is checking this payment</h1>
          <Callout tone="warning">
            Something about {amount} didn&apos;t match. The school office has been told. Please don&apos;t pay again.
          </Callout>
        </>
      ) : (
        <>
          <h1 className="font-display text-2xl font-semibold">
            {order.status === "expired" ? "The payment page expired" : "The payment didn't go through"}
          </h1>
          <Callout tone="danger">
            Nothing was credited for {amount}. If your bank shows that money left your account, ask the school office before paying again.
          </Callout>
        </>
      )}
      <Button asChild>
        <Link href={back}>Back to fees</Link>
      </Button>
    </div>
  );
}
