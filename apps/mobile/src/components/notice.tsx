import { StyleSheet, View } from "react-native";
import { radius, space, useTheme } from "@/theme";
import { Text } from "./text";

export function Notice({
  tone = "info",
  title,
  children,
}: {
  tone?: "info" | "danger" | "success" | "warning";
  title?: string;
  children?: React.ReactNode;
}) {
  const { colors } = useTheme();
  const [bg, border] =
    tone === "danger"
      ? [colors.dangerSoft, colors.danger]
      : tone === "success"
        ? [colors.successSoft, colors.success]
        : tone === "warning"
          ? [colors.warningSoft, colors.warning]
          : [colors.primarySoft, colors.primary];
  return (
    <View
      accessibilityRole={tone === "danger" ? "alert" : "summary"}
      accessibilityLiveRegion="polite"
      style={[styles.box, { backgroundColor: bg, borderLeftColor: border }]}
    >
      {title ? <Text variant="label">{title}</Text> : null}
      {typeof children === "string" ? <Text>{children}</Text> : children}
    </View>
  );
}

const styles = StyleSheet.create({
  box: { borderLeftWidth: 4, borderRadius: radius.md, padding: space[3], gap: space[1] },
});
