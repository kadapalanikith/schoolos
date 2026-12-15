import { ApiError } from "@schoolos/api-client";
import type { MarkRow, MarkStatus, RegisterDetail } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { useState } from "react";
import { Alert, StyleSheet, View } from "react-native";
import { Back, Choice, MarksPill, num, pct } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, Stat, failureText, formatDay } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

export default function Register() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { can } = useAuth();
  return (
    <Screen>
      <Back label="Marks" to="/app/marks" />
      {can("marks.enter") ? <Load key={id} id={id} /> : <Notice tone="danger">You don&apos;t have access to this page.</Notice>}
    </Screen>
  );
}

function Load({ id }: { id: string }) {
  const [tick, setTick] = useState(0);
  const state = useAsync(() => api.marks.register(id).then((d) => ({ d, tick })), [id, tick]);
  return <AsyncView state={state}>{(x) => <Editor key={x.tick} id={id} first={x.d} onReload={() => setTick((t) => t + 1)} />}</AsyncView>;
}

interface Draft {
  status: MarkStatus | "";
  marks: string;
}
const draftOf = (r: MarkRow): Draft => ({ status: r.status ?? "", marks: r.marks?.toString() ?? "" });
const WORD = { scored: "Marks", absent: "Absent", exempt: "Exempt" } as const;

