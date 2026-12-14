import { ROLES, type Role, mobileTabs } from "@schoolos/types";
import { Redirect, Slot, useGlobalSearchParams, useLocalSearchParams, useRouter } from "expo-router";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Text } from "@/components/text";
import { NavIcon } from "@/lib/icons";
import { space, touchTarget, useTheme } from "@/theme";

/**
 * Role-driven bottom navigation. Tabs come from @schoolos/types (max 5 per role),
 * so web and mobile share one information architecture.
 */
export default function RoleLayout() {
  const { role } = useLocalSearchParams<{ role: string }>();
  const { section } = useGlobalSearchParams<{ section?: string }>();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { colors } = useTheme();

  if (!ROLES.includes(role as Role)) return <Redirect href="/" />;
  const tabs = mobileTabs(role as Role);
  const current = section ?? "";

  return (
    <View style={styles.flex}>
      <View style={styles.flex}>
        <Slot />
      </View>
      <View
        accessibilityRole="tablist"
        style={[
          styles.bar,
          { paddingBottom: Math.max(insets.bottom, space[2]), backgroundColor: colors.surface, borderTopColor: colors.border },
        ]}
      >
        {tabs.map((tab) => {
          const active = tab.path === current;
          const color = active ? colors.primary : colors.mutedForeground;
          return (
            <Pressable
              key={tab.id}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel={tab.label}
              onPress={() =>
                tab.path
                  ? router.replace({ pathname: "/preview/[role]/[section]", params: { role, section: tab.path } })
                  : router.replace({ pathname: "/preview/[role]", params: { role } })
              }
              style={styles.tab}
            >
              <NavIcon name={tab.icon} color={color} />
              <Text variant="caption" numberOfLines={1} style={{ color, fontSize: 12 }}>
                {tab.label}
              </Text>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  flex: { flex: 1 },
  bar: { flexDirection: "row", borderTopWidth: StyleSheet.hairlineWidth, paddingTop: space[2] },
  tab: { flex: 1, minHeight: touchTarget.mobile, alignItems: "center", justifyContent: "center", gap: 2 },
});
