import { errorMessage } from "@schoolos/api-client";
import { useRouter } from "expo-router";
import { useState } from "react";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { ListCard } from "@/components/list-card";
import { Notice } from "@/components/notice";
import { ContactPreferences } from "@/components/preferences";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { api } from "@/lib/api";
import { useAuth, useSession } from "@/lib/auth/auth-context";
import { formatDate } from "@/lib/format";
import { useAsync } from "@/lib/use-async";

export default function Account() {
  const session = useSession();
  const { signOut } = useAuth();
  const router = useRouter();
  const sessions = useAsync(() => api.auth.sessions(), []);
  const [busy, setBusy] = useState<"out" | "all" | null>(null);
  const [error, setError] = useState<string | null>(null);
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Account
      </Text>
      <Text muted>
        {session.user.full_name} · {session.user.email_masked ?? session.user.phone_masked}
      </Text>
      {session.permissions.includes("notices.read") ? <ContactPreferences /> : null}
      <Text variant="heading" accessibilityRole="header">
        Signed-in devices
      </Text>
      <AsyncView state={sessions}>
        {(list) => (
          <ListCard
            items={list.map((s) => ({
              key: s.id,
              title: s.client === "mobile" ? "Mobile app" : "Web browser",
              subtitle: `Last active ${formatDate(s.last_seen_at)}`,
              meta: s.current ? "This device" : undefined,
            }))}
          />
        )}
      </AsyncView>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Button
        label="Sign out"
        loading={busy === "out"}
        onPress={() => {
          setBusy("out");
          void signOut().then(() => router.replace("/"));
        }}
      />
      <Button
        label="Sign out on all devices"
        variant="secondary"
        loading={busy === "all"}
        onPress={() => {
          setBusy("all");
          api.auth
            .logoutAll()
            .then(() => signOut())
            .then(() => router.replace("/"))
            .catch((e: unknown) => {
              setError(errorMessage(e));
              setBusy(null);
            });
        }}
      />
    </Screen>
  );
}
