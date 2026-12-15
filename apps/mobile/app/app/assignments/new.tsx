import { type Href, useRouter } from "expo-router";
import { useState } from "react";
import { Back, Choice, useAction } from "@/components/academics";
import { AsyncView } from "@/components/async-view";
import { Button } from "@/components/button";
import { Notice } from "@/components/notice";
import { Card } from "@/components/ops";
import { Screen } from "@/components/screen";
import { Text } from "@/components/text";
import { TextField } from "@/components/text-field";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth/auth-context";
import { useAsync } from "@/lib/use-async";

const YMD = /^\d{4}-\d{2}-\d{2}$/;
const HM = /^([01]\d|2[0-3]):[0-5]\d$/;

/** Saved as a draft first, so files can be attached and the class sees nothing until it's published. */
export default function NewAssignment() {
  const { can } = useAuth();
  return (
    <Screen>
      <Back label="Assignments" to="/app/assignments" />
      <Text variant="title" accessibilityRole="header">
        New assignment
      </Text>
      {can("assignments.manage.assigned") ? <Form /> : <Notice tone="danger">You don&apos;t have access to this page.</Notice>}
    </Screen>
  );
}

function Form() {
  const router = useRouter();
  const options = useAsync(() => api.homework.options(), []);
  const [pair, setPair] = useState("");
  const [title, setTitle] = useState("");
  const [instructions, setInstructions] = useState("");
  const [date, setDate] = useState("");
  const [time, setTime] = useState("18:00");
  const [marks, setMarks] = useState("");
  const [late, setLate] = useState<"no" | "yes">("no");
  const [release, setRelease] = useState<"on_review" | "together">("on_review");
  const { busy, error, run } = useAction();
  const due = YMD.test(date) && HM.test(time) ? new Date(`${date}T${time}:00`) : null;
  const maxMarks = marks === "" ? null : Number(marks);
  const marksBad = maxMarks !== null && !(maxMarks > 0 && maxMarks <= 1000);
  const valid = !!pair && title.trim().length >= 2 && !!due && !Number.isNaN(due.getTime()) && !marksBad;
  const save = () =>
    run("save", async () => {
      const [section_id, subject_id] = pair.split("|") as [string, string];
      const a = await api.homework.create({
        section_id,
        subject_id,
        title: title.trim(),
        instructions: instructions.trim(),
        due_at: due!.toISOString(),
        max_marks: maxMarks,
        allow_late: late === "yes",
        release_mode: release,
      });
      router.replace(`/app/assignments/${a.id}` as Href);
    });
  return (
    <AsyncView state={options}>
      {(list) =>
        list.length === 0 ? (
          <Notice title="No classes to set work for">Your administrator needs to assign you a class and subject first.</Notice>
        ) : (
          <Card>
            <Text variant="label">Class and subject</Text>
            <Choice
              label="Class and subject"
              value={pair}
              options={list.map((o) => [`${o.section_id}|${o.subject_id}`, `${o.section_label} · ${o.subject_name}`] as const)}
              onChange={setPair}
            />
            <TextField label="Title" value={title} onChangeText={setTitle} maxLength={160} />
            <TextField label="Instructions" value={instructions} onChangeText={setInstructions} multiline maxLength={8000} />
            <TextField
              label="Due date (YYYY-MM-DD)"
              value={date}
              onChangeText={setDate}
              autoCapitalize="none"
              keyboardType="numbers-and-punctuation"
              error={date && !YMD.test(date) ? "Use YYYY-MM-DD" : null}
            />
            <TextField
              label="Due time (24-hour, HH:MM)"
              value={time}
              onChangeText={setTime}
              keyboardType="numbers-and-punctuation"
              error={HM.test(time) ? null : "Use HH:MM, such as 18:00"}
            />
            <TextField
              label="Marks (optional)"
              hint="Leave blank if it isn't marked."
              value={marks}
              onChangeText={setMarks}
              keyboardType="decimal-pad"
              error={marksBad ? "Enter a number above 0, up to 1000" : null}
            />
            <Text variant="label">Late work</Text>
            <Choice
              label="Late work"
              value={late}
              options={[
                ["no", "Not accepted"],
                ["yes", "Accepted, marked late"],
              ]}
              onChange={setLate}
            />
            <Text variant="label">Students see marks and feedback</Text>
            <Choice
              label="Students see marks and feedback"
              value={release}
              options={[
                ["on_review", "As I review each one"],
                ["together", "When I release them all"],
              ]}
              onChange={setRelease}
            />
            {error ? <Notice tone="danger">{error}</Notice> : null}
            <Button label="Save draft" loading={!!busy} disabled={!valid} onPress={() => void save()} />
            <Text variant="caption" muted>
              Next you can attach files and publish it to the class.
            </Text>
          </Card>
        )
      }
    </AsyncView>
  );
}
