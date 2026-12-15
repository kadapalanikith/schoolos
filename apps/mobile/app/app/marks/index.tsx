import { type Href, useRouter } from "expo-router";
import { MarksPill } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, formatDay } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";

export default function Marks() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Marks
      </Text>
      {can("marks.enter") ? <Registers /> : <Notice tone="danger">You don&apos;t have access to this page.</Notice>}
    </Screen>
  );
}

function Registers() {
  const router = useRouter();
  const state = useAsync(() => api.marks.registers(), []);
  return (
    <AsyncView state={state}>
      {(list) =>
        list.length === 0 ? (
          <Notice title="No marks registers yet">When an exam with your subject is published, its register appears here.</Notice>
        ) : (
          [...list]
            .sort((a, b) => Number(b.can_enter) - Number(a.can_enter))
            .map((r) => (
              <Card key={r.sitting_id}>
                <Text variant="heading">
                  {r.section_label} · {r.subject_name}
                </Text>
                <Text muted>
                  {r.exam_name} · {r.held_on ? formatDay(r.held_on) : "no date yet"} · {r.entered}/{r.students} entered
                </Text>
                <MarksPill status={r.marks_status} />
                <Button
                  label={r.can_enter ? "Enter marks" : "View"}
                  accessibilityLabel={`${r.can_enter ? "Enter marks" : "View"}, ${r.section_label} ${r.subject_name}, ${r.exam_name}`}
                  variant={r.can_enter ? "primary" : "secondary"}
                  onPress={() => router.push(`/app/marks/${r.sitting_id}` as Href)}
                />
              </Card>
            ))
        )
      }
    </AsyncView>
  );
}
