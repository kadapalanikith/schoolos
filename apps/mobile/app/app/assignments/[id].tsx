import type { HomeworkOut, StudentAssignment, SubmissionDetail, SubmissionRow } from "@schoolos/types";
import { useLocalSearchParams } from "expo-router";
import { useEffect, useState } from "react";
import { Alert, StyleSheet, View } from "react-native";
import { AttachButton, Back, FileList, Pill, WorkPill, num, useAction, when } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card, Stat } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";
import { space } from "@/theme";

export default function Assignment() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { can } = useAuth();
  return (
    <Screen>
      <Back label="Assignments" to="/app/assignments" />
      {can("assignments.submit") ? (
        <MyWork key={id} id={id} />
      ) : can("assignments.manage.assigned") || can("assignments.read.school") ? (
        <Staff key={id} id={id} />
      ) : (
        <Notice tone="danger">You don&apos;t have access to this page.</Notice>
      )}
    </Screen>
  );
}

// ---- students --------------------------------------------------------------------------------------

function MyWork({ id }: { id: string }) {
  const state = useAsync(() => api.homework.mineOne(id), [id]);
  return <AsyncView state={state}>{(a) => <Editor first={a} />}</AsyncView>;
}

function Editor({ first }: { first: StudentAssignment }) {
  const [a, setA] = useState(first);
  const [body, setBody] = useState(first.work.body ?? "");
  const [done, setDone] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const w = a.work;
  const dirty = body !== (w.body ?? "");
  const save = () => api.homework.saveWork(a.id, body).then(setA);
  const act = (name: string, work: () => Promise<unknown>, message: string | null) => {
    setDone(null);
    void run(name, work).then((ok) => {
      if (ok) setDone(message);
    });
  };
  return (
    <>
      <Text variant="title" accessibilityRole="header">
        {a.title}
      </Text>
      <Text muted>
        {a.subject_name}
        {a.teacher_name ? ` · ${a.teacher_name}` : ""} · due {when(a.due_at)}
      </Text>
      <WorkPill status={w.status} late={w.is_late} overdue={a.overdue} />
      <Card>
        <Text variant="heading">What to do</Text>
        <Text>{a.instructions || "Your teacher hasn't written any instructions."}</Text>
        <FileList files={a.files} />
        <Text variant="caption" muted>
          {a.max_marks ? `${num(a.max_marks)} marks. ` : ""}
          {a.allow_late ? `Late work is accepted${a.late_until ? ` until ${when(a.late_until)}` : ""}.` : "Late work isn't accepted."}
        </Text>
      </Card>
      {w.feedback || w.marks !== null ? (
        <Notice
          tone={w.status === "returned" ? "warning" : "success"}
          title={w.status === "returned" ? "Your teacher asked for changes" : "Feedback"}
        >
          {w.marks !== null ? (
            <Text variant="label">
              {num(w.marks)} out of {num(a.max_marks)}
            </Text>
          ) : null}
          {w.feedback ? <Text>{w.feedback}</Text> : null}
        </Notice>
      ) : null}
      <Card>
        <Text variant="heading">Your work</Text>
        {!w.can_edit && (w.status === "not_started" || w.status === "draft") ? (
          <Notice tone="warning">
            This is closed, so work can&apos;t be handed in any more. Talk to your teacher if you need more time.
          </Notice>
        ) : null}
        {a.accepts_text && w.can_edit ? (
          <TextField
            label="Your answer"
            value={body}
            onChangeText={setBody}
            multiline
            maxLength={8000}
            textAlignVertical="top"
            style={styles.answer}
          />
        ) : w.body ? (
          <Text>{w.body}</Text>
        ) : null}
        {a.accepts_files ? (
          <>
            <FileList
              files={w.files}
              onRemove={w.can_edit ? (f) => act("file", () => api.homework.removeWorkFile(a.id, f.id).then(setA), null) : undefined}
            />
            {w.can_edit && w.files.length < a.max_files ? (
              <AttachButton onUpload={(f) => api.homework.addWorkFile(a.id, f).then(setA)} />
            ) : null}
          </>
        ) : null}
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {done && !error ? <Notice tone="success">{done}</Notice> : null}
        {w.can_edit ? (
          <Button
            label="Hand in"
            loading={busy === "submit"}
            onPress={() =>
              act(
                "submit",
                async () => {
                  if (dirty) await save();
                  setA(await api.homework.submit(a.id));
                },
                "Handed in. Your teacher can see it now.",
              )
            }
          />
        ) : null}
        {w.can_edit && a.accepts_text ? (
          <Button
            label="Save draft"
            variant="secondary"
            disabled={!dirty}
            loading={busy === "save"}
            onPress={() => act("save", save, "Draft saved. It isn't handed in yet.")}
          />
        ) : null}
        {w.can_withdraw ? (
          <Button
            label="Take back and edit"
            variant="secondary"
            loading={busy === "withdraw"}
            onPress={() =>
              Alert.alert("Take your work back?", "It won't count as handed in until you hand it in again before the due date.", [
                { text: "Keep it handed in", style: "cancel" },
                { text: "Take back", onPress: () => act("withdraw", () => api.homework.withdraw(a.id).then(setA), null) },
              ])
            }
          />
        ) : null}
        {w.submitted_at ? (
          <Text variant="caption" muted>
            Last handed in {when(w.submitted_at)}.
          </Text>
        ) : null}
      </Card>
    </>
  );
}

