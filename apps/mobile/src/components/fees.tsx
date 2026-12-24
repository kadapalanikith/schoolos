import {
  type FamilyAccount,
  INVOICE_STATUS,
  type InvoiceOut,
  type InvoiceStatus,
  PAYMENT_STATUS,
  REFUND_STATUS,
  type Tone,
  formatMoney,
  parseAmount,
  plainAmount,
} from "@schoolos/types";
import { type Href, useFocusEffect, useRouter } from "expo-router";
import { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Pressable, StyleSheet, View } from "react-native";
import { DocumentButton, ForChild, Pill, useAction } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, Stat, formatDay } from "@/components/ops";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { openCheckout } from "@/lib/checkout";
import { useAsync } from "@/lib/use-async";
import { radius, space, touchTarget, useTheme } from "@/theme";

/** The shared labels use the web badge's tones; the app has no outlined or brand-coloured pill. */
export function StatePill({ state: [label, tone] }: { state: [string, Tone] }) {
  return <Pill label={label} tone={tone === "outline" ? "neutral" : tone === "primary" ? "info" : tone} />;
}
export const InvoicePill = ({ status }: { status: InvoiceStatus }) => <StatePill state={INVOICE_STATUS[status]} />;

const OPEN = new Set<InvoiceStatus>(["issued", "partially_paid", "overdue"]);

/** Runs `refresh` when the screen is shown again and when the app returns to the front, for example from the payment page. */
export function useOnReturn(refresh: () => void) {
  const ref = useRef(refresh);
  ref.current = refresh;
  useFocusEffect(useCallback(() => ref.current(), []));
  useEffect(() => {
    const sub = AppState.addEventListener("change", (s) => {
      if (s === "active") ref.current();
    });
    return () => sub.remove();
  }, []);
}

/** Collections at a glance. Recording money and approvals need the web workspace's full detail. */
export function OfficeSummary() {
  const state = useAsync(() => api.fees.dashboard(), []);
  useOnReturn(state.reload);
  return (
    <AsyncView state={state}>
      {(d) => (
        <>
          <View style={styles.stats}>
            <Stat label="Collected today" value={formatMoney(d.collected_today_minor, d.currency)} />
            <Stat label="Collected this year" value={formatMoney(d.collected_minor, d.currency)} />
            <Stat label="Outstanding" value={formatMoney(d.outstanding_minor, d.currency)} />
            <Stat label="Overdue" value={formatMoney(d.overdue_minor, d.currency)} />
          </View>
          <Card>
            <Text variant="heading">Needs attention</Text>
            {(
              [
                ["Requests to approve", d.pending_concessions + d.pending_adjustments + d.pending_refunds],
                ["Payments awaiting confirmation", d.pending_payments],
                ["Online payments to check", d.orders_in_review],
                ["Draft invoices", d.drafts],
                ["Days not counted", d.uncounted_days],
              ] as const
            ).map(([label, n]) => (
              <View key={label} style={styles.between}>
                <Text style={styles.flex}>{label}</Text>
                <Text variant="label">{n}</Text>
              </View>
            ))}
          </Card>
          <Notice>Record payments, approve requests and run reports in the SchoolOS web workspace.</Notice>
        </>
      )}
    </AsyncView>
  );
}

/** What a student may see, if the school allows it at all. */
export function OwnFees() {
  const state = useAsync(() => api.family.own(), []);
  return (
    <AsyncView state={state}>
      {(d) =>
        !d.enabled ? (
          <Notice title="Fees are shown to your parents">Your school shares fee information with parents and guardians only.</Notice>
        ) : d.items.length === 0 ? (
          <Notice>Nothing is due.</Notice>
        ) : (
          d.items.map((i, n) => (
            <Card key={n}>
              <Text variant="heading">{i.title}</Text>
              <InvoicePill status={i.status} />
              <Text>
                {formatMoney(i.outstanding_minor, d.currency)} of {formatMoney(i.total_minor, d.currency)} still to pay
              </Text>
              <Text variant="caption" muted>
                Due {formatDay(i.due_on)}
              </Text>
            </Card>
          ))
        )
      }
    </AsyncView>
  );
}

export const FamilyFees = () => <ForChild>{(c) => <ChildAccount studentId={c.student_id} name={c.full_name} />}</ForChild>;

