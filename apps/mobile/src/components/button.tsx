import { ActivityIndicator, Pressable, type PressableProps, StyleSheet, View } from "react-native";
import { radius, space, touchTarget, useTheme } from "@/theme";
import { Text } from "./text";

export interface ButtonProps extends Omit<PressableProps, "children"> {
  label: string;
  variant?: "primary" | "secondary" | "ghost";
  loading?: boolean;
  icon?: React.ReactNode;
}

/** 48dp minimum target, pressed feedback, busy state announced to screen readers. */
export function Button({ label, variant = "primary", loading, icon, disabled, style, ...props }: ButtonProps) {
  const { colors } = useTheme();
  const bg = variant === "primary" ? colors.primary : variant === "secondary" ? colors.surface : "transparent";
  const fg = variant === "primary" ? colors.primaryForeground : colors.foreground;
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={label}
      accessibilityState={{ disabled: !!(disabled || loading), busy: !!loading }}
      disabled={disabled || loading}
      style={(state) => [
        styles.base,
        {
          backgroundColor: bg,
          borderColor: variant === "secondary" ? colors.borderStrong : "transparent",
          opacity: disabled ? 0.5 : state.pressed ? 0.85 : 1,
        },
        typeof style === "function" ? style(state) : style,
      ]}
      {...props}
    >
      {loading ? <ActivityIndicator color={fg} /> : icon ? <View>{icon}</View> : null}
      <Text variant="label" style={{ color: fg, fontSize: 16 }}>
        {label}
      </Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  base: {
    minHeight: touchTarget.mobile,
    paddingHorizontal: space[5],
    borderRadius: radius.md,
    borderWidth: 1,
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: space[2],
  },
});
