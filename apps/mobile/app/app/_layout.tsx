import { type Href, Redirect, Slot, usePathname, useRouter } from "expo-router";
import { workspaceTabs } from "@schoolos/types";
import { Pressable, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { Text } from "@/components/text";
import { useAuth } from "@/lib/auth/auth-context";
import { NavIcon } from "@/lib/icons";
import { space, touchTarget, useTheme } from "@/theme";

/**
 * Protected workspace. Tabs come from the permissions the server granted for the
 * active context; the API enforces every permission again on each request, so this
 * only shapes navigation — it is not a security boundary.
 */
export default function WorkspaceLayout() {
  const { state } = useAuth();
  const pathname = usePathname();
  const router = useRouter();
  const insets = useSafeAreaInsets();
  const { colors } = useTheme();

  if (state.status !== "signed_in") return <Redirect href="/" />;
  if (!state.session.context) return <Redirect href="/select-workspace" />;
  const tabs = workspaceTabs(state.session.permissions);
  const current = pathname.replace(/^\/app\/?/, "");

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
          const active = tab.href === "" ? current === "" : current === tab.href || current.startsWith(`${tab.href}/`);
          const color = active ? colors.primary : colors.mutedForeground;
          return (
            <Pressable
              key={tab.id}
              accessibilityRole="tab"
              accessibilityState={{ selected: active }}
              accessibilityLabel={tab.label}
              onPress={() => router.replace((tab.href ? `/app/${tab.href}` : "/app") as Href)}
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
