import { ROLES, ROLE_LABELS } from "@schoolos/types";
import { Link, Redirect, useRouter } from "expo-router";
import { ChevronRight } from "lucide-react-native";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { LogoSymbol } from "@/components/logo";
import { Screen } from "@/components/screen";
import { Notice } from "@/components/notice";
import { Text } from "@/components/text";
import { useAuth } from "@/lib/auth/auth-context";
import { radius, space, touchTarget, useTheme } from "@/theme";

/**
 * Entry point. Signed-in users go straight to their workspace (or pick one);
 * everyone else sees sign-in plus the design preview (sample data only).
 */
export default function Welcome() {
  const { colors } = useTheme();
  const { state, reload } = useAuth();
  const router = useRouter();
  if (state.status === "loading") {
    return (
      <View style={[styles.center, { backgroundColor: colors.background }]}>
        <ActivityIndicator color={colors.primary} accessibilityLabel="Loading" />
      </View>
    );
  }
  if (state.status === "signed_in") return <Redirect href={state.session.context ? "/app" : "/select-workspace"} />;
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
      {state.status === "offline" ? (
        <Notice tone="warning" title="You're offline">
          <Text>We couldn't reach SchoolOS to restore your session.</Text>
          <Button label="Try again" variant="secondary" onPress={() => void reload()} />
        </Notice>
      ) : null}
      <Text muted>One app for your school: staff, students and parents each see what is theirs.</Text>
      <Button label="Sign in" onPress={() => router.push("/sign-in")} />
      <Text variant="heading" accessibilityRole="header" style={styles.previewTitle}>
        Explore the app
      </Text>
      <Text muted>A preview of each role's layout with sample data. No sign-in needed and nothing here is real.</Text>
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
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  previewTitle: { marginTop: space[4] },
});
