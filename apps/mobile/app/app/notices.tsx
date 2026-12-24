import { type Href, useRouter } from "expo-router";
import { Pill, useAction, when } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";

/** The pages a notice can lead to that exist in the app. */
const IN_APP = /^\/app\/(assignments|exams|results|fees|announcements|messages|leave)(\/[0-9a-f-]+)?(\?(student|id)=[0-9a-f-]+)?$/;

export default function Notices() {
  const { can } = useAuth();
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Notifications
      </Text>
      {can("notices.read") ? <List /> : <Notice tone="danger">You don&apos;t have access to this page.</Notice>}
    </Screen>
  );
}

function List() {
  const router = useRouter();
  const state = useAsync(() => api.notices.list({ limit: 50 }), []);
  const { busy, error, run } = useAction();
  return (
    <AsyncView state={state}>
      {(list) => (
        <>
          {error ? <Notice tone="danger">{error}</Notice> : null}
          {list.unread ? (
            <Button
              label="Mark all as read"
              variant="secondary"
              loading={busy === "all"}
              onPress={() => void run("all", () => api.notices.readAll().then(state.reload))}
            />
          ) : null}
          {list.items.length === 0 ? <Notice>You&apos;ll be told here when something new is published.</Notice> : null}
          {list.items.map((n) => (
            <Card key={n.id}>
              <Text variant="heading">{n.title}</Text>
              {n.read ? null : <Pill label="New" tone="info" />}
              <Text>{n.body}</Text>
              <Text variant="caption" muted>
                {when(n.created_at)}
              </Text>
              {n.link && IN_APP.test(n.link) ? (
                <Button
                  label="Open"
                  accessibilityLabel={`Open: ${n.title}`}
                  variant="secondary"
                  onPress={() => {
                    if (!n.read) void api.notices.read(n.id).catch(() => undefined); // it simply stays marked new
                    router.push(n.link as Href);
                  }}
                />
              ) : null}
            </Card>
          ))}
        </>
      )}
    </AsyncView>
  );
}
