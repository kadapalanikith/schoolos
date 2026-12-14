import { AsyncView } from "@/components/async-view";
import { ListCard } from "@/components/list-card";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";

export default function Schools() {
  const { can } = useAuth();
  const schools = useAsync(() => api.platform.schools({ page_size: 50 }), []);
  if (!can("platform.schools.manage"))
    return (
      <Screen>
        <Notice tone="danger">You don't have access to this page.</Notice>
      </Screen>
    );
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Schools
      </Text>
      <AsyncView state={schools}>
        {(page) =>
          page.items.length === 0 ? (
            <Notice>No schools yet.</Notice>
          ) : (
            <ListCard
              items={page.items.map((s) => ({
                key: s.id,
                title: s.name,
                subtitle: [s.city, s.state].filter(Boolean).join(", "),
                meta: s.status === "approved" ? "setting up" : s.status,
              }))}
            />
          )
        }
      </AsyncView>
    </Screen>
  );
}
