import { StyleSheet, View } from "react-native";
import { radius, space, useTheme } from "@/theme";
import { Text } from "./text";

export function ListCard({ items }: { items: { key: string; title: string; subtitle?: string; meta?: string }[] }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.list, { borderColor: colors.border, backgroundColor: colors.surface }]}>
      {items.map((it, i) => (
        <View
          key={it.key}
          accessible
          style={[styles.row, { borderTopColor: colors.border, borderTopWidth: i === 0 ? 0 : StyleSheet.hairlineWidth }]}
        >
          <View style={styles.flex}>
            <Text variant="heading">{it.title}</Text>
            {it.subtitle ? (
              <Text variant="caption" muted>
                {it.subtitle}
              </Text>
            ) : null}
          </View>
          {it.meta ? (
            <Text variant="label" muted>
              {it.meta}
            </Text>
          ) : null}
        </View>
      ))}
    </View>
  );
}

const styles = StyleSheet.create({
  list: { borderWidth: 1, borderRadius: radius.lg, overflow: "hidden" },
  row: { paddingHorizontal: space[4], paddingVertical: space[3], flexDirection: "row", alignItems: "center", gap: space[3] },
  flex: { flex: 1, gap: 2 },
});
