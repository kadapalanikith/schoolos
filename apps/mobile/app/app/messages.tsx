import { type AttachmentInput, type ConversationDetail, type ConversationTopic, TOPIC_LABEL, type UploadLimits } from "@schoolos/types";
import { type Href, useLocalSearchParams, useRouter } from "expo-router";
import { useEffect, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Back, Choice, DocumentButton, Pill, useAction, when } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { useOnReturn } from "@/components/fees";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { pickFile } from "@/lib/files";
import { roleLabel } from "@/lib/format";
import { useAsync } from "@/lib/use-async";
import { radius, space, touchTarget, useTheme } from "@/theme";

const LIMITS: UploadLimits = { max_file_mb: 5, allowed_file_types: ["pdf", "image", "document", "text"] };

export default function Messages() {
  const { can } = useAuth();
  const p = useLocalSearchParams<{ id?: string; new?: string; student?: string }>();
  const allowed = can("messages.linked_children") || can("messages.assigned_classes") || can("messages.oversee");
  return (
    <Screen>
      {!allowed ? (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      ) : p.id ? (
        <Thread key={p.id} id={p.id} />
      ) : p.new ? (
        <Compose topic={p.new} student={p.student} />
      ) : (
        <List />
      )}
    </Screen>
  );
}

function List() {
  const router = useRouter();
  const { can } = useAuth();
  const parent = can("messages.linked_children");
  const [show, setShow] = useState<"open" | "closed">("open");
  const state = useAsync(() => api.conversations.list({ status: show }), [show]);
  useOnReturn(state.reload);
  return (
    <>
      <Text variant="title" accessibilityRole="header">
        Messages
      </Text>
      <Text muted>
        {parent ? "Write to the school office or your child's teachers." : "Conversations with verified parents about their children."}
      </Text>
      <Button label="New message" onPress={() => router.push("/app/messages?new=1" as Href)} />
      <Choice
        label="Show"
        value={show}
        options={[
          ["open", "Open"],
          ["closed", "Closed"],
        ]}
        onChange={setShow}
      />
      <AsyncView state={state}>
        {(list) => (
          <>
            {list.length === 0 ? <Notice>No conversations here.</Notice> : null}
            {list.map((c) => (
              <Pressable key={c.id} accessibilityRole="button" onPress={() => router.push(`/app/messages?id=${c.id}` as Href)}>
                <Card>
                  <Text variant="label">{c.subject}</Text>
                  <Text>
                    {c.student_name} · {parent ? (c.teacher_name ?? "School office") : c.guardian_name}
                  </Text>
                  <View style={styles.wrap}>
                    {c.unread ? <Pill label="New" tone="info" /> : null}
                    {c.escalated ? <Pill label="With the office" tone="warning" /> : null}
                  </View>
                  <Text variant="caption" muted>
                    {when(c.last_message_at)}
                  </Text>
                </Card>
              </Pressable>
            ))}
          </>
        )}
      </AsyncView>
    </>
  );
}

function Thread({ id }: { id: string }) {
  const { colors } = useTheme();
  const loaded = useAsync(() => api.conversations.get(id), [id]);
  const [latest, setLatest] = useState<ConversationDetail | null>(null);
  const [text, setText] = useState("");
  const [files, setFiles] = useState<AttachmentInput[]>([]);
  const [asking, setAsking] = useState<"escalate" | "close" | null>(null);
  const [reason, setReason] = useState("");
  const { busy, error, run } = useAction();
  const refresh = () =>
    void api.conversations
      .get(id)
      .then(setLatest)
      .catch(() => undefined); // what is on the screen stays
  useOnReturn(refresh);
  useEffect(() => {
    const t = setInterval(
      () =>
        void api.conversations
          .get(id)
          .then(setLatest)
          .catch(() => undefined),
      30_000,
    );
    return () => clearInterval(t);
  }, [id]);
  return (
    <>
      <Back label="Messages" to="/app/messages" />
      <AsyncView state={{ ...loaded, data: latest ?? loaded.data }}>
        {(d) => (
          <>
            <Text variant="title" accessibilityRole="header">
              {d.conversation.subject}
            </Text>
            <Text muted>
              About {d.conversation.student_name} · {TOPIC_LABEL[d.conversation.topic]} · {d.conversation.guardian_name} and{" "}
              {d.conversation.teacher_name ?? "the school office"}
            </Text>
            {d.messages.map((m) =>
              m.kind === "event" ? (
                <Text key={m.id} variant="caption" muted style={styles.event}>
                  {m.sender_name}: {m.body}
                </Text>
              ) : (
                <View
                  key={m.id}
                  style={[styles.bubble, m.mine ? styles.mine : null, { backgroundColor: m.mine ? colors.primarySoft : colors.muted }]}
                >
                  <Text variant="label">{m.mine ? "You" : `${m.sender_name} (${roleLabel(m.sender_role)})`}</Text>
                  <Text selectable>{m.body}</Text>
                  {m.files.map((f) => (
                    <DocumentButton
                      key={f.id}
                      label={f.file_name}
                      url={api.announcements.fileUrl(f.id)}
                      fileName={f.file_name}
                      mime={f.content_type}
                    />
                  ))}
                  <Text variant="caption" muted>
                    {when(m.created_at)}
                  </Text>
                </View>
              ),
            )}
            {d.can_write ? (
              <Card>
                <TextField label="Your message" value={text} onChangeText={setText} multiline maxLength={4000} style={styles.area} />
                {files.map((f, i) => (
                  <Button
                    key={i}
                    label={`Remove ${f.file_name}`}
                    variant="ghost"
                    onPress={() => setFiles(files.filter((_, k) => k !== i))}
                  />
                ))}
                {files.length < 3 ? (
                  <Button
                    label="Attach a file"
                    variant="secondary"
                    loading={busy === "file"}
                    onPress={() =>
                      void run("file", async () => {
                        const f = await pickFile(LIMITS);
                        if (f) setFiles([...files, { file_name: f.file_name, data: f.content_base64 }]);
                      })
                    }
                  />
                ) : null}
                <Button
                  label="Send"
                  loading={busy === "send"}
                  disabled={!text.trim()}
                  onPress={() =>
                    void run("send", () =>
                      api.conversations.send(id, { body: text.trim(), files }).then((next) => {
                        setLatest(next);
                        setText("");
                        setFiles([]);
                      }),
                    )
                  }
                />
              </Card>
            ) : d.blocked_reason ? (
              <Notice>{d.blocked_reason}</Notice>
            ) : null}
            {error ? <Notice tone="danger">{error}</Notice> : null}
            {asking ? (
              <Card>
                <TextField
                  label={asking === "close" ? "Why is it finished?" : "What should the office know?"}
                  value={reason}
                  onChangeText={setReason}
                  maxLength={300}
                />
                <Button
                  label={asking === "close" ? "Close conversation" : "Ask the office to join"}
                  loading={busy === "end"}
                  disabled={reason.trim().length < 3}
                  onPress={() =>
                    void run("end", () =>
                      api.conversations.end(id, asking, reason.trim()).then((next) => {
                        setLatest(next);
                        setAsking(null);
                        setReason("");
                      }),
                    )
                  }
                />
                <Button label="Not now" variant="ghost" onPress={() => setAsking(null)} />
              </Card>
            ) : (
              <View style={styles.wrap}>
                {d.can_escalate ? (
                  <Button label="Ask the office to join" variant="secondary" onPress={() => setAsking("escalate")} />
                ) : null}
                {d.can_close ? <Button label="Close" variant="ghost" onPress={() => setAsking("close")} /> : null}
              </View>
            )}
          </>
        )}
      </AsyncView>
    </>
  );
}

