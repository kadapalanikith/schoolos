import { type AnnouncementInput, type AudienceRole, type MyAnnouncement, PRIORITY } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { Alert, Pressable, StyleSheet, View } from "react-native";
import { Choice, DocumentButton, Pill, useAction, when } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { StatePill } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { radius, space, touchTarget, useTheme } from "@/theme";

export default function Announcements() {
  const { can } = useAuth();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const author = can("notices.publish");
  const [tab, setTab] = useState<"mine" | "sent">("mine");
  const [writing, setWriting] = useState(false);
  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Announcements
      </Text>
      {!can("notices.read") ? (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      ) : writing ? (
        <Write
          admin={can("notices.manage")}
          onClose={(sent) => {
            setWriting(false);
            if (sent) setTab("sent");
          }}
        />
      ) : (
        <>
          {author ? (
            <>
              <Button label="New announcement" onPress={() => setWriting(true)} />
              <Choice
                label="Which announcements"
                value={tab}
                options={[
                  ["mine", "For me"],
                  ["sent", can("notices.manage") ? "All sent" : "Sent by me"],
                ]}
                onChange={setTab}
              />
            </>
          ) : null}
          {tab === "sent" && author ? <Sent /> : <Mine open={id} />}
        </>
      )}
    </Screen>
  );
}

function Mine({ open }: { open?: string }) {
  const state = useAsync(() => api.announcements.mine(), []);
  return (
    <AsyncView state={state}>
      {(list) => (
        <>
          {open && !list.some((a) => a.id === open) ? <Notice>That announcement has ended or is no longer available to you.</Notice> : null}
          {list.length === 0 ? <Notice>New announcements from your school appear here.</Notice> : null}
          {[...list.filter((a) => a.id === open), ...list.filter((a) => a.id !== open)].map((a) => (
            <Item key={a.id} a={a} opened={a.id === open} />
          ))}
        </>
      )}
    </AsyncView>
  );
}

/** The text is shown when it is opened, and that is when it counts as read. */
function Item({ a, opened }: { a: MyAnnouncement; opened: boolean }) {
  const [open, setOpen] = useState(opened);
  const [read, setRead] = useState(a.read);
  const [confirmed, setConfirmed] = useState(a.acknowledged);
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!open || read) return;
    api.announcements.read(a.id).then(
      () => setRead(true),
      () => undefined, // it simply stays marked new
    );
  }, [open, read, a.id]);
  return (
    <Card>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)} style={styles.head}>
        <Text variant="heading">{a.title}</Text>
        <View style={styles.wrap}>
          {a.priority === "normal" ? null : <StatePill state={PRIORITY[a.priority]} />}
          {read ? null : <Pill label="New" tone="info" />}
          {a.requires_ack && !confirmed ? <Pill label="Please confirm" tone="warning" /> : null}
        </View>
        <Text variant="caption" muted>
          {a.author_name ?? "Your school"} · {when(a.published_at)}
          {open ? "" : " · tap to read"}
        </Text>
      </Pressable>
      {open ? (
        <>
          <Text selectable>{a.body}</Text>
          {a.files.map((f) => (
            <DocumentButton
              key={f.id}
              label={f.file_name}
              url={api.announcements.fileUrl(f.id)}
              fileName={f.file_name}
              mime={f.content_type}
            />
          ))}
          {a.requires_ack ? (
            confirmed ? (
              <Pill label="You confirmed that you have read this" tone="success" />
            ) : (
              <Button
                label="I have read this"
                loading={!!busy}
                onPress={() => void run("ack", () => api.announcements.acknowledge(a.id).then(() => setConfirmed(true)))}
              />
            )
          ) : null}
          {error ? <Notice tone="danger">{error}</Notice> : null}
        </>
      ) : null}
    </Card>
  );
}

function Sent() {
  const state = useAsync(() => api.announcements.list({ limit: 50 }), []);
  return (
    <AsyncView state={state}>
      {(list) => (
        <>
          {list.length === 0 ? <Notice>Nothing written yet.</Notice> : null}
          {list.map((a) => (
            <Card key={a.id}>
              <Text variant="heading">{a.title}</Text>
              <Text variant="caption" muted>
                {a.audience_label} · {a.status === "published" ? when(a.published_at) : a.status}
              </Text>
              {a.status === "published" ? (
                <Text>
                  {a.read} of {a.recipients} read it{a.requires_ack ? `, ${a.acknowledged} confirmed it` : ""}
                </Text>
              ) : (
                <Text muted>Edit, schedule or publish it in the web workspace.</Text>
              )}
            </Card>
          ))}
        </>
      )}
    </AsyncView>
  );
}

