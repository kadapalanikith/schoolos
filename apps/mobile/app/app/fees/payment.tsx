import { ApiError } from "@schoolos/api-client";
import { type CheckoutOut, formatMoney } from "@schoolos/types";
import { type Href, useLocalSearchParams, useRouter } from "expo-router";
import { useCallback, useEffect, useState } from "react";
import { ActivityIndicator } from "react-native";
import { Back, DocumentButton, useAction } from "@/components/academics";
import { Button } from "@/components/button";
import { useOnReturn } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { openCheckout } from "@/lib/checkout";

const WAITING = new Set(["created", "open"]);

/**
 * What became of one payment. "Confirmed" is shown only for the server's `paid`, which it sets only
 * after the provider confirmed the money. Closing the app, losing the network or coming back early
 * changes nothing: the screen asks again.
 */
export default function Payment() {
  const { order: id } = useLocalSearchParams<{ order: string }>();
  const router = useRouter();
  const [order, setOrder] = useState<CheckoutOut | null>(null);
  const [offline, setOffline] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  const { busy, error, run } = useAction();
  const check = useCallback(() => {
    if (!id) return;
    api.family
      .order(id)
      .then((o) => {
        setOrder(o);
        setOffline(null);
      })
      .catch((e: unknown) =>
        setOffline(e instanceof ApiError && e.status === 404 ? "This payment wasn't found." : "We can't reach SchoolOS right now."),
      )
      .finally(() => setTries((n) => n + 1));
  }, [id]);
  useOnReturn(check);
  const settled = order !== null && !WAITING.has(order.status);
  useEffect(() => {
    if (settled || tries === 0 || tries > 60) return;
    const t = setTimeout(check, tries < 10 ? 3000 : 10_000);
    return () => clearTimeout(t);
  }, [settled, tries, check]);
  const back = order ? `/app/fees?student=${order.student_id}` : "/app/fees";
  const amount = order ? formatMoney(order.amount_minor, order.currency) : "your payment";
  return (
    <Screen>
      <Back label="Fees" to={back} />
      {order && settled ? (
        order.status === "paid" ? (
          <>
            <Text variant="title" accessibilityRole="header">
              Payment confirmed
            </Text>
            <Notice tone="success" title={amount}>
              {`For ${order.student_name}. Receipt ${order.receipt_number ?? ""}.`}
            </Notice>
            {order.test_mode ? <Notice tone="warning">This was a test payment. No money was received.</Notice> : null}
            {order.receipt_id ? (
              <DocumentButton
                label="Receipt"
                url={api.fees.documentUrl("receipts", order.receipt_id)}
                fileName={`receipt-${order.receipt_number ?? order.id}.pdf`}
                mime="application/pdf"
              />
            ) : null}
          </>
        ) : order.status === "review" ? (
          <>
            <Text variant="title" accessibilityRole="header">
              The school is checking this payment
            </Text>
            <Notice tone="warning">{`Something about ${amount} didn't match. Please don't pay again.`}</Notice>
          </>
        ) : (
          <>
            <Text variant="title" accessibilityRole="header">
              {order.status === "expired" ? "The payment page expired" : "The payment didn't go through"}
            </Text>
            <Notice tone="danger">
              {`Nothing was credited for ${amount}. If your bank shows that money left your account, ask the school office before paying again.`}
            </Notice>
          </>
        )
      ) : (
        <>
          <Text variant="title" accessibilityRole="header">
            Waiting for confirmation
          </Text>
          {offline ? (
            <Notice tone="warning" title={offline}>
              If you paid, don&apos;t pay again. This screen checks again by itself.
            </Notice>
          ) : (
            <ActivityIndicator accessibilityLabel="Checking" />
          )}
          <Text>We are asking the payment provider whether {amount} arrived. You can leave this screen: nothing is lost.</Text>
          <Button label="Check now" variant="secondary" onPress={check} />
          {order?.checkout_url ? (
            <Button
              label="I haven't paid yet: open the payment page"
              variant="ghost"
              loading={!!busy}
              onPress={() => void run("open", () => openCheckout(order.checkout_url ?? ""))}
            />
          ) : null}
          {error ? <Notice tone="danger">{error}</Notice> : null}
        </>
      )}
      <Button label="Back to fees" variant={settled ? "primary" : "ghost"} onPress={() => router.replace(back as Href)} />
    </Screen>
  );
}