/** Typed marks stay a local draft until the server confirms them; a failed save keeps the draft. */
function Editor({ id, first, onReload }: { id: string; first: RegisterDetail; onReload: () => void }) {
  const [d, setD] = useState(first);
  const [draft, setDraft] = useState<Record<string, Draft>>({});
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [message, setMessage] = useState<{ tone: "success" | "danger"; text: string; stale?: boolean } | null>(null);
  const [rowErrors, setRowErrors] = useState<Record<string, string>>({});
  const i = d.info;
  const reopened = i.marks_status === "reopened";
  const changed = d.rows.filter((r) => {
    const x = draft[r.student_id];
    const was = draftOf(r);
    return x && x.status !== "" && (x.status !== was.status || x.marks !== was.marks);
  });
  const problem = (x: Draft): string | null => {
    if (x.status !== "scored") return null;
    const n = Number(x.marks);
    if (x.marks === "") return "Enter marks, or choose absent or exempt.";
    if (!Number.isFinite(n) || n < 0) return "Marks can't be below zero.";
    if (n > i.max_marks) return `The maximum is ${num(i.max_marks)}.`;
    return null;
  };
  const invalid = changed.some((r) => problem(draft[r.student_id]!));

  const act = (name: string, call: () => Promise<RegisterDetail>, done: string) => {
    if (busy) return;
    setBusy(name);
    setMessage(null);
    setRowErrors({});
    call()
      .then((x) => {
        setD(x);
        setDraft({});
        setReason("");
        setMessage({ tone: "success", text: done });
      })
      .catch((e: unknown) => {
        setMessage({ tone: "danger", text: failureText(e), stale: e instanceof ApiError && e.code === "marks_changed" });
        if (e instanceof ApiError && Array.isArray(e.details)) {
          const list = e.details as { student_id?: string; message?: string }[];
          setRowErrors(
            Object.fromEntries(list.flatMap((x) => (x.student_id ? [[x.student_id, x.message ?? "Check this entry."] as const] : []))),
          );
        }
      })
      .finally(() => setBusy(null));
  };
  const save = () =>
    act(
      "save",
      () =>
        api.marks.save(id, {
          entries: changed.map((r) => {
            const x = draft[r.student_id]!;
            return {
              student_id: r.student_id,
              status: x.status as MarkStatus,
              marks: x.status === "scored" ? Number(x.marks) : null,
              remark: r.remark, // remarks are edited on the web; saving here keeps them
              revision: r.revision,
            };
          }),
          reason: reopened ? reason.trim() : null,
        }),
      "Saved.",
    );

  return (
    <>
      <Text variant="title" accessibilityRole="header">
        {i.subject_name}: {i.section_label}
      </Text>
      <Text muted>
        {i.exam_name} · {i.held_on ? formatDay(i.held_on) : "no date yet"} · out of {num(i.max_marks)}
        {i.pass_marks !== null ? `, pass mark ${num(i.pass_marks)}` : ""}
      </Text>
      <MarksPill status={i.marks_status} />
      <View style={styles.stats}>
        <Stat label="Entered" value={`${i.entered}/${i.students}`} />
        <Stat label="Average" value={pct(d.summary.average_percent)} />
      </View>
      {reopened && i.can_enter ? (
        <Notice tone="warning" title="Reopened for correction">
          Each change needs a reason. The old mark stays in the history.
        </Notice>
      ) : null}
      {!i.can_enter ? (
        <Notice>
          {i.marks_status === "draft" || reopened
            ? "Marks can be entered once the paper has been held."
            : "These marks have been submitted. An administrator can reopen them if something needs correcting."}
        </Notice>
      ) : null}
      {d.rows.map((r) => {
        const x = draft[r.student_id] ?? draftOf(r);
        const bad = rowErrors[r.student_id] ?? (draft[r.student_id] ? problem(x) : null);
        const set = (next: Draft) => {
          setMessage(null);
          setDraft((all) => ({ ...all, [r.student_id]: next }));
        };
        return (
          <Card key={r.student_id}>
            <View style={styles.between}>
              <Text variant="label" style={styles.flex}>
                {r.roll_number ? `${r.roll_number}. ` : ""}
                {r.full_name}
              </Text>
              {!i.can_enter ? (
                <Text variant="label">
                  {r.status === "scored" ? `${num(r.marks)}/${num(i.max_marks)}` : r.status ? WORD[r.status] : "Not entered"}
                </Text>
              ) : null}
            </View>
            {i.can_enter ? (
              <>
                <Choice<MarkStatus | "">
                  label={`Attendance, ${r.full_name}`}
                  value={x.status}
                  options={[
                    ["scored", "Marks"],
                    ["absent", "Absent"],
                    ["exempt", "Exempt"],
                  ]}
                  onChange={(status) => set({ status, marks: status === "scored" ? x.marks : "" })}
                />
                {x.status === "absent" || x.status === "exempt" ? null : (
                  <TextField
                    label={`Marks out of ${num(i.max_marks)}`}
                    accessibilityLabel={`Marks, ${r.full_name}`}
                    value={x.marks}
                    onChangeText={(marks) => set({ marks, status: marks === "" && !r.status ? "" : "scored" })}
                    keyboardType="decimal-pad"
                    error={bad}
                  />
                )}
                {bad && (x.status === "absent" || x.status === "exempt") ? <Notice tone="danger">{bad}</Notice> : null}
              </>
            ) : null}
            {r.remark ? (
              <Text variant="caption" muted>
                {r.remark}
              </Text>
            ) : null}
          </Card>
        );
      })}
      {reopened && changed.length ? (
        <TextField label="Reason for the correction" value={reason} onChangeText={setReason} maxLength={500} />
      ) : null}
      {message ? (
        <Notice tone={message.tone}>
          <Text>{message.text}</Text>
          {message.stale ? <Button label="Load the latest marks" variant="secondary" onPress={onReload} /> : null}
        </Notice>
      ) : null}
      {i.can_enter ? (
        <>
          {changed.length ? <Text muted>{changed.length} not saved yet.</Text> : null}
          <Button
            label="Save marks"
            loading={busy === "save"}
            disabled={!changed.length || invalid || (reopened && reason.trim().length < 3)}
            onPress={save}
          />
          <Button
            label="Submit for approval"
            variant="secondary"
            loading={busy === "submit"}
            disabled={changed.length > 0 || i.students === 0 || i.entered < i.students}
            onPress={() =>
              Alert.alert("Submit these marks?", "You can't change them after this unless an administrator reopens the register.", [
                { text: "Cancel", style: "cancel" },
                { text: "Submit", onPress: () => act("submit", () => api.marks.submit(id), "Submitted for approval.") },
              ])
            }
          />
        </>
      ) : null}
    </>
  );
}

const styles = StyleSheet.create({
  stats: { flexDirection: "row", flexWrap: "wrap", gap: space[3] },
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[2] },
  flex: { flex: 1 },
});
