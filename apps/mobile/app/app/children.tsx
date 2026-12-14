import { AsyncView } from "@/components/async-view";
import { ListCard } from "@/components/list-card";
import { Notice } from "@/components/notice";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function Children() {
  const { can } = useAuth();
  const children = useAsync(() => api.me.children(), []);
  if (!can("students.read.linked_children"))
    return (
      <Screen>
        <Notice tone="danger">You don't have access to this page.</Notice>
      </Screen>
    );
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        My children
      </Text>
      <AsyncView state={children}>
        {(list) =>
          list.length === 0 ? (
            <Notice title="No children linked yet">
              Your school links parents to students and verifies each relationship. If you expected to see your child here, contact the
              school office.
            </Notice>
          ) : (
            <ListCard
              items={list.map((c) => ({
                key: c.student_id,
                title: c.full_name,
                subtitle: `Admission ${c.admission_number} · ${c.school_name} · verified ${formatDate(c.verified_at)}`,
                meta: c.relationship,
              }))}
            />
          )
        }
      </AsyncView>
    </Screen>
  );
}