function ChildAccount({ studentId, name }: { studentId: string; name: string }) {
  const router = useRouter();
  const state = useAsync(() => api.family.account(studentId), [studentId]);
  useOnReturn(state.reload);
  return (
    <AsyncView state={state}>
      {(a) => {
        const cur = a.summary.currency;
        const order = a.open_order;
        return (
          <>
            <View style={styles.stats}>
              <Stat label="To pay" value={formatMoney(a.summary.outstanding_minor, cur)} />
              <Stat label="Overdue" value={formatMoney(a.summary.overdue_minor, cur)} />
              {a.summary.credit_minor ? <Stat label="Paid in advance" value={formatMoney(a.summary.credit_minor, cur)} /> : null}
            </View>
            {order ? (
              <Notice tone="warning" title="A payment is not finished">
                <Text>
                  {formatMoney(order.amount_minor, cur)} was started but isn&apos;t confirmed. If you already paid, don&apos;t pay again.
                </Text>
                <Button label="Check its status" onPress={() => router.push(`/app/fees/payment?order=${order.id}` as Href)} />
              </Notice>
            ) : null}
            <Invoices a={a} />
            <Card>
              <Text variant="heading">Payments and receipts</Text>
              {a.payments.length === 0 ? <Text muted>No payments yet.</Text> : null}
              {a.payments.map((p) => (
                <View key={p.id} style={styles.item}>
                  <View style={styles.between}>
                    <Text variant="label">{formatMoney(p.amount_minor, cur)}</Text>
                    <StatePill state={PAYMENT_STATUS[p.status]} />
                  </View>
                  <Text variant="caption" muted>
                    {formatDay(p.received_on)} · {p.method_label}
                    {p.refunded_minor ? ` · ${formatMoney(p.refunded_minor, cur)} returned` : ""}
                  </Text>
                  {p.receipt_id ? (
                    <DocumentButton
                      label={`Receipt ${p.receipt_number ?? ""}`}
                      url={api.fees.documentUrl("receipts", p.receipt_id)}
                      fileName={`receipt-${p.receipt_number ?? p.id}.pdf`}
                      mime="application/pdf"
                    />
                  ) : null}
                </View>
              ))}
              {a.refunds.map((r) => (
                <View key={r.id} style={styles.item}>
                  <View style={styles.between}>
                    <Text variant="label">Refund of {formatMoney(r.amount_minor, cur)}</Text>
                    <StatePill state={REFUND_STATUS[r.status]} />
                  </View>
                  {r.receipt_id ? (
                    <DocumentButton
                      label="Refund receipt"
                      url={api.fees.documentUrl("receipts", r.receipt_id)}
                      fileName="refund-receipt.pdf"
                      mime="application/pdf"
                    />
                  ) : null}
                </View>
              ))}
            </Card>
            <Card>
              <Text variant="heading">Fee plan</Text>
              <Text>{a.plans.join(", ") || "No fee plan has been set yet."}</Text>
              {a.concessions.map((c) => (
                <Pill key={c} label={c} tone="success" />
              ))}
              {a.upcoming.map((u, i) => (
                <View key={i} style={styles.between}>
                  <Text style={styles.flex}>
                    {u.label}, due {formatDay(u.due_on)}
                  </Text>
                  <Text>{formatMoney(u.amount_minor, cur)}</Text>
                </View>
              ))}
              {a.upcoming.length ? (
                <Text variant="caption" muted>
                  Not billed yet. Before tax and concessions.
                </Text>
              ) : null}
            </Card>
            <DocumentButton
              label="Statement for this year"
              url={api.fees.documentUrl("statements", studentId)}
              fileName={`fee-statement-${name}.pdf`}
              mime="application/pdf"
            />
            <Button
              label="Ask the school office"
              variant="secondary"
              onPress={() => router.push(`/app/messages?new=fees&student=${studentId}` as Href)}
            />
          </>
        );
      }}
    </AsyncView>
  );
}

