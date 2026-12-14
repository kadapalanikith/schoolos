import { useRouter } from "expo-router";
import { StyleSheet, View } from "react-native";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { useAuth, useSession } from "@/lib/auth/auth-context";
import { roleLabel } from "@/lib/format";
import { space } from "@/theme";

export default function WorkspaceHome() {
  const session = useSession();
  const { can } = useAuth();
  const router = useRouter();
  const ctx = session.context!;
  const multiple = session.contexts.filter((c) => c.available).length > 1;
  return (
    <Screen>
      <View style={styles.top}>
        <Text variant="caption" muted>
          {ctx.kind === "platform" ? "SchoolOS platform" : ctx.school_name} · {roleLabel(ctx.role)}
        </Text>
        <Text variant="title" accessibilityRole="header">
          Hello, {session.user.full_name.split(" ")[0]}
        </Text>
      </View>
      {ctx.school_status === "approved" && can("school.settings.manage") ? (
        <Notice tone="warning" title="Finish setting up your school">
          Confirm your school's details in the SchoolOS web workspace to activate it for staff and families.
        </Notice>
      ) : null}
      {can("students.read.linked_children") ? <Button label="My children" onPress={() => router.replace("/app/children")} /> : null}
      {can("platform.schools.review") ? (
        <Notice title="Platform administration">
          Review applications and manage schools here. Approve, reject and suspend from the web workspace, where every decision has full
          detail.
        </Notice>
      ) : null}
      {ctx.role === "teacher" || ctx.role === "student" ? (
        <Notice title="More is coming">Classes, attendance and marks arrive as your school starts using them.</Notice>
      ) : null}
      {multiple ? <Button label="Switch workspace" variant="secondary" onPress={() => router.push("/select-workspace")} /> : null}
    </Screen>
  );
}

const styles = StyleSheet.create({ top: { marginTop: space[4], gap: space[1] } });
