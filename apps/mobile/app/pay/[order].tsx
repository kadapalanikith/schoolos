import { type Href, Redirect, useLocalSearchParams } from "expo-router";

/**
 * schoolos://pay/<order>: the button on the web page that a payment ends on. Anyone can open such a
 * link, so it carries no result; the payment screen asks the server.
 */
export default function PayReturn() {
  const { order } = useLocalSearchParams<{ order: string }>();
  const known = /^[0-9a-f-]{36}$/i.test(order ?? "");
  return <Redirect href={(known ? `/app/fees/payment?order=${order}` : "/app/fees") as Href} />;
}