function Invoices({ a }: { a: FamilyAccount }) {
  const router = useRouter();
  const { colors } = useTheme();
  const cur = a.summary.currency;
  const open = a.invoices.filter((i) => OPEN.has(i.status) && i.outstanding_minor > 0);
  const earlier = a.invoices.filter((i) => !open.includes(i));
  const [chosen, setChosen] = useState<Record<string, string>>({});
  const [all, setAll] = useState(false);
  const { busy, error, run } = useAction();
  // Sent again unchanged when the same request is repeated, so one tap too many can't start a second payment.
  const key = useRef<{ for: string; value: string } | null>(null);
  const parts = open
    .filter((i) => i.id in chosen)
    .map((i) => ({ i, amount: a.allow_partial ? parseAmount(chosen[i.id] ?? "") : i.outstanding_minor }));
  const bad = parts.some((p) => !p.amount || p.amount > p.i.outstanding_minor);
  const total = parts.reduce((n, p) => n + (p.amount ?? 0), 0);
  const small = total > 0 && total < a.min_online_minor;
  const pay = () =>
    void run("pay", async () => {
      const allocations = parts.map((p) => ({ invoice_id: p.i.id, amount_minor: p.amount ?? 0 }));
      const what = JSON.stringify(allocations);
      if (key.current?.for !== what) key.current = { for: what, value: `app-${a.student_id}-${Date.now().toString(36)}` };
      const order = await api.family.checkout({
        student_id: a.student_id,
        allocations,
        client: "mobile",
        idempotency_key: key.current.value,
      });
      // The status screen first: whatever happens in the browser, the person comes back to it.
      router.push(`/app/fees/payment?order=${order.id}` as Href);
      if (order.checkout_url) await openCheckout(order.checkout_url);
    });
  const toggle = (i: InvoiceOut) =>
    setChosen((c) => {
      const next = { ...c };
      if (i.id in next) delete next[i.id];
      else next[i.id] = plainAmount(i.outstanding_minor);
      return next;
    });
  return (
    <Card>
      <Text variant="heading">Invoices</Text>
      {a.online_payments && a.test_mode ? (
        <Notice tone="warning" title="Test payments">
          No real money is taken. Receipts are marked as tests.
        </Notice>
      ) : null}
      {a.invoices.length === 0 ? <Text muted>No invoices yet.</Text> : open.length === 0 ? <Text>Nothing is due. Thank you.</Text> : null}
      {open.map((i) => {
        const on = i.id in chosen;
        return (
          <View key={i.id} style={styles.item}>
            <Pressable
              accessibilityRole={a.online_payments ? "checkbox" : "text"}
              accessibilityState={a.online_payments ? { checked: on } : undefined}
              accessibilityLabel={`${i.title}, ${formatMoney(i.outstanding_minor, cur)} due ${formatDay(i.due_on)}`}
              disabled={!a.online_payments}
              onPress={() => toggle(i)}
              style={[
                styles.pick,
                { borderColor: on ? colors.primary : colors.border, backgroundColor: on ? colors.primarySoft : colors.surface },
              ]}
            >
              <View style={styles.flex}>
                <Text variant="label">{i.title}</Text>
                <Text variant="caption" muted>
                  {i.number} · due {formatDay(i.due_on)}
                </Text>
                <InvoicePill status={i.status} />
              </View>
              <Text variant="label">{formatMoney(i.outstanding_minor, cur)}</Text>
            </Pressable>
            {on && a.allow_partial ? (
              <TextField
                label={`Amount to pay for ${i.title}`}
                keyboardType="decimal-pad"
                value={chosen[i.id]}
                onChangeText={(v) => setChosen({ ...chosen, [i.id]: v })}
                error={
                  (parseAmount(chosen[i.id] ?? "") ?? 0) > i.outstanding_minor
                    ? "That is more than what is due."
                    : parseAmount(chosen[i.id] ?? "")
                      ? null
                      : "Enter an amount."
                }
              />
            ) : null}
            <Button label={`See invoice ${i.number ?? ""}`} variant="ghost" onPress={() => router.push(`/app/fees/${i.id}` as Href)} />
          </View>
        );
      })}
      {open.length && a.online_payments ? (
        <>
          {small ? <Text>The smallest online payment is {formatMoney(a.min_online_minor, cur)}.</Text> : null}
          {error ? <Notice tone="danger">{error}</Notice> : null}
          <Button
            label={total ? `Pay ${formatMoney(total, cur)}` : "Choose what to pay"}
            loading={!!busy}
            disabled={!total || bad || small || !!a.open_order}
            onPress={pay}
          />
        </>
      ) : open.length ? (
        <Text muted>Your school doesn&apos;t take online payments here. Please pay at the school office.</Text>
      ) : null}
      {earlier.length ? (
        all ? (
          earlier.map((i) => (
            <Pressable
              key={i.id}
              accessibilityRole="link"
              onPress={() => router.push(`/app/fees/${i.id}` as Href)}
              style={[styles.between, styles.touch]}
            >
              <View style={styles.flex}>
                <Text>{i.title}</Text>
                <Text variant="caption" muted>
                  {i.number} · {formatMoney(i.total_minor, cur)}
                </Text>
              </View>
              <InvoicePill status={i.status} />
            </Pressable>
          ))
        ) : (
          <Button label={`Earlier invoices (${earlier.length})`} variant="secondary" onPress={() => setAll(true)} />
        )
      ) : null}
    </Card>
  );
}

const styles = StyleSheet.create({
  stats: { flexDirection: "row", flexWrap: "wrap", gap: space[3] },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: space[3] },
  flex: { flex: 1, gap: 2 },
  item: { gap: space[2] },
  touch: { minHeight: touchTarget.mobile },
  pick: {
    flexDirection: "row",
    alignItems: "center",
    gap: space[3],
    minHeight: touchTarget.mobile,
    borderWidth: 1,
    borderRadius: radius.md,
    padding: space[3],
  },
});