// ---- teachers --------------------------------------------------------------------------------------

function Staff({ id }: { id: string }) {
  const state = useAsync(() => api.homework.get(id), [id]);
  return <AsyncView state={state}>{(a) => <Manage first={a} />}</AsyncView>;
}

type Step = "publish" | "close" | "reopen" | "release";
const STEP: Record<Step, { label: string; title: string; text: string; yes: string }> = {
  publish: {
    label: "Publish to the class",
    title: "Publish this assignment?",
    text: "The class will see it and be told about it.",
    yes: "Publish",
  },
  close: {
    label: "Close assignment",
    title: "Stop accepting work?",
    text: "Students can't hand anything in after this. You can reopen it.",
    yes: "Close",
  },
  reopen: {
    label: "Reopen",
    title: "Reopen this assignment?",
    text: "Students can hand work in again, as its dates allow.",
    yes: "Reopen",
  },
  release: {
    label: "Release marks and feedback",
    title: "Release marks and feedback?",
    text: "Every student whose work you have reviewed sees theirs now.",
    yes: "Release",
  },
};

function Manage({ first }: { first: HomeworkOut }) {
  const [a, setA] = useState(first);
  const [open, setOpen] = useState<string | null>(null);
  const rows = useAsync(
    () => (a.status === "draft" ? Promise.resolve([]) : api.homework.submissions(a.id)),
    [a.id, a.status, a.released_at],
  );
  const { busy, error, run } = useAction();
  const refresh = () => api.homework.get(a.id).then(setA);
  const steps: Step[] = !a.can_manage
    ? []
    : a.status === "draft"
      ? ["publish"]
      : [a.status === "published" ? "close" : "reopen", ...(a.release_mode === "together" ? (["release"] as const) : [])];
  return (
    <>
      <Text variant="title" accessibilityRole="header">
        {a.title}
      </Text>
      <Text muted>
        {a.section_label} · {a.subject_name} · due {when(a.due_at)}
      </Text>
      <Card>
        <Text>{a.instructions || "No written instructions."}</Text>
        <FileList files={a.files} />
        {a.can_manage && a.status !== "closed" ? <AttachButton onUpload={(f) => api.homework.addFile(a.id, f).then(refresh)} /> : null}
        {a.status === "draft" ? <Notice>This is a draft. Students can&apos;t see it until you publish it.</Notice> : null}
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {steps.map((s) => (
          <Button
            key={s}
            label={STEP[s].label}
            variant={s === "publish" || s === "release" ? "primary" : "secondary"}
            loading={busy === s}
            onPress={() =>
              Alert.alert(STEP[s].title, STEP[s].text, [
                { text: "Cancel", style: "cancel" },
                { text: STEP[s].yes, onPress: () => void run(s, () => api.homework.step(a.id, s).then(setA)) },
              ])
            }
          />
        ))}
      </Card>
      {a.status !== "draft" ? (
        <>
          <View style={styles.stats}>
            <Stat label="Handed in" value={`${a.stats.submitted}/${a.stats.students}`} />
            <Stat label="To review" value={a.stats.to_review} />
          </View>
          <AsyncView state={rows}>
            {(list) =>
              list.map((r) => (
                <Row
                  key={r.student_id}
                  r={r}
                  max={a.max_marks}
                  open={open === r.student_id}
                  onToggle={() => setOpen(open === r.student_id ? null : r.student_id)}
                  onReviewed={() => {
                    rows.reload();
                    void refresh().catch(() => undefined); // the review itself is saved; only the totals are older
                  }}
                />
              ))
            }
          </AsyncView>
        </>
      ) : null}
    </>
  );
}

