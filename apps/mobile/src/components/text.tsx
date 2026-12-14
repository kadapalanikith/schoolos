import { Text as RNText, type TextProps as RNTextProps, StyleSheet } from "react-native";
import { fontSize, fonts, useTheme } from "@/theme";

type Variant = "display" | "title" | "heading" | "body" | "label" | "caption";

const variants = StyleSheet.create({
  display: { fontFamily: fonts.display, fontSize: fontSize["3xl"][0], lineHeight: fontSize["3xl"][1], letterSpacing: -0.6 },
  title: { fontFamily: fonts.display, fontSize: fontSize["2xl"][0], lineHeight: fontSize["2xl"][1], letterSpacing: -0.3 },
  heading: { fontFamily: fonts.semibold, fontSize: fontSize.lg[0], lineHeight: fontSize.lg[1] },
  body: { fontFamily: fonts.regular, fontSize: fontSize.base[0], lineHeight: fontSize.base[1] },
  label: { fontFamily: fonts.semibold, fontSize: fontSize.sm[0], lineHeight: fontSize.sm[1] },
  caption: { fontFamily: fonts.regular, fontSize: fontSize.sm[0], lineHeight: fontSize.sm[1] },
});

export interface TextProps extends RNTextProps {
  variant?: Variant;
  muted?: boolean;
}

/** Themed text. Respects the OS font-size setting (allowFontScaling) up to 2x. */
export function Text({ variant = "body", muted, style, ...props }: TextProps) {
  const { colors } = useTheme();
  return (
    <RNText
      maxFontSizeMultiplier={2}
      style={[variants[variant], { color: muted ? colors.mutedForeground : colors.foreground }, style]}
      {...props}
    />
  );
}
