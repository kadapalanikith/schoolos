import { ROLES, ROLE_LABELS } from "@schoolos/types";
import { Link } from "expo-router";
import { ChevronRight } from "lucide-react-native";
import { Pressable, StyleSheet, View } from "react-native";
import { Badge } from "@/components/badge";
import { LogoSymbol } from "@/components/logo";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { radius, space, touchTarget, useTheme } from "@/theme";

/**
 * P0 welcome screen. Sign-in (P1) will replace the role list: after login the
 * app routes straight to the user's active membership workspace.
 */
export default function Welcome() {
  const { colors } = useTheme();
  return (
    <Screen>
      <View style={styles.header}>
        <LogoSymbol size={48} />
        <Text variant="display" accessibilityRole="header">
          School
          <Text variant="display" style={{ color: colors.primary }}>
            OS
          </Text>
        </Text>
      </View>
      <Badge tone="accent" label="P0 · Foundation preview" />
      <Text muted>
        Sign-in arrives in the next phase. For now you can review how the app is organised for each role. Nothing here uses real data.
      </Text>
      <View style={[styles.list, { borderColor: colors.border, backgroundColor: colors.surface }]}>
        {ROLES.map((role, i) => (
          <Link key={role} href={{ pathname: "/preview/[role]", params: { role } }} asChild>
            <Pressable
              accessibilityRole="button"
              accessibilityHint={`Opens the ${ROLE_LABELS[role]} preview`}
              style={({ pressed }) => [
                styles.row,
                { borderTopColor: colors.border, borderTopWidth: i === 0 ? 0 : StyleSheet.hairlineWidth },
                pressed && { backgroundColor: colors.muted },
              ]}
            >
              <Text variant="heading" style={styles.flex}>
                {ROLE_LABELS[role]}
              </Text>
              <ChevronRight color={colors.mutedForeground} size={20} />
            </Pressable>
          </Link>
        ))}
      </View>
    </Screen>
  );
}

const styles = StyleSheet.create({
  header: { flexDirection: "row", alignItems: "center", gap: space[3], marginTop: space[6] },
  list: { borderWidth: 1, borderRadius: radius.lg, overflow: "hidden" },
  row: { minHeight: touchTarget.mobile + 8, paddingHorizontal: space[4], flexDirection: "row", alignItems: "center" },
  flex: { flex: 1 },
});