function Row({
  r,
  max,
  open,
  onToggle,
  onReviewed,
}: {
  r: SubmissionRow;
  max: number | null;
  open: boolean;
  onToggle: () => void;
  onReviewed: () => void;
}) {
  return (
    <Card>
      <View style={styles.between}>
        <Text variant="label" style={styles.flex}>
          {r.roll_number ? `${r.roll_number}. ` : ""}
          {r.full_name}
        </Text>
        {r.marks !== null ? (
          <Text variant="label">
            {num(r.marks)}/{num(max)}
          </Text>
        ) : null}
      </View>
      <WorkPill status={r.status} late={r.is_late} />
      {r.marks !== null && !r.released ? <Pill label="Not released yet" /> : null}
      {r.submission_id ? (
        <>
          <Button
            label={open ? "Hide" : r.status === "submitted" ? "Review" : "Open"}
            accessibilityLabel={`${open ? "Hide" : "Open"} work by ${r.full_name}`}
            variant="secondary"
            onPress={onToggle}
          />
          {open ? <Review submissionId={r.submission_id} onReviewed={onReviewed} /> : null}
        </>
      ) : null}
    </Card>
  );
}

function Review({ submissionId, onReviewed }: { submissionId: string; onReviewed: () => void }) {
  const state = useAsync(() => api.homework.submission(submissionId), [submissionId]);
  const [s, setS] = useState<SubmissionDetail | null>(null);
  const [marks, setMarks] = useState("");
  const [feedback, setFeedback] = useState("");
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!state.data) return;
    setS(state.data);
    setMarks(state.data.marks?.toString() ?? "");
    setFeedback(state.data.feedback ?? "");
  }, [state.data]);
  if (!s) return <AsyncView state={state}>{() => null}</AsyncView>;
  const max = s.assignment.max_marks;
  const value = marks === "" ? null : Number(marks);
  const bad = max && value !== null && !(value >= 0 && value <= max) ? `Enter a number from 0 to ${num(max)}` : null;
  const act = (action: "review" | "return") =>
    void run(action, () =>
      api.homework
        .review(s.id, { action, attempt: s.attempt, feedback: feedback.trim() || null, marks: action === "review" ? value : null })
        .then((d) => {
          setS(d);
          onReviewed();
        }),
    );
  return (
    <>
      <Text variant="caption" muted>
        Handed in {when(s.submitted_at)}
        {s.attempt > 1 ? ` · attempt ${s.attempt}` : ""}
      </Text>
      <Text>{s.body || "No written answer."}</Text>
      <FileList files={s.files} />
      {s.assignment.can_manage && (s.status === "submitted" || s.status === "reviewed") ? (
        <>
          {max ? (
            <TextField label={`Marks out of ${num(max)}`} value={marks} onChangeText={setMarks} keyboardType="decimal-pad" error={bad} />
          ) : null}
          <TextField
            label="Feedback"
            hint="The student sees this."
            value={feedback}
            onChangeText={setFeedback}
            multiline
            maxLength={8000}
          />
          {error ? <Notice tone="danger">{error}</Notice> : null}
          <Button
            label={s.status === "reviewed" ? "Update review" : "Save review"}
            loading={busy === "review"}
            disabled={!!bad || (!!max && value === null)}
            onPress={() => act("review")}
          />
          <Button
            label="Return for changes"
            variant="secondary"
            loading={busy === "return"}
            disabled={!feedback.trim()}
            onPress={() => act("return")}
          />
        </>
      ) : s.feedback ? (
        <Text muted>{s.feedback}</Text>
      ) : null}
    </>
  );
}

const styles = StyleSheet.create({
  answer: { minHeight: 160, paddingVertical: space[3] },
  stats: { flexDirection: "row", flexWrap: "wrap", gap: space[3] },
  between: { flexDirection: "row", justifyContent: "space-between", gap: space[2] },
  flex: { flex: 1 },
});
