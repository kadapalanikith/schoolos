import { errorMessage } from "@schoolos/api-client";
import type { ContextOption } from "@schoolos/types";
import { Redirect, useRouter } from "expo-router";
import { ChevronRight } from "lucide-react-native";
import { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { REASON_TEXT, roleLabel } from "@/lib/format";
import { radius, space, touchTarget, useTheme } from "@/theme";

export default function SelectWorkspace() {
  const { state, setSession, signOut } = useAuth();
  const router = useRouter();
  const { colors } = useTheme();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (state.status !== "signed_in") return <Redirect href="/" />;
  const { contexts } = state.session;

  async function choose(c: ContextOption) {
    const key = c.membership_id ?? "platform";
    setBusy(key);
    setError(null);
    try {
      setSession(await api.auth.selectContext(c.kind, c.membership_id ?? undefined));
      router.replace("/app");
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <Screen>
      <Text variant="title" accessibilityRole="header" style={styles.top}>
        Choose a workspace
      </Text>
      {contexts.length === 0 ? (
        <Notice title="No workspaces yet">Your account isn't linked to an active school. Contact your school office.</Notice>
      ) : (
        <View style={[styles.list, { borderColor: colors.border, backgroundColor: colors.surface }]}>
          {contexts.map((c, i) => (
            <Pressable
              key={c.membership_id ?? "platform"}
              accessibilityRole="button"
              accessibilityState={{ disabled: !c.available, busy: busy === (c.membership_id ?? "platform") }}
              disabled={!c.available || busy !== null}
              onPress={() => void choose(c)}
              style={({ pressed }) => [
                styles.row,
                { borderTopColor: colors.border, borderTopWidth: i === 0 ? 0 : StyleSheet.hairlineWidth, opacity: c.available ? 1 : 0.6 },
                pressed && { backgroundColor: colors.muted },
              ]}
            >
              <View style={styles.flex}>
                <Text variant="heading">{c.kind === "platform" ? "SchoolOS platform" : c.school_name}</Text>
                <Text variant="caption" muted>
                  {c.available ? roleLabel(c.role) : c.unavailable_reason ? REASON_TEXT[c.unavailable_reason] : "Unavailable"}
                </Text>
              </View>
              {c.available ? <ChevronRight color={colors.mutedForeground} size={20} /> : null}
            </Pressable>
          ))}
        </View>
      )}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Button label="Sign out" variant="ghost" onPress={() => void signOut().then(() => router.replace("/"))} />
    </Screen>
  );
}

const styles = StyleSheet.create({
  top: { marginTop: space[4] },
  flex: { flex: 1, gap: 2 },
  list: { borderWidth: 1, borderRadius: radius.lg, overflow: "hidden" },
  row: {
    minHeight: touchTarget.mobile + 16,
    paddingHorizontal: space[4],
    paddingVertical: space[3],
    flexDirection: "row",
    alignItems: "center",
    gap: space[3],
  },
});
