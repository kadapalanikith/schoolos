import type { LeaveCategory, LeaveOut } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { Alert, StyleSheet, View } from "react-native";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, failureText, formatDay } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

const STUDENT: LeaveCategory[] = ["sick", "medical", "family", "other"];
const STAFF: LeaveCategory[] = ["casual", "sick", "medical", "earned", "official", "family", "other"];
const YMD = /^\d{4}-\d{2}-\d{2}$/;

export default function LeaveScreen() {
  const { can } = useAuth();
  const params = useLocalSearchParams<{ student?: string }>();
  const parent = can("leave.request.linked_children");
  const self = can("leave.request.self");
  const approver = can("leave.approve") || can("leave.approve.assigned_classes");
  const list = useAsync(() => api.leave.list(), []);
  const ctx = useAsync(() => api.config.context(), []);
  const children = useAsync(() => (parent ? api.me.children() : Promise.resolve([])), [parent]);
  const [studentId, setStudentId] = useState(params.student ?? "");
  const categories = parent ? STUDENT : STAFF;
  const [category, setCategory] = useState<LeaveCategory>(categories[0]!);
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string } | null>(null);
  const [rejecting, setRejecting] = useState<{ id: string; note: string } | null>(null);
  useEffect(() => {
    const first = children.data?.[0];
    if (parent && !studentId && first) setStudentId(first.student_id);
  }, [children.data, parent, studentId]);
  useEffect(() => {
    if (ctx.data && !from) setFrom(ctx.data.today);
  }, [ctx.data, from]);

  const canRequest = parent || self;
  const valid = YMD.test(from) && (!to || YMD.test(to)) && reason.trim().length >= 3 && (!parent || studentId);

  const submit = () => {
    setBusy(true);
    setMessage(null);
    api.leave
      .create({
        kind: parent ? "student" : "staff",
        student_id: parent ? studentId : null,
        category,
        starts_on: from,
        ends_on: to || from,
        reason,
      })
      .then((l) => {
        setMessage({ tone: "success", text: `Leave requested for ${l.subject_name}. You'll see the decision here.` });
        setReason("");
        setTo("");
        list.reload();
      })
      .catch((err: unknown) => setMessage({ tone: "danger", text: failureText(err) }))
      .finally(() => setBusy(false));
  };

  const decide = (l: LeaveOut, decision: "approve" | "reject") => {
    const run = (note: string | null) =>
      api.leave.decide(l.id, { decision, note }).then(list.reload, (err: unknown) => Alert.alert("Not saved", failureText(err)));
    if (decision === "approve") {
      Alert.alert(`Approve leave for ${l.subject_name}?`, "Absences already marked on these days become excused.", [
        { text: "Cancel", style: "cancel" },
        { text: "Approve", onPress: () => void run(null) },
      ]);
    } else {
      setRejecting({ id: l.id, note: "" });
    }
  };

  return (
    <Screen>
      <Text variant="title" accessibilityRole="header">
        Leave
      </Text>
      {canRequest ? (
        <Card>
          <Text variant="heading">Request leave</Text>
          {parent ? (
            <View style={styles.wrap}>
              {(children.data ?? []).map((c) => (
                <Button
                  key={c.student_id}
                  label={c.full_name}
                  variant={c.student_id === studentId ? "primary" : "secondary"}
                  onPress={() => setStudentId(c.student_id)}
                />
              ))}
              {children.data?.length === 0 ? <Text muted>No verified children yet.</Text> : null}
            </View>
          ) : null}
          <View style={styles.wrap}>
            {categories.map((c) => (
              <Button
                key={c}
                label={c[0]!.toUpperCase() + c.slice(1)}
                variant={c === category ? "primary" : "secondary"}
                onPress={() => setCategory(c)}
              />
            ))}
          </View>
          <TextField
            label="From (YYYY-MM-DD)"
            value={from}
            onChangeText={setFrom}
            autoCapitalize="none"
            keyboardType="numbers-and-punctuation"
            error={from && !YMD.test(from) ? "Use YYYY-MM-DD" : null}
          />
          <TextField
            label="To (optional)"
            hint="Leave blank for one day."
            value={to}
            onChangeText={setTo}
            autoCapitalize="none"
            keyboardType="numbers-and-punctuation"
            error={to && !YMD.test(to) ? "Use YYYY-MM-DD" : null}
          />
          <TextField label="Reason" value={reason} onChangeText={setReason} multiline maxLength={1000} />
          {message ? <Notice tone={message.tone}>{message.text}</Notice> : null}
          <Button label="Send request" loading={busy} disabled={!valid} onPress={submit} />
        </Card>
      ) : null}
      <AsyncView state={list}>
        {(items) =>
          items.length === 0 ? (
            <Notice>No leave requests yet.</Notice>
          ) : (
            <View style={styles.gap}>
              {items.map((l) => (
                <Card key={l.id}>
                  <View style={styles.between}>
                    <Text variant="label" style={styles.flex}>
                      {l.subject_name}
                      {l.section_label ? ` · ${l.section_label}` : ""}
                    </Text>
                    <Text variant="label">{l.status}</Text>
                  </View>
                  <Text muted>
                    {l.category} · {formatDay(l.starts_on)}
                    {l.ends_on !== l.starts_on ? ` – ${formatDay(l.ends_on)}` : ""} · “{l.reason}”
                  </Text>
                  {l.decision_note ? <Text muted>Note: {l.decision_note}</Text> : null}
                  {rejecting?.id === l.id ? (
                    <>
                      <TextField
                        label="Reason for rejecting"
                        hint="The requester sees this."
                        value={rejecting.note}
                        onChangeText={(note) => setRejecting({ id: l.id, note })}
                        maxLength={500}
                      />
                      <View style={styles.wrap}>
                        <Button
                          label="Reject request"
                          disabled={rejecting.note.trim().length < 3}
                          onPress={() =>
                            void api.leave.decide(l.id, { decision: "reject", note: rejecting.note.trim() }).then(
                              () => {
                                setRejecting(null);
                                list.reload();
                              },
                              (err: unknown) => Alert.alert("Not saved", failureText(err)),
                            )
                          }
                        />
                        <Button label="Cancel" variant="ghost" onPress={() => setRejecting(null)} />
                      </View>
                    </>
                  ) : approver && l.can_decide ? (
                    <View style={styles.wrap}>
                      <Button label="Approve" onPress={() => decide(l, "approve")} />
                      <Button label="Reject" variant="secondary" onPress={() => decide(l, "reject")} />
                    </View>
                  ) : null}
                  {l.can_cancel ? (
                    <Button
                      label="Cancel request"
                      variant="ghost"
                      onPress={() =>
                        Alert.alert("Cancel this request?", undefined, [
                          { text: "Keep", style: "cancel" },
                          {
                            text: "Cancel request",
                            style: "destructive",
                            onPress: () =>
                              void api.leave.cancel(l.id).then(list.reload, (e: unknown) => Alert.alert("Not cancelled", failureText(e))),
                          },
                        ])
                      }
                    />
                  ) : null}
                </Card>
              ))}
            </View>
          )
        }
      </AsyncView>
    </Screen>
  );
}

const styles = StyleSheet.create({
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: space[2] },
  gap: { gap: space[3] },
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[2] },
  flex: { flex: 1 },
});
