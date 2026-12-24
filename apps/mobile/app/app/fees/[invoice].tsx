import { CONCESSION_KIND, formatMoney } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { StyleSheet, View } from "react-native";
import { Back, DocumentButton } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { InvoicePill } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Card, formatDay } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

export default function Invoice() {
  const { invoice: id } = useLocalSearchParams<{ invoice: string }>();
  const state = useAsync(() => api.family.invoice(id), [id]);
  return (
    <Screen>
      <Back label="Fees" to={state.data ? `/app/fees?student=${state.data.invoice.student_id}` : "/app/fees"} />
      <AsyncView state={state}>
        {(d) => {
          const i = d.invoice;
          const money = (n: number) => formatMoney(n, i.currency);
          return (
            <>
              <Text variant="title" accessibilityRole="header">
                {i.title}
              </Text>
              <Text muted>
                {i.number} for {i.student_name} · due {formatDay(i.due_on)}
              </Text>
              <InvoicePill status={i.status} />
              {i.status === "cancelled" ? <Notice>This invoice was cancelled. Nothing is due on it.</Notice> : null}
              <Card>
                {d.lines.map((l) => (
                  <View key={l.position} style={styles.item}>
                    <View style={styles.between}>
                      <Text style={styles.flex}>{l.description}</Text>
                      <Text>{money(l.gross_minor)}</Text>
                    </View>
                    {l.concessions.map((c) => (
                      <View key={c.concession_id} style={styles.between}>
                        <Text variant="caption" muted style={styles.flex}>
                          {CONCESSION_KIND[c.kind]} concession
                        </Text>
                        <Text variant="caption" muted>
                          {money(-c.amount_minor)}
                        </Text>
                      </View>
                    ))}
                    {l.tax_minor ? (
                      <View style={styles.between}>
                        <Text variant="caption" muted style={styles.flex}>
                          {d.tax_label}
                        </Text>
                        <Text variant="caption" muted>
                          {money(l.tax_minor)}
                        </Text>
                      </View>
                    ) : null}
                  </View>
                ))}
              </Card>
              <Card>
                {(
                  [
                    ["Total", i.total_minor],
                    ["Paid", i.paid_minor],
                    ["Credited", i.credited_minor],
                    ["Still to pay", i.outstanding_minor],
                  ] as const
                ).map(([label, n]) => (
                  <View key={label} style={styles.between}>
                    <Text variant={label === "Still to pay" ? "label" : "body"}>{label}</Text>
                    <Text variant={label === "Still to pay" ? "label" : "body"}>{money(n)}</Text>
                  </View>
                ))}
              </Card>
              <DocumentButton
                label="Download invoice"
                url={api.fees.documentUrl("invoices", i.id)}
                fileName={`invoice-${i.number ?? i.id}.pdf`}
                mime="application/pdf"
              />
            </>
          );
        }}
      </AsyncView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[3] },
  flex: { flex: 1 },
  item: { gap: space[1] },
});
