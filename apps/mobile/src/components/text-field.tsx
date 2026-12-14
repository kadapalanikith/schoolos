import { useId } from "react";
import { StyleSheet, TextInput, type TextInputProps, View } from "react-native";
import { fonts, radius, space, touchTarget, useTheme } from "@/theme";
import { Text } from "./text";

export interface TextFieldProps extends TextInputProps {
  label: string;
  hint?: string;
  error?: string | null;
}

/** Labelled input with hint and error text announced to screen readers. */
export function TextField({ label, hint, error, style, ...props }: TextFieldProps) {
  const { colors } = useTheme();
  const id = useId();
  return (
    <View style={styles.wrap}>
      <Text variant="label" nativeID={`${id}-label`}>
        {label}
      </Text>
      <TextInput
        accessibilityLabel={label}
        accessibilityLabelledBy={`${id}-label`}
        accessibilityHint={error ?? hint}
        placeholderTextColor={colors.mutedForeground}
        maxFontSizeMultiplier={2}
        style={[
          styles.input,
          { borderColor: error ? colors.danger : colors.input, backgroundColor: colors.surface, color: colors.foreground },
          style,
        ]}
        {...props}
      />
      {error ? (
        <Text variant="caption" accessibilityLiveRegion="polite" style={{ color: colors.danger }}>
          {error}
        </Text>
      ) : hint ? (
        <Text variant="caption" muted>
          {hint}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  wrap: { gap: space[1] },
  input: {
    minHeight: touchTarget.mobile,
    borderWidth: 1,
    borderRadius: radius.md,
    paddingHorizontal: space[3],
    fontFamily: fonts.regular,
    fontSize: 16,
  },
});