/** Short announcements from the phone: teachers to their sections, administrators to the whole school. */
function Write({ admin, onClose }: { admin: boolean; onClose: (sent: boolean) => void }) {
  const { colors } = useTheme();
  const teaching = useAsync(() => (admin ? Promise.resolve(null) : api.me.teaching()), [admin]);
  const [who, setWho] = useState<"parent" | "student" | "both" | "teacher">("parent");
  const [sections, setSections] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [ack, setAck] = useState<"no" | "yes">("no");
  const { busy, error, run } = useAction();
  // Kept after a failed publication, so trying again can't create a second draft.
  const [draft, setDraft] = useState<string | null>(null);
  const roles: AudienceRole[] = who === "both" ? ["parent", "student"] : [who];
  const input: AnnouncementInput = {
    title: title.trim(),
    body: body.trim(),
    requires_ack: ack === "yes",
    audience: { roles, scope: admin ? "school" : "sections", ids: admin ? [] : sections },
  };
  const ready = input.title.length >= 2 && input.body && (admin || sections.length);
  const publish = () =>
    void run("send", async () => {
      const { recipients } = await api.announcements.preview(input.audience);
      if (!recipients) throw new Error("Nobody would receive this. Parents need a verified link to a child.");
      const sure = await new Promise<boolean>((resolve) =>
        Alert.alert(
          `Publish to ${recipients} ${recipients === 1 ? "person" : "people"}?`,
          "It can't be edited afterwards.",
          [
            { text: "Cancel", style: "cancel", onPress: () => resolve(false) },
            { text: "Publish", onPress: () => resolve(true) },
          ],
          { cancelable: true, onDismiss: () => resolve(false) },
        ),
      );
      if (!sure) return;
      let id = draft;
      if (id) await api.announcements.update(id, input);
      else {
        id = (await api.announcements.create(input)).summary.id;
        setDraft(id);
      }
      await api.announcements.publish(id);
      onClose(true);
    });
  return (
    <Card>
      <Text variant="label">For</Text>
      <Choice
        label="For"
        value={who}
        options={[["parent", "Parents"], ["student", "Students"], ["both", "Both"], ...(admin ? ([["teacher", "Teachers"]] as const) : [])]}
        onChange={setWho}
      />
      {admin ? (
        <Text variant="caption" muted>
          The whole school. For classes, files, scheduling or messages outside the app, use the web workspace.
        </Text>
      ) : (
        <AsyncView state={teaching}>
          {(t) => (
            <View style={styles.wrap}>
              {t?.sections.length === 0 ? <Text muted>You have no sections this year.</Text> : null}
              {t?.sections.map((s) => {
                const on = sections.includes(s.section_id);
                return (
                  <Pressable
                    key={s.section_id}
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: on }}
                    accessibilityLabel={s.label}
                    onPress={() => setSections(on ? sections.filter((x) => x !== s.section_id) : [...sections, s.section_id])}
                    style={[
                      styles.pick,
                      { borderColor: on ? colors.primary : colors.borderStrong, backgroundColor: on ? colors.primarySoft : colors.surface },
                    ]}
                  >
                    <Text variant="label">{s.label}</Text>
                  </Pressable>
                );
              })}
            </View>
          )}
        </AsyncView>
      )}
      <TextField label="Title" value={title} onChangeText={setTitle} maxLength={160} />
      <TextField label="Text" value={body} onChangeText={setBody} maxLength={10_000} multiline style={styles.area} />
      <Text variant="label">Ask them to confirm that they read it?</Text>
      <Choice
        label="Ask for confirmation"
        value={ack}
        options={[
          ["no", "No"],
          ["yes", "Yes"],
        ]}
        onChange={setAck}
      />
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Button label="Publish" loading={!!busy} disabled={!ready} onPress={publish} />
      <Button label="Cancel" variant="ghost" onPress={() => onClose(false)} />
    </Card>
  );
}

const styles = StyleSheet.create({
  head: { gap: space[2], minHeight: touchTarget.mobile, justifyContent: "center" },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  pick: { minHeight: touchTarget.mobile, justifyContent: "center", borderWidth: 1, borderRadius: radius.md, paddingHorizontal: space[4] },
  area: { minHeight: 140, textAlignVertical: "top", paddingVertical: space[3] },
});
