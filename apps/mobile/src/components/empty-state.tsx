import { StyleSheet, View } from "react-native";
import { radius, space, useTheme } from "@/theme";
import { Text } from "./text";

export function EmptyState({ icon, title, description }: { icon?: React.ReactNode; title: string; description?: string }) {
  const { colors } = useTheme();
  return (
    <View style={[styles.box, { borderColor: colors.borderStrong }]} accessible accessibilityRole="summary">
      {icon ? <View style={[styles.icon, { backgroundColor: colors.primarySoft }]}>{icon}</View> : null}
      <Text variant="heading" style={styles.center}>
        {title}
      </Text>
      {description ? (
        <Text muted style={styles.center}>
          {description}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { alignItems: "center", gap: space[2], borderWidth: 1, borderStyle: "dashed", borderRadius: radius.lg, padding: space[8] },
  icon: { width: 52, height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center", marginBottom: space[2] },
  center: { textAlign: "center" },
});
