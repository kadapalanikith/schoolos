import { StyleSheet, View } from "react-native";
import { radius, space, useTheme } from "@/theme";
import { Text } from "./text";

export function Badge({ label, tone = "neutral" }: { label: string; tone?: "neutral" | "accent" | "primary" }) {
  const { colors } = useTheme();
  const [bg, fg] =
    tone === "accent"
      ? [colors.accentSoft, colors.accentSoftForeground]
      : tone === "primary"
        ? [colors.primarySoft, colors.primarySoftForeground]
        : [colors.muted, colors.mutedForeground];
  return (
    <View style={[styles.badge, { backgroundColor: bg }]}>
      <Text variant="label" style={{ color: fg, fontSize: 12 }}>
        {label}
      </Text>
    </View>
  );
}

const styles = StyleSheet.create({
  badge: { alignSelf: "flex-start", borderRadius: radius.full, paddingHorizontal: space[3], paddingVertical: space[1] },
});
