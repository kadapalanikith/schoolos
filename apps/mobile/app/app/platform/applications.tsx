import { AsyncView } from "@/components/async-view";
import { ListCard } from "@/components/list-card";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function Applications() {
  const { can } = useAuth();
  const apps = useAsync(() => api.platform.applications({ status: "pending", page_size: 50 }), []);
  if (!can("platform.schools.review"))
    return (
      <Screen>
        <Notice tone="danger">You don't have access to this page.</Notice>
      </Screen>
    );
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Pending applications
      </Text>
      <Text muted>Review and decide on each application in the web workspace.</Text>
      <AsyncView state={apps}>
        {(page) =>
          page.items.length === 0 ? (
            <Notice>No applications are waiting for review.</Notice>
          ) : (
            <ListCard
              items={page.items.map((a) => ({
                key: a.id,
                title: a.school_name,
                subtitle: `${a.city}, ${a.state} · ${a.reference_code}`,
                meta: formatDate(a.created_at),
              }))}
            />
          )
        }
      </AsyncView>
    </Screen>
  );
}