function Compose({ topic, student }: { topic: string; student?: string }) {
  const router = useRouter();
  const { can } = useAuth();
  const parent = can("messages.linked_children");
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const people = useAsync(() => api.conversations.contacts(term), [term]);
  const [about, setAbout] = useState(student ?? "");
  const [to, setTo] = useState("0");
  const [kind, setKind] = useState<ConversationTopic>(topic in TOPIC_LABEL ? (topic as ConversationTopic) : "academic");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const { busy, error, run } = useAction();
  return (
    <>
      <Back label="Messages" to="/app/messages" />
      <Text variant="title" accessibilityRole="header">
        New message
      </Text>
      {parent ? null : (
        <TextField
          label="Find the student"
          hint="Type the name, then press search."
          value={q}
          onChangeText={setQ}
          returnKeyType="search"
          onSubmitEditing={() => setTerm(q.trim())}
        />
      )}
      <AsyncView state={people}>
        {(list) => {
          const chosen = list.find((s) => s.student_id === about) ?? (list.length === 1 || parent ? list[0] : undefined);
          const contact = chosen?.contacts[Number(to)] ?? chosen?.contacts[0];
          if (!list.length)
            return <Notice>{parent ? "No child is linked to you yet." : "No student with a verified parent matches."}</Notice>;
          return (
            <Card>
              <Text variant="label">About</Text>
              <Choice
                label="About"
                value={chosen?.student_id ?? ""}
                options={list.slice(0, 30).map((s) => [s.student_id, s.student_name] as const)}
                onChange={(v) => {
                  setAbout(v);
                  setTo("0");
                }}
              />
              {chosen ? (
                <>
                  <Text variant="label">To</Text>
                  <Choice
                    label="To"
                    value={to}
                    options={chosen.contacts.map((c, i) => [String(i), `${c.name} (${c.detail})`] as const)}
                    onChange={setTo}
                  />
                </>
              ) : null}
              <Text variant="label">Topic</Text>
              <Choice
                label="Topic"
                value={kind}
                options={Object.entries(TOPIC_LABEL) as [ConversationTopic, string][]}
                onChange={setKind}
              />
              <TextField label="Subject" value={subject} onChangeText={setSubject} maxLength={160} />
              <TextField label="Message" value={body} onChangeText={setBody} multiline maxLength={4000} style={styles.area} />
              {error ? <Notice tone="danger">{error}</Notice> : null}
              <Button
                label="Send"
                loading={!!busy}
                disabled={!contact || subject.trim().length < 2 || !body.trim()}
                onPress={() =>
                  void run("send", async () => {
                    if (!chosen || !contact) return;
                    const c = await api.conversations.start({
                      student_id: chosen.student_id,
                      teacher_membership_id: parent ? contact.membership_id : null,
                      guardian_membership_id: parent ? null : contact.membership_id,
                      topic: kind,
                      subject: subject.trim(),
                      body: body.trim(),
                    });
                    router.replace(`/app/messages?id=${c.conversation.id}` as Href);
                  })
                }
              />
            </Card>
          );
        }}
      </AsyncView>
    </>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  bubble: {
    maxWidth: "88%",
    alignSelf: "flex-start",
    borderRadius: radius.lg,
    padding: space[3],
    gap: space[1],
    minHeight: touchTarget.mobile,
  },
  mine: { alignSelf: "flex-end" },
  event: { textAlign: "center" },
  area: { minHeight: 110, textAlignVertical: "top", paddingVertical: space[3] },
});
