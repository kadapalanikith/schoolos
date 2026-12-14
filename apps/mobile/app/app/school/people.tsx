import { AsyncView } from "@/components/async-view";
import { ListCard } from "@/components/list-card";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { roleLabel } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function People() {
  const { can } = useAuth();
  const members = useAsync(() => api.school.members({ page_size: 100 }), []);
  if (!can("school.staff.manage"))
    return (
      <Screen>
        <Notice tone="danger">You don't have access to this page.</Notice>
      </Screen>
    );
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        People
      </Text>
      <Text muted>Invite people and verify guardians in the web workspace.</Text>
      <AsyncView state={members}>
        {(page) => (
          <ListCard
            items={page.items.map((m) => ({
              key: m.membership_id,
              title: m.full_name,
              subtitle: `${roleLabel(m.role)}${m.email_masked ? ` · ${m.email_masked}` : m.phone_masked ? ` · ${m.phone_masked}` : ""}`,
              meta: m.status,
            }))}
          />
        )}
      </AsyncView>
    </Screen>
  );
}
